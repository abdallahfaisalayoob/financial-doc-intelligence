"""Engine selection from settings — keeps vendor choices out of the pipeline."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.services.extraction.base import LLMExtractor, OCREngine
from app.services.extraction.mock_extractor import MockExtractor
from app.services.extraction.mock_ocr import MockOCREngine


def build_ocr_engine(settings: Settings | None = None) -> OCREngine:
    settings = settings or get_settings()
    if settings.ocr_engine == "paddleocr":
        from app.services.extraction.paddle_ocr import PaddleOCREngine

        return PaddleOCREngine()
    return MockOCREngine()


def build_llm_extractor(settings: Settings | None = None) -> LLMExtractor:
    settings = settings or get_settings()
    if settings.llm_extractor == "claude" and settings.anthropic_api_key:
        from app.services.extraction.claude_extractor import ClaudeExtractor

        return ClaudeExtractor(
            api_key=settings.anthropic_api_key, model=settings.anthropic_model
        )
    return MockExtractor()
