"""Benford's Law check on leading digits across a transaction/amount set.

Expenses, invoice totals and natural financial populations tend to follow
Benford's distribution of first digits. A large chi-square deviation across a
sufficiently large set is a classic fraud/anomaly signal (it does not prove
fraud — it flags a set for review).
"""

from __future__ import annotations

import math
from decimal import Decimal

# Expected first-digit frequencies (Benford).
BENFORD_P = {d: math.log10(1 + 1 / d) for d in range(1, 10)}

# Chi-square critical value, 8 dof, ~p<0.05.
CHI2_CRITICAL_8DOF = 15.51


def _leading_digit(value: Decimal) -> int | None:
    v = abs(value)
    if v == 0:
        return None
    s = format(v, "f").lstrip("0.").replace(".", "")
    for ch in s:
        if ch.isdigit() and ch != "0":
            return int(ch)
    return None


def benford_analysis(amounts: list[Decimal], *, min_n: int = 30) -> dict:
    """Return observed distribution, chi-square stat, and an anomaly flag.

    ``flag`` is only meaningful at n >= ``min_n``; below that the test is
    under-powered and we report ``flag=False`` with ``sufficient=False``.
    """
    digits = [d for d in (_leading_digit(a) for a in amounts) if d is not None]
    n = len(digits)
    counts = {d: 0 for d in range(1, 10)}
    for d in digits:
        counts[d] += 1

    chi2 = 0.0
    if n > 0:
        for d in range(1, 10):
            expected = BENFORD_P[d] * n
            chi2 += (counts[d] - expected) ** 2 / expected

    sufficient = n >= min_n
    return {
        "n": n,
        "counts": counts,
        "observed_freq": {d: (counts[d] / n if n else 0.0) for d in range(1, 10)},
        "expected_freq": BENFORD_P,
        "chi_square": round(chi2, 4),
        "critical": CHI2_CRITICAL_8DOF,
        "sufficient": sufficient,
        "flag": bool(sufficient and chi2 > CHI2_CRITICAL_8DOF),
    }
