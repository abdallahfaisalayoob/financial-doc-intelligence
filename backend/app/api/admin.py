"""Org administration (M5): GDPR hard-delete and observability metrics."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import Principal, current_org, repository, require_role
from app.core.metrics import get_metrics
from app.services.categorization.corrections import get_correction_store
from app.services.ingestion.repository import AuditEntry, Repository

router = APIRouter(tags=["admin"])


@router.delete("/org/data")
def hard_delete_org_data(
    principal: Principal = Depends(require_role("owner")),
    repo: Repository = Depends(repository),
) -> dict:
    """Hard-delete ALL of the org's documents and audit history (GDPR erase).

    Owner-only and irreversible. Account data is masked at rest; this removes the
    records entirely.
    """
    org_id = principal.org_id
    deleted = repo.delete_org(org_id)
    # A single tombstone audit entry survives to record that an erase happened.
    repo.append_audit(
        AuditEntry(org_id=org_id, document_id="*", action="gdpr_hard_delete",
                   actor=principal.email or principal.auth, detail={"deleted": deleted})
    )
    get_metrics().incr("gdpr_hard_delete")
    return {"status": "deleted", "documents_deleted": deleted}


@router.get("/metrics")
def metrics(org_id: str = Depends(current_org)) -> dict:
    return get_metrics().snapshot()


@router.get("/corrections")
def corrections(
    principal: Principal = Depends(require_role("reviewer")),
) -> dict:
    store = get_correction_store()
    return {
        "vendor_overrides": store.vendor_overrides(principal.org_id),
        "field_corrections": store.field_corrections(principal.org_id),
    }
