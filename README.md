# Financial Document Intelligence Platform

The data-trust layer for finance: turns messy financial documents (invoices,
receipts, statements, …) into clean, structured, **validated**, **traceable**,
confidence-scored data and flags anomalies/fraud for human review.

The product is the **trust spine**: every extracted value is traceable to its
source (page + bbox + raw text), validated against accounting logic, and
confidence-scored — numbers you don't have to re-check by hand.

> Status: **M0–M5 complete** on the deterministic path — multi-tenant auth,
> statements + reconciliation, anomaly/fraud engine, public API + webhooks +
> email-in + QuickBooks/Xero export, and hardening (encryption at rest, GDPR
> hard-delete, observability). 66 tests, ruff + mypy clean. See
> [`docs/PROGRESS.md`](docs/PROGRESS.md) and [`docs/architecture.md`](docs/architecture.md).

## Quickstart (no external services needed)

```bash
cd financial-doc-intelligence
make install         # backend venv + deps
make test            # 30 tests
make eval            # accuracy report on /data ground truth
make run             # API at http://localhost:8000  (/docs for OpenAPI)
```

Engines default to deterministic mocks so everything runs offline. To use the
real path, set in `backend/.env`:

```
FDI_OCR_ENGINE=paddleocr        # pip install -r requirements-ocr.txt
FDI_LLM_EXTRACTOR=claude
FDI_ANTHROPIC_API_KEY=sk-ant-...
```

Full stack (postgres+pgvector, redis, minio, api, worker, web):

```bash
make up
```

## API (org-scoped via `X-Org-Id`)

| Method | Path | Purpose |
|---|---|---|
| POST | `/documents` | Upload one doc → run pipeline → persist canonical JSON |
| GET | `/documents` / `/documents/{id}` | List / fetch |
| GET | `/review/queue` | Docs needing a human |
| POST | `/review/{id}/correct` | Correct a field (audited) |
| POST | `/review/{id}/confirm` | Confirm a document (audited) |
| GET | `/review/{id}/audit` | Immutable audit trail |
| GET | `/export/{id}.json` / `.csv` | Export canonical / flat CSV |
| GET | `/export/{id}/{quickbooks\|xero}.csv` | Export to external chart of accounts |
| POST | `/auth/register` · `/auth/login` · `/auth/users` · `/auth/api-keys` | Multi-tenant auth + keys |
| POST | `/reconciliation/match` · `/reconciliation/confirm` | CSV feed matching |
| GET | `/anomaly/alerts` · `/anomaly/benford` | Fraud/anomaly dashboard |
| POST/GET | `/webhooks` · `/webhooks/deliveries` | Signed event webhooks |
| POST | `/ingest/email` | Email-in batch ingestion |
| POST | `/review/vendor-category` | Active-learning override |
| DELETE | `/org/data` | GDPR hard-delete (owner) |
| GET | `/metrics` | Observability counters |

Auth: send `Authorization: Bearer <jwt>` or `X-Api-Key: <key>` (or `X-Org-Id`
for local dev).

## Guardrails (enforced)
No money movement · flag-don't-block (nothing auto-rejected) · account numbers
masked · PII-scrubbed logs · immutable audit log · every value traceable.

## Layout
`backend/` FastAPI + pipeline + eval · `frontend/` React reviewer shell ·
`infra/` docker-compose · `data/` samples + labelled ground truth · `docs/`.
