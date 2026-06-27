"""Deterministic mock OCR engine.

Treats a UTF-8 text file as if it were the OCR output of a scanned document:
each line becomes a row of tokens with synthetic but plausible bounding boxes
(so the provenance/crop machinery is exercised end to end). This lets the full
pipeline and eval run without PaddleOCR or any cloud OCR in the loop.

The real ``PaddleOCREngine`` lives alongside this and produces the same
``OCRResult`` shape from real images/PDFs.
"""

from __future__ import annotations

from app.services.extraction.base import OCREngine, OCRPage, OCRResult, OCRToken

_LINE_HEIGHT = 20
_CHAR_WIDTH = 8
_MARGIN = 40
_PAGE_WIDTH = 1000


class MockOCREngine(OCREngine):
    name = "mock_ocr"

    def run(self, file_bytes: bytes, mime: str) -> OCRResult:
        text = file_bytes.decode("utf-8", errors="replace")
        # A form-feed character splits pages, mirroring multi-page PDFs.
        raw_pages = text.split("\f")
        pages: list[OCRPage] = []
        for pidx, raw in enumerate(raw_pages, start=1):
            tokens: list[OCRToken] = []
            lines = raw.splitlines()
            for lidx, line in enumerate(lines):
                y0 = _MARGIN + lidx * _LINE_HEIGHT
                y1 = y0 + _LINE_HEIGHT - 4
                x = _MARGIN
                for word in line.split():
                    w = len(word) * _CHAR_WIDTH
                    tokens.append(
                        OCRToken(
                            text=word,
                            bbox=[float(x), float(y0), float(x + w), float(y1)],
                            page=pidx,
                            confidence=0.99,
                        )
                    )
                    x += w + _CHAR_WIDTH
            height = _MARGIN * 2 + max(len(lines), 1) * _LINE_HEIGHT
            pages.append(
                OCRPage(page=pidx, width=_PAGE_WIDTH, height=height, tokens=tokens)
            )
        return OCRResult(pages=pages, engine=self.name)
