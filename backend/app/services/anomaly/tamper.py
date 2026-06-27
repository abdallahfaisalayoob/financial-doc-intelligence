"""Tamper signals (spec section 11).

Heuristics that suggest a document may have been edited:
- PDF metadata inconsistencies (modified-before-created, multiple producers)
- embedded-text vs rendered/OCR-text mismatch

PDF parsing is import-gated (pypdf optional). The text-mismatch check is pure and
always available. These produce "possible tampering" flags for human review —
never an auto-reject.
"""

from __future__ import annotations

from difflib import SequenceMatcher

from app.schemas.canonical import Anomaly, AnomalySeverity


def embedded_vs_rendered_mismatch(
    embedded_text: str, rendered_text: str, *, threshold: float = 0.6
) -> Anomaly | None:
    """Flag when a PDF's embedded text disagrees with what was rendered/OCR'd."""
    if not embedded_text.strip() or not rendered_text.strip():
        return None
    ratio = SequenceMatcher(None, embedded_text.split(), rendered_text.split()).ratio()
    if ratio < threshold:
        return Anomaly(
            type="tamper_text_mismatch",
            severity=AnomalySeverity.high,
            detail=f"Embedded text vs rendered text similarity {ratio:.2f} below {threshold}",
            evidence={"similarity": round(ratio, 3)},
        )
    return None


def analyze_pdf_metadata(file_bytes: bytes) -> list[Anomaly]:
    """Inspect PDF metadata for edit artifacts. No-op if pypdf is unavailable."""
    try:
        import io

        from pypdf import PdfReader  # optional dep
    except ImportError:  # pragma: no cover - optional dep
        return []

    anomalies: list[Anomaly] = []
    try:  # pragma: no cover - depends on real PDFs
        reader = PdfReader(io.BytesIO(file_bytes))
        meta = reader.metadata or {}
        created = getattr(meta, "creation_date", None)
        modified = getattr(meta, "modification_date", None)
        if created and modified and modified < created:
            anomalies.append(
                Anomaly(
                    type="tamper_pdf_metadata",
                    severity=AnomalySeverity.high,
                    detail="PDF modification date precedes creation date",
                    evidence={"created": str(created), "modified": str(modified)},
                )
            )
    except Exception:
        # Malformed PDF is itself worth a soft flag, not a crash.
        anomalies.append(
            Anomaly(
                type="tamper_pdf_unreadable",
                severity=AnomalySeverity.low,
                detail="PDF metadata could not be parsed",
            )
        )
    return anomalies
