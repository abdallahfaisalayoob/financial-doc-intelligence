from datetime import date
from decimal import Decimal

from app.schemas.canonical import (
    CanonicalDocument,
    Direction,
    DocType,
    LineItem,
    StatementMeta,
    TaxBreakdownItem,
    Totals,
    Transaction,
)
from app.services.validation.engine import iban_is_valid, validate_document


def _doc(**kw) -> CanonicalDocument:
    return CanonicalDocument(document_id="d", org_id="o", **kw)


def test_totals_equation_passes_within_tolerance():
    doc = _doc(
        totals=Totals(
            subtotal=Decimal("100"), tax=Decimal("17"), shipping=Decimal("3"),
            discount=Decimal("0"), total=Decimal("120"),
        )
    )
    result = validate_document(doc)
    check = next(c for c in result.checks if c.name == "totals_equation")
    assert check.status == "pass"
    assert result.passed is True


def test_totals_equation_fails_on_mismatch():
    doc = _doc(
        totals=Totals(subtotal=Decimal("100"), tax=Decimal("17"), total=Decimal("200"))
    )
    result = validate_document(doc)
    check = next(c for c in result.checks if c.name == "totals_equation")
    assert check.status == "fail"
    assert result.passed is False


def test_line_items_sum_subtotal():
    doc = _doc(
        totals=Totals(subtotal=Decimal("30")),
        line_items=[
            LineItem(amount=Decimal("10")),
            LineItem(amount=Decimal("20")),
        ],
    )
    result = validate_document(doc)
    check = next(c for c in result.checks if c.name == "line_items_sum_subtotal")
    assert check.status == "pass"


def test_tax_breakdown_sum():
    doc = _doc(
        totals=Totals(tax=Decimal("17")),
        tax_breakdown=[TaxBreakdownItem(type="GST", amount=Decimal("17"))],
    )
    result = validate_document(doc)
    check = next(c for c in result.checks if c.name == "tax_breakdown_sum_tax")
    assert check.status == "pass"


def test_issue_before_due_fails():
    doc = _doc(issue_date=date(2024, 4, 10), due_date=date(2024, 3, 10))
    result = validate_document(doc)
    check = next(c for c in result.checks if c.name == "issue_before_due")
    assert check.status == "fail"


def test_statement_balance_reconciles():
    doc = _doc(
        doc_type=DocType.bank_statement,
        statement_meta=StatementMeta(
            opening_balance=Decimal("100"), closing_balance=Decimal("70")
        ),
        transactions=[
            Transaction(amount=Decimal("50"), direction=Direction.debit),
            Transaction(amount=Decimal("20"), direction=Direction.credit),
        ],
    )
    result = validate_document(doc)
    check = next(c for c in result.checks if c.name == "statement_balance")
    assert check.status == "pass"


def test_iban_mod97():
    assert iban_is_valid("GB82 WEST 1234 5698 7654 32")
    assert not iban_is_valid("GB00 WEST 1234 5698 7654 32")
