"""Rule-based categorization against a canonical expense taxonomy (spec section 9).

This is the deterministic baseline. The LLM proposes categories in production;
known vendor->category pairs (active-learning corrections) override the model
deterministically. User corrections feed back here.
"""

from __future__ import annotations

import re

from app.schemas.canonical import CanonicalDocument

# Canonical expense taxonomy (subset; per-org custom taxonomies extend this).
TAXONOMY = [
    "COGS",
    "payroll",
    "utilities",
    "software_saas",
    "travel",
    "marketing",
    "professional_services",
    "rent",
    "taxes",
    "office_supplies",
    "uncategorized",
]

# Keyword -> category heuristics for the baseline.
_KEYWORDS: dict[str, str] = {
    r"\b(aws|azure|gcp|saas|subscription|software|license|github|slack|zoom)\b": "software_saas",
    r"\b(flight|airfare|hotel|taxi|uber|careem|mileage|train)\b": "travel",
    r"\b(electric|water|gas|internet|broadband|utility|wifi)\b": "utilities",
    r"\b(salary|payroll|wages|bonus)\b": "payroll",
    r"\b(rent|lease)\b": "rent",
    r"\b(ad|ads|advertis|marketing|campaign|seo)\b": "marketing",
    r"\b(consult|legal|audit|accounting|advisory)\b": "professional_services",
    r"\b(tax|gst|vat|withholding)\b": "taxes",
    r"\b(paper|pen|stationery|toner|printer|desk|chair)\b": "office_supplies",
    r"\b(steel|copper|raw material|component|wholesale|inventory)\b": "COGS",
}


def categorize_text(text: str) -> tuple[str, float]:
    low = (text or "").lower()
    for pattern, category in _KEYWORDS.items():
        if re.search(pattern, low):
            return category, 0.75
    return "uncategorized", 0.2


def categorize_document(
    doc: CanonicalDocument, vendor_overrides: dict[str, str] | None = None
) -> CanonicalDocument:
    """Assign categories to line items and transactions in place; return doc."""
    overrides = {k.lower(): v for k, v in (vendor_overrides or {}).items()}
    vendor = (doc.issuer.name or "").lower()

    forced = overrides.get(vendor)
    for li in doc.line_items:
        if forced:
            li.category, li.category_confidence = forced, 1.0
        else:
            cat, conf = categorize_text(li.description or "")
            li.category, li.category_confidence = cat, conf

    for tx in doc.transactions:
        if forced:
            tx.category, tx.confidence = forced, 1.0
        else:
            cat, conf = categorize_text(tx.description or tx.counterparty or "")
            tx.category, tx.confidence = cat, conf
    return doc
