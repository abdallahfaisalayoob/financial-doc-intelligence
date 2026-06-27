"""Deterministic, label-driven extractor used as the default understanding step.

It parses the OCR token stream of an invoice/receipt into the canonical schema
using labelled-field heuristics, and — crucially — fills ``fields[]`` with real
page + bbox provenance by locating each value back in the OCR tokens. Confidence
is calibrated honestly: clean label hits score high, inferred/missing values
score low (never defaulted to 1.0).

The real ``ClaudeExtractor`` produces the same ``CanonicalDocument`` shape via
the Anthropic API; this mock keeps the pipeline and eval runnable with no key.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.schemas.canonical import (
    CanonicalDocument,
    Direction,
    DocType,
    ExtractionMeta,
    Identifiers,
    LineItem,
    Party,
    ProvenanceField,
    StatementMeta,
    Totals,
    Transaction,
)
from app.services.extraction.base import LLMExtractor, OCRResult, OCRToken

_NUM = r"[-+]?[\d.,]+"


def _parse_decimal(raw: str) -> Decimal | None:
    s = raw.strip().replace(" ", "")
    if not s:
        return None
    # Heuristic locale handling: if both separators present, the last one is the
    # decimal separator; otherwise treat ',' as thousands unless it looks decimal.
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # "1,50" -> decimal; "1,500" -> thousands
        if re.fullmatch(r"[-+]?\d{1,3}(,\d{3})+", s):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _parse_date(raw: str) -> str | None:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _locate_bbox(tokens: list[OCRToken], value: str) -> tuple[int, list[float], str | None]:
    """Find the OCR token(s) covering ``value`` to attach provenance."""
    needle = value.strip().split()
    if not needle:
        return 1, [0.0, 0.0, 0.0, 0.0], None
    first = needle[0].strip(":,")
    for tok in tokens:
        if tok.text.strip(":,") == first:
            return tok.page, list(tok.bbox), tok.text
    # Fallback: substring match on any token.
    for tok in tokens:
        if first in tok.text:
            return tok.page, list(tok.bbox), tok.text
    return 1, [0.0, 0.0, 0.0, 0.0], None


class MockExtractor(LLMExtractor):
    name = "mock_extractor"
    version = "0.1.0"

    # label -> regex (value in group 1). All anchored to line start (re.MULTILINE)
    # so e.g. "Subtotal:" never satisfies the "total" label and "Tax ID:" never
    # satisfies the "tax" label.
    _DATE_VAL = r"([0-9A-Za-z/,. -]+?)\s*$"
    _LABELS = {
        "invoice_number": r"^\s*(?:invoice|receipt)\s*(?:no|number|#)\b\s*[:#]?\s*(\S+)",
        "po_number": r"^\s*(?:po\s*(?:no|number|#)|purchase\s*order)\b\s*[:#]?\s*(\S+)",
        "issue_date": rf"^\s*(?:invoice\s*date|issue\s*date|date)\s*[:]\s*{_DATE_VAL}",
        "due_date": rf"^\s*due\s*date\s*[:]\s*{_DATE_VAL}",
        "currency": r"^\s*currency\s*[:]\s*([A-Za-z]{3})\b",
        "subtotal": rf"^\s*sub\s*total\s*[:]\s*({_NUM})",
        "tax": rf"^\s*(?:tax|gst|vat)\b(?!\s*id)[^:\n]*[:]\s*({_NUM})",
        "shipping": rf"^\s*(?:shipping|freight)\s*[:]\s*({_NUM})",
        "discount": rf"^\s*discount\s*[:]\s*({_NUM})",
        "total": rf"^\s*(?:grand\s*total|total\s*due|total)\b\s*[:]\s*({_NUM})",
        "amount_paid": rf"^\s*amount\s*paid\s*[:]\s*({_NUM})",
        "balance_due": rf"^\s*balance(?:\s*due)?\s*[:]\s*({_NUM})",
        "account": r"^\s*(?:account\s*(?:no|number|#)|iban)\s*[:#]?\s*([A-Za-z0-9 ]+)",
        "opening_balance": rf"^\s*opening\s*balance\s*[:]\s*({_NUM})",
        "closing_balance": rf"^\s*closing\s*balance\s*[:]\s*({_NUM})",
        "period_start": r"^\s*period\s*[:]\s*([0-9-]+)\s*(?:to|-)\s*[0-9-]+",
        "period_end": r"^\s*period\s*[:]\s*[0-9-]+\s*(?:to|-)\s*([0-9-]+)",
    }

    def extract(
        self, ocr: OCRResult, *, document_id: str, org_id: str
    ) -> CanonicalDocument:
        text = ocr.full_text
        low = text.lower()
        tokens = [t for p in ocr.pages for t in p.tokens]
        fields: list[ProvenanceField] = []

        def grab(key: str) -> str | None:
            m = re.search(self._LABELS[key], low, re.IGNORECASE | re.MULTILINE)
            if not m:
                return None
            # Recover original-case slice from the source text.
            start, end = m.span(1)
            # span is over `low`, which is same length as `text`.
            return text[start:end].strip()

        def add_field(name: str, value: str | None, conf: float) -> None:
            if value is None:
                fields.append(ProvenanceField(name=name, value=None, confidence=0.1))
                return
            page, bbox, src = _locate_bbox(tokens, value)
            fields.append(
                ProvenanceField(
                    name=name, value=value, confidence=conf, page=page, bbox=bbox, source_text=src
                )
            )

        # Doc type. Check statement/receipt before invoice: those documents may
        # also carry the word "invoice" (e.g. an invoice/receipt number), but a
        # true invoice rarely announces itself as a statement or receipt.
        if "credit card" in low and "statement" in low:
            doc_type, dtc = DocType.credit_card_statement, 0.9
        elif "statement" in low:
            doc_type, dtc = DocType.bank_statement, 0.88
        elif "receipt" in low:
            doc_type, dtc = DocType.receipt, 0.92
        elif "invoice" in low:
            doc_type, dtc = DocType.invoice, 0.95
        else:
            doc_type, dtc = DocType.other, 0.3
        is_statement = doc_type in (DocType.bank_statement, DocType.credit_card_statement)

        # Identifiers / dates / currency
        inv_no = grab("invoice_number")
        po_no = grab("po_number")
        acct = grab("account")
        issue = _parse_date(grab("issue_date") or "")
        due = _parse_date(grab("due_date") or "")
        currency = grab("currency")

        # Totals
        def money(key: str) -> Decimal | None:
            v = grab(key)
            return _parse_decimal(v) if v else None

        totals = Totals(
            subtotal=money("subtotal"),
            tax=money("tax"),
            shipping=money("shipping"),
            discount=money("discount"),
            total=money("total"),
            amount_paid=money("amount_paid"),
            balance_due=money("balance_due"),
        )

        # Issuer: first non-empty line is conventionally the issuer name.
        issuer_name = next((ln.strip() for ln in text.splitlines() if ln.strip()), None)

        # Provenance for the high-value invoice/receipt fields (not applicable to
        # statements, which have their own opening/closing-balance provenance).
        if not is_statement:
            add_field("invoice_number", inv_no, 0.95 if inv_no else 0.1)
            add_field("issue_date", grab("issue_date"), 0.9 if issue else 0.1)
            add_field("due_date", grab("due_date"), 0.9 if due else 0.1)
            add_field("total", grab("total"), 0.95 if totals.total is not None else 0.1)
            add_field("subtotal", grab("subtotal"), 0.9 if totals.subtotal is not None else 0.1)
            add_field("tax", grab("tax"), 0.85 if totals.tax is not None else 0.1)

        acct_masked = None
        if acct:
            clean = acct.replace(" ", "")
            acct_masked = ("*" * max(len(clean) - 4, 0)) + clean[-4:] if len(clean) >= 4 else clean

        # Statement-specific structures.
        statement_meta = StatementMeta()
        transactions: list[Transaction] = []
        if is_statement:
            statement_meta = StatementMeta(
                opening_balance=money("opening_balance"),
                closing_balance=money("closing_balance"),
                period_start=_parse_date(grab("period_start") or "") or None,
                period_end=_parse_date(grab("period_end") or "") or None,
            )
            transactions = self._parse_transactions(text)
            add_field(
                "opening_balance", grab("opening_balance"),
                0.9 if statement_meta.opening_balance is not None else 0.1,
            )
            add_field(
                "closing_balance", grab("closing_balance"),
                0.9 if statement_meta.closing_balance is not None else 0.1,
            )

        doc = CanonicalDocument(
            document_id=document_id,
            org_id=org_id,
            doc_type=doc_type,
            doc_type_confidence=dtc,
            currency=currency,
            issuer=Party(name=issuer_name, confidence=0.7 if issuer_name else 0.0),
            issue_date=issue,
            due_date=due,
            identifiers=Identifiers(
                invoice_number=inv_no, po_number=po_no, account_number_masked=acct_masked
            ),
            totals=totals,
            line_items=[] if is_statement else self._parse_line_items(text),
            transactions=transactions,
            statement_meta=statement_meta,
            fields=fields,
            extraction=ExtractionMeta(
                engine="mock",
                model="mock_extractor",
                ocr_engine=ocr.engine,
                version=self.version,
                extracted_at=datetime.utcnow(),
            ),
        )
        return doc

    def _parse_transactions(self, text: str) -> list[Transaction]:
        """Parse rows shaped like: <YYYY-MM-DD> <desc...> <debit|credit> <amount> <balance>."""
        txns: list[Transaction] = []
        row_re = re.compile(
            rf"^(?P<date>\d{{4}}-\d{{2}}-\d{{2}})\s+(?P<desc>.+?)\s+"
            rf"(?P<dir>debit|credit)\s+(?P<amt>{_NUM})\s+(?P<bal>{_NUM})\s*$",
            re.IGNORECASE,
        )
        for line in text.splitlines():
            m = row_re.match(line.strip())
            if not m:
                continue
            amt = _parse_decimal(m.group("amt"))
            if amt is None:
                continue
            txns.append(
                Transaction(
                    date=_parse_date(m.group("date")),
                    description=m.group("desc").strip(),
                    amount=amt,
                    balance=_parse_decimal(m.group("bal")),
                    direction=Direction.debit
                    if m.group("dir").lower() == "debit"
                    else Direction.credit,
                    counterparty=m.group("desc").strip(),
                    confidence=0.85,
                )
            )
        return txns

    def _parse_line_items(self, text: str) -> list[LineItem]:
        """Parse rows shaped like: <desc...> <qty> <unit_price> <amount>."""
        items: list[LineItem] = []
        row_re = re.compile(
            rf"^(?P<desc>.+?)\s+(?P<qty>\d+(?:\.\d+)?)\s+(?P<up>{_NUM})\s+(?P<amt>{_NUM})\s*$"
        )
        for line in text.splitlines():
            line = line.strip()
            low = line.lower()
            if not line or any(
                k in low for k in ("subtotal", "total", "tax", "description", "qty")
            ):
                continue
            m = row_re.match(line)
            if not m:
                continue
            qty = _parse_decimal(m.group("qty"))
            up = _parse_decimal(m.group("up"))
            amt = _parse_decimal(m.group("amt"))
            if amt is None:
                continue
            items.append(
                LineItem(
                    description=m.group("desc").strip(),
                    quantity=qty,
                    unit_price=up,
                    amount=amt,
                    category_confidence=0.0,
                )
            )
        return items
