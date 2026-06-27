"""Auth + org management endpoints (M2) and API-key issuance (M4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import Principal, require_role
from app.core.security import create_access_token
from app.services.auth.service import AuthError, AuthStore, get_auth_store

router = APIRouter(prefix="/auth", tags=["auth"])


def auth_store() -> AuthStore:
    return get_auth_store()


class RegisterRequest(BaseModel):
    org_name: str
    email: str
    password: str
    locale: str | None = None
    default_currency: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class InviteRequest(BaseModel):
    email: str
    password: str
    role: str = "viewer"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    org_id: str
    role: str


def _token_for(user) -> TokenResponse:
    token = create_access_token(
        {"sub": user.id, "org_id": user.org_id, "role": user.role, "email": user.email}
    )
    return TokenResponse(access_token=token, org_id=user.org_id, role=user.role)


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, store: AuthStore = Depends(auth_store)) -> TokenResponse:
    try:
        _, owner = store.register_org(
            body.org_name, body.email, body.password, body.locale, body.default_currency
        )
    except AuthError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _token_for(owner)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, store: AuthStore = Depends(auth_store)) -> TokenResponse:
    try:
        user = store.authenticate(body.email, body.password)
    except AuthError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e
    return _token_for(user)


@router.post("/users", response_model=TokenResponse, status_code=201)
def invite_user(
    body: InviteRequest,
    principal: Principal = Depends(require_role("admin")),
    store: AuthStore = Depends(auth_store),
) -> TokenResponse:
    """Admins/owners add users to their own org."""
    try:
        user = store.add_user(principal.org_id, body.email, body.password, body.role)
    except AuthError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _token_for(user)


class ApiKeyResponse(BaseModel):
    api_key: str
    note: str = "Store this now — it is shown only once."


@router.post("/api-keys", response_model=ApiKeyResponse, status_code=201)
def create_api_key(
    principal: Principal = Depends(require_role("admin")),
    store: AuthStore = Depends(auth_store),
) -> ApiKeyResponse:
    raw = store.create_api_key(principal.org_id)
    return ApiKeyResponse(api_key=raw)
