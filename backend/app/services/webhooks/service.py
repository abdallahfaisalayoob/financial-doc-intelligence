"""Per-org webhooks (spec section 4 / M4).

Orgs register endpoint URLs; the platform emits signed events
(e.g. ``document.processed``, ``anomaly.flagged``). Each delivery is HMAC-SHA256
signed (``X-FDI-Signature``) so receivers can verify authenticity, and every
attempt is recorded in a delivery log. Network delivery is best-effort via httpx
and degrades to a recorded (undelivered) entry when the endpoint is unreachable —
so the flow is testable without outbound network.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Webhook:
    id: str
    org_id: str
    url: str
    secret: str
    events: list[str] = field(default_factory=list)
    active: bool = True


@dataclass
class Delivery:
    id: str
    org_id: str
    webhook_id: str
    event: str
    payload: dict
    signature: str
    status: str  # delivered | failed | recorded
    at: datetime = field(default_factory=datetime.utcnow)


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class WebhookStore:
    def __init__(self) -> None:
        self._hooks: dict[str, Webhook] = {}
        self._deliveries: list[Delivery] = []
        self._lock = threading.RLock()

    def register(self, org_id: str, url: str, secret: str, events: list[str]) -> Webhook:
        with self._lock:
            hook = Webhook(id=str(uuid.uuid4()), org_id=org_id, url=url, secret=secret, events=events)
            self._hooks[hook.id] = hook
            return hook

    def list_for_org(self, org_id: str) -> list[Webhook]:
        with self._lock:
            return [h for h in self._hooks.values() if h.org_id == org_id]

    def deliveries(self, org_id: str) -> list[Delivery]:
        with self._lock:
            return [d for d in self._deliveries if d.org_id == org_id]

    def emit(self, org_id: str, event: str, data: dict[str, Any]) -> list[Delivery]:
        """Dispatch ``event`` to every active org hook subscribed to it."""
        results: list[Delivery] = []
        with self._lock:
            hooks = [
                h
                for h in self._hooks.values()
                if h.org_id == org_id and h.active and (not h.events or event in h.events)
            ]
        for hook in hooks:
            payload = {"event": event, "org_id": org_id, "data": data}
            body = json.dumps(payload, separators=(",", ":"), default=str).encode()
            signature = sign(hook.secret, body)
            status = self._attempt(hook.url, body, signature)
            delivery = Delivery(
                id=str(uuid.uuid4()), org_id=org_id, webhook_id=hook.id, event=event,
                payload=payload, signature=signature, status=status,
            )
            with self._lock:
                self._deliveries.append(delivery)
            results.append(delivery)
        return results

    def _attempt(self, url: str, body: bytes, signature: str) -> str:
        try:
            import httpx

            resp = httpx.post(
                url, content=body,
                headers={"Content-Type": "application/json", "X-FDI-Signature": signature},
                timeout=5.0,
            )
            return "delivered" if resp.status_code < 400 else "failed"
        except Exception:
            # Unreachable/offline: record the signed event so it isn't lost.
            return "recorded"


_default = WebhookStore()


def get_webhook_store() -> WebhookStore:
    return _default
