"""Email-in batch ingestion endpoint (M4).

Accepts a raw RFC-822 email; each ingestible attachment is run through the same
pipeline as an upload and persisted. Emits a webhook event per processed doc.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import current_org, repository
from app.services.categorization.corrections import get_correction_store
from app.services.ingestion.email_ingest import parse_email
from app.services.ingestion.pipeline import process_document
from app.services.ingestion.repository import Repository
from app.services.webhooks.service import get_webhook_store

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("/email")
async def ingest_email(
    request: Request,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> dict:
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty email body")
    sender, attachments = parse_email(raw)
    if not attachments:
        raise HTTPException(status_code=422, detail="No ingestible attachments found")

    processed: list[dict] = []
    for att in attachments:
        document_id = str(uuid.uuid4())
        doc = process_document(
            att.content,
            att.mime,
            org_id=org_id,
            document_id=document_id,
            uri=f"email://{org_id}/{document_id}/{att.filename}",
            existing=repo.existing_for_dedup(org_id, exclude_id=document_id),
            history=repo.list_documents(org_id),
            vendor_overrides=get_correction_store().vendor_overrides(org_id),
        )
        repo.save(doc, actor=f"email:{sender}")
        get_webhook_store().emit(
            org_id, "document.processed",
            {"document_id": doc.document_id, "review_status": str(doc.review_status)},
        )
        processed.append({"document_id": doc.document_id, "review_status": str(doc.review_status)})
    return {"sender": sender, "processed": processed}
