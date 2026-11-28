"""Application configuration via environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Runtime settings supporting local SQLite, Docker PostgreSQL, and Render."""

    app_name: str = "VendorVerify AI — Vendor Onboarding Platform"
    environment: str = "development"
    database_url: str = "sqlite:///./data/vendor_onboarding.db"
    upload_dir: str = "./data/uploads"
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"

    # LLM settings (Groq default, also supports OpenAI-compatible or Gemini)
    llm_provider: str = "auto"  # auto | groq | openai | gemini | none
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    llm_timeout_seconds: float = 25.0

    # Auto-seed rich demo scenarios (happy path + edge cases) on empty DB
    seed_demo_on_startup: bool = True

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", str(_ROOT_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def normalized_database_url(self) -> str:
        """Normalize Postgres URLs (postgres://, postgresql://, postgresql+asyncpg://) to postgresql+psycopg://."""
        url = self.database_url.strip()
        for prefix in ("postgres://", "postgresql+asyncpg://", "postgresql+psycopg2://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url[len(prefix) :]
                break
        if "ssl=require" in url and "sslmode=" not in url:
            url = url.replace("ssl=require", "sslmode=require")
        return url

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
