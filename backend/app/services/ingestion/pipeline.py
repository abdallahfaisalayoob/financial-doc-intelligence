"""Synchronous pipeline orchestrator (spec section 4).

Upload/Ingest -> Preprocess -> Extract (OCR) -> Understand (LLM -> JSON)
  -> Normalize -> Classify -> Validate -> (Reconcile) -> Detect anomalies
  -> Human-in-the-loop routing.

This callable runs the whole slice in-process so it is testable and reusable.
The Celery worker (app/workers) wraps this exact function for async execution —
no logic forks between sync tests and async production.

Guardrail: we FLAG, never block. Severity/confidence decide review_status;
nothing is auto-rejected.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from app.core.config import Settings, get_settings
from app.schemas.canonical import (
    AnomalySeverity,
    CanonicalDocument,
    ReviewStatus,
    SourceFile,
)
from app.services.anomaly.duplicates import ExistingDoc, detect_duplicates, sha256_bytes
from app.services.anomaly.engine import detect_anomalies
from app.services.categorization.rules import categorize_document
from app.services.extraction.base import LLMExtractor, OCREngine
from app.services.extraction.factory import build_llm_extractor, build_ocr_engine
from app.services.validation.engine import validate_document

_HARD_STOP = {AnomalySeverity.critical.value, AnomalySeverity.high.value}


def _decide_review_status(doc: CanonicalDocument, threshold: float) -> ReviewStatus:
    # Any failed validation check -> review.
    if doc.validation.passed is False:
        return ReviewStatus.needs_review
    # High/critical anomaly -> review (hard stop for a human, not a reject).
    for a in doc.anomalies:
        sev = a.severity if isinstance(a.severity, str) else a.severity.value
        if sev in _HARD_STOP:
            return ReviewStatus.needs_review
    # Low aggregate confidence -> review.
    if doc.fields:
        avg = sum(f.confidence for f in doc.fields) / len(doc.fields)
        if avg < threshold:
            return ReviewStatus.needs_review
    # Low doc-type confidence -> review.
    if doc.doc_type_confidence < threshold:
        return ReviewStatus.needs_review
    return ReviewStatus.auto_confirmed


def process_document(
    file_bytes: bytes,
    mime: str,
    *,
    org_id: str,
    document_id: str | None = None,
    uri: str | None = None,
    existing: Iterable[ExistingDoc] = (),
    history: list[CanonicalDocument] | None = None,
    vendor_overrides: dict[str, str] | None = None,
    settings: Settings | None = None,
    ocr_engine: OCREngine | None = None,
    extractor: LLMExtractor | None = None,
) -> CanonicalDocument:
    settings = settings or get_settings()
    document_id = document_id or str(uuid.uuid4())
    ocr_engine = ocr_engine or build_ocr_engine(settings)
    extractor = extractor or build_llm_extractor(settings)

    file_hash = sha256_bytes(file_bytes)

    # Extract -> Understand
    ocr = ocr_engine.run(file_bytes, mime)
    doc = extractor.extract(ocr, document_id=document_id, org_id=org_id)

    # Source provenance
    doc.source_file = SourceFile(
        uri=uri, mime=mime, pages=len(ocr.pages), sha256=file_hash
    )

    # Classify (categories) -> Validate
    categorize_document(doc, vendor_overrides=vendor_overrides)
    doc.validation = validate_document(
        doc,
        confidence_threshold=settings.confidence_threshold,
    )

    # Surface failed validation checks as anomalies (spec section 11).
    from app.schemas.canonical import Anomaly

    for check in doc.validation.checks:
        status = check.status if isinstance(check.status, str) else check.status.value
        if status == "fail":
            doc.anomalies.append(
                Anomaly(
                    type=f"validation_failed:{check.name}",
                    severity=AnomalySeverity.medium,
                    detail=check.detail,
                    evidence={"expected": check.expected, "observed": check.observed},
                )
            )

    # Anomalies: duplicates
    doc.anomalies.extend(
        detect_duplicates(
            doc,
            file_hash,
            existing,
            near_threshold=settings.near_duplicate_threshold,
        )
    )

    # Anomalies: statistical + Benford + threshold/velocity + tamper + ML ensemble
    doc.anomalies.extend(
        detect_anomalies(doc, history or [], file_bytes=file_bytes)
    )

    # Human-in-the-loop routing
    doc.review_status = _decide_review_status(doc, settings.confidence_threshold)
    return doc
