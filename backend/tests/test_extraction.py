from decimal import Decimal

from app.services.extraction.mock_extractor import MockExtractor, _parse_decimal
from app.services.extraction.mock_ocr import MockOCREngine

INVOICE = b"""ACME SUPPLIES (PVT) LTD
Tax ID: 1234567-8

INVOICE
Invoice Number: INV-2024-042
Invoice Date: 2024-03-15
Due Date: 2024-04-14
Currency: PKR

Description Qty Unit Price Amount
Steel bolts 100 5.00 500.00

Subtotal: 1000.00
GST (17%): 170.00
Shipping: 30.00
Total: 1200.00
"""


def test_mock_ocr_reconstructs_lines():
    ocr = MockOCREngine().run(INVOICE, "text/plain")
    assert len(ocr.pages) == 1
    text = ocr.full_text
    # Line reconstruction keeps "Total:" and "Subtotal:" on distinct rows.
    assert "Subtotal: 1000.00" in text
    assert "Total: 1200.00" in text


def test_extractor_does_not_confuse_total_with_subtotal():
    ocr = MockOCREngine().run(INVOICE, "text/plain")
    doc = MockExtractor().extract(ocr, document_id="d", org_id="o")
    assert doc.totals.subtotal == Decimal("1000.00")
    assert doc.totals.total == Decimal("1200.00")
    assert doc.totals.tax == Decimal("170.00")  # not the "Tax ID" value


def test_extractor_populates_provenance_with_bbox():
    ocr = MockOCREngine().run(INVOICE, "text/plain")
    doc = MockExtractor().extract(ocr, document_id="d", org_id="o")
    total_field = next(f for f in doc.fields if f.name == "total")
    assert total_field.value == "1200.00"
    assert total_field.confidence > 0.8
    assert total_field.bbox != [0.0, 0.0, 0.0, 0.0]
    assert total_field.source_text is not None


def test_confidence_not_defaulted_to_one_for_missing():
    ocr = MockOCREngine().run(b"random text no fields here", "text/plain")
    doc = MockExtractor().extract(ocr, document_id="d", org_id="o")
    # Missing high-value fields must carry low confidence, never 1.0.
    inv = next(f for f in doc.fields if f.name == "invoice_number")
    assert inv.confidence < 0.5


def test_locale_decimal_parsing():
    assert _parse_decimal("1.234,56") == Decimal("1234.56")  # European
    assert _parse_decimal("1,234.56") == Decimal("1234.56")  # US/UK
    assert _parse_decimal("1,500") == Decimal("1500")        # thousands


def test_account_number_masked():
    doc_bytes = b"INVOICE\nAccount Number: 1234567890123456\nTotal: 5.00\n"
    ocr = MockOCREngine().run(doc_bytes, "text/plain")
    doc = MockExtractor().extract(ocr, document_id="d", org_id="o")
    masked = doc.identifiers.account_number_masked
    assert masked is not None
    assert masked.endswith("3456")
    assert masked.startswith("*")
