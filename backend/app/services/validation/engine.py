"""Deterministic validation engine (spec section 8).

Runs after extraction. Each check is recorded as pass/warn/fail in
``validation.checks``. Any ``fail`` (or aggregate low confidence) routes the
document to human review. We never auto-reject — flag, don't block.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal

from app.schemas.canonical import (
    CanonicalDocument,
    CheckStatus,
    DocType,
    ValidationCheck,
    ValidationResult,
)

# Currency rounding tolerance. Most regimes round to 2dp; allow a cent of drift
# to absorb per-line rounding without masking real discrepancies.
DEFAULT_TOLERANCE = Decimal("0.01")


def _money(values: Iterable[Decimal | None]) -> Decimal:
    total = Decimal("0")
    for v in values:
        if v is not None:
            total += v
    return total


def _close(a: Decimal | None, b: Decimal | None, tol: Decimal) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= tol


def _check_totals(doc: CanonicalDocument, tol: Decimal) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    t = doc.totals

    # subtotal + tax + shipping - discount == total
    if t.total is not None and t.subtotal is not None:
        expected = (
            t.subtotal
            + (t.tax or Decimal("0"))
            + (t.shipping or Decimal("0"))
            - (t.discount or Decimal("0"))
        )
        ok = _close(expected, t.total, tol)
        checks.append(
            ValidationCheck(
                name="totals_equation",
                status=CheckStatus.pass_ if ok else CheckStatus.fail,
                detail="subtotal + tax + shipping - discount == total",
                expected=str(expected),
                observed=str(t.total),
            )
        )

    # sum(line_items.amount) == subtotal
    if doc.line_items and t.subtotal is not None:
        line_sum = _money(li.amount for li in doc.line_items)
        ok = _close(line_sum, t.subtotal, tol)
        checks.append(
            ValidationCheck(
                name="line_items_sum_subtotal",
                status=CheckStatus.pass_ if ok else CheckStatus.fail,
                detail="sum(line_items.amount) == subtotal",
                expected=str(t.subtotal),
                observed=str(line_sum),
            )
        )

    # sum(tax_breakdown.amount) == tax
    if doc.tax_breakdown and t.tax is not None:
        tax_sum = _money(tb.amount for tb in doc.tax_breakdown)
        ok = _close(tax_sum, t.tax, tol)
        checks.append(
            ValidationCheck(
                name="tax_breakdown_sum_tax",
                status=CheckStatus.pass_ if ok else CheckStatus.fail,
                detail="sum(tax_breakdown.amount) == tax",
                expected=str(t.tax),
                observed=str(tax_sum),
            )
        )
    return checks


def _check_dates(doc: CanonicalDocument) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    if doc.issue_date is not None and doc.due_date is not None:
        ok = doc.issue_date <= doc.due_date
        checks.append(
            ValidationCheck(
                name="issue_before_due",
                status=CheckStatus.pass_ if ok else CheckStatus.fail,
                detail="issue_date <= due_date",
                observed=f"{doc.issue_date} -> {doc.due_date}",
            )
        )
    return checks


def _check_statement(doc: CanonicalDocument, tol: Decimal) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    sm = doc.statement_meta
    is_statement = doc.doc_type in (
        DocType.bank_statement.value,
        DocType.credit_card_statement.value,
        DocType.bank_statement,
        DocType.credit_card_statement,
    )
    if not is_statement:
        return checks
    if sm.opening_balance is not None and sm.closing_balance is not None and doc.transactions:
        delta = Decimal("0")
        for tx in doc.transactions:
            if tx.amount is None:
                continue
            # direction is stored as its enum value string ("debit"/"credit").
            sign = Decimal("-1") if str(tx.direction) == "debit" else Decimal("1")
            delta += sign * tx.amount
        expected_close = sm.opening_balance + delta
        ok = _close(expected_close, sm.closing_balance, tol)
        checks.append(
            ValidationCheck(
                name="statement_balance",
                status=CheckStatus.pass_ if ok else CheckStatus.fail,
                detail="opening_balance + sum(transactions) == closing_balance",
                expected=str(expected_close),
                observed=str(sm.closing_balance),
            )
        )
    return checks


def iban_is_valid(iban: str) -> bool:
    """IBAN mod-97 checksum (ISO 13616)."""
    s = re.sub(r"\s+", "", iban).upper()
    if not re.fullmatch(r"[A-Z0-9]+", s) or len(s) < 5:
        return False
    rearranged = s[4:] + s[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    try:
        return int(digits) % 97 == 1
    except ValueError:
        return False


def _check_iban(doc: CanonicalDocument) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    raw = doc.identifiers.account_number_masked
    # Only validate when an unmasked IBAN-looking value is present.
    if raw and "*" not in raw and re.fullmatch(r"[A-Za-z]{2}[0-9A-Za-z ]{6,}", raw):
        ok = iban_is_valid(raw)
        checks.append(
            ValidationCheck(
                name="iban_checksum",
                status=CheckStatus.pass_ if ok else CheckStatus.fail,
                detail="IBAN mod-97 checksum",
                observed=raw,
            )
        )
    return checks


def _check_currency_consistency(doc: CanonicalDocument) -> list[ValidationCheck]:
    # We store amounts as numbers and a single document currency. A single
    # consistent currency is enforced structurally; warn if currency missing.
    checks: list[ValidationCheck] = []
    if doc.currency is None:
        checks.append(
            ValidationCheck(
                name="currency_present",
                status=CheckStatus.warn,
                detail="No document currency resolved",
            )
        )
    return checks


def validate_document(
    doc: CanonicalDocument,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
    confidence_threshold: float = 0.7,
) -> ValidationResult:
    """Run all deterministic checks and return a ``ValidationResult``.

    ``passed`` is True only when there are no ``fail`` checks. Low aggregate
    confidence adds a warn but does not by itself fail validation (it still
    routes to review upstream).
    """
    checks: list[ValidationCheck] = []
    checks += _check_totals(doc, tolerance)
    checks += _check_dates(doc)
    checks += _check_statement(doc, tolerance)
    checks += _check_iban(doc)
    checks += _check_currency_consistency(doc)

    # Aggregate confidence signal.
    if doc.fields:
        avg = sum(f.confidence for f in doc.fields) / len(doc.fields)
        if avg < confidence_threshold:
            checks.append(
                ValidationCheck(
                    name="aggregate_confidence",
                    status=CheckStatus.warn,
                    detail="Average field confidence below threshold",
                    expected=f">= {confidence_threshold}",
                    observed=f"{avg:.3f}",
                )
            )

    has_fail = any(c.status == CheckStatus.fail.value or c.status == CheckStatus.fail for c in checks)
    return ValidationResult(passed=not has_fail, checks=checks)
