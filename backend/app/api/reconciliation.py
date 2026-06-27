"""Reconciliation endpoints: import a CSV feed, get scored candidates, confirm.

Confirmations are recorded (a lightweight training signal for the matcher) and
written to the audit log.
"""

from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.deps import current_org, repository, require_role
from app.services.ingestion.repository import AuditEntry, Repository
from app.services.reconciliation.service import match_documents, parse_feed_csv

router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])


# Process-local confirmation log (training signal). Production: a table.
_confirmations: list[dict] = []
_lock = threading.Lock()


class MatchResult(BaseModel):
    document_id: str
    feed_index: int
    score: float
    reasons: dict


@router.post("/match", response_model=list[MatchResult])
async def match_feed(
    file: UploadFile = File(...),
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> list[MatchResult]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty feed")
    feed = parse_feed_csv(raw)
    docs = repo.list_documents(org_id)
    matches = match_documents(docs, feed)
    return [
        MatchResult(
            document_id=m.document_id, feed_index=m.feed_index, score=m.score, reasons=m.reasons
        )
        for m in matches
    ]


class ConfirmMatch(BaseModel):
    document_id: str
    feed_index: int
    actor: str = "reviewer"


@router.post("/confirm")
def confirm_match(
    body: ConfirmMatch,
    principal=Depends(require_role("reviewer")),
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> dict:
    if repo.get(org_id, body.document_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    with _lock:
        _confirmations.append(
            {"org_id": org_id, "document_id": body.document_id, "feed_index": body.feed_index}
        )
    repo.append_audit(
        AuditEntry(
            org_id=org_id,
            document_id=body.document_id,
            action="reconciliation_confirm",
            actor=body.actor,
            detail={"feed_index": body.feed_index},
        )
    )
    return {"status": "confirmed", "document_id": body.document_id, "feed_index": body.feed_index}
