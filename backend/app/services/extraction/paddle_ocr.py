"""PaddleOCR adapter (default real OCR engine, import-gated).

PaddleOCR + its model weights are heavy, so the import is lazy: the package
imports fine without paddleocr installed, and instantiation fails loudly only
when you actually try to use it without the dependency.
"""

from __future__ import annotations

import io

from app.services.extraction.base import OCREngine, OCRPage, OCRResult, OCRToken


class PaddleOCREngine(OCREngine):
    name = "paddleocr"

    def __init__(self, lang: str = "en") -> None:
        try:
            from paddleocr import PaddleOCR  # lazy heavy import
        except ImportError as exc:  # pragma: no cover - depends on optional dep
            raise RuntimeError(
                "paddleocr is not installed. Install the 'ocr' extra or use MockOCREngine."
            ) from exc
        self._ocr = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False)

    def _render_pages(self, file_bytes: bytes, mime: str):  # pragma: no cover
        from PIL import Image

        if mime == "application/pdf":
            import pdf2image

            return pdf2image.convert_from_bytes(file_bytes)
        return [Image.open(io.BytesIO(file_bytes))]

    def run(self, file_bytes: bytes, mime: str) -> OCRResult:  # pragma: no cover
        import numpy as np

        pages: list[OCRPage] = []
        for pidx, img in enumerate(self._render_pages(file_bytes, mime), start=1):
            arr = np.array(img)
            result = self._ocr.ocr(arr, cls=True)
            tokens: list[OCRToken] = []
            for line in result[0] or []:
                box, (text, conf) = line
                xs = [pt[0] for pt in box]
                ys = [pt[1] for pt in box]
                tokens.append(
                    OCRToken(
                        text=text,
                        bbox=[min(xs), min(ys), max(xs), max(ys)],
                        page=pidx,
                        confidence=float(conf),
                    )
                )
            pages.append(
                OCRPage(page=pidx, width=img.width, height=img.height, tokens=tokens)
            )
        return OCRResult(pages=pages, engine=self.name)
