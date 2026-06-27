"""Security primitives: password hashing + HS256 JWT, dependency-free (stdlib).

We avoid an external JWT/crypto dependency for the slice: PBKDF2-HMAC-SHA256 for
passwords and a hand-rolled HS256 JWT. Pluggable by design — a production deploy
can swap in PyJWT / Argon2 / Clerk / Auth0 behind these same helpers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from app.core.config import get_settings

# ---- Password hashing (PBKDF2-HMAC-SHA256) ----

_PBKDF2_ROUNDS = 200_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, dk_hex = stored.split("$")
        assert algo == "pbkdf2_sha256"
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)
        )
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, AssertionError):
        return False


# ---- JWT (HS256) ----


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def create_access_token(claims: dict[str, Any], ttl_seconds: int | None = None) -> str:
    settings = get_settings()
    ttl = ttl_seconds if ttl_seconds is not None else settings.access_token_ttl_minutes * 60
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {**claims, "iat": int(time.time()), "exp": int(time.time()) + ttl}
    segments = [
        _b64url(json.dumps(header, separators=(",", ":")).encode()),
        _b64url(json.dumps(payload, separators=(",", ":")).encode()),
    ]
    signing_input = ".".join(segments).encode()
    sig = hmac.new(settings.jwt_secret.encode(), signing_input, hashlib.sha256).digest()
    segments.append(_b64url(sig))
    return ".".join(segments)


def decode_access_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        h_seg, p_seg, s_seg = token.split(".")
    except ValueError:
        return None
    signing_input = f"{h_seg}.{p_seg}".encode()
    expected = hmac.new(settings.jwt_secret.encode(), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url_decode(s_seg)):
        return None
    payload = json.loads(_b64url_decode(p_seg))
    if payload.get("exp", 0) < int(time.time()):
        return None
    return payload
