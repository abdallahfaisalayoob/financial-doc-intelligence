"""Ground-truth evaluation harness (spec section 12).

Loads sample documents + labelled ground truth from /data, runs the full
pipeline on each, and reports doc-type accuracy, field-level P/R/F1,
total-amount exact-match rate, and straight-through-processing rate.

Run as a module: ``python -m app.eval.harness`` (prints a Markdown report).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.eval.metrics import EvalReport, score_fields
from app.schemas.canonical import CanonicalDocument, ReviewStatus
from app.services.ingestion.pipeline import process_document

# Resolve /data relative to the repo root (…/financial-doc-intelligence).
REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
GT_DIR = DATA_DIR / "ground_truth"


def _predicted_fields(doc: CanonicalDocument) -> dict[str, Any]:
    return {
        "doc_type": doc.doc_type,
        "currency": doc.currency,
        "invoice_number": doc.identifiers.invoice_number,
        "issue_date": str(doc.issue_date) if doc.issue_date else None,
        "due_date": str(doc.due_date) if doc.due_date else None,
        "subtotal": doc.totals.subtotal,
        "tax": doc.totals.tax,
        "total": doc.totals.total,
        "issuer_name": doc.issuer.name,
    }


def run_eval(org_id: str = "eval-org") -> tuple[EvalReport, list[dict[str, Any]]]:
    report = EvalReport()
    rows: list[dict[str, Any]] = []

    gt_files = sorted(GT_DIR.glob("*.json"))
    for gt_path in gt_files:
        gt = json.loads(gt_path.read_text())
        sample_path = SAMPLES_DIR / gt["source_file"]
        if not sample_path.exists():
            continue
        mime = gt.get("mime", "text/plain")
        file_bytes = sample_path.read_bytes()

        doc = process_document(file_bytes, mime, org_id=org_id)
        report.n_docs += 1

        predicted = _predicted_fields(doc)
        expected = gt["fields"]

        # Doc type
        if str(predicted["doc_type"]) == str(expected.get("doc_type")):
            report.doc_type_correct += 1

        # Total exact match
        if expected.get("total") is not None:
            report.total_comparable += 1
            from app.eval.metrics import _values_match

            if _values_match(predicted["total"], expected["total"]):
                report.total_exact_match += 1

        # Field-level P/R/F1
        score_fields(predicted, expected, report)

        # STP: auto-confirmed with no failed validation and no anomalies.
        status = doc.review_status if isinstance(doc.review_status, str) else doc.review_status.value
        if status == ReviewStatus.auto_confirmed.value:
            report.straight_through += 1

        rows.append(
            {
                "sample": gt["source_file"],
                "doc_type": str(predicted["doc_type"]),
                "review_status": status,
                "anomalies": [a.type for a in doc.anomalies],
                "validation_passed": doc.validation.passed,
            }
        )

    return report, rows


def render_markdown(report: EvalReport, rows: list[dict[str, Any]]) -> str:
    lines = ["## Evaluation Report", ""]
    lines.append(f"- Documents evaluated: **{report.n_docs}**")
    lines.append(f"- Doc-type accuracy: **{report.doc_type_accuracy:.1%}**")
    lines.append(f"- Total-amount exact-match rate: **{report.total_exact_match_rate:.1%}**")
    lines.append(
        f"- Field-level P/R/F1: **{report.field_prf.precision:.3f} / "
        f"{report.field_prf.recall:.3f} / {report.field_prf.f1:.3f}**"
    )
    lines.append(f"- Straight-through-processing rate: **{report.stp_rate:.1%}**")
    lines.append("")
    lines.append("### Per-field F1")
    lines.append("")
    lines.append("| Field | Precision | Recall | F1 |")
    lines.append("|---|---|---|---|")
    for name, prf in sorted(report.per_field.items()):
        lines.append(f"| {name} | {prf.precision:.3f} | {prf.recall:.3f} | {prf.f1:.3f} |")
    lines.append("")
    lines.append("### Per-document outcome")
    lines.append("")
    lines.append("| Sample | Doc type | Review status | Validation | Anomalies |")
    lines.append("|---|---|---|---|---|")
    for r in rows:
        anomalies = ", ".join(r["anomalies"]) or "—"
        lines.append(
            f"| {r['sample']} | {r['doc_type']} | {r['review_status']} | "
            f"{r['validation_passed']} | {anomalies} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    rep, rows = run_eval()
    print(render_markdown(rep, rows))
