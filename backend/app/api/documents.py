"""Document ingestion + retrieval endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.deps import current_org, repository
from app.schemas.canonical import CanonicalDocument
from app.services.categorization.corrections import get_correction_store
from app.services.ingestion.pipeline import process_document
from app.services.ingestion.repository import Repository

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=CanonicalDocument, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> CanonicalDocument:
    """Upload one document, run it through the pipeline, and persist the result."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file")
    document_id = str(uuid.uuid4())
    mime = file.content_type or "application/octet-stream"

    doc = process_document(
        raw,
        mime,
        org_id=org_id,
        document_id=document_id,
        uri=f"memory://{org_id}/{document_id}/{file.filename}",
        existing=repo.existing_for_dedup(org_id, exclude_id=document_id),
        history=repo.list_documents(org_id),
        vendor_overrides=get_correction_store().vendor_overrides(org_id),
    )
    repo.save(doc, actor="upload")
    # Emit platform event (anomalous docs get an extra signal).
    from app.services.webhooks.service import get_webhook_store

    store = get_webhook_store()
    store.emit(
        org_id, "document.processed",
        {"document_id": doc.document_id, "review_status": str(doc.review_status)},
    )
    if doc.anomalies:
        store.emit(
            org_id, "anomaly.flagged",
            {"document_id": doc.document_id, "anomalies": [a.type for a in doc.anomalies]},
        )
    return doc


@router.get("", response_model=list[CanonicalDocument])
def list_documents(
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> list[CanonicalDocument]:
    return repo.list_documents(org_id)


@router.get("/{document_id}", response_model=CanonicalDocument)
def get_document(
    document_id: str,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> CanonicalDocument:
    doc = repo.get(org_id, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc
