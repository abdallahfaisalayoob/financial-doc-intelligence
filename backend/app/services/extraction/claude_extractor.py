"""Real Claude understanding step (Anthropic API).

Dormant by default: only used when an Anthropic API key is configured. It passes
OCR tokens + the canonical JSON schema to Claude, requests strict JSON, then
validates and (on failure) runs a single JSON-repair retry before giving up.

Kept import-light so the package imports fine without the ``anthropic`` SDK
installed; the SDK is imported lazily inside ``extract``.
"""

from __future__ import annotations

import json
from datetime import datetime

from app.schemas.canonical import CanonicalDocument, ExtractionMeta
from app.services.extraction.base import LLMExtractor, OCRResult
from app.services.extraction.prompt import EXTRACTION_SYSTEM_PROMPT, build_user_prompt

# Latest Claude model id at time of writing. Swap via settings if needed.
DEFAULT_MODEL = "claude-opus-4-8"


def _ocr_to_layout_text(ocr: OCRResult, max_tokens: int = 4000) -> str:
    lines: list[str] = []
    count = 0
    for page in ocr.pages:
        for tok in page.tokens:
            bx = ",".join(str(int(v)) for v in tok.bbox)
            lines.append(f"{tok.text} @ [{bx}] page={page.page}")
            count += 1
            if count >= max_tokens:
                return "\n".join(lines)
    return "\n".join(lines)


class ClaudeExtractor(LLMExtractor):
    name = "claude_extractor"
    version = "0.1.0"

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL) -> None:
        self._api_key = api_key
        self._model = model

    def _client(self):
        from anthropic import Anthropic  # lazy import

        return Anthropic(api_key=self._api_key)

    def _call(self, system: str, user: str) -> str:
        client = self._client()
        msg = client.messages.create(
            model=self._model,
            max_tokens=4096,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in msg.content if block.type == "text")

    def _parse(self, raw: str) -> dict | None:
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            raw = raw[raw.find("{") :]
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            start, end = raw.find("{"), raw.rfind("}")
            if start != -1 and end != -1:
                try:
                    return json.loads(raw[start : end + 1])
                except json.JSONDecodeError:
                    return None
        return None

    def extract(
        self, ocr: OCRResult, *, document_id: str, org_id: str
    ) -> CanonicalDocument:
        schema_json = json.dumps(CanonicalDocument.model_json_schema())
        layout = _ocr_to_layout_text(ocr)
        user = build_user_prompt(layout, schema_json)

        raw = self._call(EXTRACTION_SYSTEM_PROMPT, user)
        data = self._parse(raw)

        if data is None:
            # JSON-repair-and-retry pass.
            repair = (
                "The previous output was not valid JSON. Return ONLY a corrected, "
                "valid JSON object conforming to the schema. Previous output:\n" + raw
            )
            raw = self._call(EXTRACTION_SYSTEM_PROMPT, repair)
            data = self._parse(raw)

        if data is None:
            raise ValueError("Claude extraction failed to produce valid JSON after repair")

        data.setdefault("document_id", document_id)
        data.setdefault("org_id", org_id)
        data["extraction"] = ExtractionMeta(
            engine="llm",
            model=self._model,
            ocr_engine=ocr.engine,
            version=self.version,
            extracted_at=datetime.utcnow(),
        ).model_dump()
        return CanonicalDocument.model_validate(data)
