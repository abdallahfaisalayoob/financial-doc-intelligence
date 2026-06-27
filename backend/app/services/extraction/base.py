"""Swappable extraction interfaces.

Two layers (spec section 7):
  1. ``OCREngine`` -> per-page text tokens with bounding boxes + a page render.
  2. ``LLMExtractor`` -> turns OCR tokens + target schema into a
     ``CanonicalDocument`` with per-field confidence and provenance.

Both are interfaces so the open-source default (PaddleOCR / Claude) can be
swapped for a cloud Document AI or a fine-tuned OCR-free model without touching
downstream code. Do not hardcode a single vendor anywhere else.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.schemas.canonical import CanonicalDocument


@dataclass
class OCRToken:
    text: str
    bbox: list[float]  # [x0, y0, x1, y1] page pixel coords
    page: int = 1
    confidence: float = 1.0


@dataclass
class OCRPage:
    page: int
    width: int
    height: int
    tokens: list[OCRToken] = field(default_factory=list)

    def lines(self, y_tol: float = 6.0) -> list[list[OCRToken]]:
        """Reconstruct text rows by grouping tokens on a shared y-band.

        This is how layout is recovered from OCR boxes in practice, and it makes
        downstream line-based parsing robust to the token-stream representation.
        """
        rows: list[list[OCRToken]] = []
        for tok in sorted(self.tokens, key=lambda t: (t.bbox[1], t.bbox[0])):
            placed = False
            for row in rows:
                if abs(row[0].bbox[1] - tok.bbox[1]) <= y_tol:
                    row.append(tok)
                    placed = True
                    break
            if not placed:
                rows.append([tok])
        for row in rows:
            row.sort(key=lambda t: t.bbox[0])
        return rows

    @property
    def text(self) -> str:
        return "\n".join(" ".join(t.text for t in row) for row in self.lines())


@dataclass
class OCRResult:
    pages: list[OCRPage] = field(default_factory=list)
    engine: str = "unknown"

    @property
    def full_text(self) -> str:
        """Layout-aware text: newline per reconstructed row, form-feed per page."""
        return "\n".join(p.text for p in self.pages)


class OCREngine(ABC):
    """Returns per-page text tokens with bounding boxes."""

    name: str = "abstract"

    @abstractmethod
    def run(self, file_bytes: bytes, mime: str) -> OCRResult:  # pragma: no cover
        raise NotImplementedError


class LLMExtractor(ABC):
    """Turns OCR output into the canonical schema."""

    name: str = "abstract"

    @abstractmethod
    def extract(
        self,
        ocr: OCRResult,
        *,
        document_id: str,
        org_id: str,
    ) -> CanonicalDocument:  # pragma: no cover
        raise NotImplementedError
