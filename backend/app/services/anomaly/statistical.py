"""Statistical + rule anomaly baselines (spec section 11).

These are deterministic and always-on (no ML dependency):
- per-(vendor[,category]) z-score outlier on amounts
- threshold-avoidance (amounts just under approval/reporting limits)
- velocity (many documents from a new vendor in a short window)
- round-number flag

The unsupervised ML ensemble (PyOD / sklearn) lives in ``ensemble.py`` and is
import-gated so the baselines run everywhere.
"""

from __future__ import annotations

import statistics
from decimal import Decimal

from app.schemas.canonical import Anomaly, AnomalySeverity

# Common approval / reporting limits; amounts just under these invite scrutiny.
DEFAULT_THRESHOLDS = [Decimal("1000"), Decimal("5000"), Decimal("10000"), Decimal("25000")]


def zscore_outlier(
    amount: Decimal, history: list[Decimal], *, z: float = 3.0, min_n: int = 3
) -> Anomaly | None:
    if len(history) < min_n:
        return None
    mean = statistics.fmean(float(h) for h in history)
    stdev = statistics.pstdev(float(h) for h in history)
    if stdev == 0:
        # Perfectly constant history: any large *relative* deviation is suspicious.
        rel = abs(float(amount) - mean) / max(abs(mean), 1.0)
        if rel > 0.5:
            return Anomaly(
                type="statistical_outlier",
                severity=AnomalySeverity.high if rel > 2 else AnomalySeverity.medium,
                detail=f"Amount deviates {rel:.0%} from a constant vendor history (n={len(history)})",
                evidence={"relative_deviation": round(rel, 3), "mean": round(mean, 2)},
            )
        return None
    score = (float(amount) - mean) / stdev
    if abs(score) >= z:
        return Anomaly(
            type="statistical_outlier",
            severity=AnomalySeverity.medium if abs(score) < 5 else AnomalySeverity.high,
            detail=f"Amount z-score {score:.2f} vs vendor history (n={len(history)})",
            evidence={"z": round(score, 3), "mean": round(mean, 2), "stdev": round(stdev, 2)},
        )
    return None


def threshold_avoidance(
    amount: Decimal, thresholds: list[Decimal] | None = None, *, band: Decimal = Decimal("0.03")
) -> Anomaly | None:
    """Flag amounts within ``band`` *below* a limit (e.g. 9,750 under 10,000)."""
    for limit in thresholds or DEFAULT_THRESHOLDS:
        low = limit * (1 - band)
        if low <= amount < limit:
            return Anomaly(
                type="threshold_avoidance",
                severity=AnomalySeverity.medium,
                detail=f"Amount {amount} just below limit {limit}",
                evidence={"limit": str(limit), "amount": str(amount)},
            )
    return None


def velocity(
    vendor_doc_count_in_window: int, *, is_new_vendor: bool, threshold: int = 3
) -> Anomaly | None:
    if is_new_vendor and vendor_doc_count_in_window >= threshold:
        return Anomaly(
            type="velocity",
            severity=AnomalySeverity.medium,
            detail=f"{vendor_doc_count_in_window} documents from a new vendor in a short window",
            evidence={"count": vendor_doc_count_in_window},
        )
    return None


def round_number_flag(amount: Decimal) -> Anomaly | None:
    """Suspiciously round amounts (often benign, surfaced as info)."""
    if amount >= 100 and amount % Decimal("100") == 0:
        return Anomaly(
            type="round_number",
            severity=AnomalySeverity.info,
            detail=f"Round amount {amount}",
            evidence={"amount": str(amount)},
        )
    return None
