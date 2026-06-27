# PROGRESS

Running log of milestones, acceptance criteria, and eval numbers.

## Status: M0–M5 complete (deterministic path) · 66 tests · ruff + mypy clean

### Environment note
This session had **no `ANTHROPIC_API_KEY`** and could not boot the heavy
PaddleOCR/cloud stack. Per agreement, the default engines are deterministic
mocks (`MockOCREngine`, `MockExtractor`) so the pipeline, tests, and eval run
end-to-end; the **real `ClaudeExtractor` and `PaddleOCREngine` are coded behind
the same interfaces** and activate via config when their deps/keys are present.
The trust spine (schema, provenance, validation, dedup, routing, eval) is real
and tested.

---

## M0 — Scaffold ✅
- Monorepo per spec §13 (`backend/ frontend/ infra/ data/ docs/`).
- `infra/docker-compose.yml`: postgres+pgvector, redis, minio, api, worker, web.
- FastAPI `/health`; React+TS+Vite shell with a reviewer screen.
- Quality: ruff (clean), pytest, pyproject config, pre-commit, GitHub Actions CI.
- `make up` boots the stack; `make test` / `make eval` run the core.

**Acceptance:** stack defined to boot with one command; backend imports, lints
clean, tests pass. ✅

## M1 — Invoice/receipt vertical slice ✅
Upload → store (SHA-256 + uri) → OCR → understand → canonical schema → categorize
→ validate → dedup → review routing → export JSON/CSV, plus the eval harness.

- **Canonical schema** (`schemas/canonical.py`) exactly per §6, incl. `fields[]`
  provenance backbone (page + bbox + source_text + calibrated confidence).
- **OCR layer**: `OCREngine` interface, `MockOCREngine` (row reconstruction from
  token y-bands), `PaddleOCREngine` (import-gated real engine).
- **Understanding**: `LLMExtractor` interface, `MockExtractor` (label parser with
  honest confidences, never 1.0 for missing), `ClaudeExtractor` (strict-JSON +
  repair-retry). Account numbers masked to last 4 at extraction.
- **Validation** (`services/validation/engine.py`, §8): totals equation, line-item
  sum, tax-breakdown sum, date order, statement balance, IBAN mod-97, currency
  presence — pass/warn/fail.
- **Categorization** (§9): rule baseline + vendor→category override hook.
- **Anomalies** (§11 subset): exact dup (SHA-256 + composite key), near-dup
  (rapidfuzz signature), failed-validation surfaced as anomalies.
- **Trust/HITL** (§12): confidence-driven review routing (auto_confirm vs
  needs_review), review queue + field correction + confirm + **immutable audit
  log**. PII-scrubbed logging.
- **Multi-tenant**: `org_id` on every record; API org-scoped; cross-org access 404s.

**Acceptance:** accuracy measured by the eval harness; low-confidence / failed /
duplicate docs route to review (STP < 100%). ✅

## M2 — Tenancy & breadth ✅
- JWT (HS256) + PBKDF2 passwords, dependency-free; org/user store with roles
  owner>admin>reviewer>viewer; per-org API keys (hashed, shown once)
- Auth API (register/login/invite/api-keys); principal resolution via Bearer JWT,
  X-Api-Key, or legacy X-Org-Id; role-gated endpoints; cross-org isolation
- Bank/credit-card statement extraction (statement_meta + transactions) with
  opening+sum==closing balance reconciliation → review on mismatch
- CSV reconciliation: feed import + scored candidate matching (amount + date
  window + fuzzy counterparty), confirm endpoint, audit-logged

## M3 — Anomaly engine ✅
- Per-vendor z-score outliers (with constant-history relative fallback),
  threshold-avoidance, velocity, round-number rules
- Benford's-Law leading-digit chi-square over the org amount population
- Tamper signals: PDF metadata + embedded-vs-rendered text mismatch (import-gated)
- Unsupervised Isolation Forest ensemble (PyOD/sklearn, import-gated) with
  engineered features; baselines always-on when ML absent
- Wired into the pipeline over org history; /anomaly/alerts + /anomaly/benford;
  labeled anomaly precision/recall test = 1.0 / 1.0

## M4 — Platform ✅
- Signed per-org webhooks (HMAC-SHA256) with delivery log; emits
  document.processed + anomaly.flagged; best-effort delivery, recorded offline
- Email-in ingestion (RFC-822) → same pipeline
- QuickBooks/Xero chart-of-accounts mapping + external CSV export
- Active-learning loop: vendor→category overrides applied deterministically on
  upload; field corrections recorded

## M5 — Hardening ✅
- Encryption at rest (Fernet/AES, PBKDF2-derived key) for fields + document bytes
- PII redaction helpers + account masking (no PII in logs)
- GDPR hard-delete of all org data (owner-only, tombstone audit)
- Observability: request timing/counters middleware + /metrics

### Tests: **66 passed**; ruff clean; **mypy clean (enforced in CI)**

### Eval (run `make eval`)

<!-- BEGIN EVAL -->
- Documents evaluated: **5**
- Doc-type accuracy: **100.0%**
- Total-amount exact-match rate: **100.0%**
- Field-level P/R/F1: **1.000 / 1.000 / 1.000**
- Straight-through-processing rate: **80.0%**

| Sample | Doc type | Review status | Validation | Anomalies |
|---|---|---|---|---|
| bank_statement.txt (USD) | bank_statement | auto_confirmed | True | — |
| invoice_math_error.txt | invoice | needs_review | False | totals_equation + issue_before_due + round_number |
| invoice_pk_gst.txt (PKR/GST) | invoice | auto_confirmed | True | round_number |
| invoice_us_saas.txt (USD) | invoice | auto_confirmed | True | — |
| receipt_cafe.txt (PKR) | receipt | auto_confirmed | True | — |
<!-- END EVAL -->

**Reading the numbers honestly:** the eval set is small, clean, synthetic text
that exercises the deterministic plumbing + parser end-to-end (schema, provenance,
validation, routing). 100% here proves the *trust spine works*, not real
noisy-scan OCR accuracy — that needs the PaddleOCR + Claude path and a larger
labelled set, which the harness is built to measure. The math-error doc correctly
drops to review (STP 75%), demonstrating flag-don't-block.

---

## Remaining work to productionize (beyond this build)
- Swap the in-memory repository/auth/webhook stores for the SQLAlchemy+Postgres
  implementations (models + Alembic already defined) and run the real
  PaddleOCR + Claude path on scanned images/PDFs.
- Expand the labelled eval set with real noisy scans (current set is clean
  synthetic text exercising the deterministic path) and add pgvector cosine
  near-dup + STL seasonality + 3-way AP match.
- Webhook retry/backoff queue, email mailbox poller, and the source-crop image
  overlay in the reviewer UI.
