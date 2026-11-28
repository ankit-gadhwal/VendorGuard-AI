"""PDF fixture generator (text + scanned image-only PDFs) and demo scenario seeding."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pymupdf as fitz  # PyMuPDF
from sqlmodel import Session, select

from app.config import get_settings
from app.models import AuditEvent, VendorDocument, VendorSubmission
from app.services.pipeline import process_submission_pipeline


def build_text_pdf(dest_path: Path, title: str, lines: list[str]) -> Path:
    """Create a clean vector-text PDF document using PyMuPDF."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 54
    page.insert_text((48, y), title, fontsize=15, fontname="helv", color=(0.08, 0.14, 0.28))
    y += 14
    page.draw_line((48, y), (547, y), color=(0.75, 0.78, 0.85), width=1)
    y += 26
    for line in lines:
        page.insert_text((48, y), line, fontsize=10.5, fontname="helv", color=(0.12, 0.12, 0.14))
        y += 18
        if y > 780:
            page = doc.new_page(width=595, height=842)
            y = 54
    doc.save(str(dest_path))
    doc.close()
    return dest_path


def build_scanned_image_pdf(dest_path: Path, title: str, lines: list[str]) -> Path:
    """
    Create an image-only scanned PDF (zero embedded text layer) so that
    PyMuPDF must rasterize it and RapidOCR must read the pixels.
    """
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    # Step 1: render crisp text onto a temporary page, rasterize to PNG, then embed only the image
    tmp_doc = fitz.open()
    tmp_page = tmp_doc.new_page(width=595, height=842)
    y = 60
    tmp_page.insert_text((48, y), title, fontsize=16, fontname="helv", color=(0.05, 0.05, 0.05))
    y += 32
    for line in lines:
        tmp_page.insert_text((48, y), line, fontsize=12, fontname="helv", color=(0.08, 0.08, 0.08))
        y += 24
    pix = tmp_page.get_pixmap(dpi=180, alpha=False)
    png_bytes = pix.tobytes("png")
    tmp_doc.close()

    img_doc = fitz.open()
    page = img_doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=png_bytes)
    img_doc.save(str(dest_path))
    img_doc.close()
    return dest_path


EDGE_CASE_CATALOG = [
    {
        "code": "EDGE_CASE_1_DBA_VARIANCE",
        "title": "Edge Case 1A: Corroborated DBA / Parent-Subsidiary Name Variance",
        "category": "Entity & Payment Integrity",
        "why_non_trivial": (
            "Naive exact matching rejects legitimate vendors operating under a trade name (DBA), "
            "while naive fuzzy matching risks payment fraud. Our engine cross-checks explicit "
            "d/b/a clauses and shared Tax IDs across documents to route corroborated DBAs to PENDING "
            "instead of false-positive rejection."
        ),
        "expected_outcome": "PENDING (DBA verification)",
    },
    {
        "code": "EDGE_CASE_1_BANK_DIVERSION",
        "title": "Edge Case 1B: Uncorroborated Third-Party Bank Diversion (BEC Fraud)",
        "category": "Fraud Prevention",
        "why_non_trivial": (
            "Form and bank letter name a completely unrelated beneficiary entity with no DBA or "
            "parent-subsidiary corroboration on tax/incorporation documents—a classic Business Email "
            "Compromise (BEC) payment diversion attack."
        ),
        "expected_outcome": "REJECTED (Critical Fraud Signal)",
    },
    {
        "code": "EDGE_CASE_2_SHARED_BANK_ACCOUNT",
        "title": "Edge Case 2: Cross-Vendor Shared Bank Account Collusion",
        "category": "Cross-Database Fraud Graph",
        "why_non_trivial": (
            "A submission can pass every single-document check on its own yet funnel payments into "
            "a bank account already registered to a different legal entity in the vendor database—a "
            "classic shell-vendor split-invoicing fraud pattern."
        ),
        "expected_outcome": "REJECTED (Collusion Detected)",
    },
    {
        "code": "EDGE_CASE_3_SPEND_TIER_COMPLIANCE",
        "title": "Edge Case 3: Dynamic Spend-Tier Escalation & Stale Compliance Docs",
        "category": "Risk-Tiered Policy",
        "why_non_trivial": (
            "Policy thresholds adapt to annual spend: >= $100k Tier-3 vendors require corporate email "
            "domains, >= 180 days operating history, and non-expired liability insurance certificates."
        ),
        "expected_outcome": "PENDING (EDD & Renewal Required)",
    },
    {
        "code": "EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
        "title": "Edge Case 4: Image-Only Scanned PDF + Subtle Cross-Field Country/IBAN/Tax Conflict",
        "category": "OCR & Deep Cross-Referencing",
        "why_non_trivial": (
            "Image-only scanned PDFs bypass naive text parsers, and subtle cross-field mismatches "
            "(e.g., UK vendor claiming German IBAN prefix or US EIN inside scanned tax certificate) "
            "look fine on the surface until mathematically cross-checked."
        ),
        "expected_outcome": "REJECTED (OCR + Cross-Field Conflict)",
    },
]


def get_scenario_definitions() -> list[dict]:
    """Return 6 rich, realistic demo vendor onboarding scenarios."""
    today = date.today()
    valid_expiry = (today + timedelta(days=240)).isoformat()
    expired_date = (today - timedelta(days=45)).isoformat()
    recent_incorp = (today - timedelta(days=60)).isoformat()

    return [
        # 1. Happy Path -> APPROVED
        {
            "scenario_tag": "happy_path_approved",
            "reference_code": "VND-2026-1001",
            "form": {
                "legal_name": "Northstar Analytics Inc.",
                "trade_name": "Northstar AI",
                "country": "US",
                "entity_type": "C-Corp",
                "registration_number": "DE-7749201",
                "incorporation_date": "2021-04-12",
                "registered_address": "548 Market St, Suite 400, San Francisco, CA 94104",
                "website": "https://northstaranalytics.io",
                "contact_name": "Elena Rostova",
                "contact_email": "ap@northstaranalytics.io",
                "contact_phone": "+1-415-555-0142",
                "tax_id": "84-3920145",
                "tax_id_type": "EIN",
                "tax_classification": "C-Corporation",
                "bank_account_holder": "Northstar Analytics Inc.",
                "bank_name": "JPMorgan Chase Bank, N.A.",
                "account_number": "4490128831",
                "routing_or_swift_or_ifsc": "021000021",
                "iban": "",
                "currency": "USD",
                "vendor_category": "Software/SaaS",
                "expected_annual_spend_usd": 48000.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "northstar_w9.pdf",
                    "text",
                    "IRS FORM W-9 — REQUEST FOR TAXPAYER IDENTIFICATION NUMBER",
                    [
                        "Legal Name: Northstar Analytics Inc.",
                        "Business Name / Trade Name: Northstar AI",
                        "Tax Classification: C-Corporation",
                        "EIN: 84-3920145",
                        "Address: 548 Market St, Suite 400, San Francisco, CA 94104",
                        "Country: US",
                        "Authorized Signature: /s/ Elena Rostova, CFO",
                        f"Issue Date: {(today - timedelta(days=20)).isoformat()}",
                    ],
                ),
                (
                    "bank_letter",
                    "northstar_bank_letter.pdf",
                    "text",
                    "JPMORGAN CHASE — BANK ACCOUNT VERIFICATION LETTER",
                    [
                        "Bank Name: JPMorgan Chase Bank, N.A.",
                        "Account Holder Name: Northstar Analytics Inc.",
                        "Account Number: ******8831",
                        "ABA Routing Number: 021000021",
                        "Currency: USD",
                        "Authorized Signature: /s/ Marcus Vance, VP Treasury",
                    ],
                ),
                (
                    "incorporation_cert",
                    "northstar_incorporation.pdf",
                    "text",
                    "STATE OF DELAWARE — CERTIFICATE OF INCORPORATION",
                    [
                        "Entity Name: Northstar Analytics Inc.",
                        "Jurisdiction: Delaware, US",
                        "Date of Incorporation: 2021-04-12",
                        "Status: Active / Good Standing",
                    ],
                ),
                (
                    "compliance_doc",
                    "northstar_coi.pdf",
                    "text",
                    "CERTIFICATE OF LIABILITY INSURANCE (ACORD 25)",
                    [
                        "Insured Legal Name: Northstar Analytics Inc.",
                        "Policy Type: Commercial General Liability & Cyber",
                        f"Effective Date: {(today - timedelta(days=125)).isoformat()}",
                        f"Expiration Date: {valid_expiry}",
                        "Authorized Signature: /s/ Aon Risk Services",
                    ],
                ),
            ],
        },
        # 2. Incomplete + Wrong Document Attached -> PENDING
        {
            "scenario_tag": "incomplete_wrong_doc",
            "reference_code": "VND-2026-1002",
            "form": {
                "legal_name": "Kestrel Logistics Pvt Ltd",
                "trade_name": "Kestrel Freight",
                "country": "IN",
                "entity_type": "Pvt Ltd",
                "registration_number": "U63090KA2020PTC139402",
                "incorporation_date": "2020-09-18",
                "registered_address": "42 MG Road, Bengaluru, Karnataka 560001",
                "website": "https://kestrellogistics.in",
                "contact_name": "Rohan Deshmukh",
                "contact_email": "finance@kestrellogistics.in",
                "contact_phone": "+91-80-4120-8890",
                "tax_id": "29AABCK4821M1Z5",
                "tax_id_type": "GSTIN",
                "tax_classification": "Private Limited",
                "bank_account_holder": "Kestrel Logistics Pvt Ltd",
                "bank_name": "HDFC Bank",
                "account_number": "50200049182731",
                "routing_or_swift_or_ifsc": "HDFC0000140",
                "iban": "",
                "currency": "INR",
                "vendor_category": "Logistics",
                "expected_annual_spend_usd": 36000.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "kestrel_gst.pdf",
                    "text",
                    "GOVERNMENT OF INDIA — GST REGISTRATION CERTIFICATE",
                    [
                        "Legal Name: Kestrel Logistics Pvt Ltd",
                        "Trade Name: Kestrel Freight",
                        "GSTIN: 29AABCK4821M1Z5",
                        "Address: 42 MG Road, Bengaluru, Karnataka 560001",
                        "Country: India",
                    ],
                ),
                (
                    # Intentionally uploaded Incorporation Cert into the bank_letter slot!
                    "bank_letter",
                    "kestrel_wrong_upload.pdf",
                    "text",
                    "MINISTRY OF CORPORATE AFFAIRS — CERTIFICATE OF INCORPORATION",
                    [
                        "Entity Name: Kestrel Logistics Pvt Ltd",
                        "Corporate Identity Number: U63090KA2020PTC139402",
                        "Date of Incorporation: 2020-09-18",
                        "Registrar of Companies: Bengaluru",
                    ],
                ),
                # Missing incorporation_cert and compliance_doc slots!
            ],
        },
        # 3. Edge Case 1A: Corroborated DBA Name Variance -> PENDING (not rejected!)
        {
            "scenario_tag": "edge_case_1_dba_variance",
            "reference_code": "VND-2026-1003",
            "form": {
                "legal_name": "Apex Cloud Solutions",
                "trade_name": "Apex Cloud Solutions",
                "country": "US",
                "entity_type": "LLC",
                "registration_number": "TX-9038122",
                "incorporation_date": "2019-06-03",
                "registered_address": "301 Congress Ave, Austin, TX 78701",
                "website": "https://apexcloudsolutions.com",
                "contact_name": "Maya Lin",
                "contact_email": "billing@apexcloudsolutions.com",
                "contact_phone": "+1-512-555-0193",
                "tax_id": "75-4829103",
                "tax_id_type": "EIN",
                "tax_classification": "LLC",
                "bank_account_holder": "Apex Holdings LLC",
                "bank_name": "Silicon Valley Commercial Bank",
                "account_number": "3301984722",
                "routing_or_swift_or_ifsc": "021000021",
                "iban": "",
                "currency": "USD",
                "vendor_category": "Software/SaaS",
                "expected_annual_spend_usd": 18000.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "apex_w9.pdf",
                    "text",
                    "IRS FORM W-9 — TAXPAYER IDENTIFICATION",
                    [
                        "Legal Name: Apex Holdings LLC",
                        "Business Name / DBA: Apex Cloud Solutions",
                        "Apex Holdings LLC d/b/a Apex Cloud Solutions",
                        "EIN: 75-4829103",
                        "Authorized Signature: /s/ Maya Lin",
                    ],
                ),
                (
                    "bank_letter",
                    "apex_bank_dba.pdf",
                    "text",
                    "BANK ACCOUNT VERIFICATION LETTER",
                    [
                        "Bank Name: Silicon Valley Commercial Bank",
                        "Account Holder Name: Apex Holdings LLC",
                        "Memo: Account operates for Apex Holdings LLC d/b/a Apex Cloud Solutions",
                        "Account Number: ******4722",
                        "ABA Routing Number: 021000021",
                        "Authorized Signature: /s/ Bank Operations",
                    ],
                ),
                (
                    "incorporation_cert",
                    "apex_formation.pdf",
                    "text",
                    "CERTIFICATE OF FORMATION — TEXAS SECRETARY OF STATE",
                    [
                        "Entity Name: Apex Holdings LLC",
                        "Date of Incorporation: 2019-06-03",
                        "Assumed Name Filing: Apex Cloud Solutions",
                    ],
                ),
            ],
        },
        # 4. Edge Case 1B: Uncorroborated Third-Party Bank Diversion -> REJECTED
        {
            "scenario_tag": "edge_case_1_bank_diversion",
            "reference_code": "VND-2026-1004",
            "form": {
                "legal_name": "Silverline Advisory Group Inc.",
                "trade_name": "",
                "country": "US",
                "entity_type": "Corp",
                "registration_number": "NY-5519204",
                "incorporation_date": "2018-02-14",
                "registered_address": "120 Broadway, New York, NY 10271",
                "website": "https://silverlineadvisory.com",
                "contact_name": "Jordan Mercer",
                "contact_email": "accounts@silverlineadvisory.com",
                "contact_phone": "+1-212-555-0177",
                "tax_id": "13-6649201",
                "tax_id_type": "EIN",
                "tax_classification": "Corporation",
                "bank_account_holder": "Vanguard Offshore Clearing Ltd",
                "bank_name": "Metropolitan Trust Bank",
                "account_number": "9910283746",
                "routing_or_swift_or_ifsc": "021000021",
                "iban": "",
                "currency": "USD",
                "vendor_category": "Consulting",
                "expected_annual_spend_usd": 22000.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "silverline_w9.pdf",
                    "text",
                    "IRS FORM W-9",
                    [
                        "Legal Name: Silverline Advisory Group Inc.",
                        "EIN: 13-6649201",
                        "Authorized Signature: /s/ Jordan Mercer",
                    ],
                ),
                (
                    "bank_letter",
                    "silverline_bank.pdf",
                    "text",
                    "BANK VERIFICATION LETTER",
                    [
                        "Bank Name: Metropolitan Trust Bank",
                        "Account Holder Name: Vanguard Offshore Clearing Ltd",
                        "Account Number: ******3746",
                        "ABA Routing Number: 021000021",
                    ],
                ),
                (
                    "incorporation_cert",
                    "silverline_inc.pdf",
                    "text",
                    "CERTIFICATE OF INCORPORATION — NEW YORK",
                    [
                        "Entity Name: Silverline Advisory Group Inc.",
                        "Date of Incorporation: 2018-02-14",
                    ],
                ),
            ],
        },
        # 5. Edge Case 2: Cross-Vendor Shared Bank Account Collusion -> REJECTED
        # (Shares exact routing + account number 021000021:4490128831 with Northstar Analytics Inc.!)
        {
            "scenario_tag": "edge_case_2_shared_bank",
            "reference_code": "VND-2026-1005",
            "form": {
                "legal_name": "BluePeak Digital Media LLC",
                "trade_name": "BluePeak",
                "country": "US",
                "entity_type": "LLC",
                "registration_number": "WY-8820194",
                "incorporation_date": "2022-11-05",
                "registered_address": "1712 Pioneer Ave, Cheyenne, WY 82001",
                "website": "https://bluepeakmedia.co",
                "contact_name": "Devon Hart",
                "contact_email": "invoices@bluepeakmedia.co",
                "contact_phone": "+1-307-555-0118",
                "tax_id": "88-9102934",
                "tax_id_type": "EIN",
                "tax_classification": "LLC",
                "bank_account_holder": "BluePeak Digital Media LLC",
                "bank_name": "JPMorgan Chase Bank, N.A.",
                "account_number": "4490128831",
                "routing_or_swift_or_ifsc": "021000021",
                "iban": "",
                "currency": "USD",
                "vendor_category": "Marketing",
                "expected_annual_spend_usd": 19500.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "bluepeak_w9.pdf",
                    "text",
                    "IRS FORM W-9",
                    [
                        "Legal Name: BluePeak Digital Media LLC",
                        "EIN: 88-9102934",
                        "Authorized Signature: /s/ Devon Hart",
                    ],
                ),
                (
                    "bank_letter",
                    "bluepeak_bank.pdf",
                    "text",
                    "BANK VERIFICATION LETTER",
                    [
                        "Bank Name: JPMorgan Chase Bank, N.A.",
                        "Account Holder Name: BluePeak Digital Media LLC",
                        "Account Number: ******8831",
                        "ABA Routing Number: 021000021",
                    ],
                ),
                (
                    "incorporation_cert",
                    "bluepeak_inc.pdf",
                    "text",
                    "CERTIFICATE OF ORGANIZATION — WYOMING",
                    [
                        "Entity Name: BluePeak Digital Media LLC",
                        "Date of Incorporation: 2022-11-05",
                    ],
                ),
            ],
        },
        # 6. Edge Case 3: High-Spend Tier-3 Escalation + Expired COI -> PENDING
        {
            "scenario_tag": "edge_case_3_tier3_expired",
            "reference_code": "VND-2026-1006",
            "form": {
                "legal_name": "Titan Infrastructure Builders LLC",
                "trade_name": "Titan Infra",
                "country": "US",
                "entity_type": "LLC",
                "registration_number": "NV-20261019",
                "incorporation_date": recent_incorp,
                "registered_address": "400 S 4th St, Las Vegas, NV 89101",
                "website": "https://titaninfra.build",
                "contact_name": "Carlos Mendez",
                "contact_email": "titan.bids2026@gmail.com",
                "contact_phone": "+1-702-555-0166",
                "tax_id": "91-3348291",
                "tax_id_type": "EIN",
                "tax_classification": "LLC",
                "bank_account_holder": "Titan Infrastructure Builders LLC",
                "bank_name": "Wells Fargo Bank",
                "account_number": "7741029384",
                "routing_or_swift_or_ifsc": "021000021",
                "iban": "",
                "currency": "USD",
                "vendor_category": "Construction",
                "expected_annual_spend_usd": 175000.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "titan_w9.pdf",
                    "text",
                    "IRS FORM W-9",
                    [
                        "Legal Name: Titan Infrastructure Builders LLC",
                        "EIN: 91-3348291",
                        "Authorized Signature: /s/ Carlos Mendez",
                    ],
                ),
                (
                    "bank_letter",
                    "titan_bank.pdf",
                    "text",
                    "WELLS FARGO — BANK VERIFICATION LETTER",
                    [
                        "Bank Name: Wells Fargo Bank",
                        "Account Holder Name: Titan Infrastructure Builders LLC",
                        "Account Number: ******9384",
                        "ABA Routing Number: 021000021",
                    ],
                ),
                (
                    "incorporation_cert",
                    "titan_inc.pdf",
                    "text",
                    "CERTIFICATE OF ORGANIZATION — NEVADA",
                    [
                        "Entity Name: Titan Infrastructure Builders LLC",
                        f"Date of Incorporation: {recent_incorp}",
                    ],
                ),
                (
                    "compliance_doc",
                    "titan_expired_coi.pdf",
                    "text",
                    "CERTIFICATE OF LIABILITY INSURANCE",
                    [
                        "Insured Legal Name: Titan Infrastructure Builders LLC",
                        f"Effective Date: {(today - timedelta(days=410)).isoformat()}",
                        f"Expiration Date: {expired_date}",
                    ],
                ),
            ],
        },
        # 7. Edge Case 4: Scanned Image-Only PDF + Cross-Field Country/IBAN/Tax Mismatch -> REJECTED
        {
            "scenario_tag": "edge_case_4_scanned_ocr_conflict",
            "reference_code": "VND-2026-1007",
            "form": {
                "legal_name": "Thames Bridge Hardware Ltd",
                "trade_name": "Thames Bridge",
                "country": "GB",
                "entity_type": "Ltd",
                "registration_number": "UK-11928374",
                "incorporation_date": "2020-01-22",
                "registered_address": "18 Bishopsgate, London EC2N 4BQ, UK",
                "website": "https://thamesbridge.co.uk",
                "contact_name": "Oliver Grant",
                "contact_email": "finance@thamesbridge.co.uk",
                "contact_phone": "+44-20-7946-0921",
                "tax_id": "GB918273645",
                "tax_id_type": "VAT",
                "tax_classification": "Private Limited",
                "bank_account_holder": "Thames Bridge Hardware Ltd",
                "bank_name": "Barclays Commercial",
                "account_number": "0532013000",
                "routing_or_swift_or_ifsc": "DEUTDEFF",
                "iban": "DE89370400440532013000",
                "currency": "GBP",
                "vendor_category": "Hardware",
                "expected_annual_spend_usd": 32000.0,
                "is_related_party_or_pep": False,
            },
            "docs": [
                (
                    "tax_certificate",
                    "thames_scanned_tax.pdf",
                    "scanned",
                    "TAX REGISTRATION CERTIFICATE (SCANNED)",
                    [
                        "Legal Name: Thames Bridge Hardware Ltd",
                        "Taxpayer Identification Number",
                        "EIN: 47-8829104",
                        "Country: United States",
                    ],
                ),
                (
                    "bank_letter",
                    "thames_scanned_bank.pdf",
                    "scanned",
                    "BANK ACCOUNT VERIFICATION LETTER",
                    [
                        "Bank Name: Deutsche Handelsbank",
                        "Account Holder Name: Thames Bridge Hardware Ltd",
                        "IBAN: DE89370400440532013000",
                        "Account Number: 0532013000",
                        "SWIFT: DEUTDEFF",
                    ],
                ),
                (
                    "incorporation_cert",
                    "thames_inc.pdf",
                    "text",
                    "COMPANIES HOUSE UK — CERTIFICATE OF INCORPORATION",
                    [
                        "Company Name: Thames Bridge Hardware Ltd",
                        "Date of Incorporation: 2020-01-22",
                    ],
                ),
                (
                    "compliance_doc",
                    "thames_coi.pdf",
                    "text",
                    "CERTIFICATE OF INSURANCE",
                    [
                        "Insured: Thames Bridge Hardware Ltd",
                        f"Expiration Date: {valid_expiry}",
                    ],
                ),
            ],
        },
    ]


async def seed_demo_scenarios(session: Session, reset: bool = False) -> int:
    """Seed realistic demo submissions & PDFs (including scanned OCR PDFs)."""
    if reset:
        existing_all = session.exec(select(VendorSubmission)).all()
        for sub in existing_all:
            session.delete(sub)
        session.commit()
    else:
        existing = session.exec(select(VendorSubmission)).first()
        if existing is not None:
            return 0

    settings = get_settings()
    count = 0

    # Ensure deterministic seed order (so Northstar Analytics Inc. is processed before BluePeak!)
    for scenario in get_scenario_definitions():
        sub_id = str(uuid4())
        form = scenario["form"]
        submission = VendorSubmission(
            id=sub_id,
            reference_code=scenario["reference_code"],
            scenario_tag=scenario["scenario_tag"],
            **form,
        )
        session.add(submission)
        session.add(
            AuditEvent(
                submission_id=sub_id,
                actor="vendor_portal",
                event_type="SUBMISSION_CREATED",
                details=f"Vendor submission created for {submission.legal_name} ({submission.country}).",
            )
        )

        sub_dir = settings.upload_path / sub_id
        for slot_type, filename, mode, title, lines in scenario["docs"]:
            dest = sub_dir / filename
            if mode == "scanned":
                build_scanned_image_pdf(dest, title, lines)
            else:
                build_text_pdf(dest, title, lines)

            session.add(
                VendorDocument(
                    submission_id=sub_id,
                    slot_type=slot_type,
                    filename=filename,
                    file_path=str(dest),
                )
            )
        session.commit()

        await process_submission_pipeline(sub_id, session=session)
        count += 1

    return count


def seed_demo_scenarios_sync(session: Session, reset: bool = False) -> int:
    return asyncio.run(seed_demo_scenarios(session, reset=reset))
