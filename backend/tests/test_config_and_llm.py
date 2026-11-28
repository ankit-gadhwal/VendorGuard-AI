"""Tests for .env configuration, database URL normalization, and LLM integration."""

from __future__ import annotations

import asyncio
import json

from app.config import Settings, get_settings
from app.services import llm_extractor


def test_database_url_normalization(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://user:pass@ep-test.neon.tech/db?ssl=require",
    )
    s = Settings(_env_file=None)
    assert s.normalized_database_url == "postgresql+psycopg://user:pass@ep-test.neon.tech/db?sslmode=require"

    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host:5432/db")
    s2 = Settings(_env_file=None)
    assert s2.normalized_database_url == "postgresql+psycopg://user:pass@host:5432/db"


def test_resolve_llm_config_providers(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    cfg = llm_extractor._resolve_llm_config()
    assert cfg is not None
    provider, url, api_key, model = cfg
    assert provider == "groq"
    assert url == "https://api.groq.com/openai/v1/chat/completions"
    assert api_key == "gsk_test_key"
    assert model == "openai/gpt-oss-120b"

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "gem_test_key")
    get_settings.cache_clear()
    cfg_gem = llm_extractor._resolve_llm_config()
    assert cfg_gem is not None
    assert cfg_gem[0] == "gemini"
    assert "generativelanguage.googleapis.com" in cfg_gem[1]

    monkeypatch.setenv("LLM_PROVIDER", "none")
    get_settings.cache_clear()
    assert llm_extractor._resolve_llm_config() is None
    get_settings.cache_clear()


def test_llm_extraction_and_insights_merge(monkeypatch):
    async def fake_call_llm_json(system_prompt: str, user_prompt: str):
        if "procurement compliance document extractor" in system_prompt:
            return {
                "detected_doc_type": "tax_certificate",
                "legal_name": "Orion Robotics Inc.",
                "tax_id": "46-7182930",
                "is_signed": True,
            }
        return {
            "executive_summary": "Orion Robotics Inc. passed all tax and banking checks.",
            "risk_highlights": ["Verified US EIN format"],
            "communication_subject": "[Approved] Orion Robotics",
            "communication_body": "",
        }

    monkeypatch.setattr(llm_extractor, "_call_llm_json", fake_call_llm_json)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    get_settings.cache_clear()

    extracted = asyncio.run(
        llm_extractor.extract_document_structured(
            "Legal Name: Orion Robotics Inc.\nEIN: 46-7182930",
            slot_hint="tax_certificate",
        )
    )
    assert extracted["extractor"] == "llm+deterministic"
    assert extracted["legal_name"] == "Orion Robotics Inc."
    assert extracted["tax_id"] == "46-7182930"

    insights = asyncio.run(
        llm_extractor.generate_llm_insights_and_message(
            submission_snapshot={"legal_name": "Orion Robotics Inc."},
            checks=[],
            status="approved",
            default_subject="[Approved] Default",
            default_body="",
        )
    )
    assert insights["provider"].startswith("groq:")
    assert insights["executive_summary"] == "Orion Robotics Inc. passed all tax and banking checks."
    assert insights["risk_highlights"] == ["Verified US EIN format"]
    get_settings.cache_clear()
