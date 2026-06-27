"""Webhook registration + delivery inspection (M4)."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import Principal, current_org, require_role
from app.services.webhooks.service import WebhookStore, get_webhook_store

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def webhook_store() -> WebhookStore:
    return get_webhook_store()


class RegisterWebhook(BaseModel):
    url: str
    events: list[str] = []


class WebhookResponse(BaseModel):
    id: str
    url: str
    events: list[str]
    secret: str


@router.post("", response_model=WebhookResponse, status_code=201)
def register_webhook(
    body: RegisterWebhook,
    principal: Principal = Depends(require_role("admin")),
    store: WebhookStore = Depends(webhook_store),
) -> WebhookResponse:
    secret = "whsec_" + secrets.token_urlsafe(24)
    hook = store.register(principal.org_id, body.url, secret, body.events)
    return WebhookResponse(id=hook.id, url=hook.url, events=hook.events, secret=secret)


@router.get("")
def list_webhooks(
    org_id: str = Depends(current_org),
    store: WebhookStore = Depends(webhook_store),
) -> list[dict]:
    return [{"id": h.id, "url": h.url, "events": h.events, "active": h.active} for h in store.list_for_org(org_id)]


@router.get("/deliveries")
def list_deliveries(
    org_id: str = Depends(current_org),
    store: WebhookStore = Depends(webhook_store),
) -> list[dict]:
    return [
        {
            "id": d.id, "event": d.event, "status": d.status,
            "signature": d.signature, "at": d.at.isoformat(),
        }
        for d in store.deliveries(org_id)
    ]
