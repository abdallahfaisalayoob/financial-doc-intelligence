# Architecture

The platform turns messy financial documents into clean, structured, validated,
reconciled data with anomaly/fraud flags. The product is the **trust spine**:
every value is traceable to its source, validated against accounting logic, and
confidence-scored.

## Pipeline (each stage swappable)

```
Upload/Ingest → Preprocess → Extract (OCR+layout) → Understand (LLM → JSON)
  → Normalize → Classify (doc type + categories) → Validate → Reconcile
  → Detect anomalies → Human-in-the-loop review → Export / API / Webhook
```

The whole pipeline is one in-process callable, `services/ingestion/pipeline.py::process_document`.
The Celery worker (`workers/tasks.py`) wraps that exact function so there is **no
logic fork between sync tests and async production**.

## Canonical schema is the single source of truth

`schemas/canonical.py::CanonicalDocument` (Pydantic v2) is what every extractor
emits and every downstream stage consumes. `fields[]` is the provenance backbone:
each important value carries `page + bbox + source_text + calibrated confidence`.

## Swappable engines (no vendor lock-in)

- `OCREngine` interface — default `MockOCREngine` (reconstructs layout rows from
  token y-bands), real `PaddleOCREngine` (import-gated). A cloud Document AI can
  slot in behind the same interface.
- `LLMExtractor` interface — default `MockExtractor` (deterministic label parser
  with honest, non-1.0 confidences), real `ClaudeExtractor` (Anthropic API,
  strict-JSON + repair-retry). Selected by `services/extraction/factory.py` from
  settings; Claude activates automatically when `FDI_ANTHROPIC_API_KEY` is set.

## Trust mechanisms (built first, not last)

- **Confidence everywhere**, calibrated; thresholds route to review.
- **Validation engine** (`services/validation/engine.py`): totals equation, line-item
  sum, tax-breakdown sum, date sanity, statement balance, IBAN mod-97; pass/warn/fail.
- **Anomalies** (`services/anomaly/`): exact dup (SHA-256 + composite key), near-dup
  (rapidfuzz signature), failed-validation surfaced as anomalies. Severity drives
  routing. **Flag, never block.**
- **Human-in-the-loop** review API: queue, field correct, confirm, per-document
  **immutable audit log**.
- **Eval harness** (`eval/`): doc-type accuracy, field P/R/F1, total exact-match,
  STP rate over labelled ground truth in `/data`.

## Multi-tenancy & security

- `org_id` on every record; API scopes by `X-Org-Id` (per-org API keys land in M4).
- Account numbers masked to last 4 at extraction time.
- PII-scrubbed structured logging (`core/logging.py`): emails, IBANs, long digit
  runs redacted before emit. Raw document text is never logged.

## Persistence

- SQLAlchemy 2.0 models in `app/models` (org-scoped) + Alembic = Postgres+pgvector
  target. The API slice currently runs on an in-memory repository behind the same
  `Repository` protocol, so the whole flow is testable with zero infrastructure.

## Milestones M2–M5 (also built, deterministic path)

- **Auth/tenancy**: JWT (HS256) + PBKDF2, roles owner>admin>reviewer>viewer,
  per-org API keys; principal via Bearer/API-key/dev-header (`app/services/auth`,
  `app/core/security.py`, `app/api/auth.py`, `app/api/deps.py`).
- **Statements + reconciliation**: statement extraction + balance check; CSV feed
  matching (`app/services/reconciliation`).
- **Anomaly engine**: z-score, threshold-avoidance, velocity, Benford, tamper,
  optional Isolation Forest ensemble (`app/services/anomaly`).
- **Platform**: signed webhooks, email-in, QuickBooks/Xero export, active-learning
  corrections (`app/services/webhooks`, `app/services/ingestion/email_ingest.py`,
  `app/services/categorization`).
- **Hardening**: encryption at rest (`app/core/crypto.py`), PII redaction
  (`app/core/pii.py`), GDPR hard-delete, metrics middleware (`app/core/metrics.py`).

## Known scope boundaries

- Eval samples are clean synthetic text docs that exercise the deterministic path;
  100% metrics here measure the *plumbing + parser*, not real noisy-scan accuracy.
  Real-world numbers require the PaddleOCR + Claude path on scanned images.
- Stores (documents, auth, webhooks, corrections) are in-memory behind interfaces;
  the SQLAlchemy+Postgres implementations (models + Alembic) are the production
  target. pgvector cosine near-dup, STL seasonality, and 3-way AP match are future.
