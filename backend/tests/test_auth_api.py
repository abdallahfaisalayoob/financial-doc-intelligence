from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_register_login_and_jwt_scoped_upload():
    r = client.post(
        "/auth/register",
        json={"org_name": "Acme", "email": "owner@acme.io", "password": "pw12345"},
    )
    assert r.status_code == 201
    token = r.json()["access_token"]
    auth = {"Authorization": f"Bearer {token}"}

    # Upload scoped by JWT org (no X-Org-Id needed).
    up = client.post(
        "/documents",
        files={"file": ("inv.txt", b"INVOICE\nInvoice Number: A-1\nTotal: 5.00\n", "text/plain")},
        headers=auth,
    )
    assert up.status_code == 201


def test_unauthenticated_request_rejected():
    r = client.get("/documents")  # no auth headers
    assert r.status_code == 401


def test_viewer_cannot_create_api_key():
    # Register org, then add a viewer, then ensure the viewer is forbidden.
    reg = client.post(
        "/auth/register",
        json={"org_name": "RoleCo", "email": "boss@roleco.io", "password": "pw12345"},
    )
    owner_auth = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    inv = client.post(
        "/auth/users",
        json={"email": "viewer@roleco.io", "password": "pw12345", "role": "viewer"},
        headers=owner_auth,
    )
    viewer_auth = {"Authorization": f"Bearer {inv.json()['access_token']}"}

    forbidden = client.post("/auth/api-keys", headers=viewer_auth)
    assert forbidden.status_code == 403

    ok = client.post("/auth/api-keys", headers=owner_auth)
    assert ok.status_code == 201
    api_key = ok.json()["api_key"]

    # API key authenticates document listing for the org.
    listed = client.get("/documents", headers={"X-Api-Key": api_key})
    assert listed.status_code == 200
