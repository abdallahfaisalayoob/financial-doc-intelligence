"""Document repository abstraction.

The API and pipeline depend on this interface, not on a concrete store. The
default ``InMemoryRepository`` lets the whole slice run and be tested with zero
infrastructure; a SQLAlchemy/Postgres implementation (see app/models) is the
production target and satisfies the same protocol.

Every mutation appends to an immutable audit log (guardrail: auditability).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.schemas.canonical import CanonicalDocument
from app.services.anomaly.duplicates import ExistingDoc, composite_key, document_signature


@dataclass
class AuditEntry:
    org_id: str
    document_id: str
    action: str
    actor: str
    at: datetime = field(default_factory=datetime.utcnow)
    detail: dict = field(default_factory=dict)


class Repository(Protocol):
    def save(self, doc: CanonicalDocument, actor: str = "system") -> None: ...
    def get(self, org_id: str, document_id: str) -> CanonicalDocument | None: ...
    def list_documents(self, org_id: str) -> list[CanonicalDocument]: ...
    def existing_for_dedup(self, org_id: str, exclude_id: str) -> list[ExistingDoc]: ...
    def audit(self, org_id: str, document_id: str) -> list[AuditEntry]: ...
    def append_audit(self, entry: AuditEntry) -> None: ...
    def delete_org(self, org_id: str) -> int: ...


class InMemoryRepository:
    """Thread-safe, org-scoped, process-local store."""

    def __init__(self) -> None:
        self._docs: dict[tuple[str, str], CanonicalDocument] = {}
        self._audit: list[AuditEntry] = []
        self._lock = threading.RLock()

    def save(self, doc: CanonicalDocument, actor: str = "system") -> None:
        with self._lock:
            key = (doc.org_id, doc.document_id)
            action = "update" if key in self._docs else "create"
            self._docs[key] = doc
            self._audit.append(
                AuditEntry(
                    org_id=doc.org_id,
                    document_id=doc.document_id,
                    action=action,
                    actor=actor,
                    detail={"review_status": str(doc.review_status)},
                )
            )

    def get(self, org_id: str, document_id: str) -> CanonicalDocument | None:
        with self._lock:
            return self._docs.get((org_id, document_id))

    def list_documents(self, org_id: str) -> list[CanonicalDocument]:
        with self._lock:
            return [d for (o, _), d in self._docs.items() if o == org_id]

    def existing_for_dedup(self, org_id: str, exclude_id: str) -> list[ExistingDoc]:
        with self._lock:
            out: list[ExistingDoc] = []
            for (o, did), d in self._docs.items():
                if o != org_id or did == exclude_id:
                    continue
                out.append(
                    ExistingDoc(
                        document_id=did,
                        sha256=d.source_file.sha256,
                        composite_key=composite_key(d),
                        signature=document_signature(d),
                    )
                )
            return out

    def audit(self, org_id: str, document_id: str) -> list[AuditEntry]:
        with self._lock:
            return [
                e for e in self._audit if e.org_id == org_id and e.document_id == document_id
            ]

    def append_audit(self, entry: AuditEntry) -> None:
        with self._lock:
            self._audit.append(entry)

    def delete_org(self, org_id: str) -> int:
        """Hard-delete all of an org's documents and audit entries (GDPR)."""
        with self._lock:
            keys = [k for k in self._docs if k[0] == org_id]
            for k in keys:
                del self._docs[k]
            self._audit = [e for e in self._audit if e.org_id != org_id]
            return len(keys)


# Default process-wide repository for the API slice.
_default = InMemoryRepository()


def get_repository() -> Repository:
    return _default
