"""Encryption at rest for sensitive fields and document bytes (spec section 3).

Authenticated symmetric encryption (Fernet / AES-128-CBC + HMAC) via the
``cryptography`` package. The data key is derived from a configured secret with
PBKDF2-HMAC-SHA256, so rotating ``FDI_ENCRYPTION_KEY`` rotates the at-rest key.

Import-gated: if ``cryptography`` is unavailable the helpers raise a clear error
rather than silently storing plaintext.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache

from app.core.config import get_settings

_SALT = b"fdi-at-rest-v1"


@lru_cache(maxsize=1)
def _fernet():
    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:  # pragma: no cover - optional dep
        raise RuntimeError(
            "cryptography is required for encryption at rest (pip install cryptography)"
        ) from exc
    settings = get_settings()
    secret = (settings.encryption_key or settings.jwt_secret).encode()
    key = hashlib.pbkdf2_hmac("sha256", secret, _SALT, 100_000)
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_bytes(plaintext: bytes) -> bytes:
    return _fernet().encrypt(plaintext)


def decrypt_bytes(token: bytes) -> bytes:
    return _fernet().decrypt(token)


def encrypt_field(plaintext: str | None) -> str | None:
    if plaintext is None:
        return None
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_field(token: str | None) -> str | None:
    if token is None:
        return None
    return _fernet().decrypt(token.encode()).decode()
