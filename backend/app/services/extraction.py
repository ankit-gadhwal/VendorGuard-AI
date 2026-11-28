"""PDF text & OCR extraction service using PyMuPDF (fitz) and RapidOCR."""

from __future__ import annotations

import hashlib
import io
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from PIL import Image

logger = logging.getLogger(__name__)


@dataclass
class PdfExtractionResult:
    """Normalized result from extracting text from an uploaded PDF."""

    sha256_hash: str
    file_size_bytes: int
    page_count: int
    extraction_method: str  # pymupdf_text | pymupdf_ocr | hybrid | failed
    ocr_confidence: float
    raw_text: str
    error: str | None = None


@lru_cache(maxsize=1)
def _get_ocr_engine():
    """Lazily initialize RapidOCR ONNX engine once per process."""
    try:
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning("RapidOCR unavailable: %s", exc)
        return None


def compute_sha256(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()


def _run_ocr_on_png_bytes(png_bytes: bytes) -> tuple[str, float]:
    """Run RapidOCR on a rendered page PNG and return (text, mean_confidence)."""
    ocr = _get_ocr_engine()
    if ocr is None:
        return "", 0.0

    try:
        with Image.open(io.BytesIO(png_bytes)) as img:
            rgb = img.convert("RGB")
            import numpy as np

            arr = np.array(rgb)
        result, _ = ocr(arr)
        if not result:
            return "", 0.0
        lines: list[str] = []
        scores: list[float] = []
        for item in result:
            if len(item) >= 3:
                text = str(item[1]).strip()
                conf = float(item[2])
                if text:
                    lines.append(text)
                    scores.append(conf)
        mean_conf = sum(scores) / len(scores) if scores else 0.0
        return "\n".join(lines), round(mean_conf, 4)
    except Exception as exc:
        logger.warning("OCR failed on page image: %s", exc)
        return "", 0.0


def extract_pdf_content(file_path: str | Path) -> PdfExtractionResult:
    """
    Extract text from a PDF using PyMuPDF.

    If a page contains fewer than 40 embedded characters (e.g. a scanned image-only
    PDF), automatically rasterizes the page at 220 DPI and applies OCR.
    """
    path = Path(file_path)
    file_bytes = path.read_bytes()
    sha256_hash = compute_sha256(file_bytes)
    file_size = len(file_bytes)

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        return PdfExtractionResult(
            sha256_hash=sha256_hash,
            file_size_bytes=file_size,
            page_count=0,
            extraction_method="failed",
            ocr_confidence=0.0,
            raw_text="",
            error=f"Unreadable or corrupt PDF: {exc}",
        )

    try:
        if doc.needs_pass:
            return PdfExtractionResult(
                sha256_hash=sha256_hash,
                file_size_bytes=file_size,
                page_count=len(doc),
                extraction_method="failed",
                ocr_confidence=0.0,
                raw_text="",
                error="PDF is password-protected / encrypted and cannot be verified automatically.",
            )

        page_texts: list[str] = []
        used_text = False
        used_ocr = False
        ocr_confidences: list[float] = []

        for page_index, page in enumerate(doc):
            embedded = (page.get_text("text") or "").strip()
            if len(embedded) >= 40:
                used_text = True
                page_texts.append(f"--- Page {page_index + 1} ---\n{embedded}")
            else:
                # Rasterize scanned page for OCR
                pix = page.get_pixmap(dpi=220, alpha=False)
                ocr_text, conf = _run_ocr_on_png_bytes(pix.tobytes("png"))
                if ocr_text.strip():
                    used_ocr = True
                    ocr_confidences.append(conf)
                    combined = f"{embedded}\n{ocr_text}".strip() if embedded else ocr_text
                    page_texts.append(f"--- Page {page_index + 1} (OCR) ---\n{combined}")
                elif embedded:
                    used_text = True
                    page_texts.append(f"--- Page {page_index + 1} ---\n{embedded}")

        if used_text and used_ocr:
            method = "hybrid"
        elif used_ocr:
            method = "pymupdf_ocr"
        elif used_text:
            method = "pymupdf_text"
        else:
            method = "failed"

        avg_conf = (
            round(sum(ocr_confidences) / len(ocr_confidences), 4)
            if ocr_confidences
            else (1.0 if used_text else 0.0)
        )

        return PdfExtractionResult(
            sha256_hash=sha256_hash,
            file_size_bytes=file_size,
            page_count=len(doc),
            extraction_method=method,
            ocr_confidence=avg_conf,
            raw_text="\n\n".join(page_texts).strip(),
            error=None if page_texts else "No extractable text or legible OCR text found in PDF.",
        )
    finally:
        doc.close()
