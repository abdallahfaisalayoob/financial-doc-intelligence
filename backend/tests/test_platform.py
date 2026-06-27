from email.message import EmailMessage

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.canonical import CanonicalDocument, LineItem, Party
from app.services.categorization.chart_of_accounts import export_line_items, map_category
from app.services.ingestion.email_ingest import parse_email
from app.services.webhooks.service import WebhookStore, sign

client = TestClient(app)


def _register(org_name, email):
    r = client.post(
        "/auth/register", json={"org_name": org_name, "email": email, "password": "pw12345"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---- active learning ----

def test_vendor_category_override_applied_on_upload():
    auth = _register("LearnCo", "learn@co.io")
    client.post(
        "/review/vendor-category",
        json={"vendor": "CloudStack Inc", "category": "marketing"},
        headers=auth,
    )
    inv = b"CloudStack Inc\nINVOICE\nInvoice Number: X-1\nSubtotal: 10.00\nTotal: 10.00\nWidget 1 10.00 10.00\n"
    up = client.post("/documents", files={"file": ("i.txt", inv, "text/plain")}, headers=auth)
    cats = {li["category"] for li in up.json()["line_items"]}
    assert "marketing" in cats  # deterministic override beat the rule baseline


# ---- external chart-of-accounts export ----

def test_chart_of_accounts_mapping():
    assert map_category("software_saas", "quickbooks") == "Dues & Subscriptions"
    assert "Subscriptions" in map_category("software_saas", "xero")


def test_export_line_items_csv():
    doc = CanonicalDocument(
        document_id="d", org_id="o", issuer=Party(name="Acme"),
        line_items=[LineItem(description="AWS", amount=None, category="software_saas")],
    )
    out = export_line_items(doc, "quickbooks")
    assert "Dues & Subscriptions" in out


# ---- webhooks ----

def test_webhook_signature_and_delivery_log():
    store = WebhookStore()
    hook = store.register("o", "http://127.0.0.1:9/none", "whsec_test", ["document.processed"])
    deliveries = store.emit("o", "document.processed", {"document_id": "d1"})
    assert len(deliveries) == 1
    d = deliveries[0]
    # Endpoint unreachable -> recorded (not lost), and signature verifies.
    assert d.status in ("recorded", "failed")
    import json
    body = json.dumps(d.payload, separators=(",", ":"), default=str).encode()
    assert d.signature == sign(hook.secret, body)


def test_webhook_emitted_on_upload():
    auth = _register("HookCo", "hook@co.io")
    client.post("/webhooks", json={"url": "http://127.0.0.1:9/x", "events": []}, headers=auth)
    client.post(
        "/documents",
        files={"file": ("i.txt", b"INVOICE\nInvoice Number: H-1\nTotal: 1.00\n", "text/plain")},
        headers=auth,
    )
    deliveries = client.get("/webhooks/deliveries", headers=auth).json()
    assert any(d["event"] == "document.processed" for d in deliveries)


# ---- email-in ----

def test_parse_email_extracts_attachment():
    msg = EmailMessage()
    msg["From"] = "vendor@example.com"
    msg["Subject"] = "Invoice"
    msg.set_content("See attached")
    msg.add_attachment(
        b"INVOICE\nInvoice Number: E-1\nTotal: 7.00\n",
        maintype="text", subtype="plain", filename="invoice.txt",
    )
    sender, atts = parse_email(bytes(msg))
    assert sender == "vendor@example.com"
    assert len(atts) == 1 and atts[0].filename == "invoice.txt"


def test_ingest_email_endpoint():
    auth = _register("MailCo", "mail@co.io")
    msg = EmailMessage()
    msg["From"] = "vendor@example.com"
    msg.set_content("hi")
    msg.add_attachment(
        b"INVOICE\nInvoice Number: E-9\nTotal: 3.00\n",
        maintype="text", subtype="plain", filename="inv.txt",
    )
    r = client.post("/ingest/email", content=bytes(msg), headers=auth)
    assert r.status_code == 200
    assert len(r.json()["processed"]) == 1
