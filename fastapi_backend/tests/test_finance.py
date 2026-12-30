"""Financial rules: income, fixed bills & payments, daily expenses, udhar/lending,
net cash flow, available balance, recurring dedupe, reports and history."""

from __future__ import annotations

import pytest

from conftest import (
    add_loan_tx,
    create_daily,
    create_income,
    create_loan,
    create_template,
    generate_bills,
    make_user,
    pay_bill,
    pick_categories,
)

MONTH = "2026-03"


def _empty_month(c) -> dict:
    # Current month is always present in history; use a far-past month for "zero" checks.
    return c.get("/api/v1/dashboard?month=2020-01").json()["summary"]


def test_full_month_financial_rules():
    c, _user = make_user("finance@example.com", full_name="Finance Tester")
    inc_cat, fixed_cat, daily_cat = pick_categories(c)

    # Opening balance configured.
    r = c.put("/api/v1/settings", json={"opening_balance": "100000.00"})
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/settings").json()["opening_balance"] == "100000.00"

    # income: 50,000 regular + 10,000 extra = 60,000
    create_income(c, inc_cat["id"], "50000.00", "2026-03-01", "regular", "March Salary")
    create_income(c, inc_cat["id"], "10000.00", "2026-03-15", "extra", "Freelance Project")

    # recurring templates -> generate bills (dedupe check)
    rent_tpl = create_template(c, fixed_cat["id"], "20000.00", 5, "House Rent")
    elec_tpl = create_template(c, fixed_cat["id"], "5000.00", 31, "Electricity Bill")
    gen = generate_bills(c, MONTH)
    assert gen["created_count"] == 2
    assert gen["skipped_count"] == 0
    gen2 = generate_bills(c, MONTH)
    assert gen2["created_count"] == 0
    assert gen2["skipped_count"] == 2
    assert {s["reason"] for s in gen2["skipped"]} == {"already_generated"}

    bills = c.get(f"/api/v1/fixed-expenses?month={MONTH}").json()
    assert bills["total"] == 2
    by_title = {b["title"]: b for b in bills["items"]}
    rent = by_title["House Rent"]
    elec = by_title["Electricity Bill"]
    assert rent["status"] == "unpaid" and rent["amount"] == "20000.00"
    assert rent["due_date"] == "2026-03-05"
    assert elec["due_date"] == "2026-03-31"

    # Rent: partial payment, overpayment rejected, final payment completes it.
    r = c.post(f"/api/v1/fixed-expenses/{rent['id']}/payments", json={"amount": "8000.00", "payment_date": "2026-03-05"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "partially_paid"
    assert body["paid_amount"] == "8000.00"
    assert body["remaining_amount"] == "12000.00"
    assert len(body["payments"]) == 1

    r = c.post(f"/api/v1/fixed-expenses/{rent['id']}/payments", json={"amount": "12000.01", "payment_date": "2026-03-06"})
    assert r.status_code == 400
    assert "remaining balance" in r.json()["detail"].lower()

    r = c.post(f"/api/v1/fixed-expenses/{rent['id']}/payments", json={"amount": "12000.00", "payment_date": "2026-03-06"})
    assert r.status_code == 201
    assert r.json()["status"] == "paid"
    assert r.json()["paid_amount"] == "20000.00"
    assert r.json()["remaining_amount"] == "0.00"

    # Paying an already-paid bill is rejected.
    r = c.post(f"/api/v1/fixed-expenses/{rent['id']}/payments", json={"amount": "1.00", "payment_date": "2026-03-07"})
    assert r.status_code == 400
    r = c.post(f"/api/v1/fixed-expenses/{rent['id']}/mark-paid", json={"payment_date": "2026-03-07"})
    assert r.status_code == 400

    # Electricity: partial, then full, delete the second payment -> partial again, pay again.
    p1 = c.post(f"/api/v1/fixed-expenses/{elec['id']}/payments", json={"amount": "3000.00", "payment_date": "2026-03-10"}).json()
    assert p1["status"] == "partially_paid"
    p2 = c.post(f"/api/v1/fixed-expenses/{elec['id']}/payments", json={"amount": "2000.00", "payment_date": "2026-03-11"}).json()
    assert p2["status"] == "paid"
    second_payment_id = p2["payments"][1]["id"]
    r = c.delete(f"/api/v1/fixed-expenses/{elec['id']}/payments/{second_payment_id}")
    assert r.status_code == 200
    assert r.json()["status"] == "partially_paid"
    assert r.json()["paid_amount"] == "3000.00"
    p3 = c.post(f"/api/v1/fixed-expenses/{elec['id']}/payments", json={"amount": "2000.00", "payment_date": "2026-03-12"}).json()
    assert p3["status"] == "paid" and p3["paid_amount"] == "5000.00"

    # Daily expenses: 1,500 + 2,500 = 4,000
    create_daily(c, daily_cat["id"], "1500.00", "2026-03-02", "Groceries")
    create_daily(c, daily_cat["id"], "2500.00", "2026-03-20", "Fuel")

    # Borrowed (udhar): original principal counts in total expenses; repayments only reduce outstanding.
    borrowed = create_loan(c, "borrowed", "Uncle Zamir", "10000.00", "2026-03-03")
    assert borrowed["status"] == "outstanding"
    assert borrowed["outstanding_amount"] == "10000.00"

    r = c.post(f"/api/v1/loans/{borrowed['id']}/transactions", json={"amount": "12000.00", "transaction_date": "2026-03-09"})
    assert r.status_code == 400
    assert "outstanding balance" in r.json()["detail"].lower()

    b1 = add_loan_tx(c, borrowed["id"], "4000.00", "2026-03-10")
    assert b1["status"] == "partial"
    assert b1["outstanding_amount"] == "6000.00"
    assert b1["transactions"][0]["transaction_type"] == "repayment"
    b2 = add_loan_tx(c, borrowed["id"], "6000.00", "2026-03-20")
    assert b2["status"] == "settled"
    assert b2["outstanding_amount"] == "0.00"
    r = c.post(f"/api/v1/loans/{borrowed['id']}/transactions", json={"amount": "1.00", "transaction_date": "2026-03-21"})
    assert r.status_code == 400
    assert "settled" in r.json()["detail"].lower()

    # Lent: original principal counts in total income; receipts only reduce outstanding.
    lent = create_loan(c, "lent", "Cousin Sara", "5000.00", "2026-03-04")
    r = c.post(f"/api/v1/loans/{lent['id']}/transactions", json={"amount": "6000.00", "transaction_date": "2026-03-13"})
    assert r.status_code == 400
    l1 = add_loan_tx(c, lent["id"], "2000.00", "2026-03-12")
    assert l1["status"] == "partial"
    assert l1["outstanding_amount"] == "3000.00"
    assert l1["transactions"][0]["transaction_type"] == "receipt"
    l2 = add_loan_tx(c, lent["id"], "3000.00", "2026-03-25")
    assert l2["status"] == "settled"
    assert l2["outstanding_amount"] == "0.00"

    # Loan list totals.
    loans = c.get("/api/v1/loans").json()
    assert loans["total"] == 2
    assert loans["totals"]["borrowed_original"] == "10000.00"
    assert loans["totals"]["borrowed_outstanding"] == "0.00"
    assert loans["totals"]["lent_original"] == "5000.00"
    assert loans["totals"]["lent_outstanding"] == "0.00"
    assert loans["totals"]["repayments_made_total"] == "10000.00"
    assert loans["totals"]["receipts_received_total"] == "5000.00"

    # ---- Dashboard / financial formula assertions ----
    dash = c.get(f"/api/v1/dashboard?month={MONTH}").json()
    s = dash["summary"]
    assert s["regular_income"] == "50000.00"
    assert s["extra_income"] == "10000.00"
    assert s["lent_money"] == "5000.00"
    assert s["total_income"] == "65000.00"  # 50,000 + 10,000 + 5,000 lent
    assert s["fixed_expenses_paid"] == "25000.00"
    assert s["fixed_expenses_billed"] == "25000.00"
    assert s["unpaid_fixed_bills"] == "0.00"
    assert s["daily_expenses"] == "4000.00"
    assert s["borrowed_money"] == "10000.00"
    assert s["total_expenses"] == "39000.00"  # 25,000 fixed + 4,000 daily + 10,000 borrowed
    assert s["remaining_balance"] == "26000.00"
    assert s["borrowing_repayments_made"] == "10000.00"
    assert s["lending_receipts_received"] == "5000.00"
    # net_cash_flow is a backwards-compatible alias of remaining_balance
    assert s["net_cash_flow"] == "26000.00"
    assert s["opening_balance_configured"] is True
    assert s["opening_balance"] == "100000.00"
    assert s["available_balance"] == "126000.00"
    assert s["closing_cash_balance"] == "126000.00"
    assert s["borrowed_total_original"] == "10000.00"
    assert s["borrowed_total_outstanding"] == "0.00"
    assert s["lent_total_original"] == "5000.00"
    assert s["lent_total_outstanding"] == "0.00"

    # Charts data.
    assert len(dash["trend"]) == 6
    assert dash["trend"][-1]["month"] == MONTH
    assert dash["trend"][-1]["net_cash_flow"] == "26000.00"
    assert dash["trend"][-1]["remaining_balance"] == "26000.00"
    assert {x["name"] for x in dash["income_split"]} == {"Regular income", "Extra income", "Lent money"}
    assert {x["name"] for x in dash["expense_mix"]} == {
        "Daily / extra expenses",
        "Fixed expenses",
        "Borrowed money",
    }
    assert len(dash["category_breakdown"]) >= 2
    assert len(dash["income_by_category"]) >= 1

    # ---- Monthly report ----
    rep = c.get(f"/api/v1/reports/monthly?month={MONTH}").json()
    rs = rep["summary"]
    assert rs["total_income"] == "65000.00"
    assert rs["total_expenses"] == "39000.00"
    assert rs["remaining_balance"] == "26000.00"
    assert rs["lent_money"] == "5000.00"
    assert rs["borrowed_money"] == "10000.00"
    assert rs["net_cash_flow"] == "26000.00"
    assert rs["available_balance"] == "126000.00"
    cf = rep["cash_flow"]
    assert cf["income"] == "65000.00"
    assert cf["total_expenses"] == "39000.00"
    assert cf["remaining_balance"] == "26000.00"
    assert cf["lent_money"] == "5000.00"
    assert cf["borrowed_money"] == "10000.00"
    assert cf["lending_receipts_received"] == "5000.00"
    assert cf["fixed_expenses_paid"] == "25000.00"
    assert cf["daily_expenses"] == "4000.00"
    assert cf["borrowing_repayments_made"] == "10000.00"
    assert cf["net_cash_flow"] == "26000.00"
    assert cf["available_balance"] == "126000.00"
    assert len(rep["income"]["items"]) == 2
    assert len(rep["fixed_expenses"]["items"]) == 2
    assert len(rep["daily_expenses"]["items"]) == 2
    assert len(rep["borrowing"]["items"]) == 1
    assert len(rep["lending"]["items"]) == 1
    assert rep["repayments"]["total"] == "10000.00"
    assert rep["receipts"]["total"] == "5000.00"
    assert rep["previous_month"]["month"] == "2026-02"
    assert rep["previous_month"]["net_cash_flow"] == "0.00"

    # ---- Annual report ----
    annual = c.get("/api/v1/reports/annual?year=2026").json()
    assert len(annual["months"]) == 12
    march = next(m for m in annual["months"] if m["month"] == MONTH)
    assert march["total_income"] == "65000.00"
    assert march["total_expenses"] == "39000.00"
    assert march["remaining_balance"] == "26000.00"
    assert march["net_cash_flow"] == "26000.00"
    assert annual["summary"]["total_income"] == "65000.00"
    assert annual["summary"]["total_expenses"] == "39000.00"
    assert annual["summary"]["remaining_balance"] == "26000.00"
    assert annual["summary"]["net_cash_flow"] == "26000.00"

    # ---- Exports ----
    for fmt, marker in (("csv", "text/csv"), ("xlsx", "spreadsheetml"), ("pdf", "pdf")):
        r = c.get(f"/api/v1/reports/export?format={fmt}&scope=monthly&month={MONTH}")
        assert r.status_code == 200, (fmt, r.text[:200])
        assert marker in r.headers.get("content-type", "")
        assert len(r.content) > 200
        assert "attachment" in r.headers.get("content-disposition", "")
    r = c.get(f"/api/v1/reports/export?format=csv&scope=monthly&month={MONTH}")
    text = r.content.decode("utf-8-sig")
    for expected in ("65,000.00", "39,000.00", "25,000.00", "26,000.00", "126,000.00", "March Salary", "House Rent"):
        assert expected in text, expected
    r = c.get(f"/api/v1/reports/export?format=xlsx&scope=annual&year=2026")
    assert r.status_code == 200 and len(r.content) > 1000
    r = c.get(f"/api/v1/reports/export?format=pdf&scope=annual&year=2026")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    # Unsupported format is a clean 400.
    assert c.get("/api/v1/reports/export?format=docx&scope=monthly&month=2026-03").status_code == 400
    # Invalid month is a clean 400.
    assert c.get("/api/v1/reports/monthly?month=2026-13").status_code == 400


def test_available_balance_none_when_opening_balance_not_configured():
    c, _ = make_user("noopen@example.com")
    inc_cat, _fixed_cat, daily_cat = pick_categories(c)
    # Fresh user has no opening balance configured.
    s = c.get("/api/v1/settings").json()
    assert s["opening_balance"] is None
    create_income(c, inc_cat["id"], "1000.00", "2026-04-01", "regular", "Small income")
    create_daily(c, daily_cat["id"], "200.00", "2026-04-02", "Small expense")

    summary = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert summary["opening_balance_configured"] is False
    assert summary["available_balance"] is None
    assert summary["net_cash_flow"] == "800.00"
    assert summary["closing_cash_balance"] == "800.00"

    # Configuring a zero opening balance IS a configured balance.
    r = c.put("/api/v1/settings", json={"opening_balance": "0.00"})
    assert r.status_code == 200
    summary = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert summary["opening_balance_configured"] is True
    assert summary["available_balance"] == "800.00"


def test_unpaid_partial_paid_and_mark_unpaid_affect_cash_flow():
    c, _ = make_user("bills@example.com")
    _inc, fixed_cat, _daily = pick_categories(c)
    tpl = create_template(c, fixed_cat["id"], "20000.00", 10, "Internet")
    gen = generate_bills(c, "2026-04")
    bill_id = gen["items"][0]["id"]

    # Unpaid bill: monthly fixed expenses count in full; paid amount is tracked separately.
    s = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert s["fixed_expenses_billed"] == "20000.00"
    assert s["unpaid_fixed_bills"] == "20000.00"
    assert s["fixed_expenses_paid"] == "0.00"
    assert s["total_expenses"] == "20000.00"
    assert s["remaining_balance"] == "-20000.00"
    assert s["net_cash_flow"] == "-20000.00"

    # Partial payment updates payment tracking but does not change monthly total expenses.
    c.post(f"/api/v1/fixed-expenses/{bill_id}/payments", json={"amount": "5000.00", "payment_date": "2026-04-10"})
    s = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert s["fixed_expenses_paid"] == "5000.00"
    assert s["unpaid_fixed_bills"] == "15000.00"
    assert s["total_expenses"] == "20000.00"
    assert s["remaining_balance"] == "-20000.00"

    # mark-paid pays the remaining balance.
    r = c.post(f"/api/v1/fixed-expenses/{bill_id}/mark-paid", json={"payment_date": "2026-04-12"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid"
    assert r.json()["paid_amount"] == "20000.00"
    assert r.json()["payments"][-1]["amount"] == "15000.00"
    s = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert s["fixed_expenses_paid"] == "20000.00"
    assert s["unpaid_fixed_bills"] == "0.00"
    assert s["total_expenses"] == "20000.00"
    assert s["remaining_balance"] == "-20000.00"

    # mark-unpaid reverses all payments for the bill.
    r = c.post(f"/api/v1/fixed-expenses/{bill_id}/mark-unpaid")
    assert r.status_code == 200
    assert r.json()["status"] == "unpaid"
    assert r.json()["paid_amount"] == "0.00"
    assert r.json()["remaining_amount"] == "20000.00"
    s = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert s["fixed_expenses_paid"] == "0.00"
    assert s["total_expenses"] == "20000.00"
    assert s["remaining_balance"] == "-20000.00"
    assert s["net_cash_flow"] == "-20000.00"
    # Already unpaid -> 400.
    assert c.post(f"/api/v1/fixed-expenses/{bill_id}/mark-unpaid").status_code == 400


def test_recurring_generation_dedupe_delete_and_regenerate():
    c, _ = make_user("recurring@example.com")
    _inc, fixed_cat, _daily = pick_categories(c)
    create_template(c, fixed_cat["id"], "1200.00", 1, "Gym")
    create_template(c, fixed_cat["id"], "800.00", 15, "Subscriptions")

    # Explicit generation only: nothing exists before calling generate.
    assert c.get("/api/v1/fixed-expenses?month=2026-06").json()["total"] == 0

    gen = generate_bills(c, "2026-06")
    assert gen["created_count"] == 2

    # Same month again: no duplicates (DB unique key + app check).
    gen_again = generate_bills(c, "2026-06")
    assert gen_again["created_count"] == 0
    assert gen_again["skipped_count"] == 2
    assert c.get("/api/v1/fixed-expenses?month=2026-06").json()["total"] == 2

    # A different month generates new bills normally.
    gen_july = generate_bills(c, "2026-07")
    assert gen_july["created_count"] == 2
    assert c.get("/api/v1/fixed-expenses?month=2026-07").json()["total"] == 2

    # Deleting a generated bill detaches it so the month can be regenerated.
    bill = c.get("/api/v1/fixed-expenses?month=2026-06").json()["items"][0]
    r = c.delete(f"/api/v1/fixed-expenses/{bill['id']}")
    assert r.status_code == 200
    assert c.get("/api/v1/fixed-expenses?month=2026-06").json()["total"] == 1
    regen = generate_bills(c, "2026-06")
    assert regen["created_count"] == 1
    assert regen["skipped_count"] == 1
    assert c.get("/api/v1/fixed-expenses?month=2026-06").json()["total"] == 2

    # Manual bill in a month is allowed and independent of templates.
    r = c.post(
        "/api/v1/fixed-expenses",
        json={"title": "One-off Repair", "category_id": fixed_cat["id"], "amount": "3500.00", "billing_month": "2026-06"},
    )
    assert r.status_code == 201, r.text
    assert c.get("/api/v1/fixed-expenses?month=2026-06").json()["total"] == 3

    # Inactive templates are not generated.
    tpls = c.get("/api/v1/expense-templates").json()["items"]
    gym = next(t for t in tpls if t["title"] == "Gym")
    r = c.put(
        f"/api/v1/expense-templates/{gym['id']}",
        json={"title": "Gym", "category_id": fixed_cat["id"], "expected_amount": "1200.00", "due_day": 1, "is_active": False},
    )
    assert r.status_code == 200
    aug = generate_bills(c, "2026-08")
    assert aug["created_count"] == 1
    assert [i["title"] for i in aug["items"]] == ["Subscriptions"]


def test_fixed_bills_use_billing_month_and_payments_use_payment_date():
    c, _ = make_user("billsmonth@example.com")
    _inc, fixed_cat, _daily = pick_categories(c)
    create_template(c, fixed_cat["id"], "20000.00", 5, "Rent")
    bill_id = generate_bills(c, "2026-03")["items"][0]["id"]
    # March bill paid in April: fixed expense belongs to March; cash payment is tracked in April.
    pay_bill(c, bill_id, "20000.00", "2026-04-02")
    march = c.get("/api/v1/dashboard?month=2026-03").json()["summary"]
    april = c.get("/api/v1/dashboard?month=2026-04").json()["summary"]
    assert march["fixed_expenses_billed"] == "20000.00"
    assert march["fixed_expenses_paid"] == "0.00"
    assert march["total_expenses"] == "20000.00"
    assert march["remaining_balance"] == "-20000.00"
    assert april["fixed_expenses_billed"] == "0.00"
    assert april["fixed_expenses_paid"] == "20000.00"
    assert april["total_expenses"] == "0.00"
    assert april["remaining_balance"] == "0.00"


def test_daily_expense_crud_and_filtering():
    c, _ = make_user("daily@example.com")
    _inc, _fixed, daily_cat = pick_categories(c)
    cats = c.get("/api/v1/categories").json()
    other_cat = next(x for x in cats["expense_daily"] if x["id"] != daily_cat["id"])

    d1 = create_daily(c, daily_cat["id"], "400.00", "2026-08-05", "Lunch")
    d2 = create_daily(c, other_cat["id"], "1500.00", "2026-08-06", "Taxi fare")
    create_daily(c, daily_cat["id"], "900.00", "2026-09-01", "Next month lunch")

    r = c.get("/api/v1/daily-expenses?month=2026-08").json()
    assert r["total"] == 2
    assert r["totals"]["month"] == "1900.00"

    # update
    r = c.put(
        f"/api/v1/daily-expenses/{d1['id']}",
        json={"title": "Lunch with team", "amount": "650.00", "expense_date": "2026-08-05", "category_id": daily_cat["id"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == "650.00"
    assert c.get("/api/v1/daily-expenses?month=2026-08").json()["totals"]["month"] == "2150.00"

    # search / category filter
    assert c.get("/api/v1/daily-expenses?month=2026-08&search=Taxi").json()["total"] == 1
    assert c.get(f"/api/v1/daily-expenses?month=2026-08&category_id={other_cat['id']}").json()["total"] == 1

    # delete
    r = c.delete(f"/api/v1/daily-expenses/{d2['id']}")
    assert r.status_code == 200
    r = c.get("/api/v1/daily-expenses?month=2026-08").json()
    assert r["total"] == 1
    assert r["totals"]["month"] == "650.00"


def test_loan_deletion_rules_and_partial_reversal():
    c, _ = make_user("loans@example.com")
    loan = create_loan(c, "borrowed", "Friend", "5000.00", "2026-05-01")
    tx = add_loan_tx(c, loan["id"], "2000.00", "2026-05-05")
    tx_id = tx["transactions"][0]["id"]

    # Cannot delete a loan that still has recorded transactions.
    r = c.delete(f"/api/v1/loans/{loan['id']}")
    assert r.status_code == 409

    # Deleting the transaction restores the outstanding balance.
    r = c.delete(f"/api/v1/loans/{loan['id']}/transactions/{tx_id}")
    assert r.status_code == 200, r.text
    listed = c.get("/api/v1/loans").json()["items"][0]
    assert listed["status"] == "outstanding"
    assert listed["outstanding_amount"] == "5000.00"

    # Now the loan has no transactions and can be deleted.
    r = c.delete(f"/api/v1/loans/{loan['id']}")
    assert r.status_code == 200
    assert c.get("/api/v1/loans").json()["total"] == 0

    # The deletion is soft: history/dashboard no longer counts the loan.
    s = c.get("/api/v1/dashboard?month=2026-05").json()["summary"]
    assert s["borrowed_total_original"] == "0.00"


def test_monthly_history_preserves_previous_months():
    c, _ = make_user("history@example.com")
    inc_cat, _fixed, daily_cat = pick_categories(c)
    jan = create_income(c, inc_cat["id"], "30000.00", "2026-01-10", "regular", "Jan salary")
    create_income(c, inc_cat["id"], "5000.00", "2026-02-10", "extra", "Feb bonus")
    create_daily(c, daily_cat["id"], "1000.00", "2026-01-15", "Jan expense")

    h = c.get("/api/v1/history/months?year=2026").json()
    months = {m["month"]: m for m in h["items"]}
    assert months["2026-01"]["total_income"] == "30000.00"
    assert months["2026-01"]["net_cash_flow"] == "29000.00"
    assert months["2026-02"]["total_income"] == "5000.00"

    # Deleting February's income removes it from totals but January stays intact.
    jan_id = jan["id"]
    r = c.delete(f"/api/v1/income/{jan_id}")
    assert r.status_code == 200
    h2 = c.get("/api/v1/history/months?year=2026").json()
    months2 = {m["month"]: m for m in h2["items"]}
    assert months2["2026-01"]["total_income"] == "0.00"
    assert months2["2026-01"]["daily_expenses"] == "1000.00"
    assert months2["2026-02"]["total_income"] == "5000.00"
    # Annual report reflects the same state.
    annual = c.get("/api/v1/reports/annual?year=2026").json()
    month_list = {m["month"]: m for m in annual["months"]}
    assert month_list["2026-01"]["daily_expenses"] == "1000.00"
    assert month_list["2026-02"]["total_income"] == "5000.00"


def test_income_crud_search_filter_and_validation():
    c, _ = make_user("incomecrud@example.com")
    inc_cat, _fixed, _daily = pick_categories(c)
    cats = c.get("/api/v1/categories").json()
    other_cat = next(x for x in cats["income"] if x["id"] != inc_cat["id"])

    a = create_income(c, inc_cat["id"], "1000.00", "2026-07-01", "regular", "Salary")
    # DECIMAL(12,2): values with more than 2 decimal places are rejected by schema.
    assert c.post(
        "/api/v1/income",
        json={"title": "Too precise", "amount": "10.005", "received_date": "2026-07-01", "income_type": "regular", "category_id": inc_cat["id"]},
    ).status_code == 422
    # Zero / negative rejected.
    for bad in ("0", "-5"):
        assert c.post(
            "/api/v1/income",
            json={"title": "Bad", "amount": bad, "received_date": "2026-07-01", "income_type": "regular", "category_id": inc_cat["id"]},
        ).status_code == 422

    b = create_income(c, other_cat["id"], "250.50", "2026-07-15", "extra", "Gift")
    r = c.get("/api/v1/income?month=2026-07").json()
    assert r["total"] == 2
    assert r["totals"]["regular_income"] == "1000.00"
    assert r["totals"]["extra_income"] == "250.50"
    assert r["totals"]["total_income"] == "1250.50"

    assert c.get("/api/v1/income?month=2026-07&income_type=extra").json()["total"] == 1
    assert c.get("/api/v1/income?month=2026-07&search=Gift").json()["total"] == 1
    assert c.get(f"/api/v1/income?month=2026-07&category_id={inc_cat['id']}").json()["total"] == 1
    assert c.get("/api/v1/income?year=2026").json()["total"] == 2

    r = c.put(
        f"/api/v1/income/{b['id']}",
        json={"title": "Birthday gift", "amount": "300.00", "received_date": "2026-07-16", "income_type": "extra", "category_id": other_cat["id"]},
    )
    assert r.status_code == 200 and r.json()["amount"] == "300.00"
    assert c.get("/api/v1/income?month=2026-07").json()["totals"]["total_income"] == "1300.00"

    r = c.delete(f"/api/v1/income/{a['id']}")
    assert r.status_code == 200
    assert c.get("/api/v1/income?month=2026-07").json()["total"] == 1
    # Deleting again -> 404.
    assert c.delete(f"/api/v1/income/{a['id']}").status_code == 404


def test_templates_and_categories_validation():
    c, _ = make_user("tplval@example.com")
    inc_cat, fixed_cat, daily_cat = pick_categories(c)

    # Template using a daily category is rejected.
    r = c.post(
        "/api/v1/expense-templates",
        json={"title": "Wrong cat", "category_id": daily_cat["id"], "expected_amount": "100.00", "due_day": 1, "is_active": True},
    )
    assert r.status_code == 400

    # Fixed bill using a daily category is rejected.
    r = c.post(
        "/api/v1/fixed-expenses",
        json={"title": "Wrong cat", "category_id": daily_cat["id"], "amount": "100.00", "billing_month": "2026-03"},
    )
    assert r.status_code == 400

    # Daily expense using a fixed category is rejected.
    r = c.post(
        "/api/v1/daily-expenses",
        json={"title": "Wrong cat", "amount": "100.00", "expense_date": "2026-03-01", "category_id": fixed_cat["id"]},
    )
    assert r.status_code == 400

    # Category CRUD + duplicate names.
    r = c.post("/api/v1/categories/income", json={"name": "Freelance Design"})
    assert r.status_code == 201, r.text
    new_id = r.json()["id"]
    assert c.post("/api/v1/categories/income", json={"name": "Freelance Design"}).status_code == 409
    assert c.put(f"/api/v1/categories/income/{new_id}", json={"name": "Design Work"}).json()["name"] == "Design Work"
    assert c.put(f"/api/v1/categories/income/{new_id}", json={"is_active": False}).json()["is_active"] is False
    # Inactive categories are hidden by default but visible with include_inactive.
    names = [x["name"] for x in c.get("/api/v1/categories").json()["income"]]
    assert "Design Work" not in names
    assert "Design Work" in [x["name"] for x in c.get("/api/v1/categories?include_inactive=true").json()["income"]]
    # A category in use cannot be deleted.
    create_income(c, inc_cat["id"], "10.00", "2026-03-01", "regular", "Uses category")
    assert c.delete(f"/api/v1/categories/income/{inc_cat['id']}").status_code == 409
    # An unused category can be deleted.
    assert c.delete(f"/api/v1/categories/income/{new_id}").status_code == 200

    # Expense category duplicate type validation.
    r = c.post("/api/v1/categories/expense", json={"name": "Custom Fixed", "expense_type": "fixed"})
    assert r.status_code == 201
    cat_id = r.json()["id"]
    assert c.put(f"/api/v1/categories/expense/{cat_id}", json={"expense_type": "daily"}).json()["expense_type"] == "daily"
    assert c.delete(f"/api/v1/categories/expense/{cat_id}").status_code == 200



def test_user_example_new_rules_repayments_returns_and_crud_recalculation():
    c, _ = make_user("newexample@example.com", full_name="New Rules Tester")
    inc_cat, fixed_cat, daily_cat = pick_categories(c)
    month = "2026-10"

    # Required example: Regular 40,000 + Extra 5,000 + Lent 10,000 = Total Income 55,000.
    # Daily 5,000 + Fixed 15,000 + Borrowed 10,000 = Total Expenses 30,000.
    # Remaining Balance = 55,000 - 30,000 = 25,000.
    income_reg = create_income(c, inc_cat["id"], "40000.00", "2026-10-01", "regular", "October salary")
    income_extra = create_income(c, inc_cat["id"], "5000.00", "2026-10-05", "extra", "October bonus")
    daily = create_daily(c, daily_cat["id"], "5000.00", "2026-10-08", "October groceries")
    r = c.post(
        "/api/v1/fixed-expenses",
        json={"title": "October rent", "category_id": fixed_cat["id"], "amount": "15000.00", "billing_month": month},
    )
    assert r.status_code == 201, r.text
    fixed_bill = r.json()
    borrowed = create_loan(c, "borrowed", "Lender Ali", "10000.00", "2026-10-10")
    lent = create_loan(c, "lent", "Friend Sara", "10000.00", "2026-10-12")

    def summary():
        return c.get(f"/api/v1/dashboard?month={month}").json()["summary"]

    s = summary()
    assert s["regular_income"] == "40000.00"
    assert s["extra_income"] == "5000.00"
    assert s["lent_money"] == "10000.00"
    assert s["total_income"] == "55000.00"
    assert s["daily_expenses"] == "5000.00"
    assert s["fixed_expenses_billed"] == "15000.00"
    assert s["borrowed_money"] == "10000.00"
    assert s["total_expenses"] == "30000.00"
    assert s["remaining_balance"] == "25000.00"
    assert s["net_cash_flow"] == "25000.00"
    assert s["borrowed_total_original"] == "10000.00"
    assert s["lent_total_original"] == "10000.00"
    assert s["borrowed_total_outstanding"] == "10000.00"
    assert s["lent_total_outstanding"] == "10000.00"

    # The /income endpoint exposes the same total income including lent money for the month.
    inc = c.get(f"/api/v1/income?month={month}").json()
    assert inc["totals"]["regular_income"] == "40000.00"
    assert inc["totals"]["extra_income"] == "5000.00"
    assert inc["totals"]["lent_money"] == "10000.00"
    assert inc["totals"]["total_income"] == "55000.00"

    # Recording a repayment and a return updates outstanding balances only.
    add_loan_tx(c, borrowed["id"], "3000.00", "2026-10-15")
    add_loan_tx(c, lent["id"], "2000.00", "2026-10-16")
    s = summary()
    assert s["borrowed_money"] == "10000.00"
    assert s["lent_money"] == "10000.00"
    assert s["total_income"] == "55000.00"
    assert s["total_expenses"] == "30000.00"
    assert s["remaining_balance"] == "25000.00"
    assert s["borrowing_repayments_made"] == "3000.00"
    assert s["lending_receipts_received"] == "2000.00"
    assert s["borrowed_total_outstanding"] == "7000.00"
    assert s["lent_total_outstanding"] == "8000.00"

    # Monthly report, annual report and history all agree with the dashboard.
    rep = c.get(f"/api/v1/reports/monthly?month={month}").json()
    assert rep["summary"]["total_income"] == "55000.00"
    assert rep["summary"]["total_expenses"] == "30000.00"
    assert rep["summary"]["remaining_balance"] == "25000.00"
    assert rep["summary"]["borrowed_total_outstanding"] == "7000.00"
    assert rep["summary"]["lent_total_outstanding"] == "8000.00"
    assert rep["cash_flow"]["income"] == "55000.00"
    assert rep["cash_flow"]["total_expenses"] == "30000.00"
    assert rep["cash_flow"]["remaining_balance"] == "25000.00"

    annual = c.get("/api/v1/reports/annual?year=2026").json()
    october = next(m for m in annual["months"] if m["month"] == month)
    assert october["total_income"] == "55000.00"
    assert october["total_expenses"] == "30000.00"
    assert october["remaining_balance"] == "25000.00"
    assert october["lent_money"] == "10000.00"
    assert october["borrowed_money"] == "10000.00"
    assert annual["summary"]["remaining_balance"] == "25000.00"

    hist = c.get("/api/v1/history/months?year=2026").json()
    october_h = next(m for m in hist["items"] if m["month"] == month)
    assert october_h["total_income"] == "55000.00"
    assert october_h["total_expenses"] == "30000.00"
    assert october_h["remaining_balance"] == "25000.00"
    assert october_h["borrowed_total_outstanding"] == "7000.00"
    assert october_h["lent_total_outstanding"] == "8000.00"

    # Exports contain the new rules and amounts.
    csv_resp = c.get(f"/api/v1/reports/export?format=csv&scope=monthly&month={month}")
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("utf-8-sig")
    for expected in ("55,000.00", "30,000.00", "25,000.00", "Lent money", "Borrowed money"):
        assert expected in csv_text, expected

    # Reversal/deletion recalculates: remove repayment -> outstanding restored, totals unchanged.
    rep_loan = c.get("/api/v1/loans?loan_type=borrowed").json()["items"][0]
    rep_tx_id = rep_loan["transactions"][0]["id"]
    assert c.delete(f"/api/v1/loans/{rep_loan['id']}/transactions/{rep_tx_id}").status_code == 200
    s = summary()
    assert s["borrowed_total_outstanding"] == "10000.00"
    assert s["total_expenses"] == "30000.00"
    assert s["remaining_balance"] == "25000.00"

    # Edit income: 40,000 -> 45,000 raises income and remaining balance.
    r = c.put(
        f"/api/v1/income/{income_reg['id']}",
        json={
            "title": "October salary revised",
            "amount": "45000.00",
            "received_date": "2026-10-01",
            "income_type": "regular",
            "category_id": inc_cat["id"],
        },
    )
    assert r.status_code == 200, r.text
    s = summary()
    assert s["total_income"] == "60000.00"
    assert s["remaining_balance"] == "30000.00"

    # Edit borrowed original amount: 10,000 -> 12,000 raises expenses and lowers remaining.
    r = c.put(
        f"/api/v1/loans/{borrowed['id']}",
        json={"person_name": "Lender Ali", "original_amount": "12000.00", "loan_date": "2026-10-10", "description": "Updated"},
    )
    assert r.status_code == 200, r.text
    s = summary()
    assert s["borrowed_money"] == "12000.00"
    assert s["total_expenses"] == "32000.00"
    assert s["remaining_balance"] == "28000.00"

    # Delete daily expense -> total expenses decrease.
    assert c.delete(f"/api/v1/daily-expenses/{daily['id']}").status_code == 200
    s = summary()
    assert s["daily_expenses"] == "0.00"
    assert s["total_expenses"] == "27000.00"
    assert s["remaining_balance"] == "33000.00"

    # Delete fixed bill -> total expenses decrease.
    assert c.delete(f"/api/v1/fixed-expenses/{fixed_bill['id']}").status_code == 200
    s = summary()
    assert s["fixed_expenses_billed"] == "0.00"
    assert s["total_expenses"] == "12000.00"
    assert s["remaining_balance"] == "48000.00"

    # Delete lent return transaction, then delete lent loan -> income decreases.
    lent_loan = c.get("/api/v1/loans?loan_type=lent").json()["items"][0]
    lent_tx_id = lent_loan["transactions"][0]["id"]
    assert c.delete(f"/api/v1/loans/{lent_loan['id']}/transactions/{lent_tx_id}").status_code == 200
    assert c.delete(f"/api/v1/loans/{lent_loan['id']}").status_code == 200
    s = summary()
    assert s["lent_money"] == "0.00"
    assert s["total_income"] == "50000.00"
    assert s["remaining_balance"] == "38000.00"

    # Delete extra income -> remaining recalculates again.
    assert c.delete(f"/api/v1/income/{income_extra['id']}").status_code == 200
    s = summary()
    assert s["total_income"] == "45000.00"
    assert s["remaining_balance"] == "33000.00"
