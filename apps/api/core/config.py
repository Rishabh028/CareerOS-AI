from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Annotated, Any, List

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[3] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_SECRET_KEY: str = "dev-secret-change-in-production"
    SUPABASE_JWT_SECRET: str = ""
    MULTI_USER_MODE: bool = True
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    CORS_ORIGINS: Annotated[List[str], NoDecode] = ["http://localhost:5173", "http://localhost:3000"]
    EXTENSION_API_TOKEN: str = "careeros-local-extension-dev-token"
    CRON_SECRET: str = ""

    DATABASE_URL: str = "sqlite+aiosqlite:///./careeros_local.db"
    DATABASE_SYNC_URL: str = "sqlite:///./careeros_local.db"
    EMBEDDING_DIM: int = 768

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    SCOUT_INTERVAL_MINUTES: int = 60
    SENTINEL_INTERVAL_MINUTES: int = 15

    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_DIR: str = str(Path(__file__).resolve().parents[1] / "storage")
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_BUCKET: str = "careeros-artifacts"

    LLM_PROVIDER: str = "local_deterministic"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-latest"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"

    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/gmail/callback"
    GOOGLE_LOGIN_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"
    GMAIL_SCOPES: List[str] = [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
    ]
    FRONTEND_URL: str = "http://localhost:5173"
    APP_BASE_URL: str = ""

    # --- Email Fallback Transports (when Gmail OAuth is unavailable/revoked) ---
    SMTP_USER: str = ""
    SMTP_APP_PASSWORD: str = ""
    SMTP_FROM_NAME: str = "CareerOS AI Alerts"
    RESEND_API_KEY: str = ""

    # --- Job Source Connectors & Portal Aggregators ---
    GREENHOUSE_BOARDS: List[str] = [
        "stripe", "anthropic", "linear", "vercel", "databricks", "cloudflare", "gitlab"
    ]
    LEVER_COMPANIES: List[str] = ["figma", "scaleai", "palantir", "mistral", "cohere"]
    ASHBY_COMPANIES: List[str] = ["ramp", "replit", "notion", "perplexity", "supabase"]
    ENABLE_GOVT_PSU_SCRAPERS: bool = True
    ENABLE_PUBLIC_PORTAL_FEEDS: bool = True
    TAVILY_API_KEY: str = ""
    JINA_API_KEY: str = ""
    GOOGLE_CSE_API_KEY: str = ""
    GOOGLE_CSE_CX: str = ""
    SERPAPI_API_KEY: str = ""
    ADZUNA_APP_ID: str = ""
    ADZUNA_APP_KEY: str = ""
    WATCHLIST_SOURCES_PATH: str = str(Path(__file__).resolve().parents[3] / "data" / "watchlist_sources.json")
    SEED_PROFILE_PATH: str = str(Path(__file__).resolve().parents[3] / "data" / "profile.seed.json")

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            raw = v.strip()
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return [str(x).strip().rstrip("/") for x in parsed if str(x).strip()]
                except Exception:
                    pass
            return [part.strip().rstrip("/") for part in raw.split(",") if part.strip()]
        if isinstance(v, list):
            return [str(x).strip().rstrip("/") for x in v if str(x).strip()]
        return ["http://localhost:5173", "http://localhost:3000"]

    @field_validator("FRONTEND_URL", "APP_BASE_URL", mode="after")
    @classmethod
    def _strip_frontend_url(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @property
    def effective_app_base_url(self) -> str:
        return (self.APP_BASE_URL or self.FRONTEND_URL or "http://localhost:5173").rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
