"""Request dependencies: principal resolution, org scoping, role checks.

A request is authenticated by (in order): a Bearer JWT, an ``X-Api-Key`` header
(per-org API key, M4), or — for local dev / the original slice — a plain
``X-Org-Id`` header. Every authenticated principal carries an ``org_id`` so org
scoping is enforced at the boundary and threaded to every record.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

from app.core.security import decode_access_token
from app.services.auth.service import get_auth_store, role_at_least
from app.services.ingestion.repository import Repository, get_repository


@dataclass
class Principal:
    org_id: str
    role: str
    user_id: str | None = None
    email: str | None = None
    auth: str = "none"


def get_principal(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    x_org_id: str | None = Header(default=None),
) -> Principal:
    # 1) Bearer JWT
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1]
        claims = decode_access_token(token)
        if claims is None:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        return Principal(
            org_id=claims["org_id"], role=claims.get("role", "viewer"),
            user_id=claims.get("sub"), email=claims.get("email"), auth="jwt",
        )
    # 2) Per-org API key
    if x_api_key:
        org_id = get_auth_store().resolve_api_key(x_api_key)
        if org_id is None:
            raise HTTPException(status_code=401, detail="Invalid API key")
        # API keys act with admin scope for their org (programmatic integrations).
        return Principal(org_id=org_id, role="admin", auth="api_key")
    # 3) Legacy/dev header — full scope within the named org.
    if x_org_id:
        return Principal(org_id=x_org_id, role="owner", auth="header")
    raise HTTPException(status_code=401, detail="Not authenticated")


def current_org(principal: Principal = Depends(get_principal)) -> str:
    return principal.org_id


def require_role(minimum: str):
    """Dependency factory enforcing a minimum role."""

    def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not role_at_least(principal.role, minimum):
            raise HTTPException(
                status_code=403, detail=f"Requires role >= {minimum} (have {principal.role})"
            )
        return principal

    return _dep


def repository() -> Repository:
    return get_repository()
