from pathlib import Path

from app.schemas.canonical import ReviewStatus
from app.services.anomaly.duplicates import ExistingDoc, composite_key, document_signature
from app.services.ingestion.pipeline import process_document

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"


def _bytes(name: str) -> bytes:
    return (SAMPLES / name).read_bytes()


def test_clean_invoice_auto_confirms():
    doc = process_document(_bytes("invoice_pk_gst.txt"), "text/plain", org_id="o")
    assert str(doc.review_status) == ReviewStatus.auto_confirmed.value
    assert doc.validation.passed is True
    assert doc.source_file.sha256 is not None


def test_math_error_routes_to_review_with_anomaly():
    doc = process_document(_bytes("invoice_math_error.txt"), "text/plain", org_id="o")
    assert str(doc.review_status) == ReviewStatus.needs_review.value
    assert doc.validation.passed is False
    # Failed validation must be surfaced as an anomaly (flag, don't block).
    assert any(a.type.startswith("validation_failed") for a in doc.anomalies)


def test_duplicate_upload_flags_anomaly():
    first = process_document(_bytes("invoice_us_saas.txt"), "text/plain", org_id="o")
    existing = [
        ExistingDoc(
            document_id=first.document_id,
            sha256=first.source_file.sha256,
            composite_key=composite_key(first),
            signature=document_signature(first),
        )
    ]
    second = process_document(
        _bytes("invoice_us_saas.txt"), "text/plain", org_id="o", existing=existing
    )
    assert any("duplicate" in a.type for a in second.anomalies)
    assert str(second.review_status) == ReviewStatus.needs_review.value


def test_categorization_applied():
    doc = process_document(_bytes("invoice_us_saas.txt"), "text/plain", org_id="o")
    cats = {li.category for li in doc.line_items}
    assert "software_saas" in cats
