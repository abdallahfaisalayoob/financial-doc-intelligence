"""Human-in-the-loop review endpoints (spec section 12).

The review queue surfaces docs needing attention. For each field the UI shows
value, confidence and the source crop (page + bbox). A reviewer confirms or
corrects; every action is written to the immutable audit log and (for vendor
category corrections) can feed the active-learning override map.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import current_org, repository
from app.schemas.canonical import CanonicalDocument, ReviewStatus
from app.services.categorization.corrections import get_correction_store
from app.services.ingestion.repository import AuditEntry, Repository

router = APIRouter(prefix="/review", tags=["review"])


class FieldCorrection(BaseModel):
    field_name: str
    new_value: str | None = None
    actor: str = "reviewer"


class ConfirmRequest(BaseModel):
    actor: str = "reviewer"


@router.get("/queue", response_model=list[CanonicalDocument])
def review_queue(
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> list[CanonicalDocument]:
    """Docs whose review_status requires a human."""
    return [
        d
        for d in repo.list_documents(org_id)
        if str(d.review_status) == ReviewStatus.needs_review.value
    ]


@router.post("/{document_id}/correct", response_model=CanonicalDocument)
def correct_field(
    document_id: str,
    correction: FieldCorrection,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> CanonicalDocument:
    doc = repo.get(org_id, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    matched = None
    for f in doc.fields:
        if f.name == correction.field_name:
            matched = f
            break
    if matched is None:
        raise HTTPException(status_code=404, detail="Field not found")

    old_value = matched.value
    matched.value = correction.new_value
    matched.confidence = 1.0  # human-confirmed
    repo.save(doc, actor=correction.actor)
    # Active-learning signal.
    get_correction_store().record_field_correction(
        org_id, document_id, correction.field_name, old_value, correction.new_value
    )
    repo.append_audit(
        AuditEntry(
            org_id=org_id,
            document_id=document_id,
            action="field_correction",
            actor=correction.actor,
            detail={
                "field": correction.field_name,
                "old": old_value,
                "new": correction.new_value,
            },
        )
    )
    return doc


@router.post("/{document_id}/confirm", response_model=CanonicalDocument)
def confirm_document(
    document_id: str,
    body: ConfirmRequest,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> CanonicalDocument:
    doc = repo.get(org_id, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.review_status = ReviewStatus.confirmed
    repo.save(doc, actor=body.actor)
    repo.append_audit(
        AuditEntry(
            org_id=org_id,
            document_id=document_id,
            action="confirm",
            actor=body.actor,
        )
    )
    return doc


class VendorCategoryRule(BaseModel):
    vendor: str
    category: str
    actor: str = "reviewer"


@router.post("/vendor-category")
def set_vendor_category(
    rule: VendorCategoryRule,
    org_id: str = Depends(current_org),
) -> dict:
    """Teach a deterministic vendor->category override (active learning)."""
    get_correction_store().set_vendor_category(org_id, rule.vendor, rule.category)
    return {"status": "learned", "vendor": rule.vendor, "category": rule.category}


@router.get("/{document_id}/audit")
def document_audit(
    document_id: str,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> list[dict]:
    return [
        {
            "action": e.action,
            "actor": e.actor,
            "at": e.at.isoformat(),
            "detail": e.detail,
        }
        for e in repo.audit(org_id, document_id)
    ]
