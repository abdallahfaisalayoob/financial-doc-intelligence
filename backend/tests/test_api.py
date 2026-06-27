from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
HEADERS = {"X-Org-Id": "test-org"}

INVOICE = b"""CloudStack Inc

INVOICE
Invoice Number: CS-9001
Invoice Date: 2024-05-01
Due Date: 2024-05-31
Currency: USD

Subtotal: 150.00
Tax (8%): 12.00
Total: 162.00
"""


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_upload_and_retrieve():
    r = client.post(
        "/documents",
        files={"file": ("inv.txt", INVOICE, "text/plain")},
        headers=HEADERS,
    )
    assert r.status_code == 201
    doc = r.json()
    assert doc["doc_type"] == "invoice"
    assert doc["totals"]["total"] == "162.00"
    doc_id = doc["document_id"]

    got = client.get(f"/documents/{doc_id}", headers=HEADERS)
    assert got.status_code == 200
    assert got.json()["document_id"] == doc_id


def test_org_isolation():
    r = client.post(
        "/documents",
        files={"file": ("inv.txt", INVOICE, "text/plain")},
        headers={"X-Org-Id": "org-a"},
    )
    doc_id = r.json()["document_id"]
    # Another org must not see it.
    other = client.get(f"/documents/{doc_id}", headers={"X-Org-Id": "org-b"})
    assert other.status_code == 404


def test_review_correct_confirm_and_audit():
    bad = INVOICE.replace(b"Total: 162.00", b"Total: 999.00")
    r = client.post(
        "/documents",
        files={"file": ("bad.txt", bad, "text/plain")},
        headers={"X-Org-Id": "rev-org"},
    )
    doc_id = r.json()["document_id"]
    assert r.json()["review_status"] == "needs_review"

    queue = client.get("/review/queue", headers={"X-Org-Id": "rev-org"})
    assert any(d["document_id"] == doc_id for d in queue.json())

    corr = client.post(
        f"/review/{doc_id}/correct",
        json={"field_name": "total", "new_value": "162.00", "actor": "alice"},
        headers={"X-Org-Id": "rev-org"},
    )
    assert corr.status_code == 200

    conf = client.post(
        f"/review/{doc_id}/confirm",
        json={"actor": "alice"},
        headers={"X-Org-Id": "rev-org"},
    )
    assert conf.json()["review_status"] == "confirmed"

    audit = client.get(f"/review/{doc_id}/audit", headers={"X-Org-Id": "rev-org"})
    actions = {e["action"] for e in audit.json()}
    assert {"create", "field_correction", "confirm"}.issubset(actions)


def test_export_json_and_csv():
    r = client.post(
        "/documents",
        files={"file": ("inv.txt", INVOICE, "text/plain")},
        headers={"X-Org-Id": "exp-org"},
    )
    doc_id = r.json()["document_id"]
    j = client.get(f"/export/{doc_id}.json", headers={"X-Org-Id": "exp-org"})
    assert j.status_code == 200
    c = client.get(f"/export/{doc_id}.csv", headers={"X-Org-Id": "exp-org"})
    assert c.status_code == 200
    assert "document_id" in c.text
