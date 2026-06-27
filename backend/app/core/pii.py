"""PII helpers (spec section 3): redaction + account masking.

Centralises the rules used to keep PII out of logs and to mask sensitive
identifiers before they reach storage or the UI. ``redact_pii`` reuses the same
scrubber as structured logging so behaviour is consistent everywhere.
"""

from __future__ import annotations

from app.core.logging import scrub


def redact_pii(text: str) -> str:
    """Redact emails, IBANs and long account numbers from free text."""
    return scrub(text)


def mask_account(number: str | None, keep: int = 4) -> str | None:
    """Mask all but the last ``keep`` digits of an account/card number."""
    if not number:
        return None
    clean = number.replace(" ", "").replace("-", "")
    if len(clean) <= keep:
        return clean
    return ("*" * (len(clean) - keep)) + clean[-keep:]
