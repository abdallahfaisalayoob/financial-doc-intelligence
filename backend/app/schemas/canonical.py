"""Canonical extracted-document schema (Pydantic v2).

This is the pipeline's single source of truth. Every extractor MUST emit a
``CanonicalDocument``; every downstream stage (validation, categorization,
reconciliation, anomaly, review, export) consumes it.

The ``fields`` list is the provenance / trust backbone: every important value
appears there with page + bbox + raw source text so the UI can show the user
the exact source crop.
"""

# NOTE: types are referenced via the ``dt`` module alias (not ``from datetime
# import date``) so the field literally named ``date`` on Transaction cannot
# shadow the ``date`` type during annotation evaluation.

import datetime as dt
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

# ISO-4217 length, simple guard. We do not ship the full registry here.
CurrencyCode = str


class DocType(str, Enum):
    invoice = "invoice"
    receipt = "receipt"
    bank_statement = "bank_statement"
    credit_card_statement = "credit_card_statement"
    payslip = "payslip"
    purchase_order = "purchase_order"
    tax_form = "tax_form"
    other = "other"


class ReviewStatus(str, Enum):
    pending = "pending"
    needs_review = "needs_review"
    confirmed = "confirmed"
    auto_confirmed = "auto_confirmed"


class Direction(str, Enum):
    debit = "debit"
    credit = "credit"


class CheckStatus(str, Enum):
    pass_ = "pass"
    warn = "warn"
    fail = "fail"


class _Base(BaseModel):
    # validate_assignment keeps enums coerced to their string values even when a
    # field is set after construction (e.g. review_status in the pipeline).
    model_config = ConfigDict(
        use_enum_values=True, extra="forbid", validate_assignment=True
    )


class SourceFile(_Base):
    uri: str | None = None
    mime: str | None = None
    pages: int = 0
    sha256: str | None = None


class Party(_Base):
    name: str | None = None
    tax_id: str | None = None
    address: str | None = None
    confidence: float = 0.0


class Identifiers(_Base):
    invoice_number: str | None = None
    po_number: str | None = None
    account_number_masked: str | None = None


class Totals(_Base):
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    discount: Decimal | None = None
    shipping: Decimal | None = None
    total: Decimal | None = None
    amount_paid: Decimal | None = None
    balance_due: Decimal | None = None


class TaxBreakdownItem(_Base):
    type: str | None = None
    rate: Decimal | None = None
    base: Decimal | None = None
    amount: Decimal | None = None


class LineItem(_Base):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    tax_rate: Decimal | None = None
    category: str | None = None
    category_confidence: float = 0.0


class Transaction(_Base):
    date: dt.date | None = None
    description: str | None = None
    amount: Decimal | None = None
    balance: Decimal | None = None
    direction: Direction = Direction.debit
    counterparty: str | None = None
    category: str | None = None
    confidence: float = 0.0


class StatementMeta(_Base):
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    period_start: dt.date | None = None
    period_end: dt.date | None = None


class ProvenanceField(_Base):
    """One traceable value: page + bbox + raw source text + calibrated confidence."""

    name: str
    value: str | None = None
    confidence: float = 0.0
    page: int = 1
    # [x0, y0, x1, y1] in page pixel coordinates
    bbox: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    source_text: str | None = None


class ExtractionMeta(_Base):
    engine: str = "llm"
    model: str | None = None
    ocr_engine: str | None = None
    version: str = "0.1.0"
    extracted_at: dt.datetime | None = None


class ValidationCheck(_Base):
    name: str
    status: CheckStatus
    detail: str | None = None
    # Tolerance/observed/expected help the reviewer understand a failure.
    expected: str | None = None
    observed: str | None = None


class ValidationResult(_Base):
    passed: bool | None = None
    checks: list[ValidationCheck] = Field(default_factory=list)


class AnomalySeverity(str, Enum):
    info = "info"
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class Anomaly(_Base):
    type: str
    severity: AnomalySeverity = AnomalySeverity.low
    detail: str | None = None
    evidence: dict = Field(default_factory=dict)


class CanonicalDocument(_Base):
    document_id: str
    org_id: str
    source_file: SourceFile = Field(default_factory=SourceFile)
    doc_type: DocType = DocType.other
    doc_type_confidence: float = 0.0
    locale: str | None = None
    currency: CurrencyCode | None = None
    issuer: Party = Field(default_factory=Party)
    recipient: Party = Field(default_factory=Party)
    issue_date: dt.date | None = None
    due_date: dt.date | None = None
    identifiers: Identifiers = Field(default_factory=Identifiers)
    totals: Totals = Field(default_factory=Totals)
    tax_breakdown: list[TaxBreakdownItem] = Field(default_factory=list)
    line_items: list[LineItem] = Field(default_factory=list)
    transactions: list[Transaction] = Field(default_factory=list)
    statement_meta: StatementMeta = Field(default_factory=StatementMeta)
    fields: list[ProvenanceField] = Field(default_factory=list)
    extraction: ExtractionMeta = Field(default_factory=ExtractionMeta)
    validation: ValidationResult = Field(default_factory=ValidationResult)
    anomalies: list[Anomaly] = Field(default_factory=list)
    review_status: ReviewStatus = ReviewStatus.pending
