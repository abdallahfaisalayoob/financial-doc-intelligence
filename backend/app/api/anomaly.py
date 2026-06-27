"""Anomaly dashboard endpoints (spec section 11): org-wide alerts + Benford."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import current_org, repository
from app.services.anomaly.benford import benford_analysis
from app.services.anomaly.engine import _all_amounts
from app.services.ingestion.repository import Repository

router = APIRouter(prefix="/anomaly", tags=["anomaly"])


@router.get("/alerts")
def alerts(
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> list[dict]:
    """All anomalies across the org's documents, severity first."""
    rank = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
    out: list[dict] = []
    for d in repo.list_documents(org_id):
        for a in d.anomalies:
            sev = a.severity if isinstance(a.severity, str) else a.severity.value
            out.append(
                {
                    "document_id": d.document_id,
                    "type": a.type,
                    "severity": sev,
                    "detail": a.detail,
                    "evidence": a.evidence,
                }
            )
    out.sort(key=lambda x: rank.get(x["severity"], 0), reverse=True)
    return out


@router.get("/benford")
def benford(
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> dict:
    """Benford's-Law analysis over all amounts in the org's documents."""
    population = []
    for d in repo.list_documents(org_id):
        population += _all_amounts(d)
    result = benford_analysis(population)
    # Decimal keys/values are JSON-serialisable as-is here (ints/floats), but the
    # expected_freq dict has int keys — coerce for a clean JSON payload.
    result["expected_freq"] = {str(k): v for k, v in result["expected_freq"].items()}
    result["observed_freq"] = {str(k): v for k, v in result["observed_freq"].items()}
    result["counts"] = {str(k): v for k, v in result["counts"].items()}
    return result
