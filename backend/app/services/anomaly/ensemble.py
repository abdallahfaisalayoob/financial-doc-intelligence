"""Unsupervised anomaly ensemble (spec section 11), import-gated.

Engineers per-document features (amount, vendor frequency, day-of-week,
time-since-last-from-vendor, round-number flag, new-vendor flag) and scores the
current document against the org's history with an Isolation Forest (PyOD if
present, else scikit-learn). If neither is installed, returns no anomaly and the
statistical baselines carry the load — the platform never hard-depends on ML.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.canonical import Anomaly, AnomalySeverity


@dataclass
class DocFeatures:
    amount: float
    vendor_frequency: int
    day_of_week: int
    days_since_last_from_vendor: float
    round_number: int
    new_vendor: int

    def vector(self) -> list[float]:
        return [
            self.amount,
            float(self.vendor_frequency),
            float(self.day_of_week),
            self.days_since_last_from_vendor,
            float(self.round_number),
            float(self.new_vendor),
        ]


def _isolation_forest():
    """Return a fitted-capable IsolationForest class, or None."""
    try:
        from pyod.models.iforest import IForest

        return ("pyod", IForest)
    except ImportError:
        pass
    try:
        from sklearn.ensemble import IsolationForest

        return ("sklearn", IsolationForest)
    except ImportError:
        return None


def score_with_ensemble(
    current: DocFeatures, history: list[DocFeatures], *, min_history: int = 10
) -> Anomaly | None:
    backend = _isolation_forest()
    if backend is None or len(history) < min_history:
        return None

    kind, cls = backend
    X = [f.vector() for f in history]
    try:  # pragma: no cover - exercised only when ML deps are installed
        if kind == "pyod":
            model = cls(contamination=0.1)
            model.fit(X)
            is_outlier = int(model.predict([current.vector()])[0]) == 1
        else:
            model = cls(contamination=0.1, random_state=0)
            model.fit(X)
            is_outlier = int(model.predict([current.vector()])[0]) == -1
    except Exception:
        return None

    if is_outlier:
        return Anomaly(
            type="ml_ensemble_outlier",
            severity=AnomalySeverity.medium,
            detail="Isolation Forest flagged this document as an outlier vs history",
            evidence={"backend": kind, "history_n": len(history)},
        )
    return None
