"""LLM + deterministic structured extractor and vendor communication generator."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


DOC_TYPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "tax_certificate": (
        "w-9",
        "w9",
        "w-8ben",
        "taxpayer identification",
        "employer identification",
        "ein",
        "gstin",
        "goods and services tax",
        "pan card",
        "permanent account number",
        "vat registration",
        "tax registration",
        "tax certificate",
        "irs",
        "hmrc",
    ),
    "bank_letter": (
        "bank verification",
        "account holder",
        "beneficiary name",
        "routing number",
        "aba routing",
        "ifsc",
        "iban",
        "swift",
        "bic",
        "voided check",
        "bank letter",
        "account number",
        "sort code",
    ),
    "incorporation_cert": (
        "certificate of incorporation",
        "articles of organization",
        "certificate of formation",
        "articles of incorporation",
        "company registration",
        "registrar of companies",
        "secretary of state",
        "corporate registry",
        "date of incorporation",
        "handelsregister",
        "companies house",
    ),
    "compliance_doc": (
        "certificate of liability insurance",
        "certificate of insurance",
        "acord",
        "general liability",
        "policy expiration",
        "expiration date",
        "soc 2",
        "iso 27001",
        "compliance certificate",
        "sanctions attestation",
        "anti-bribery",
    ),
}


def classify_document_text(text: str) -> str:
    """Classify a document into its semantic type based on extracted text."""
    lower = text.lower()
    if not lower.strip():
        return "unreadable"

    scores: dict[str, int] = {}
    for doc_type, keywords in DOC_TYPE_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in lower)
        if score > 0:
            scores[doc_type] = score

    if not scores:
        return "irrelevant_or_unknown"

    best_type = max(scores, key=lambda k: scores[k])
    return best_type


def _extract_label_value(text: str, labels: list[str]) -> str:
    """Extract value following common key: value patterns on a line."""
    for label in labels:
        pattern = re.compile(
            rf"(?:^|\n)\s*{label}\s*[:\-]\s*([^\n]+)",
            flags=re.IGNORECASE,
        )
        match = pattern.search(text)
        if match:
            val = match.group(1).strip(" \t\r|")
            if val:
                return val
    return ""


def deterministic_extract_fields(text: str, slot_hint: str = "other") -> dict[str, Any]:
    """
    Deterministic regex/layout field extractor used when no LLM API key is configured
    or as a corroborating baseline alongside LLM extraction.
    """
    detected_type = classify_document_text(text)

    legal_name = _extract_label_value(
        text,
        [
            r"legal\s*(?:entity\s*)?name",
            r"entity\s*name",
            r"company\s*name",
            r"business\s*name",
            r"registered\s*name",
            r"taxpayer\s*name",
        ],
    )
    trade_name = _extract_label_value(
        text,
        [
            r"trade\s*name",
            r"dba",
            r"doing\s*business\s*as",
            r"trading\s*as",
        ],
    )
    account_holder = _extract_label_value(
        text,
        [
            r"account\s*holder(?:\s*name)?",
            r"beneficiary\s*(?:account\s*)?name",
            r"name\s*on\s*account",
        ],
    )
    bank_name = _extract_label_value(
        text,
        [r"bank\s*name", r"financial\s*institution", r"issuing\s*bank"],
    )
    address = _extract_label_value(
        text,
        [r"registered\s*address", r"business\s*address", r"address"],
    )
    country_line = _extract_label_value(
        text,
        [r"country(?:\s*of\s*incorporation)?", r"jurisdiction"],
    )

    # Check explicit DBA phrasing in body text, e.g. "Apex Holdings LLC d/b/a Apex Cloud Solutions"
    dba_match = re.search(
        r"([A-Z][A-Za-z0-9&.,' \-]{2,60})\s+(?:d/?b/?a|doing business as|trading as)\s+([A-Z][A-Za-z0-9&.,' \-]{2,60})",
        text,
        flags=re.IGNORECASE,
    )
    dba_parent = dba_match.group(1).strip() if dba_match else ""
    dba_alias = dba_match.group(2).strip() if dba_match else ""
    if dba_alias and not trade_name:
        trade_name = dba_alias

    # Tax IDs (EIN, GSTIN, PAN, UK VAT, DE VAT, AE TRN, CA BN, SG UEN)
    tax_id = ""
    tax_patterns = [
        r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b",  # India GSTIN
        r"\b([A-Z]{5}\d{4}[A-Z])\b",  # India PAN
        r"\b(GB(?:\d{9}|\d{12}))\b",  # UK VAT
        r"\b(DE\d{9})\b",  # Germany VAT
        r"\b(\d{2}-\d{7})\b",  # US EIN
        r"\b(\d{9}(?:RC|RT|RP)\d{4})\b",  # Canada BN
        r"\b(\d{15})\b",  # UAE TRN
    ]
    labeled_tax = _extract_label_value(
        text,
        [
            r"tax\s*(?:id|identification\s*number)",
            r"ein",
            r"gstin",
            r"vat\s*(?:number|id)",
            r"pan",
            r"trn",
            r"uen",
        ],
    )
    if labeled_tax:
        tax_id = labeled_tax.split()[0].strip(",;")
    else:
        for pat in tax_patterns:
            m = re.search(pat, text)
            if m:
                tax_id = m.group(1)
                break

    # Banking identifiers
    iban_match = re.search(r"\b([A-Z]{2}\d{2}[A-Z0-9]{11,30})\b", text.replace(" ", ""))
    iban = iban_match.group(1) if iban_match else ""

    ifsc_match = re.search(r"\b([A-Z]{4}0[A-Z0-9]{6})\b", text)
    labeled_routing = _extract_label_value(
        text,
        [r"aba\s*routing(?:\s*number)?", r"routing\s*(?:number)?", r"ifsc(?:\s*code)?", r"swift(?:/bic)?", r"bic"],
    )
    routing = ""
    if labeled_routing:
        routing = re.split(r"[\s,;]+", labeled_routing)[0]
    elif ifsc_match:
        routing = ifsc_match.group(1)
    else:
        aba_m = re.search(r"routing[^0-9]{0,15}(\d{9})\b", text, flags=re.IGNORECASE)
        if aba_m:
            routing = aba_m.group(1)

    acct_labeled = _extract_label_value(
        text,
        [r"account\s*(?:number|no\.?)", r"acct\s*(?:no\.?|#)", r"a/c\s*(?:no\.?)?"],
    )
    account_number = ""
    if acct_labeled:
        cleaned = re.sub(r"[^A-Za-z0-9*Xx\-]", "", acct_labeled)
        account_number = cleaned
    account_last4 = re.sub(r"[^0-9]", "", account_number)[-4:] if account_number else ""

    # Dates
    incorp_date = _extract_label_value(
        text,
        [r"date\s*of\s*incorporation", r"incorporation\s*date", r"formation\s*date"],
    )
    issue_date = _extract_label_value(text, [r"issue\s*date", r"effective\s*date", r"date\s*issued"])
    expiry_date = _extract_label_value(
        text, [r"expir(?:y|ation)\s*date", r"valid\s*until", r"policy\s*expiration"]
    )

    is_signed = bool(
        re.search(r"(?:authorized\s*signature|signed\s*by|signature\s*:|/s/)", text, flags=re.I)
    )

    return {
        "detected_doc_type": detected_type,
        "slot_hint": slot_hint,
        "legal_name": legal_name,
        "trade_name": trade_name,
        "dba_parent_entity": dba_parent,
        "account_holder_name": account_holder,
        "bank_name": bank_name,
        "account_number": account_number,
        "account_last4": account_last4,
        "routing_or_swift_or_ifsc": routing,
        "iban": iban,
        "tax_id": tax_id,
        "country_or_jurisdiction": country_line,
        "registered_address": address,
        "incorporation_date": incorp_date,
        "issue_date": issue_date,
        "expiry_date": expiry_date,
        "is_signed": is_signed,
        "extractor": "deterministic_regex",
    }


def _resolve_llm_config() -> tuple[str, str, str, str] | None:
    """Return (provider, url, api_key, model) if an LLM API key is configured."""
    settings = get_settings()
    pref = settings.llm_provider.lower()

    if pref == "none":
        return None
    if pref in ("auto", "groq") and settings.groq_api_key:
        return (
            "groq",
            "https://api.groq.com/openai/v1/chat/completions",
            settings.groq_api_key,
            settings.groq_model,
        )
    if pref in ("auto", "openai") and settings.openai_api_key:
        return (
            "openai",
            f"{settings.openai_base_url.rstrip('/')}/chat/completions",
            settings.openai_api_key,
            settings.openai_model,
        )
    if pref in ("auto", "gemini") and settings.gemini_api_key:
        return (
            "gemini",
            f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent",
            settings.gemini_api_key,
            settings.gemini_model,
        )
    return None


async def _call_llm_json(system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
    """Call configured LLM provider (Groq / OpenAI-compatible / Gemini) expecting JSON."""
    cfg = _resolve_llm_config()
    if cfg is None:
        return None

    provider, url, api_key, model = cfg
    timeout = get_settings().llm_timeout_seconds

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if provider in ("groq", "openai"):
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                return json.loads(content)

            if provider == "gemini":
                resp = await client.post(
                    url,
                    params={"key": api_key},
                    headers={"Content-Type": "application/json"},
                    json={
                        "contents": [
                            {"role": "user", "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}
                        ],
                        "generationConfig": {
                            "temperature": 0.1,
                            "responseMimeType": "application/json",
                        },
                    },
                )
                resp.raise_for_status()
                content = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(content)
    except Exception as exc:
        logger.warning("LLM call (%s) failed, falling back to deterministic engine: %s", provider, exc)
        return None

    return None


async def extract_document_structured(raw_text: str, slot_hint: str) -> dict[str, Any]:
    """
    Extract structured fields from PDF text.

    Always runs deterministic baseline extraction, and merges with Groq/OpenAI/Gemini
    structured JSON extraction when an API key is configured.
    """
    baseline = deterministic_extract_fields(raw_text, slot_hint=slot_hint)
    if not raw_text.strip():
        return baseline

    system_prompt = (
        "You are a procurement compliance document extractor. Extract structured fields from "
        "the OCR/PDF text and return strict JSON with keys: "
        "detected_doc_type (one of: tax_certificate, bank_letter, incorporation_cert, "
        "compliance_doc, irrelevant_or_unknown), legal_name, trade_name, dba_parent_entity, "
        "account_holder_name, bank_name, account_number, account_last4, "
        "routing_or_swift_or_ifsc, iban, tax_id, country_or_jurisdiction, registered_address, "
        "incorporation_date (YYYY-MM-DD if visible), issue_date (YYYY-MM-DD if visible), "
        "expiry_date (YYYY-MM-DD if visible), is_signed (boolean), anomalies (array of strings). "
        "Use empty string '' if a field is not present."
    )
    llm_data = await _call_llm_json(
        system_prompt,
        f"Uploaded into slot: {slot_hint}\n\nDocument text:\n{raw_text[:8000]}",
    )
    if not isinstance(llm_data, dict):
        return baseline

    merged = dict(baseline)
    for key, val in llm_data.items():
        if val not in (None, "", []):
            merged[key] = val
    merged["extractor"] = "llm+deterministic"
    return merged


async def generate_llm_insights_and_message(
    submission_snapshot: dict[str, Any],
    checks: list[dict[str, Any]],
    status: str,
    default_subject: str,
    default_body: str,
) -> dict[str, Any]:
    """
    Optionally enrich reasoning and vendor communication via Groq/Gemini/OpenAI.
    Falls back cleanly to deterministic narrative when no API key is set.
    """
    cfg = _resolve_llm_config()
    if cfg is None:
        return {
            "provider": "deterministic_rule_engine",
            "executive_summary": None,
            "risk_highlights": [],
            "communication_subject": default_subject,
            "communication_body": default_body,
        }

    system_prompt = (
        "You are a senior vendor risk and procurement compliance analyst. Given the vendor "
        "submission summary, rule validation findings, and final status (approved, pending, or "
        "rejected), return strict JSON with keys: "
        "executive_summary (2 concise sentences explaining the decision and evidence), "
        "risk_highlights (array of up to 4 crisp bullet strings), "
        "communication_subject (email subject for vendor), "
        "communication_body (clear, polite, actionable message telling the vendor exactly what "
        "is needed or why it was rejected; empty string if approved)."
    )
    payload = {
        "status": status,
        "vendor": submission_snapshot,
        "findings": [c for c in checks if c.get("severity") != "pass"],
    }
    llm_data = await _call_llm_json(system_prompt, json.dumps(payload, default=str)[:9000])
    if not isinstance(llm_data, dict):
        return {
            "provider": "deterministic_fallback",
            "executive_summary": None,
            "risk_highlights": [],
            "communication_subject": default_subject,
            "communication_body": default_body,
        }

    return {
        "provider": f"{cfg[0]}:{cfg[3]}",
        "executive_summary": llm_data.get("executive_summary"),
        "risk_highlights": llm_data.get("risk_highlights") or [],
        "communication_subject": llm_data.get("communication_subject") or default_subject,
        "communication_body": (
            llm_data.get("communication_body")
            if status != "approved" and llm_data.get("communication_body")
            else default_body
        ),
    }
