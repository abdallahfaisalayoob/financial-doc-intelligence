"""Mapping layer from the internal taxonomy to external charts of accounts.

Maps canonical categories (services/categorization/rules.py::TAXONOMY) to
QuickBooks Online and Xero account names so line items can be exported into the
formats those systems import. Per-org custom maps can override these defaults.
"""

from __future__ import annotations

import csv
import io

from app.schemas.canonical import CanonicalDocument

QUICKBOOKS_MAP = {
    "COGS": "Cost of Goods Sold",
    "payroll": "Payroll Expenses",
    "utilities": "Utilities",
    "software_saas": "Dues & Subscriptions",
    "travel": "Travel",
    "marketing": "Advertising/Promotional",
    "professional_services": "Legal & Professional Fees",
    "rent": "Rent or Lease",
    "taxes": "Taxes & Licenses",
    "office_supplies": "Office Supplies",
    "uncategorized": "Uncategorized Expense",
}

XERO_MAP = {
    "COGS": "Cost of Goods Sold (310)",
    "payroll": "Wages and Salaries (477)",
    "utilities": "Utilities (445)",
    "software_saas": "Subscriptions (485)",
    "travel": "Travel - National (493)",
    "marketing": "Advertising (400)",
    "professional_services": "Consulting & Accounting (412)",
    "rent": "Rent (469)",
    "taxes": "Income Tax Expense (505)",
    "office_supplies": "Office Expenses (453)",
    "uncategorized": "Uncategorized (960)",
}

_MAPS = {"quickbooks": QUICKBOOKS_MAP, "xero": XERO_MAP}


def map_category(category: str | None, target: str, overrides: dict[str, str] | None = None) -> str:
    table = _MAPS[target]
    cat = category or "uncategorized"
    if overrides and cat in overrides:
        return overrides[cat]
    return table.get(cat, table["uncategorized"])


def export_line_items(
    doc: CanonicalDocument, target: str, overrides: dict[str, str] | None = None
) -> str:
    """CSV of line items with the external account mapped per row."""
    if target not in _MAPS:
        raise ValueError(f"unknown target: {target}")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Vendor", "Description", "Amount", "Account", "Currency"])
    for li in doc.line_items:
        writer.writerow(
            [
                str(doc.issue_date or ""),
                doc.issuer.name or "",
                li.description or "",
                str(li.amount or ""),
                map_category(li.category, target, overrides),
                doc.currency or "",
            ]
        )
    return buf.getvalue()
