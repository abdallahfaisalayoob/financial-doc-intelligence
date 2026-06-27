from datetime import date
from decimal import Decimal

from app.schemas.canonical import CanonicalDocument, LineItem, Party, Totals
from app.services.anomaly.benford import benford_analysis
from app.services.anomaly.engine import detect_anomalies
from app.services.anomaly.statistical import (
    round_number_flag,
    threshold_avoidance,
    velocity,
    zscore_outlier,
)


def test_zscore_outlier_detects_spike():
    history = [Decimal("100"), Decimal("105"), Decimal("98"), Decimal("102")]
    assert zscore_outlier(Decimal("500"), history) is not None
    assert zscore_outlier(Decimal("101"), history) is None


def test_threshold_avoidance():
    assert threshold_avoidance(Decimal("9800")).type == "threshold_avoidance"
    assert threshold_avoidance(Decimal("4000")) is None


def test_velocity_new_vendor():
    assert velocity(4, is_new_vendor=True).type == "velocity"
    assert velocity(4, is_new_vendor=False) is None


def test_round_number_flag():
    assert round_number_flag(Decimal("1200")).type == "round_number"
    assert round_number_flag(Decimal("1234.56")) is None


def test_benford_flags_uniform_distribution():
    # Uniform leading digits violate Benford -> should flag at high n.
    amounts = [Decimal(f"{d}00") for d in range(1, 10)] * 20  # 180 values, uniform
    result = benford_analysis(amounts)
    assert result["sufficient"]
    assert result["flag"]


def test_benford_passes_benford_like_distribution():
    amounts = []
    # Heavy on leading-digit 1, tapering — Benford-like.
    for digit, weight in zip(range(1, 10), [30, 18, 12, 9, 8, 7, 6, 5, 5], strict=True):
        amounts += [Decimal(f"{digit}50")] * weight
    result = benford_analysis(amounts)
    assert result["sufficient"]
    assert not result["flag"]


def _doc(did, name, total, issue):
    return CanonicalDocument(
        document_id=did, org_id="o", issuer=Party(name=name),
        totals=Totals(total=Decimal(total)),
        issue_date=date.fromisoformat(issue),
        line_items=[LineItem(amount=Decimal(total))],
    )


def test_engine_flags_amount_outlier_vs_history():
    history = [_doc(f"h{i}", "Acme", "100", "2024-01-01") for i in range(4)]
    current = _doc("c1", "Acme", "5000", "2024-02-01")
    anomalies = detect_anomalies(current, history)
    assert any(a.type == "statistical_outlier" for a in anomalies)


def test_engine_anomaly_precision_recall_on_labeled_set():
    """Tiny labeled set: amount outliers should be caught, normal docs left clean."""
    history = [_doc(f"h{i}", "VendorX", "200", "2024-01-01") for i in range(5)]
    labeled = [
        (_doc("normal1", "VendorX", "205", "2024-02-01"), False),
        (_doc("normal2", "VendorX", "198", "2024-02-02"), False),
        (_doc("fraud1", "VendorX", "9000", "2024-02-03"), True),
    ]
    tp = fp = fn = 0
    for doc, is_anom in labeled:
        flagged = any(
            a.type == "statistical_outlier" for a in detect_anomalies(doc, history)
        )
        tp += int(flagged and is_anom)
        fp += int(flagged and not is_anom)
        fn += int(not flagged and is_anom)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    assert precision == 1.0
    assert recall == 1.0
