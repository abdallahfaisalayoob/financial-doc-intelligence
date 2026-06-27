"""Celery tasks for async processing.

The task is a thin wrapper around the same ``process_document`` used
synchronously by the API and tests — no logic forks between sync and async.
Celery is import-gated so the package imports without a broker installed.
"""

from __future__ import annotations

from app.core.config import get_settings

try:
    from celery import Celery

    _HAVE_CELERY = True
except ImportError:  # pragma: no cover - optional dep
    _HAVE_CELERY = False


def make_celery() -> Celery:  # pragma: no cover - requires broker
    settings = get_settings()
    return Celery(
        "fdi",
        broker=settings.redis_url,
        backend=settings.redis_url,
    )


if _HAVE_CELERY:  # pragma: no cover - requires broker
    celery_app = make_celery()

    @celery_app.task(name="process_document")
    def process_document_task(
        file_bytes: bytes, mime: str, org_id: str, document_id: str
    ) -> dict:
        from app.services.ingestion.pipeline import process_document
        from app.services.ingestion.repository import get_repository

        repo = get_repository()
        doc = process_document(
            file_bytes,
            mime,
            org_id=org_id,
            document_id=document_id,
            existing=repo.existing_for_dedup(org_id, exclude_id=document_id),
        )
        repo.save(doc, actor="worker")
        return {"document_id": doc.document_id, "review_status": str(doc.review_status)}
