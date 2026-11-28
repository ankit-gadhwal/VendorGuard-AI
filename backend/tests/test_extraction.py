"""Tests for PyMuPDF text extraction, RapidOCR scanned-PDF extraction, and structured parsing."""

from pathlib import Path

from app.services.demo_fixtures import build_scanned_image_pdf, build_text_pdf
from app.services.extraction import extract_pdf_content
from app.services.llm_extractor import deterministic_extract_fields


def test_text_pdf_extraction(tmp_path: Path):
    pdf_path = build_text_pdf(
        tmp_path / "w9.pdf",
        "IRS FORM W-9",
        [
            "Legal Name: Northstar Analytics Inc.",
            "EIN: 84-3920145",
            "Country: US",
            "Authorized Signature: /s/ Elena Rostova",
        ],
    )
    res = extract_pdf_content(pdf_path)
    assert res.extraction_method == "pymupdf_text"
    assert res.page_count == 1
    assert "Northstar Analytics Inc." in res.raw_text

    parsed = deterministic_extract_fields(res.raw_text, slot_hint="tax_certificate")
    assert parsed["detected_doc_type"] == "tax_certificate"
    assert parsed["legal_name"] == "Northstar Analytics Inc."
    assert parsed["tax_id"] == "84-3920145"
    assert parsed["is_signed"] is True


def test_scanned_image_pdf_ocr_extraction(tmp_path: Path):
    pdf_path = build_scanned_image_pdf(
        tmp_path / "scanned_bank.pdf",
        "BANK ACCOUNT VERIFICATION LETTER",
        [
            "Bank Name: Deutsche Handelsbank",
            "Account Holder Name: Thames Bridge Hardware Ltd",
            "IBAN: DE89370400440532013000",
            "SWIFT: DEUTDEFF",
        ],
    )
    res = extract_pdf_content(pdf_path)
    assert res.extraction_method == "pymupdf_ocr"
    assert res.ocr_confidence > 0.70
    assert "DE89370400440532013000" in res.raw_text.replace(" ", "")

    parsed = deterministic_extract_fields(res.raw_text, slot_hint="bank_letter")
    assert parsed["detected_doc_type"] == "bank_letter"
    assert "DE89370400440532013000" in parsed["iban"]


def test_corrupt_pdf_graceful_failure(tmp_path: Path):
    bad = tmp_path / "corrupt.pdf"
    bad.write_bytes(b"not a real pdf document")
    res = extract_pdf_content(bad)
    assert res.extraction_method == "failed"
    assert res.error is not None
