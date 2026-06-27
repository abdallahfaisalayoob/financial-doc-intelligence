"""Minimal in-process metrics (spec section 5/M5 observability).

A thread-safe counter registry plus request timing. Production swaps this for
Prometheus/OpenTelemetry; the interface (``incr``/``observe``/``snapshot``) stays.
"""

from __future__ import annotations

import threading
from collections import defaultdict


class Metrics:
    def __init__(self) -> None:
        self._counters: dict[str, float] = defaultdict(float)
        self._timings: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def incr(self, name: str, value: float = 1.0) -> None:
        with self._lock:
            self._counters[name] += value

    def observe(self, name: str, value: float) -> None:
        with self._lock:
            self._timings[name].append(value)

    def snapshot(self) -> dict:
        with self._lock:
            timings = {
                k: {
                    "count": len(v),
                    "avg_ms": round(sum(v) / len(v), 2) if v else 0.0,
                    "max_ms": round(max(v), 2) if v else 0.0,
                }
                for k, v in self._timings.items()
            }
            return {"counters": dict(self._counters), "timings": timings}


_default = Metrics()


def get_metrics() -> Metrics:
    return _default
