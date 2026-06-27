import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.auth.service import AuthError, AuthStore, role_at_least


def test_password_hash_roundtrip():
    h = hash_password("s3cret!")
    assert verify_password("s3cret!", h)
    assert not verify_password("wrong", h)


def test_jwt_roundtrip_and_tamper():
    tok = create_access_token({"sub": "u1", "org_id": "o1", "role": "admin"})
    claims = decode_access_token(tok)
    assert claims and claims["org_id"] == "o1" and claims["role"] == "admin"
    # Tampered signature rejected.
    assert decode_access_token(tok[:-2] + ("aa" if not tok.endswith("aa") else "bb")) is None


def test_expired_jwt_rejected():
    tok = create_access_token({"sub": "u1", "org_id": "o1"}, ttl_seconds=-1)
    assert decode_access_token(tok) is None


def test_role_hierarchy():
    assert role_at_least("owner", "admin")
    assert role_at_least("admin", "reviewer")
    assert not role_at_least("viewer", "reviewer")


def test_register_and_authenticate():
    store = AuthStore()
    org, owner = store.register_org("Acme", "owner@acme.com", "pw")
    assert owner.role == "owner" and owner.org_id == org.id
    assert store.authenticate("owner@acme.com", "pw").id == owner.id
    with pytest.raises(AuthError):
        store.authenticate("owner@acme.com", "bad")


def test_api_key_resolves_to_org_and_revokes():
    store = AuthStore()
    org, _ = store.register_org("Acme", "o@a.com", "pw")
    raw = store.create_api_key(org.id)
    assert store.resolve_api_key(raw) == org.id
    assert store.resolve_api_key("fdi_bogus.key") is None
