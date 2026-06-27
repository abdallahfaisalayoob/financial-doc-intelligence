"""Evaluation metrics (spec section 12).

Field-level precision/recall/F1, doc-type accuracy, total-amount exact-match,
and straight-through-processing (STP) rate. Kept pure and dependency-free so it
runs anywhere the deterministic core runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dc_field
from decimal import Decimal
from typing import Any


@dataclass
class PRF:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


@dataclass
class EvalReport:
    n_docs: int = 0
    doc_type_correct: int = 0
    total_exact_match: int = 0
    total_comparable: int = 0
    straight_through: int = 0
    field_prf: PRF = dc_field(default_factory=PRF)
    per_field: dict[str, PRF] = dc_field(default_factory=dict)

    @property
    def doc_type_accuracy(self) -> float:
        return self.doc_type_correct / self.n_docs if self.n_docs else 0.0

    @property
    def total_exact_match_rate(self) -> float:
        return self.total_exact_match / self.total_comparable if self.total_comparable else 0.0

    @property
    def stp_rate(self) -> float:
        return self.straight_through / self.n_docs if self.n_docs else 0.0


def _norm(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)):
        return str(Decimal(str(value)).normalize())
    return str(value).strip().lower()


def _values_match(predicted: Any, expected: Any) -> bool:
    p, e = _norm(predicted), _norm(expected)
    if p is None and e is None:
        return True
    if p is None or e is None:
        return False
    # Numeric tolerance for money fields.
    try:
        return abs(Decimal(p) - Decimal(e)) <= Decimal("0.01")
    except Exception:
        return p == e


def score_fields(predicted: dict[str, Any], expected: dict[str, Any], report: EvalReport) -> None:
    """Accumulate field-level TP/FP/FN over the set of expected/predicted keys."""
    keys = set(predicted) | set(expected)
    for key in keys:
        pred = predicted.get(key)
        exp = expected.get(key)
        prf = report.per_field.setdefault(key, PRF())
        pred_present = _norm(pred) is not None
        exp_present = _norm(exp) is not None

        if exp_present and pred_present:
            if _values_match(pred, exp):
                prf.tp += 1
                report.field_prf.tp += 1
            else:
                # Wrong value: counts as both a false positive and a false negative.
                prf.fp += 1
                prf.fn += 1
                report.field_prf.fp += 1
                report.field_prf.fn += 1
        elif pred_present and not exp_present:
            prf.fp += 1
            report.field_prf.fp += 1
        elif exp_present and not pred_present:
            prf.fn += 1
            report.field_prf.fn += 1
