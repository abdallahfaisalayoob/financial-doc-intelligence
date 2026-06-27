"""Reconciliation: match extracted documents to a bank/card feed (spec section 10).

v1 ingests the feed via CSV (designed for Plaid/open-banking later). Candidate
matching scores each (document, feed-entry) pair by amount closeness, date
proximity, and fuzzy counterparty similarity (rapidfuzz). Returns scored
candidates for a human to confirm; confirmations are recorded to train the
matcher. Supports one-to-many / many-to-one by surfacing all candidates above a
score floor rather than forcing a single assignment.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.schemas.canonical import CanonicalDocument

try:
    from rapidfuzz import fuzz

    _HAVE_RAPIDFUZZ = True
except ImportError:  # pragma: no cover
    _HAVE_RAPIDFUZZ = False


@dataclass
class FeedEntry:
    index: int
    date: date | None
    description: str
    amount: Decimal | None


@dataclass
class ScoredMatch:
    document_id: str
    feed_index: int
    score: float
    reasons: dict = field(default_factory=dict)


def _parse_amount(s: str) -> Decimal | None:
    s = (s or "").strip().replace(",", "")
    try:
        return abs(Decimal(s)) if s else None
    except InvalidOperation:
        return None


def _parse_date(s: str) -> date | None:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_feed_csv(data: bytes) -> list[FeedEntry]:
    """Expect a header with date, description, amount columns (case-insensitive)."""
    text = data.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    entries: list[FeedEntry] = []
    for i, row in enumerate(reader):
        norm = {(k or "").strip().lower(): v for k, v in row.items()}
        entries.append(
            FeedEntry(
                index=i,
                date=_parse_date(norm.get("date", "")),
                description=(norm.get("description") or norm.get("counterparty") or "").strip(),
                amount=_parse_amount(norm.get("amount", "")),
            )
        )
    return entries


def _name_similarity(a: str, b: str) -> float:
    a, b = a.lower(), b.lower()
    if _HAVE_RAPIDFUZZ:
        return fuzz.token_set_ratio(a, b) / 100.0
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def score_match(
    doc: CanonicalDocument,
    entry: FeedEntry,
    *,
    amount_tol: Decimal = Decimal("0.01"),
    date_window_days: int = 5,
) -> ScoredMatch:
    reasons: dict = {}
    score = 0.0

    # Amount (strongest signal): exact within tolerance dominates.
    doc_amount = doc.totals.total
    if doc_amount is not None and entry.amount is not None:
        if abs(doc_amount - entry.amount) <= amount_tol:
            score += 0.6
            reasons["amount"] = "exact"
        else:
            rel = abs(doc_amount - entry.amount) / max(doc_amount, Decimal("1"))
            if rel < Decimal("0.02"):
                score += 0.3
                reasons["amount"] = "near"

    # Date proximity.
    doc_date = doc.issue_date
    if doc_date and entry.date:
        days = abs((doc_date - entry.date).days)
        if days <= date_window_days:
            score += 0.2 * (1 - days / (date_window_days + 1))
            reasons["date_days"] = days

    # Fuzzy counterparty.
    name = doc.issuer.name or ""
    if name and entry.description:
        sim = _name_similarity(name, entry.description)
        score += 0.2 * sim
        reasons["counterparty_sim"] = round(sim, 3)

    return ScoredMatch(
        document_id=doc.document_id, feed_index=entry.index, score=round(score, 4), reasons=reasons
    )


def match_documents(
    documents: list[CanonicalDocument],
    feed: list[FeedEntry],
    *,
    min_score: float = 0.5,
    amount_tol: Decimal = Decimal("0.01"),
    date_window_days: int = 5,
) -> list[ScoredMatch]:
    """All (doc, entry) candidates above ``min_score``, best first.

    Returning every candidate (not a single assignment) is what enables
    one-to-many and many-to-one reconciliation downstream.
    """
    out: list[ScoredMatch] = []
    for doc in documents:
        for entry in feed:
            m = score_match(
                doc, entry, amount_tol=amount_tol, date_window_days=date_window_days
            )
            if m.score >= min_score:
                out.append(m)
    out.sort(key=lambda m: m.score, reverse=True)
    return out
