"""Duplicate / near-duplicate detection (spec section 11, M1 subset).

- Exact: file SHA-256, plus a composite business key (issuer, invoice_number,
  total, date).
- Near: rapidfuzz token-set ratio over a normalized document signature. The
  pgvector cosine path is added in M3; this keeps the M1 slice dependency-light.

Emits ``Anomaly`` records; never blocks — routes to review.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.schemas.canonical import Anomaly, AnomalySeverity, CanonicalDocument

try:
    from rapidfuzz import fuzz

    _HAVE_RAPIDFUZZ = True
except ImportError:  # pragma: no cover - exercised only without the dep
    _HAVE_RAPIDFUZZ = False


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def composite_key(doc: CanonicalDocument) -> str:
    parts = [
        (doc.issuer.name or "").strip().lower(),
        (doc.identifiers.invoice_number or "").strip().lower(),
        str(doc.totals.total) if doc.totals.total is not None else "",
        str(doc.issue_date) if doc.issue_date else "",
    ]
    return "|".join(parts)


def document_signature(doc: CanonicalDocument) -> str:
    """A normalized text signature for fuzzy near-duplicate comparison."""
    bits = [
        doc.issuer.name or "",
        doc.identifiers.invoice_number or "",
        str(doc.totals.total or ""),
        str(doc.issue_date or ""),
        " ".join(li.description or "" for li in doc.line_items),
    ]
    text = " ".join(bits).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text)).strip()


@dataclass
class ExistingDoc:
    document_id: str
    sha256: str | None
    composite_key: str
    signature: str


def _ratio(a: str, b: str) -> float:
    if _HAVE_RAPIDFUZZ:
        return fuzz.token_set_ratio(a, b) / 100.0
    # Lightweight Jaccard fallback when rapidfuzz is unavailable.
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def detect_duplicates(
    doc: CanonicalDocument,
    file_sha256: str | None,
    existing: Iterable[ExistingDoc],
    *,
    near_threshold: float = 0.92,
) -> list[Anomaly]:
    anomalies: list[Anomaly] = []
    ckey = composite_key(doc)
    sig = document_signature(doc)

    for other in existing:
        if file_sha256 and other.sha256 and file_sha256 == other.sha256:
            anomalies.append(
                Anomaly(
                    type="exact_duplicate_file",
                    severity=AnomalySeverity.high,
                    detail="Identical file SHA-256 already ingested",
                    evidence={"match_document_id": other.document_id, "sha256": file_sha256},
                )
            )
            continue
        if ckey and ckey == other.composite_key:
            anomalies.append(
                Anomaly(
                    type="exact_duplicate_key",
                    severity=AnomalySeverity.high,
                    detail="Same issuer/invoice_number/total/date already exists",
                    evidence={"match_document_id": other.document_id, "key": ckey},
                )
            )
            continue
        score = _ratio(sig, other.signature)
        if score >= near_threshold:
            anomalies.append(
                Anomaly(
                    type="near_duplicate",
                    severity=AnomalySeverity.medium,
                    detail=f"Near-duplicate document (similarity {score:.2f})",
                    evidence={"match_document_id": other.document_id, "similarity": round(score, 3)},
                )
            )
    return anomalies
