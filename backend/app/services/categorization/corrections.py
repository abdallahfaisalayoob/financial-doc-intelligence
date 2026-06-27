"""Active-learning corrections store (spec sections 9 & 12).

Persists human corrections so they improve future runs:
- vendor -> category overrides (deterministic override for known pairs)
- field-level corrections (signal for extraction improvement)

In-memory for the slice; the production target is a table feeding both the
deterministic override map and an offline retraining job.
"""

from __future__ import annotations

import threading
from collections import defaultdict


class CorrectionStore:
    def __init__(self) -> None:
        self._vendor_category: dict[str, dict[str, str]] = defaultdict(dict)
        self._field_corrections: list[dict] = []
        self._lock = threading.RLock()

    def set_vendor_category(self, org_id: str, vendor: str, category: str) -> None:
        with self._lock:
            self._vendor_category[org_id][vendor.strip().lower()] = category

    def vendor_overrides(self, org_id: str) -> dict[str, str]:
        with self._lock:
            return dict(self._vendor_category.get(org_id, {}))

    def record_field_correction(
        self, org_id: str, document_id: str, field_name: str, old: str | None, new: str | None
    ) -> None:
        with self._lock:
            self._field_corrections.append(
                {
                    "org_id": org_id,
                    "document_id": document_id,
                    "field": field_name,
                    "old": old,
                    "new": new,
                }
            )

    def field_corrections(self, org_id: str) -> list[dict]:
        with self._lock:
            return [c for c in self._field_corrections if c["org_id"] == org_id]


_default = CorrectionStore()


def get_correction_store() -> CorrectionStore:
    return _default
