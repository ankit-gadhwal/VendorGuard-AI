"""Python rule engine for completeness, format checksums, cross-field consistency, and edge cases."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from sqlmodel import Session, select

from app.models import CheckSeverity, VendorDocument, VendorSubmission

LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "llc",
    "l.l.c",
    "ltd",
    "limited",
    "pvt",
    "private",
    "corp",
    "corporation",
    "co",
    "company",
    "gmbh",
    "ag",
    "llp",
    "plc",
    "sa",
    "bv",
    "pte",
}

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
    "mail.com",
    "yandex.com",
}

PLACEHOLDER_VALUES = {"n/a", "na", "none", "tbd", "test", "unknown", "pending", "xxx", "12345", "00000"}

IBAN_LENGTHS: dict[str, int] = {
    "AE": 23,
    "AT": 20,
    "BE": 16,
    "CH": 21,
    "DE": 22,
    "ES": 24,
    "FR": 27,
    "GB": 22,
    "IE": 22,
    "IT": 27,
    "LU": 20,
    "NL": 18,
    "PL": 28,
    "PT": 25,
    "SE": 24,
}

INVALID_EIN_PREFIXES = {
    "00",
    "07",
    "08",
    "09",
    "17",
    "18",
    "19",
    "28",
    "29",
    "49",
    "69",
    "70",
    "78",
    "79",
    "89",
    "96",
    "97",
}

INDIA_STATE_CODES: dict[str, tuple[str, ...]] = {
    "07": ("delhi", "new delhi", "dl"),
    "27": ("maharashtra", "mumbai", "pune", "nagpur", "mh"),
    "29": ("karnataka", "bengaluru", "bangalore", "ka"),
    "33": ("tamil nadu", "chennai", "tn"),
    "36": ("telangana", "hyderabad", "ts"),
    "06": ("haryana", "gurugram", "gurgaon", "hr"),
    "09": ("uttar pradesh", "noida", "lucknow", "up"),
    "24": ("gujarat", "ahmedabad", "surat", "gj"),
}


@dataclass
class CheckResult:
    rule_id: str
    category: str
    severity: str
    field: str
    expected: str
    actual: str
    message: str
    evidence: str = ""
    edge_case_code: str | None = None


def normalize_entity_name(name: str) -> str:
    """Normalize company / account holder name by stripping punctuation and legal suffixes."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    tokens = [t for t in cleaned.split() if t and t not in LEGAL_SUFFIXES]
    return " ".join(tokens)


def entity_similarity(name_a: str, name_b: str) -> float:
    """Compute blended token-overlap + sequence similarity between two normalized names."""
    na = normalize_entity_name(name_a)
    nb = normalize_entity_name(name_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq_ratio = SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(na.split()), set(nb.split())
    jaccard = len(ta & tb) / max(1, len(ta | tb))
    return round(0.6 * seq_ratio + 0.4 * jaccard, 4)


def validate_iban(iban: str) -> tuple[bool, str]:
    """Validate IBAN structure, country length, and ISO 13616 MOD-97-10 checksum."""
    clean = re.sub(r"\s+", "", (iban or "").upper())
    if not re.match(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$", clean):
        return False, "IBAN must start with 2-letter country code, 2 check digits, and BBAN."
    country = clean[:2]
    expected_len = IBAN_LENGTHS.get(country)
    if expected_len and len(clean) != expected_len:
        return False, f"IBAN for {country} must be {expected_len} characters (got {len(clean)})."
    rearranged = clean[4:] + clean[:4]
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
    if int(numeric) % 97 != 1:
        return False, "IBAN failed ISO 13616 MOD-97 checksum validation."
    return True, "Valid IBAN checksum"


def validate_aba_routing(routing: str) -> tuple[bool, str]:
    """Validate 9-digit US ABA routing transit number using weighted mod-10 checksum."""
    clean = re.sub(r"[\s\-]", "", routing or "")
    if not re.match(r"^\d{9}$", clean):
        return False, "US ABA routing number must be exactly 9 digits."
    digits = [int(c) for c in clean]
    checksum = (
        3 * (digits[0] + digits[3] + digits[6])
        + 7 * (digits[1] + digits[4] + digits[7])
        + (digits[2] + digits[5] + digits[8])
    )
    if checksum % 10 != 0:
        return False, "US ABA routing number failed mod-10 bank checksum."
    return True, "Valid US ABA routing checksum"


def validate_tax_id_format(country: str, tax_id: str, tax_id_type: str = "") -> tuple[bool, str]:
    """Validate tax ID syntax against the claimed country's registration standard."""
    c = (country or "").strip().upper()
    tid = re.sub(r"\s+", "", (tax_id or "").upper())
    if not tid:
        return False, "Tax ID is missing."

    if c == "US":
        if not re.match(r"^\d{2}-\d{7}$", tid):
            return False, "US EIN must match XX-XXXXXXX format."
        if tid[:2] in INVALID_EIN_PREFIXES:
            return False, f"US EIN prefix '{tid[:2]}' is not an assigned IRS campus prefix."
        return True, "Valid US EIN format"

    if c == "IN":
        if re.match(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", tid):
            state_code = int(tid[:2])
            if not (1 <= state_code <= 38):
                return False, f"Indian GSTIN state code '{tid[:2]}' is outside 01–38."
            return True, "Valid India GSTIN format"
        if re.match(r"^[A-Z]{5}\d{4}[A-Z]$", tid):
            return True, "Valid India PAN format"
        return False, "India Tax ID must be a 15-char GSTIN or 10-char PAN."

    if c == "GB":
        if re.match(r"^GB(\d{9}|\d{12}|GD\d{3}|HA\d{3})$", tid) or re.match(r"^\d{10}$", tid):
            return True, "Valid UK VAT / UTR format"
        return False, "UK Tax ID must be GB999999999 VAT or 10-digit UTR."

    if c == "DE":
        if re.match(r"^DE\d{9}$", tid):
            return True, "Valid German VAT (USt-IdNr) format"
        return False, "German VAT ID must match DE + 9 digits (e.g., DE123456789)."

    if c == "CA":
        if re.match(r"^\d{9}(RC|RT|RP)\d{4}$", tid):
            return True, "Valid Canadian Business Number format"
        return False, "Canadian BN must match 9 digits + RC/RT/RP + 4 digits."

    if c == "SG":
        if re.match(r"^(\d{8,9}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z])$", tid):
            return True, "Valid Singapore UEN format"
        return False, "Singapore UEN format is invalid."

    if c == "AE":
        if re.match(r"^\d{15}$", tid):
            return True, "Valid UAE TRN (15 digits) format"
        return False, "UAE TRN must be 15 digits."

    if len(tid) < 5:
        return False, f"Tax ID '{tid}' is too short for country '{c}'."
    return True, f"Accepted generic tax ID format for {c} ({tax_id_type or 'Tax ID'})"


def _detect_tax_id_origin(tax_id: str) -> str | None:
    tid = re.sub(r"\s+", "", (tax_id or "").upper())
    if re.match(r"^\d{2}-\d{7}$", tid):
        return "US"
    if re.match(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", tid) or re.match(
        r"^[A-Z]{5}\d{4}[A-Z]$", tid
    ):
        return "IN"
    if re.match(r"^GB(\d{9}|\d{12})$", tid):
        return "GB"
    if re.match(r"^DE\d{9}$", tid):
        return "DE"
    if re.match(r"^\d{9}(RC|RT|RP)\d{4}$", tid):
        return "CA"
    return None


def _parse_iso_date(val: str) -> date | None:
    raw = (val or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return None


def _is_placeholder(val: str) -> bool:
    return (val or "").strip().lower() in PLACEHOLDER_VALUES


def _last4(val: str) -> str:
    digits = re.sub(r"[^0-9]", "", val or "")
    return digits[-4:] if len(digits) >= 4 else digits


def run_validation_engine(
    submission: VendorSubmission,
    documents: list[VendorDocument],
    session: Session,
    reference_today: date | None = None,
) -> list[CheckResult]:
    """
    Execute completeness, format/checksum, cross-document consistency,
    and the 4 non-trivial edge-case checks on a vendor submission.
    """
    today = reference_today or datetime.now(timezone.utc).date()
    checks: list[CheckResult] = []
    country = (submission.country or "").strip().upper()
    spend = float(submission.expected_annual_spend_usd or 0.0)

    # ------------------------------------------------------------------
    # 1. COMPLETENESS CHECKS
    # ------------------------------------------------------------------
    required_fields = [
        ("legal_name", submission.legal_name, "Company Legal Name"),
        ("country", country, "Country"),
        ("contact_email", submission.contact_email, "Contact Email"),
        ("tax_id", submission.tax_id, "Tax ID"),
        ("bank_account_holder", submission.bank_account_holder, "Bank Account Holder"),
        ("bank_name", submission.bank_name, "Bank Name"),
        ("account_number", submission.account_number, "Bank Account Number"),
        ("registered_address", submission.registered_address, "Registered Address"),
    ]
    missing_fields = [
        label
        for _, val, label in required_fields
        if not (val or "").strip() or _is_placeholder(val)
    ]
    if missing_fields:
        checks.append(
            CheckResult(
                rule_id="COMP_REQUIRED_FIELDS",
                category="completeness",
                severity=CheckSeverity.ACTION_REQUIRED.value,
                field="submission_form",
                expected="All mandatory company, tax, and banking fields populated",
                actual=f"Missing/placeholder: {', '.join(missing_fields)}",
                message=f"Required submission fields are missing or placeholder values: {', '.join(missing_fields)}.",
            )
        )
    else:
        checks.append(
            CheckResult(
                rule_id="COMP_REQUIRED_FIELDS",
                category="completeness",
                severity=CheckSeverity.PASS.value,
                field="submission_form",
                expected="Mandatory form fields present",
                actual="All mandatory fields present",
                message="All required company, tax, and banking fields are populated.",
            )
        )

    # Document slot presence + wrong document detection
    docs_by_slot: dict[str, list[VendorDocument]] = {}
    for d in documents:
        docs_by_slot.setdefault(d.slot_type, []).append(d)

    required_slots = ["tax_certificate", "bank_letter", "incorporation_cert"]
    if spend >= 25000.0 or submission.is_related_party_or_pep:
        required_slots.append("compliance_doc")

    missing_slots = [s for s in required_slots if s not in docs_by_slot]
    if missing_slots:
        checks.append(
            CheckResult(
                rule_id="COMP_REQUIRED_DOCS",
                category="completeness",
                severity=CheckSeverity.ACTION_REQUIRED.value,
                field="documents",
                expected=f"Required documents: {', '.join(required_slots)}",
                actual=f"Missing: {', '.join(missing_slots)}",
                message=f"Missing required supporting PDF document(s): {', '.join(missing_slots)}.",
            )
        )
    else:
        checks.append(
            CheckResult(
                rule_id="COMP_REQUIRED_DOCS",
                category="completeness",
                severity=CheckSeverity.PASS.value,
                field="documents",
                expected=f"Required slots: {', '.join(required_slots)}",
                actual=f"Uploaded: {', '.join(sorted(docs_by_slot.keys()))}",
                message="All required supporting PDF slots for this spend tier were uploaded.",
            )
        )

    # Check unreadable/encrypted PDFs and wrong-document-in-slot
    for d in documents:
        if d.extraction_method == "failed" or not d.raw_text.strip():
            checks.append(
                CheckResult(
                    rule_id="DOC_READABILITY",
                    category="completeness",
                    severity=CheckSeverity.ACTION_REQUIRED.value,
                    field=d.slot_type,
                    expected="Legible, unencrypted PDF with extractable text or clear scan",
                    actual=f"{d.filename} (extraction failed / 0 text)",
                    message=f"Uploaded file '{d.filename}' in '{d.slot_type}' could not be read or contained no legible text.",
                )
            )
            continue

        if d.slot_type != "other" and d.detected_doc_type not in (d.slot_type, "unknown"):
            # Wrong document uploaded into slot
            severity = (
                CheckSeverity.ACTION_REQUIRED.value
                if d.detected_doc_type in ("tax_certificate", "bank_letter", "incorporation_cert", "compliance_doc")
                else CheckSeverity.CRITICAL_REJECT.value
            )
            checks.append(
                CheckResult(
                    rule_id="DOC_SLOT_MISMATCH",
                    category="completeness",
                    severity=severity,
                    field=d.slot_type,
                    expected=d.slot_type,
                    actual=d.detected_doc_type,
                    message=(
                        f"File '{d.filename}' uploaded as '{d.slot_type}' appears to be "
                        f"'{d.detected_doc_type}' instead."
                    ),
                    evidence=d.raw_text[:240],
                )
            )

    # ------------------------------------------------------------------
    # 2. FORMAT & MATHEMATICAL CHECKSUM VALIDATION
    # ------------------------------------------------------------------
    tax_ok, tax_msg = validate_tax_id_format(country, submission.tax_id, submission.tax_id_type)
    checks.append(
        CheckResult(
            rule_id="FMT_TAX_ID",
            category="format",
            severity=CheckSeverity.PASS.value if tax_ok else CheckSeverity.ACTION_REQUIRED.value,
            field="tax_id",
            expected=f"Valid {country} Tax ID format",
            actual=f"{submission.tax_id} ({submission.tax_id_type or 'unspecified'})",
            message=tax_msg,
        )
    )

    # Banking format checks (ABA / IFSC / IBAN MOD-97)
    if submission.iban:
        iban_ok, iban_msg = validate_iban(submission.iban)
        checks.append(
            CheckResult(
                rule_id="FMT_IBAN_MOD97",
                category="format",
                severity=CheckSeverity.PASS.value if iban_ok else CheckSeverity.CRITICAL_REJECT.value,
                field="iban",
                expected="Valid ISO 13616 IBAN MOD-97 checksum",
                actual=submission.iban,
                message=iban_msg,
                edge_case_code=None if iban_ok else "EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
            )
        )
        iban_country = re.sub(r"\s+", "", submission.iban.upper())[:2]
        if country and iban_country != country and country in IBAN_LENGTHS:
            checks.append(
                CheckResult(
                    rule_id="XREF_IBAN_COUNTRY",
                    category="consistency",
                    severity=CheckSeverity.CRITICAL_REJECT.value,
                    field="iban",
                    expected=f"IBAN prefix matching declared country '{country}'",
                    actual=f"IBAN prefix '{iban_country}'",
                    message=(
                        f"Declared vendor country is '{country}', but submitted IBAN belongs to "
                        f"'{iban_country}' ({submission.iban[:8]}...)."
                    ),
                    edge_case_code="EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
                )
            )

    routing = (submission.routing_or_swift_or_ifsc or "").strip().upper()
    if country == "US" and routing:
        aba_ok, aba_msg = validate_aba_routing(routing)
        checks.append(
            CheckResult(
                rule_id="FMT_US_ABA_ROUTING",
                category="format",
                severity=CheckSeverity.PASS.value if aba_ok else CheckSeverity.ACTION_REQUIRED.value,
                field="routing_or_swift_or_ifsc",
                expected="Valid 9-digit US ABA routing checksum",
                actual=routing,
                message=aba_msg,
            )
        )
    elif country == "IN" and routing:
        ifsc_ok = bool(re.match(r"^[A-Z]{4}0[A-Z0-9]{6}$", routing))
        checks.append(
            CheckResult(
                rule_id="FMT_IN_IFSC",
                category="format",
                severity=CheckSeverity.PASS.value if ifsc_ok else CheckSeverity.ACTION_REQUIRED.value,
                field="routing_or_swift_or_ifsc",
                expected="Valid 11-character Indian IFSC (AAAA0BBBBBB)",
                actual=routing,
                message="Valid IFSC code format." if ifsc_ok else "Invalid Indian IFSC code format.",
            )
        )

    # Email / website domain consistency check
    email_domain = submission.contact_email.split("@")[-1].lower().strip() if "@" in submission.contact_email else ""
    is_free_email = email_domain in FREE_EMAIL_DOMAINS
    website_host = (
        re.sub(r"^https?://(www\.)?", "", (submission.website or "").lower()).split("/")[0].strip()
    )
    if website_host and email_domain and not is_free_email and website_host not in email_domain and email_domain not in website_host:
        checks.append(
            CheckResult(
                rule_id="XREF_EMAIL_WEBSITE_DOMAIN",
                category="consistency",
                severity=CheckSeverity.WARNING.value,
                field="contact_email",
                expected=f"Email domain matching corporate website '{website_host}'",
                actual=email_domain,
                message=(
                    f"Contact email domain '{email_domain}' does not match company website "
                    f"'{website_host}'. Verify contact authority."
                ),
            )
        )

    # ------------------------------------------------------------------
    # 3. CROSS-REFERENCE CONSISTENCY + EDGE CASE 1 (DBA vs BANK DIVERSION)
    # ------------------------------------------------------------------
    all_extracted_text = "\n".join(d.raw_text for d in documents)
    tax_docs = [d for d in documents if d.slot_type == "tax_certificate" or d.detected_doc_type == "tax_certificate"]
    bank_docs = [d for d in documents if d.slot_type == "bank_letter" or d.detected_doc_type == "bank_letter"]
    inc_docs = [d for d in documents if d.slot_type == "incorporation_cert" or d.detected_doc_type == "incorporation_cert"]
    comp_docs = [d for d in documents if d.slot_type == "compliance_doc" or d.detected_doc_type == "compliance_doc"]

    # Helper to find extracted values from relevant doc
    def _first_doc_field(docs: list[VendorDocument], key: str) -> str:
        for d in docs:
            val = str((d.extracted_fields or {}).get(key) or "").strip()
            if val:
                return val
        return ""

    tax_doc_tax_id = _first_doc_field(tax_docs, "tax_id")
    if tax_doc_tax_id and submission.tax_id:
        norm_sub_tid = re.sub(r"[^A-Z0-9]", "", submission.tax_id.upper())
        norm_doc_tid = re.sub(r"[^A-Z0-9]", "", tax_doc_tax_id.upper())
        if norm_sub_tid != norm_doc_tid:
            doc_origin = _detect_tax_id_origin(tax_doc_tax_id)
            if doc_origin and doc_origin != country:
                checks.append(
                    CheckResult(
                        rule_id="XREF_TAX_COUNTRY_CONFLICT",
                        category="consistency",
                        severity=CheckSeverity.CRITICAL_REJECT.value,
                        field="tax_id",
                        expected=f"{country} Tax ID ({submission.tax_id})",
                        actual=f"{tax_doc_tax_id} (origin: {doc_origin})",
                        message=(
                            f"Tax certificate contains a '{doc_origin}' Tax ID ({tax_doc_tax_id}) "
                            f"which contradicts declared country '{country}' and form Tax ID '{submission.tax_id}'."
                        ),
                        edge_case_code="EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
                    )
                )
            else:
                checks.append(
                    CheckResult(
                        rule_id="XREF_TAX_ID_MATCH",
                        category="consistency",
                        severity=CheckSeverity.ACTION_REQUIRED.value,
                        field="tax_id",
                        expected=submission.tax_id,
                        actual=tax_doc_tax_id,
                        message=f"Form Tax ID '{submission.tax_id}' does not match Tax Certificate ID '{tax_doc_tax_id}'.",
                    )
                )
        else:
            checks.append(
                CheckResult(
                    rule_id="XREF_TAX_ID_MATCH",
                    category="consistency",
                    severity=CheckSeverity.PASS.value,
                    field="tax_id",
                    expected=submission.tax_id,
                    actual=tax_doc_tax_id,
                    message="Tax ID matches between submission form and tax certificate.",
                )
            )

    # Bank account number / routing / IBAN match with Bank Letter
    bank_doc_last4 = _first_doc_field(bank_docs, "account_last4")
    sub_last4 = _last4(submission.account_number)
    if bank_doc_last4 and sub_last4:
        if bank_doc_last4 != sub_last4:
            checks.append(
                CheckResult(
                    rule_id="XREF_BANK_ACCOUNT_MATCH",
                    category="consistency",
                    severity=CheckSeverity.CRITICAL_REJECT.value,
                    field="account_number",
                    expected=f"Ending in {sub_last4}",
                    actual=f"Ending in {bank_doc_last4}",
                    message=f"Submitted bank account ending in '{sub_last4}' does not match Bank Letter account ending in '{bank_doc_last4}'.",
                )
            )
        else:
            checks.append(
                CheckResult(
                    rule_id="XREF_BANK_ACCOUNT_MATCH",
                    category="consistency",
                    severity=CheckSeverity.PASS.value,
                    field="account_number",
                    expected=f"Ending in {sub_last4}",
                    actual=f"Ending in {bank_doc_last4}",
                    message="Bank account last-4 digits verified against bank verification letter.",
                )
            )

    bank_doc_iban = re.sub(r"\s+", "", _first_doc_field(bank_docs, "iban").upper())
    sub_iban = re.sub(r"\s+", "", (submission.iban or "").upper())
    if bank_doc_iban and sub_iban and bank_doc_iban != sub_iban:
        checks.append(
            CheckResult(
                rule_id="XREF_BANK_IBAN_MATCH",
                category="consistency",
                severity=CheckSeverity.CRITICAL_REJECT.value,
                field="iban",
                expected=sub_iban,
                actual=bank_doc_iban,
                message=f"Form IBAN '{sub_iban}' does not match Bank Letter IBAN '{bank_doc_iban}'.",
            )
        )

    # EDGE CASE 1: Legitimate DBA / Parent-Subsidiary Variance vs. High-Risk Bank Diversion
    bank_doc_holder = _first_doc_field(bank_docs, "account_holder_name")
    effective_bank_holder = bank_doc_holder or submission.bank_account_holder
    sim_form_vs_bank = entity_similarity(submission.legal_name, effective_bank_holder)
    sim_trade_vs_bank = (
        entity_similarity(submission.trade_name, effective_bank_holder)
        if submission.trade_name
        else 0.0
    )
    sim_form_holder_vs_doc = (
        entity_similarity(submission.bank_account_holder, bank_doc_holder)
        if (submission.bank_account_holder and bank_doc_holder)
        else 1.0
    )

    if effective_bank_holder and sim_form_vs_bank < 0.78:
        # Check whether DBA / parent-subsidiary relationship is corroborated by official docs
        tax_doc_legal = _first_doc_field(tax_docs, "legal_name")
        inc_doc_legal = _first_doc_field(inc_docs, "legal_name")
        dba_parent = _first_doc_field(bank_docs, "dba_parent_entity") or _first_doc_field(
            tax_docs, "dba_parent_entity"
        )
        dba_alias = _first_doc_field(bank_docs, "trade_name") or _first_doc_field(
            tax_docs, "trade_name"
        )

        lower_all = all_extracted_text.lower()
        has_dba_phrase = any(
            kw in lower_all for kw in ("d/b/a", "dba", "doing business as", "trading as", "subsidiary of")
        )
        parent_matches_docs = bool(
            (tax_doc_legal and entity_similarity(tax_doc_legal, effective_bank_holder) >= 0.72)
            or (inc_doc_legal and entity_similarity(inc_doc_legal, effective_bank_holder) >= 0.72)
            or (dba_parent and entity_similarity(dba_parent, effective_bank_holder) >= 0.72)
        )
        trade_links_submission = bool(
            (submission.trade_name and entity_similarity(submission.trade_name, submission.legal_name) >= 0.7)
            or (dba_alias and entity_similarity(dba_alias, submission.legal_name) >= 0.7)
            or (sim_trade_vs_bank >= 0.72)
            or (
                normalize_entity_name(submission.legal_name)
                and normalize_entity_name(submission.legal_name) in normalize_entity_name(all_extracted_text)
                and normalize_entity_name(effective_bank_holder) in normalize_entity_name(all_extracted_text)
            )
        )
        tax_id_corroborated = bool(
            tax_doc_tax_id
            and re.sub(r"[^A-Z0-9]", "", tax_doc_tax_id.upper())
            == re.sub(r"[^A-Z0-9]", "", submission.tax_id.upper())
        )

        if has_dba_phrase and parent_matches_docs and trade_links_submission and tax_id_corroborated and sim_form_holder_vs_doc >= 0.65:
            checks.append(
                CheckResult(
                    rule_id="EC1_DBA_VARIANCE",
                    category="fraud_risk",
                    severity=CheckSeverity.ACTION_REQUIRED.value,
                    field="bank_account_holder",
                    expected=f"Legal entity '{submission.legal_name}' or corroborated DBA",
                    actual=f"Bank holder '{effective_bank_holder}' (corroborated DBA / parent)",
                    message=(
                        f"Submitted legal/trade name '{submission.legal_name}' differs from bank account "
                        f"holder '{effective_bank_holder}', but Tax ID and d/b/a wording across uploaded "
                        "documents corroborate a parent/DBA linkage. Hold in PENDING for DBA certificate confirmation."
                    ),
                    evidence=f"Tax Doc Entity: {tax_doc_legal or 'N/A'} | Bank Holder: {effective_bank_holder}",
                    edge_case_code="EDGE_CASE_1_DBA_VARIANCE",
                )
            )
        else:
            checks.append(
                CheckResult(
                    rule_id="EC1_BANK_DIVERSION",
                    category="fraud_risk",
                    severity=CheckSeverity.CRITICAL_REJECT.value,
                    field="bank_account_holder",
                    expected=submission.legal_name,
                    actual=effective_bank_holder,
                    message=(
                        f"CRITICAL PAYMENT FRAUD RISK: Bank account holder '{effective_bank_holder}' "
                        f"does not match vendor legal name '{submission.legal_name}' (similarity {sim_form_vs_bank:.0%}) "
                        "and has no corroborated DBA/parent-subsidiary documentation."
                    ),
                    evidence=f"Form Holder: {submission.bank_account_holder} | Bank PDF Holder: {bank_doc_holder or 'N/A'}",
                    edge_case_code="EDGE_CASE_1_BANK_DIVERSION",
                )
            )
    elif effective_bank_holder:
        checks.append(
            CheckResult(
                rule_id="XREF_BANK_HOLDER_NAME",
                category="consistency",
                severity=CheckSeverity.PASS.value,
                field="bank_account_holder",
                expected=submission.legal_name,
                actual=effective_bank_holder,
                message=f"Bank account holder '{effective_bank_holder}' matches vendor legal name (similarity {sim_form_vs_bank:.0%}).",
            )
        )

    # ------------------------------------------------------------------
    # 4. EDGE CASE 2: CROSS-VENDOR SHARED BANK ACCOUNT / DUPLICATE TAX ID
    # ------------------------------------------------------------------
    other_vendors = session.exec(
        select(VendorSubmission).where(VendorSubmission.id != submission.id)
    ).all()

    sub_norm_name = normalize_entity_name(submission.legal_name)
    sub_acct_key = (
        re.sub(r"\s+", "", submission.iban.upper())
        if submission.iban
        else f"{re.sub(r'[^A-Z0-9]', '', routing)}:{re.sub(r'[^A-Z0-9]', '', submission.account_number.upper())}"
    )
    sub_tid_norm = re.sub(r"[^A-Z0-9]", "", (submission.tax_id or "").upper())

    shared_bank_match: VendorSubmission | None = None
    duplicate_vendor_match: VendorSubmission | None = None

    for existing in other_vendors:
        ex_norm_name = normalize_entity_name(existing.legal_name)
        ex_routing = re.sub(r"[^A-Z0-9]", "", (existing.routing_or_swift_or_ifsc or "").upper())
        ex_acct = re.sub(r"[^A-Z0-9]", "", (existing.account_number or "").upper())
        ex_acct_key = (
            re.sub(r"\s+", "", existing.iban.upper())
            if existing.iban
            else f"{ex_routing}:{ex_acct}"
        )
        ex_tid_norm = re.sub(r"[^A-Z0-9]", "", (existing.tax_id or "").upper())

        if sub_acct_key and sub_acct_key != ":" and ex_acct_key == sub_acct_key:
            if ex_norm_name != sub_norm_name:
                shared_bank_match = existing
                break
        if sub_tid_norm and ex_tid_norm == sub_tid_norm and ex_norm_name == sub_norm_name:
            duplicate_vendor_match = existing

    if shared_bank_match is not None:
        checks.append(
            CheckResult(
                rule_id="EC2_SHARED_BANK_COLLUSION",
                category="fraud_risk",
                severity=CheckSeverity.CRITICAL_REJECT.value,
                field="account_number",
                expected="Bank account / IBAN unique to this legal entity",
                actual=f"Shared with {shared_bank_match.legal_name} ({shared_bank_match.reference_code})",
                message=(
                    f"CROSS-VENDOR FRAUD SIGNAL: This bank account/IBAN is already registered to a "
                    f"different vendor '{shared_bank_match.legal_name}' (Ref: {shared_bank_match.reference_code}, "
                    f"Status: {shared_bank_match.status.upper()}). Possible shell-vendor collusion or payment diversion."
                ),
                evidence=f"Colliding Vendor ID: {shared_bank_match.id}",
                edge_case_code="EDGE_CASE_2_SHARED_BANK_ACCOUNT",
            )
        )
    elif duplicate_vendor_match is not None:
        checks.append(
            CheckResult(
                rule_id="EC2_DUPLICATE_SUBMISSION",
                category="fraud_risk",
                severity=CheckSeverity.ACTION_REQUIRED.value,
                field="tax_id",
                expected="New vendor record",
                actual=f"Matches existing {duplicate_vendor_match.reference_code}",
                message=(
                    f"Vendor '{submission.legal_name}' with Tax ID '{submission.tax_id}' already exists "
                    f"(Ref: {duplicate_vendor_match.reference_code}). Confirm whether this is a banking/profile update."
                ),
                edge_case_code="EDGE_CASE_2_DUPLICATE_VENDOR",
            )
        )
    else:
        checks.append(
            CheckResult(
                rule_id="EC2_CROSS_VENDOR_UNIQUENESS",
                category="fraud_risk",
                severity=CheckSeverity.PASS.value,
                field="account_number",
                expected="Unique bank account across active vendor directory",
                actual="No cross-vendor collision detected",
                message="Bank account and Tax ID are unique across existing vendor records.",
            )
        )

    # ------------------------------------------------------------------
    # 5. EDGE CASE 3: SPEND-TIERED COMPLIANCE & DOCUMENT FRESHNESS
    # ------------------------------------------------------------------
    inc_date = _parse_iso_date(submission.incorporation_date)
    if inc_date:
        if inc_date > today:
            checks.append(
                CheckResult(
                    rule_id="DATE_INCORP_FUTURE",
                    category="consistency",
                    severity=CheckSeverity.CRITICAL_REJECT.value,
                    field="incorporation_date",
                    expected=f"Date on or before {today.isoformat()}",
                    actual=inc_date.isoformat(),
                    message=f"Incorporation date '{inc_date.isoformat()}' is in the future.",
                )
            )
        else:
            age_days = (today - inc_date).days
            if spend >= 100000.0 and age_days < 180:
                checks.append(
                    CheckResult(
                        rule_id="EC3_HIGH_SPEND_NEW_ENTITY",
                        category="compliance_tier",
                        severity=CheckSeverity.ACTION_REQUIRED.value,
                        field="incorporation_date",
                        expected="Entity age >= 180 days for Tier-3 spend (>= $100k)",
                        actual=f"{age_days} days old (incorporated {inc_date.isoformat()})",
                        message=(
                            f"Tier-3 High-Spend Escalation (${spend:,.0f}/yr): Entity is only {age_days} days old. "
                            "Enhanced Due Diligence (audited financials / executive sign-off) required."
                        ),
                        edge_case_code="EDGE_CASE_3_SPEND_TIER_COMPLIANCE",
                    )
                )

    if spend >= 100000.0 and is_free_email:
        checks.append(
            CheckResult(
                rule_id="EC3_HIGH_SPEND_FREE_EMAIL",
                category="compliance_tier",
                severity=CheckSeverity.ACTION_REQUIRED.value,
                field="contact_email",
                expected="Corporate domain email required for Tier-3 spend (>= $100k)",
                actual=submission.contact_email,
                message=(
                    f"Tier-3 High-Spend Escalation (${spend:,.0f}/yr): Submission uses free webmail "
                    f"('{email_domain}'). Provide a verified corporate domain email."
                ),
                edge_case_code="EDGE_CASE_3_SPEND_TIER_COMPLIANCE",
            )
        )

    if submission.is_related_party_or_pep:
        checks.append(
            CheckResult(
                rule_id="EC3_RELATED_PARTY_EDD",
                category="compliance_tier",
                severity=CheckSeverity.ACTION_REQUIRED.value,
                field="is_related_party_or_pep",
                expected="Conflict-of-interest clearance",
                actual="Declared True",
                message="Vendor disclosed Related-Party / PEP affiliation. Compliance Officer sign-off required.",
                edge_case_code="EDGE_CASE_3_SPEND_TIER_COMPLIANCE",
            )
        )

    # Check compliance document expiry dates
    expiry_str = _first_doc_field(comp_docs, "expiry_date")
    expiry_date = _parse_iso_date(expiry_str)
    if comp_docs and expiry_date:
        days_left = (expiry_date - today).days
        if days_left < 0:
            checks.append(
                CheckResult(
                    rule_id="EC3_COMPLIANCE_DOC_EXPIRED",
                    category="compliance_tier",
                    severity=CheckSeverity.ACTION_REQUIRED.value,
                    field="compliance_doc",
                    expected=f"Active certificate valid past {today.isoformat()}",
                    actual=f"Expired {abs(days_left)} days ago ({expiry_date.isoformat()})",
                    message=(
                        f"Compliance/Insurance certificate expired on {expiry_date.isoformat()} "
                        f"({abs(days_left)} days ago). Upload a renewed certificate."
                    ),
                    edge_case_code="EDGE_CASE_3_SPEND_TIER_COMPLIANCE",
                )
            )
        elif days_left <= 14 and spend >= 25000.0:
            checks.append(
                CheckResult(
                    rule_id="EC3_COMPLIANCE_EXPIRING_SOON",
                    category="compliance_tier",
                    severity=CheckSeverity.WARNING.value,
                    field="compliance_doc",
                    expected="At least 15 days remaining validity",
                    actual=f"Expires in {days_left} days ({expiry_date.isoformat()})",
                    message=f"Compliance certificate expires in {days_left} days ({expiry_date.isoformat()}); renewal reminder queued.",
                    edge_case_code="EDGE_CASE_3_SPEND_TIER_COMPLIANCE",
                )
            )
        else:
            checks.append(
                CheckResult(
                    rule_id="EC3_COMPLIANCE_DOC_VALID",
                    category="compliance_tier",
                    severity=CheckSeverity.PASS.value,
                    field="compliance_doc",
                    expected="Active compliance certificate",
                    actual=f"Valid until {expiry_date.isoformat()}",
                    message=f"Compliance certificate is active through {expiry_date.isoformat()}.",
                )
            )

    # ------------------------------------------------------------------
    # 6. EDGE CASE 4: SCANNED PDF OCR QUALITY & SUBTLE CROSS-FIELD CHECKS
    # ------------------------------------------------------------------
    ocr_docs = [d for d in documents if d.extraction_method in ("pymupdf_ocr", "hybrid")]
    if ocr_docs:
        min_conf = min(d.ocr_confidence for d in ocr_docs)
        if min_conf < 0.72:
            checks.append(
                CheckResult(
                    rule_id="EC4_OCR_LOW_CONFIDENCE",
                    category="completeness",
                    severity=CheckSeverity.ACTION_REQUIRED.value,
                    field="documents",
                    expected="OCR confidence >= 72%",
                    actual=f"{min_conf:.0%}",
                    message=(
                        f"Scanned PDF required OCR and yielded low legibility confidence ({min_conf:.0%}). "
                        "Provide a clearer scan or native digital PDF."
                    ),
                    edge_case_code="EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
                )
            )
        else:
            checks.append(
                CheckResult(
                    rule_id="EC4_OCR_EXTRACTED",
                    category="completeness",
                    severity=CheckSeverity.INFO.value,
                    field="documents",
                    expected="Legible scanned PDF",
                    actual=f"OCR confidence {min_conf:.0%}",
                    message=f"Image-only scanned PDF(s) processed via PyMuPDF+OCR with {min_conf:.0%} confidence.",
                    edge_case_code="EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
                )
            )

    # Subtle Indian GSTIN state code vs registered address check
    if country == "IN" and re.match(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", submission.tax_id.upper()):
        gst_state = submission.tax_id[:2]
        addr_lower = (submission.registered_address or "").lower()
        expected_hints = INDIA_STATE_CODES.get(gst_state)
        if expected_hints and addr_lower:
            # Check if address explicitly names a *different* known state
            mentioned_other = [
                code
                for code, hints in INDIA_STATE_CODES.items()
                if code != gst_state and any(h in addr_lower for h in hints)
            ]
            if mentioned_other and not any(h in addr_lower for h in expected_hints):
                checks.append(
                    CheckResult(
                        rule_id="EC4_GSTIN_STATE_MISMATCH",
                        category="consistency",
                        severity=CheckSeverity.ACTION_REQUIRED.value,
                        field="tax_id",
                        expected=f"Registered address matching GSTIN state code {gst_state} ({expected_hints[0].title()})",
                        actual=submission.registered_address,
                        message=(
                            f"Subtle cross-field mismatch: GSTIN state prefix '{gst_state}' indicates "
                            f"{expected_hints[0].title()}, but registered address states '{submission.registered_address}'."
                        ),
                        edge_case_code="EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD",
                    )
                )

    return checks
