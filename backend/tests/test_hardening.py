import pytest
from cryptography.fernet import InvalidToken
from fastapi.testclient import TestClient

from app.core.crypto import (
    decrypt_bytes,
    decrypt_field,
    encrypt_bytes,
    encrypt_field,
)
from app.core.pii import mask_account, redact_pii
from app.main import app

client = TestClient(app)


# ---- encryption at rest ----

def test_field_encryption_roundtrip():
    token = encrypt_field("Account 1234567890")
    assert token != "Account 1234567890"
    assert decrypt_field(token) == "Account 1234567890"
    assert encrypt_field(None) is None


def test_bytes_encryption_roundtrip_and_tamper_detection():
    blob = b"%PDF-1.7 sensitive document bytes"
    token = encrypt_bytes(blob)
    assert token != blob
    assert decrypt_bytes(token) == blob
    with pytest.raises(InvalidToken):
        decrypt_bytes(token[:-1] + bytes([token[-1] ^ 0x01]))


def test_ciphertext_is_nondeterministic():
    # Fernet uses a random IV, so identical plaintext encrypts differently.
    assert encrypt_field("same") != encrypt_field("same")


# ---- PII ----

def test_redact_pii():
    out = redact_pii("mail me at a@b.com about acct 1234567890123456")
    assert "a@b.com" not in out
    assert "1234567890123456" not in out


def test_mask_account():
    assert mask_account("1234567890123456").endswith("3456")
    assert mask_account("1234567890123456").startswith("*")
    assert mask_account(None) is None


# ---- GDPR hard delete + metrics ----

def _register(org_name, email):
    r = client.post(
        "/auth/register", json={"org_name": org_name, "email": email, "password": "pw12345"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_hard_delete_removes_org_data():
    auth = _register("DeleteCo", "del@co.io")
    client.post(
        "/documents",
        files={"file": ("i.txt", b"INVOICE\nInvoice Number: D-1\nTotal: 1.00\n", "text/plain")},
        headers=auth,
    )
    assert len(client.get("/documents", headers=auth).json()) == 1

    resp = client.delete("/org/data", headers=auth)
    assert resp.status_code == 200
    assert resp.json()["documents_deleted"] == 1
    assert client.get("/documents", headers=auth).json() == []


def test_metrics_endpoint_counts_requests():
    auth = _register("MetricCo", "met@co.io")
    snap = client.get("/metrics", headers=auth).json()
    assert "http_requests_total" in snap["counters"]
