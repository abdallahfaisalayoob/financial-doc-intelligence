from decimal import Decimal

from app.schemas.canonical import CanonicalDocument, Party, Totals
from app.services.reconciliation.service import (
    match_documents,
    parse_feed_csv,
    score_match,
)

FEED = b"""date,description,amount
2024-05-02,CLOUDSTACK INC,162.00
2024-05-15,Random Other Vendor,55.00
"""


def _doc(did, name, total, issue):
    from datetime import date

    return CanonicalDocument(
        document_id=did,
        org_id="o",
        issuer=Party(name=name),
        totals=Totals(total=Decimal(total)),
        issue_date=date.fromisoformat(issue),
    )


def test_parse_feed_csv():
    feed = parse_feed_csv(FEED)
    assert len(feed) == 2
    assert feed[0].amount == Decimal("162.00")
    assert feed[0].description == "CLOUDSTACK INC"


def test_strong_match_scores_high():
    doc = _doc("d1", "CloudStack Inc", "162.00", "2024-05-01")
    feed = parse_feed_csv(FEED)
    m = score_match(doc, feed[0])
    assert m.score > 0.8
    assert m.reasons["amount"] == "exact"


def test_match_documents_filters_and_ranks():
    docs = [
        _doc("d1", "CloudStack Inc", "162.00", "2024-05-01"),
        _doc("d2", "Unrelated Co", "9999.00", "2023-01-01"),
    ]
    feed = parse_feed_csv(FEED)
    matches = match_documents(docs, feed, min_score=0.5)
    assert matches
    assert matches[0].document_id == "d1"
    # The unrelated doc/amount should not produce a confident match.
    assert all(m.document_id != "d2" for m in matches)
