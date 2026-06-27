"""Export endpoints: canonical JSON and a flattened CSV."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from app.api.deps import current_org, repository
from app.schemas.canonical import CanonicalDocument
from app.services.categorization.chart_of_accounts import export_line_items
from app.services.ingestion.repository import Repository

router = APIRouter(prefix="/export", tags=["export"])


@router.get("/{document_id}.json", response_model=CanonicalDocument)
def export_json(
    document_id: str,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> CanonicalDocument:
    doc = repo.get(org_id, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.get("/{document_id}.csv", response_class=PlainTextResponse)
def export_csv(
    document_id: str,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> str:
    doc = repo.get(org_id, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["document_id", "doc_type", "currency", "invoice_number", "issue_date", "total", "review_status"]
    )
    writer.writerow(
        [
            doc.document_id,
            str(doc.doc_type),
            doc.currency or "",
            doc.identifiers.invoice_number or "",
            str(doc.issue_date or ""),
            str(doc.totals.total or ""),
            str(doc.review_status),
        ]
    )
    writer.writerow([])
    writer.writerow(["line_item_description", "quantity", "unit_price", "amount", "category"])
    for li in doc.line_items:
        writer.writerow(
            [li.description or "", str(li.quantity or ""), str(li.unit_price or ""), str(li.amount or ""), li.category or ""]
        )
    return buf.getvalue()


@router.get("/{document_id}/{target}.csv", response_class=PlainTextResponse)
def export_external(
    document_id: str,
    target: str,
    org_id: str = Depends(current_org),
    repo: Repository = Depends(repository),
) -> str:
    """Export line items mapped to an external chart of accounts (quickbooks|xero)."""
    if target not in ("quickbooks", "xero"):
        raise HTTPException(status_code=404, detail="Unknown export target")
    doc = repo.get(org_id, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return export_line_items(doc, target)
