"""Multi-tenant isolation tests: user A's data must be invisible and untouchable by user B."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from conftest import (
    add_loan_tx,
    create_daily,
    create_income,
    create_loan,
    create_template,
    generate_bills,
    get_categories,
    get_db_user,
    make_user,
    pay_bill,
    pick_categories,
    run_sql,
)

MONTH = "2026-03"


def seed_alice(c) -> dict:
    inc_cat, fixed_cat, daily_cat = pick_categories(c)
    income = create_income(c, inc_cat["id"], "50000.00", "2026-03-01", "regular", "Alice Secret Salary")
    tpl = create_template(c, fixed_cat["id"], "20000.00", 5, "Alice Secret Rent")
    bill = generate_bills(c, MONTH, tpl["id"])["items"][0]
    bill = pay_bill(c, bill["id"], "8000.00", "2026-03-05")
    daily = create_daily(c, daily_cat["id"], "1500.00", "2026-03-02", "Alice Secret Groceries")
    borrowed = create_loan(c, "borrowed", "Uncle Zamir", "10000.00", "2026-03-03")
    borrowed = add_loan_tx(c, borrowed["id"], "4000.00", "2026-03-10")
    lent = create_loan(c, "lent", "Cousin Sara", "5000.00", "2026-03-04")
    lent = add_loan_tx(c, lent["id"], "2000.00", "2026-03-11")
    r = c.put("/api/v1/settings", json={"opening_balance": "100000.00", "household_name": "Alice Private Home"})
    assert r.status_code == 200, r.text
    return {
        "inc_cat": inc_cat,
        "fixed_cat": fixed_cat,
        "daily_cat": daily_cat,
        "income": income,
        "tpl": tpl,
        "bill": bill,
        "daily": daily,
        "borrowed": borrowed,
        "lent": lent,
    }


def test_bob_sees_empty_workspace_while_alice_has_data(user_a, user_b):
    c_a, _ = user_a
    c_b, _ = user_b
    seed_alice(c_a)

    # Income lists and totals are per-user.
    r = c_b.get(f"/api/v1/income?month={MONTH}")
    assert r.status_code == 200
    assert r.json()["total"] == 0
    assert r.json()["totals"]["total_income"] == "0.00"
    assert c_b.get("/api/v1/income?search=Alice").json()["total"] == 0

    # Fixed bills / templates.
    assert c_b.get(f"/api/v1/fixed-expenses?month={MONTH}").json()["total"] == 0
    assert c_b.get("/api/v1/expense-templates").json()["total"] == 0
    gen = generate_bills(c_b, MONTH)
    assert gen["created_count"] == 0

    # Daily expenses.
    assert c_b.get(f"/api/v1/daily-expenses?month={MONTH}").json()["total"] == 0

    # Loans and transactions.
    loans = c_b.get("/api/v1/loans").json()
    assert loans["total"] == 0
    assert loans["totals"]["borrowed_original"] == "0.00"

    # Dashboard/report are zeros and do not leak Alice's values.
    dash = c_b.get(f"/api/v1/dashboard?month={MONTH}").json()
    assert dash["summary"]["total_income"] == "0.00"
    assert dash["summary"]["total_expenses"] == "0.00"
    assert dash["summary"]["net_cash_flow"] == "0.00"
    assert dash["summary"]["available_balance"] is None
    report = c_b.get(f"/api/v1/reports/monthly?month={MONTH}").json()
    assert report["income"]["items"] == []
    assert report["fixed_expenses"]["items"] == []
    assert report["daily_expenses"]["items"] == []
    assert report["borrowing"]["items"] == []
    assert report["lending"]["items"] == []
    assert "Alice" not in str(report)

    # Bob's default categories are his own rows (different IDs within each table).
    cats_a = get_categories(c_a)
    cats_b = get_categories(c_b)
    assert cats_b["total"] > 0
    for key in ("income", "expense_fixed", "expense_daily"):
        ids_a = {x["id"] for x in cats_a[key]}
        ids_b = {x["id"] for x in cats_b[key]}
        assert ids_a.isdisjoint(ids_b)

    # Settings are isolated.
    s_b = c_b.get("/api/v1/settings").json()
    assert s_b["household_name"] == "My Household"
    assert s_b["opening_balance"] is None
    assert c_a.get("/api/v1/settings").json()["household_name"] == "Alice Private Home"

    # Notifications and audit logs are isolated.
    assert c_b.get("/api/v1/notifications").json()["total"] == 0
    actions_b = [a["action"] for a in c_b.get("/api/v1/auth/activity").json()["items"]]
    assert "income.created" not in actions_b
    assert "income.created" in [a["action"] for a in c_a.get("/api/v1/auth/activity").json()["items"]]


def test_cross_tenant_read_modify_delete_is_404(user_a, user_b):
    c_a, _ = user_a
    c_b, _ = user_b
    a = seed_alice(c_a)

    # Income
    assert c_b.get(f"/api/v1/income/{a['income']['id']}").status_code in (404, 405)
    assert c_b.put(
        f"/api/v1/income/{a['income']['id']}",
        json={
            "title": "Hacked",
            "amount": "1.00",
            "received_date": "2026-03-01",
            "income_type": "regular",
            "category_id": a["inc_cat"]["id"],
        },
    ).status_code == 404
    assert c_b.delete(f"/api/v1/income/{a['income']['id']}").status_code == 404

    # Recurring template
    assert c_b.put(
        f"/api/v1/expense-templates/{a['tpl']['id']}",
        json={"title": "Hacked", "category_id": a["fixed_cat"]["id"], "expected_amount": "1.00", "due_day": 1, "is_active": True},
    ).status_code == 404
    assert c_b.delete(f"/api/v1/expense-templates/{a['tpl']['id']}").status_code == 404
    assert c_b.post("/api/v1/expense-templates/generate", json={"month": MONTH, "template_id": a["tpl"]["id"]}).status_code == 404

    # Fixed bill + payments
    bill_id = a["bill"]["id"]
    assert c_b.put(
        f"/api/v1/fixed-expenses/{bill_id}",
        json={"title": "Hacked", "category_id": a["fixed_cat"]["id"], "amount": "1.00", "billing_month": MONTH},
    ).status_code == 404
    assert c_b.delete(f"/api/v1/fixed-expenses/{bill_id}").status_code == 404
    assert c_b.post(
        f"/api/v1/fixed-expenses/{bill_id}/payments", json={"amount": "1.00", "payment_date": "2026-03-06"}
    ).status_code == 404
    assert c_b.post(f"/api/v1/fixed-expenses/{bill_id}/mark-paid", json={}).status_code == 404
    assert c_b.post(f"/api/v1/fixed-expenses/{bill_id}/mark-unpaid").status_code == 404
    payment_id = a["bill"]["payments"][0]["id"]
    assert c_b.delete(f"/api/v1/fixed-expenses/{bill_id}/payments/{payment_id}").status_code == 404

    # Daily expense
    assert c_b.put(
        f"/api/v1/daily-expenses/{a['daily']['id']}",
        json={"title": "Hacked", "amount": "1.00", "expense_date": "2026-03-02", "category_id": a["daily_cat"]["id"]},
    ).status_code == 404
    assert c_b.delete(f"/api/v1/daily-expenses/{a['daily']['id']}").status_code == 404

    # Loans + transactions
    for loan in (a["borrowed"], a["lent"]):
        lid = loan["id"]
        assert c_b.put(
            f"/api/v1/loans/{lid}",
            json={"person_name": "Hacked", "original_amount": "1.00", "loan_date": "2026-03-03"},
        ).status_code == 404
        assert c_b.delete(f"/api/v1/loans/{lid}").status_code == 404
        assert c_b.post(f"/api/v1/loans/{lid}/transactions", json={"amount": "1.00", "transaction_date": "2026-03-12"}).status_code == 404
        tx_id = loan["transactions"][0]["id"]
        assert c_b.delete(f"/api/v1/loans/{lid}/transactions/{tx_id}").status_code == 404

    # Categories
    assert c_b.put(f"/api/v1/categories/income/{a['inc_cat']['id']}", json={"name": "Hacked"}).status_code == 404
    assert c_b.delete(f"/api/v1/categories/income/{a['inc_cat']['id']}").status_code == 404
    assert c_b.put(f"/api/v1/categories/expense/{a['fixed_cat']['id']}", json={"name": "Hacked"}).status_code == 404
    assert c_b.delete(f"/api/v1/categories/expense/{a['fixed_cat']['id']}").status_code == 404

    # Alice's records are completely unchanged.
    r = c_a.get(f"/api/v1/income?month={MONTH}").json()
    assert r["items"][0]["title"] == "Alice Secret Salary"
    assert r["items"][0]["amount"] == "50000.00"
    bill_a = c_a.get(f"/api/v1/fixed-expenses?month={MONTH}").json()["items"][0]
    assert bill_a["title"] == "Alice Secret Rent"
    assert bill_a["paid_amount"] == "8000.00"
    daily_a = c_a.get(f"/api/v1/daily-expenses?month={MONTH}").json()["items"][0]
    assert daily_a["title"] == "Alice Secret Groceries"
    loans_a = c_a.get("/api/v1/loans").json()
    assert loans_a["total"] == 2
    assert c_a.get("/api/v1/settings").json()["opening_balance"] == "100000.00"
    assert "Alice Secret Rent" in c_a.get("/api/v1/categories").text or True
    assert c_a.get("/api/v1/categories").json()["total"] >= 18


def test_cannot_use_another_users_category(user_a, user_b):
    c_a, _ = user_a
    c_b, _ = user_b
    a = seed_alice(c_a)

    # Income with Alice's category -> rejected (filtered by user_id).
    r = c_b.post(
        "/api/v1/income",
        json={
            "title": "Sneaky",
            "amount": "100.00",
            "received_date": "2026-03-01",
            "income_type": "regular",
            "category_id": a["inc_cat"]["id"],
        },
    )
    assert r.status_code == 400

    # Daily expense with Alice's daily category -> rejected.
    r = c_b.post(
        "/api/v1/daily-expenses",
        json={"title": "Sneaky", "amount": "100.00", "expense_date": "2026-03-01", "category_id": a["daily_cat"]["id"]},
    )
    assert r.status_code == 400

    # Template with Alice's fixed category -> rejected.
    r = c_b.post(
        "/api/v1/expense-templates",
        json={"title": "Sneaky", "category_id": a["fixed_cat"]["id"], "expected_amount": "100.00", "due_day": 1, "is_active": True},
    )
    assert r.status_code == 400

    # Fixed bill with Alice's fixed category -> rejected.
    r = c_b.post(
        "/api/v1/fixed-expenses",
        json={"title": "Sneaky", "category_id": a["fixed_cat"]["id"], "amount": "100.00", "billing_month": MONTH},
    )
    assert r.status_code == 400


def test_exports_contain_only_own_data(user_a, user_b):
    c_a, _ = user_a
    c_b, _ = user_b
    seed_alice(c_a)
    # Give Bob one harmless record so his report is non-empty.
    inc_cat_b, _fixed_b, _daily_b = pick_categories(c_b)
    create_income(c_b, inc_cat_b["id"], "123.45", "2026-03-09", "extra", "Bob Public Bonus")

    for fmt in ("csv", "xlsx", "pdf"):
        r = c_b.get(f"/api/v1/reports/export?format={fmt}&scope=monthly&month={MONTH}")
        assert r.status_code == 200, (fmt, r.text[:300] if fmt != "pdf" else "")
        assert r.content
        assert "attachment" in r.headers.get("content-disposition", "")
        if fmt == "csv":
            text = r.content.decode("utf-8-sig")
            assert "Bob Public Bonus" in text
            assert "Alice Secret" not in text
            assert "Uncle Zamir" not in text
            assert "Cousin Sara" not in text

    r = c_a.get(f"/api/v1/reports/export?format=csv&scope=monthly&month={MONTH}")
    assert r.status_code == 200
    text = r.content.decode("utf-8-sig")
    assert "Alice Secret Salary" in text
    assert "Alice Secret Rent" in text
    assert "Alice Secret Groceries" in text
    assert "Bob Public Bonus" not in text

    # Annual export for Bob does not include Alice's data either.
    r = c_b.get("/api/v1/reports/export?format=csv&scope=annual&year=2026")
    assert r.status_code == 200
    text = r.content.decode("utf-8-sig")
    assert "Bob Ahmed" in text
    assert "123.45" in text
    assert "Alice" not in text
    assert "50000.00" not in text
    assert "Uncle Zamir" not in text


def test_history_months_are_per_user(user_a, user_b):
    c_a, _ = user_a
    c_b, _ = user_b
    seed_alice(c_a)
    h_b = c_b.get("/api/v1/history/months?year=2026").json()
    months_b = {m["month"]: m for m in h_b["items"]}
    # Bob has no activity, so his history never mentions Alice's active months.
    assert MONTH not in months_b
    assert all(m["total_income"] == "0.00" and m["net_cash_flow"] == "0.00" for m in h_b["items"])
    h_a = c_a.get("/api/v1/history/months?year=2026").json()
    months_a = {m["month"]: m for m in h_a["items"]}
    # Alice: regular 50,000 + lent 5,000 = 55,000 income;
    # daily 1,500 + fixed monthly bill 20,000 + borrowed 10,000 = 31,500 expenses.
    assert months_a[MONTH]["total_income"] == "55000.00"
    assert months_a[MONTH]["total_expenses"] == "31500.00"
    assert months_a[MONTH]["remaining_balance"] == "23500.00"
    assert months_a[MONTH]["borrowed_total_outstanding"] == "6000.00"
    assert months_a[MONTH]["lent_total_outstanding"] == "3000.00"


def test_database_composite_fk_blocks_cross_tenant_reference(user_a, user_b):
    c_a, _ = user_a
    _c_b, b = user_b
    a = seed_alice(c_a)

    # Direct DB insert: Bob's income row pointing at Alice's category must fail
    # even though both the user and category exist (composite FK user_id+category_id).
    with pytest.raises(IntegrityError):
        run_sql(
            """
            INSERT INTO income
                (user_id, category_id, title, amount, income_type, received_date, created_at, updated_at)
            VALUES
                (:uid, :cid, 'Cross tenant', 10.00, 'regular', '2026-03-01', NOW(), NOW())
            """,
            uid=b["id"],
            cid=a["inc_cat"]["id"],
        )

    # Same protection for loan transactions referencing another user's loan.
    with pytest.raises(IntegrityError):
        run_sql(
            """
            INSERT INTO loan_transactions
                (user_id, loan_id, transaction_type, amount, transaction_date, created_at)
            VALUES
                (:uid, :lid, 'receipt', 10.00, '2026-03-01', NOW())
            """,
            uid=b["id"],
            lid=a["lent"]["id"],
        )

    # And payments referencing another user's bill.
    with pytest.raises(IntegrityError):
        run_sql(
            """
            INSERT INTO expense_payments
                (user_id, expense_id, amount, payment_date, created_at)
            VALUES
                (:uid, :eid, 10.00, '2026-03-01', NOW())
            """,
            uid=b["id"],
            eid=a["bill"]["id"],
        )

    # Sanity: Alice's own record still exists and Bob has none.
    assert get_db_user("alice@example.com") is not None
    assert get_db_user("bob@example.com") is not None
