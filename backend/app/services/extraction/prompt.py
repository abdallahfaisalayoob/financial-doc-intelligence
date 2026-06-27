"""Extraction system prompt for the Claude understanding step (spec section 7)."""

EXTRACTION_SYSTEM_PROMPT = """\
You are a financial-document extraction engine. You are given OCR text with layout
coordinates from a single document. Return ONLY a JSON object that conforms exactly to the
provided schema — no prose, no markdown.

Rules:
- Never invent values. If a field is not present or you are unsure, use null and set a low
  confidence. Do not guess.
- Normalize: ISO-8601 dates (YYYY-MM-DD), numeric amounts as plain numbers, ISO-4217
  currency codes. Respect the document's locale for parsing (e.g. decimal/thousands
  separators) but OUTPUT normalized values.
- Mask account numbers (keep only last 4) in account_number_masked.
- For every value you place in totals/identifiers/dates, also add an entry to fields[]
  with its page, bbox, raw source_text, and a calibrated confidence (0-1).
- Determine doc_type and give doc_type_confidence.
- Math must be internally consistent where the document allows it.
"""


def build_user_prompt(ocr_text_with_layout: str, schema_json: str) -> str:
    return (
        "TARGET JSON SCHEMA:\n"
        f"{schema_json}\n\n"
        "OCR TOKENS WITH LAYOUT (text @ [x0,y0,x1,y1] page=N):\n"
        f"{ocr_text_with_layout}\n\n"
        "Return ONLY the JSON object."
    )
