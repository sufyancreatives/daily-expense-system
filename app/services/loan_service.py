"""Udhar (borrowed / lent money) service.

Borrowed principal is a liability and lent principal is a receivable. Neither
is ever treated as income or as a household expense. Repayments are recorded
as separate transactions and the outstanding balance is always derived from
them.
"""
from __future__ import annotations

from decimal import Decimal

from app.database import Database
from app.errors import NotFoundError, ValidationError
from app.models.loan import Loan, LoanTransaction
from app.repositories.loan_repository import LoanRepository
from app.services.audit_service import AuditService
from app.services.permission_service import PermissionService
from app.utils.date_helpers import now_iso, Period
from app.utils.formatters import format_number, money_dec
from app.utils.validators import (
    validate_amount,
    validate_choice,
    validate_contact,
    validate_date,
    validate_optional_text,
    validate_required_text,
)

LOAN_TYPES = ("borrowed", "lent")
ZERO = Decimal("0.00")


def derive_loan_status(repaid: Decimal, original: Decimal) -> str:
    if repaid <= ZERO:
        return "pending"
    if repaid < original:
        return "partially_paid"
    return "paid"


def transaction_type_for(loan_type: str) -> str:
    return "repayment_made" if loan_type == "borrowed" else "repayment_received"


def _loan_snapshot(loan: Loan) -> dict:
    return {
        "id": loan.id,
        "person_name": loan.person_name,
        "contact_number": loan.contact_number,
        "loan_type": loan.loan_type,
        "original_amount": loan.original_amount,
        "repaid_amount": loan.repaid_amount,
        "outstanding": loan.outstanding,
        "loan_date": loan.loan_date,
        "status": loan.status,
        "description": loan.description,
    }


def _tx_snapshot(tx: LoanTransaction) -> dict:
    return {
        "id": tx.id,
        "loan_id": tx.loan_id,
        "transaction_type": tx.transaction_type,
        "amount": tx.amount,
        "transaction_date": tx.transaction_date,
        "notes": tx.notes,
    }


class LoanService:
    def __init__(
        self,
        db: Database,
        repo: LoanRepository,
        audit: AuditService,
        permissions: PermissionService,
    ):
        self.db = db
        self.repo = repo
        self.audit = audit
        self.permissions = permissions

    # ------------------------------------------------------------------ helpers
    def _clean_loan(self, data: dict, existing: Loan | None) -> dict:
        person_name = validate_required_text(data.get("person_name"), "Person name", 1, 80)
        contact_number = validate_contact(data.get("contact_number"))
        loan_type = validate_choice(data.get("loan_type"), LOAN_TYPES, "Direction")
        if existing is not None and loan_type != existing.loan_type:
            raise ValidationError("Direction (borrowed / lent) cannot be changed after creation.")
        original_amount = validate_amount(data.get("original_amount"), "Original amount")
        loan_date = validate_date(data.get("loan_date"), "Loan date")
        description = validate_optional_text(data.get("description"), "Description", 500)
        if existing is not None:
            repaid = money_dec(existing.repaid_amount)
            if original_amount < repaid:
                raise ValidationError(
                    f"Original amount cannot be less than the Rs. {format_number(repaid)} "
                    "already repaid / received."
                )
        return {
            "person_name": person_name,
            "contact_number": contact_number,
            "loan_type": loan_type,
            "original_amount": float(original_amount),
            "loan_date": loan_date,
            "description": description,
        }

    @staticmethod
    def _clean_tx_amount(amount, remaining: Decimal) -> Decimal:
        amt = validate_amount(amount, "Amount")
        if remaining <= ZERO:
            raise ValidationError("This loan is already fully settled.")
        if amt > remaining:
            raise ValidationError(
                f"Amount exceeds the remaining balance of Rs. {format_number(remaining)}."
            )
        return amt

    # ------------------------------------------------------------------ loans
    def create_loan(self, actor, data: dict) -> int:
        self.permissions.require(actor, "loans.create")
        clean = self._clean_loan(data, existing=None)
        ts = now_iso()
        with self.db.transaction():
            loan_id = self.repo.create_loan(
                {**clean, "status": "pending", "created_by": actor.id, "created_at": ts, "updated_at": ts}
            )
            loan = self.repo.get_loan(loan_id)
            self.audit.log(
                "loan.created",
                actor_id=actor.id,
                entity_type="loan",
                entity_id=loan_id,
                new=_loan_snapshot(loan),
            )
        return loan_id

    def update_loan(self, actor, loan_id: int, data: dict) -> None:
        self.permissions.require(actor, "loans.update")
        existing = self.repo.get_loan(loan_id)
        if existing is None:
            raise NotFoundError("Loan record not found.")
        clean = self._clean_loan(data, existing)
        new_status = derive_loan_status(money_dec(existing.repaid_amount), money_dec(clean["original_amount"]))
        ts = now_iso()
        with self.db.transaction():
            self.repo.update_loan(
                loan_id,
                person_name=clean["person_name"],
                contact_number=clean["contact_number"],
                original_amount=clean["original_amount"],
                loan_date=clean["loan_date"],
                description=clean["description"],
                status=new_status,
                updated_at=ts,
            )
            updated = self.repo.get_loan(loan_id)
            self.audit.log(
                "loan.updated",
                actor_id=actor.id,
                entity_type="loan",
                entity_id=loan_id,
                old=_loan_snapshot(existing),
                new=_loan_snapshot(updated),
            )

    def delete_loan(self, actor, loan_id: int) -> None:
        self.permissions.require(actor, "loans.delete")
        existing = self.repo.get_loan(loan_id)
        if existing is None:
            raise NotFoundError("Loan record not found.")
        ts = now_iso()
        with self.db.transaction():
            self.repo.soft_delete_loan(loan_id, actor.id, ts)
            self.audit.log(
                "loan.deleted",
                actor_id=actor.id,
                entity_type="loan",
                entity_id=loan_id,
                old=_loan_snapshot(existing),
                new={"deleted": True},
            )

    # -------------------------------------------------------------- repayments
    def add_transaction(
        self, actor, loan_id: int, amount, transaction_date, notes: str = ""
    ) -> int:
        self.permissions.require(actor, "loans.create")
        loan = self.repo.get_loan(loan_id)
        if loan is None:
            raise NotFoundError("Loan record not found.")
        original = money_dec(loan.original_amount)
        repaid = money_dec(loan.repaid_amount)
        remaining = original - repaid
        amt = self._clean_tx_amount(amount, remaining)
        tx_date = validate_date(transaction_date, "Date")
        clean_notes = validate_optional_text(notes, "Notes", 300)
        tx_type = transaction_type_for(loan.loan_type)
        new_repaid = repaid + amt
        new_status = derive_loan_status(new_repaid, original)
        ts = now_iso()
        with self.db.transaction():
            tx_id = self.repo.insert_transaction(
                {
                    "loan_id": loan.id,
                    "transaction_type": tx_type,
                    "amount": float(amt),
                    "transaction_date": tx_date,
                    "notes": clean_notes,
                    "created_by": actor.id,
                    "created_at": ts,
                }
            )
            self.repo.update_loan(loan.id, status=new_status, updated_at=ts)
            self.audit.log(
                "loan.repayment_recorded",
                actor_id=actor.id,
                entity_type="loan",
                entity_id=loan.id,
                old={"repaid_amount": loan.repaid_amount, "outstanding": loan.outstanding, "status": loan.status},
                new={
                    "transaction_id": tx_id,
                    "transaction_type": tx_type,
                    "amount": float(amt),
                    "transaction_date": tx_date,
                    "repaid_amount": float(new_repaid),
                    "outstanding": float(max(ZERO, original - new_repaid)),
                    "status": new_status,
                },
            )
        return tx_id

    def update_transaction(
        self, actor, transaction_id: int, amount, transaction_date, notes: str = ""
    ) -> None:
        self.permissions.require(actor, "loans.update")
        tx = self.repo.get_transaction(transaction_id)
        if tx is None:
            raise NotFoundError("Repayment transaction not found.")
        loan = self.repo.get_loan(tx.loan_id)
        if loan is None:
            raise NotFoundError("Loan record not found.")
        original = money_dec(loan.original_amount)
        others = sum(
            (money_dec(t.amount) for t in self.repo.list_transactions(loan.id) if t.id != tx.id), ZERO
        )
        amt = self._clean_tx_amount(amount, original - others)
        tx_date = validate_date(transaction_date, "Date")
        clean_notes = validate_optional_text(notes, "Notes", 300)
        new_repaid = others + amt
        new_status = derive_loan_status(new_repaid, original)
        ts = now_iso()
        with self.db.transaction():
            self.repo.update_transaction(
                tx.id, amount=float(amt), transaction_date=tx_date, notes=clean_notes
            )
            self.repo.update_loan(loan.id, status=new_status, updated_at=ts)
            self.audit.log(
                "loan.repayment_updated",
                actor_id=actor.id,
                entity_type="loan_transaction",
                entity_id=tx.id,
                old=_tx_snapshot(tx),
                new={
                    **_tx_snapshot(tx),
                    "amount": float(amt),
                    "transaction_date": tx_date,
                    "notes": clean_notes,
                    "loan_status": new_status,
                },
            )

    def delete_transaction(self, actor, transaction_id: int) -> None:
        self.permissions.require(actor, "loans.delete")
        tx = self.repo.get_transaction(transaction_id)
        if tx is None:
            raise NotFoundError("Repayment transaction not found.")
        loan = self.repo.get_loan(tx.loan_id)
        if loan is None:
            raise NotFoundError("Loan record not found.")
        original = money_dec(loan.original_amount)
        remaining_tx = [t for t in self.repo.list_transactions(loan.id) if t.id != tx.id]
        new_repaid = sum((money_dec(t.amount) for t in remaining_tx), ZERO)
        new_status = derive_loan_status(new_repaid, original)
        ts = now_iso()
        with self.db.transaction():
            self.repo.soft_delete_transaction(tx.id, actor.id, ts)
            self.repo.update_loan(loan.id, status=new_status, updated_at=ts)
            self.audit.log(
                "loan.repayment_deleted",
                actor_id=actor.id,
                entity_type="loan_transaction",
                entity_id=tx.id,
                old=_tx_snapshot(tx),
                new={
                    "repaid_amount": float(new_repaid),
                    "outstanding": float(max(ZERO, original - new_repaid)),
                    "loan_status": new_status,
                },
            )

    # ------------------------------------------------------------------ queries
    def list_loans(
        self, actor, loan_type: str | None = None, search: str | None = None, settled: bool | None = None
    ) -> list[Loan]:
        self.permissions.require(actor, "loans.view")
        if loan_type is not None:
            loan_type = validate_choice(loan_type, LOAN_TYPES, "Direction")
        return self.repo.list_loans(loan_type=loan_type, search=search, settled=settled)

    def get_loan(self, actor, loan_id: int) -> Loan:
        self.permissions.require(actor, "loans.view")
        loan = self.repo.get_loan(loan_id)
        if loan is None:
            raise NotFoundError("Loan record not found.")
        return loan

    def list_transactions(self, actor, loan_id: int) -> list[LoanTransaction]:
        self.permissions.require(actor, "loans.view")
        loan = self.repo.get_loan(loan_id)
        if loan is None:
            raise NotFoundError("Loan record not found.")
        return self.repo.list_transactions(loan_id)

    def transactions_for_period(self, actor, period: Period) -> list[dict]:
        self.permissions.require(actor, "loans.view")
        return self.repo.list_transactions_for_period(period.start, period.end)

    def totals(self, actor) -> dict:
        """Outstanding borrowed and lent across all active loans."""
        self.permissions.require(actor, "loans.view")
        borrowed = ZERO
        lent = ZERO
        for loan in self.repo.list_loans():
            if loan.loan_type == "borrowed":
                borrowed += money_dec(loan.outstanding)
            else:
                lent += money_dec(loan.outstanding)
        return {
            "borrowed_outstanding": float(borrowed),
            "lent_outstanding": float(lent),
            "net_position": float(lent - borrowed),
        }
