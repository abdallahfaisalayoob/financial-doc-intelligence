"""Multi-tenant auth: organizations, users, roles, and per-org API keys.

In-memory store behind a narrow API (mirrors the document repository pattern) so
auth is testable with zero infra; the SQLAlchemy models in app/models are the
production target. Roles: owner > admin > reviewer > viewer.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from app.core.security import hash_password, verify_password

ROLES = ("owner", "admin", "reviewer", "viewer")
# Power ordering (owner strongest). Ranked low->high so comparisons read naturally.
_ROLE_RANK = {"viewer": 0, "reviewer": 1, "admin": 2, "owner": 3}


def role_at_least(role: str, minimum: str) -> bool:
    return _ROLE_RANK.get(role, -1) >= _ROLE_RANK.get(minimum, 99)


@dataclass
class Org:
    id: str
    name: str
    locale: str | None = None
    default_currency: str | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class User:
    id: str
    org_id: str
    email: str
    role: str
    password_hash: str


@dataclass
class ApiKeyRecord:
    id: str
    org_id: str
    prefix: str
    key_hash: str
    revoked: bool = False


class AuthError(Exception):
    pass


def _hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class AuthStore:
    def __init__(self) -> None:
        self._orgs: dict[str, Org] = {}
        self._users: dict[str, User] = {}
        self._users_by_email: dict[str, str] = {}  # email -> user_id
        self._api_keys: dict[str, ApiKeyRecord] = {}
        self._lock = threading.RLock()

    # ---- orgs / users ----

    def register_org(
        self, org_name: str, owner_email: str, password: str, locale: str | None = None,
        default_currency: str | None = None,
    ) -> tuple[Org, User]:
        with self._lock:
            if owner_email.lower() in self._users_by_email:
                raise AuthError("email already registered")
            org = Org(
                id=str(uuid.uuid4()), name=org_name, locale=locale,
                default_currency=default_currency,
            )
            self._orgs[org.id] = org
            owner = self._add_user(org.id, owner_email, password, "owner")
            return org, owner

    def _add_user(self, org_id: str, email: str, password: str, role: str) -> User:
        if role not in ROLES:
            raise AuthError(f"invalid role: {role}")
        user = User(
            id=str(uuid.uuid4()), org_id=org_id, email=email.lower(),
            role=role, password_hash=hash_password(password),
        )
        self._users[user.id] = user
        self._users_by_email[user.email] = user.id
        return user

    def add_user(self, org_id: str, email: str, password: str, role: str) -> User:
        with self._lock:
            if email.lower() in self._users_by_email:
                raise AuthError("email already registered")
            if org_id not in self._orgs:
                raise AuthError("unknown org")
            return self._add_user(org_id, email, password, role)

    def authenticate(self, email: str, password: str) -> User:
        with self._lock:
            uid = self._users_by_email.get(email.lower())
            if uid is None:
                raise AuthError("invalid credentials")
            user = self._users[uid]
            if not verify_password(password, user.password_hash):
                raise AuthError("invalid credentials")
            return user

    def get_user(self, user_id: str) -> User | None:
        with self._lock:
            return self._users.get(user_id)

    # ---- API keys (M4) ----

    def create_api_key(self, org_id: str) -> str:
        """Returns the raw key ONCE; only its hash is stored."""
        with self._lock:
            if org_id not in self._orgs:
                raise AuthError("unknown org")
            prefix = "fdi_" + secrets.token_hex(3)
            secret = secrets.token_urlsafe(24)
            raw = f"{prefix}.{secret}"
            rec = ApiKeyRecord(
                id=str(uuid.uuid4()), org_id=org_id, prefix=prefix, key_hash=_hash_key(raw)
            )
            self._api_keys[rec.id] = rec
            return raw

    def resolve_api_key(self, raw: str) -> str | None:
        """Return org_id for a valid, non-revoked key, else None."""
        with self._lock:
            h = _hash_key(raw)
            for rec in self._api_keys.values():
                if not rec.revoked and rec.key_hash == h:
                    return rec.org_id
            return None

    def revoke_api_key(self, key_id: str) -> None:
        with self._lock:
            if key_id in self._api_keys:
                self._api_keys[key_id].revoked = True


_default_store = AuthStore()


def get_auth_store() -> AuthStore:
    return _default_store
