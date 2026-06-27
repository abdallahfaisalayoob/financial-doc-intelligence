"""Anomaly engine: combine rules + statistics + (optional) ML over org history.

Consumes the current ``CanonicalDocument`` plus the org's prior documents and
emits ``Anomaly`` records. Severity drives routing upstream (high/critical ->
hard-stop for review). Flag, never block.
"""

from __future__ import annotations

from decimal import Decimal

from app.schemas.canonical import Anomaly, CanonicalDocument
from app.services.anomaly.benford import benford_analysis
from app.services.anomaly.ensemble import DocFeatures, score_with_ensemble
from app.services.anomaly.statistical import (
    round_number_flag,
    threshold_avoidance,
    velocity,
    zscore_outlier,
)
from app.services.anomaly.tamper import analyze_pdf_metadata


def _vendor(doc: CanonicalDocument) -> str:
    return (doc.issuer.name or "").strip().lower()


def _all_amounts(doc: CanonicalDocument) -> list[Decimal]:
    amounts: list[Decimal] = []
    if doc.totals.total is not None:
        amounts.append(doc.totals.total)
    amounts += [li.amount for li in doc.line_items if li.amount is not None]
    amounts += [t.amount for t in doc.transactions if t.amount is not None]
    return amounts


def _features(doc: CanonicalDocument, history: list[CanonicalDocument]) -> DocFeatures:
    vendor = _vendor(doc)
    same_vendor = [d for d in history if _vendor(d) == vendor]
    dow = doc.issue_date.weekday() if doc.issue_date else 0
    days_since = 9999.0
    if doc.issue_date and same_vendor:
        prior_dates = [d.issue_date for d in same_vendor if d.issue_date]
        if prior_dates:
            days_since = float(min(abs((doc.issue_date - pd).days) for pd in prior_dates))
    total = float(doc.totals.total or 0)
    return DocFeatures(
        amount=total,
        vendor_frequency=len(same_vendor),
        day_of_week=dow,
        days_since_last_from_vendor=days_since,
        round_number=1 if (doc.totals.total and doc.totals.total % Decimal("100") == 0) else 0,
        new_vendor=1 if not same_vendor else 0,
    )


def detect_anomalies(
    doc: CanonicalDocument,
    history: list[CanonicalDocument],
    *,
    file_bytes: bytes | None = None,
    window_days: int = 7,
) -> list[Anomaly]:
    anomalies: list[Anomaly] = []
    vendor = _vendor(doc)
    total = doc.totals.total

    same_vendor = [d for d in history if _vendor(d) == vendor]
    vendor_amounts = [d.totals.total for d in same_vendor if d.totals.total is not None]

    if total is not None:
        for fn in (
            lambda: zscore_outlier(total, vendor_amounts),
            lambda: threshold_avoidance(total),
            lambda: round_number_flag(total),
        ):
            a = fn()
            if a:
                anomalies.append(a)

    # Velocity: docs from this vendor within the window before the issue date.
    if doc.issue_date:
        recent = [
            d
            for d in same_vendor
            if d.issue_date and 0 <= (doc.issue_date - d.issue_date).days <= window_days
        ]
        is_new = len(same_vendor) == len(recent)  # no older history for this vendor
        a = velocity(len(recent) + 1, is_new_vendor=is_new)
        if a:
            anomalies.append(a)

    # Benford across the org's amount population (history + current).
    population: list[Decimal] = []
    for d in history:
        population += _all_amounts(d)
    population += _all_amounts(doc)
    bench = benford_analysis(population)
    if bench["flag"]:
        anomalies.append(
            Anomaly(
                type="benford_deviation",
                severity="medium",
                detail=f"Benford chi-square {bench['chi_square']} exceeds {bench['critical']}",
                evidence={"chi_square": bench["chi_square"], "n": bench["n"]},
            )
        )

    # Tamper signals (PDF only; no-op without pypdf or for non-PDF bytes).
    if file_bytes and (doc.source_file.mime or "").endswith("pdf"):
        anomalies += analyze_pdf_metadata(file_bytes)

    # Optional ML ensemble.
    ens = score_with_ensemble(
        _features(doc, history), [_features(d, history) for d in history]
    )
    if ens:
        anomalies.append(ens)

    return anomalies
