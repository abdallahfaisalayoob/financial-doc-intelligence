from decimal import Decimal

from app.schemas.canonical import CanonicalDocument, Identifiers, Party, Totals
from app.services.anomaly.duplicates import (
    ExistingDoc,
    composite_key,
    detect_duplicates,
    document_signature,
)


def _doc(inv="INV-1", total="100", name="Acme") -> CanonicalDocument:
    return CanonicalDocument(
        document_id="d1",
        org_id="o",
        issuer=Party(name=name),
        identifiers=Identifiers(invoice_number=inv),
        totals=Totals(total=Decimal(total)),
    )


def test_exact_duplicate_file_sha():
    doc = _doc()
    existing = [ExistingDoc(document_id="old", sha256="abc", composite_key="x", signature="y")]
    anomalies = detect_duplicates(doc, "abc", existing)
    assert any(a.type == "exact_duplicate_file" for a in anomalies)


def test_exact_duplicate_composite_key():
    doc = _doc()
    existing = [
        ExistingDoc(
            document_id="old", sha256="zzz", composite_key=composite_key(doc), signature="y"
        )
    ]
    anomalies = detect_duplicates(doc, "different", existing)
    assert any(a.type == "exact_duplicate_key" for a in anomalies)


def test_near_duplicate_signature():
    doc = _doc()
    sig = document_signature(doc)
    existing = [ExistingDoc(document_id="old", sha256="zzz", composite_key="k", signature=sig)]
    anomalies = detect_duplicates(doc, "diff", existing, near_threshold=0.9)
    assert any(a.type == "near_duplicate" for a in anomalies)


def test_no_false_positive_for_distinct_docs():
    doc = _doc(inv="INV-1", total="100", name="Acme")
    other = _doc(inv="ZZZ-999", total="9999", name="Globex Totally Different Vendor")
    existing = [
        ExistingDoc(
            document_id="old",
            sha256="zzz",
            composite_key=composite_key(other),
            signature=document_signature(other),
        )
    ]
    anomalies = detect_duplicates(doc, "diff", existing)
    assert anomalies == []
