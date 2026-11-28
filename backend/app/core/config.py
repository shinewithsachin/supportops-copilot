"""Application settings, loaded from environment variables and `.env`."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProvider = Literal["google_genai", "groq", "openai", "scripted"]
EmbeddingsProvider = Literal["google_genai", "hash"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    # --- App ---
    app_name: str = "SupportOps Copilot"
    environment: Literal["local", "test", "production"] = "local"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    log_level: str = "INFO"

    # --- Database ---
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/supportops"
    db_pool_size: int = 5
    db_echo: bool = False

    # --- Auth ---
    jwt_secret: str = "change-me-in-production-please-32+chars"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12

    # --- LLM ---
    llm_provider: LLMProvider = "scripted"
    llm_model: str = "gemini-2.5-flash"
    llm_fallback_provider: LLMProvider | None = None
    llm_fallback_model: str | None = None
    llm_temperature: float = 0.2
    llm_timeout_seconds: float = 45.0
    # Optional cost estimate shown on the dashboard (USD per 1M tokens).
    llm_input_price_per_m: float = 0.0
    llm_output_price_per_m: float = 0.0

    # --- Embeddings / retrieval ---
    embeddings_provider: EmbeddingsProvider = "hash"
    embeddings_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    retrieval_top_k: int = 4
    chunk_size: int = 900
    chunk_overlap: int = 120

    # --- Agent behaviour ---
    prompt_version: str = "support-v1"
    history_window: int = 12
    max_message_chars: int = 2000
    widget_rate_limit_per_minute: int = 20

    # --- LangSmith ---
    langsmith_tracing: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str = "supportops-copilot"
    langsmith_endpoint: str | None = None

    # --- Provider keys (read by the LangChain integrations from the environment) ---
    google_api_key: str | None = None
    groq_api_key: str | None = None
    openai_api_key: str | None = None

    @property
    def psycopg_url(self) -> str:
        """Plain libpq URL for psycopg (LangGraph checkpointer). asyncpg spells SSL as
        `ssl=require` (e.g. Neon); libpq needs `sslmode=require`."""
        url = urlsplit(self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1))
        query = [("sslmode", v) if k == "ssl" else (k, v) for k, v in parse_qsl(url.query)]
        return urlunsplit(url._replace(query=urlencode(query)))

    def export_provider_env(self) -> None:
        """LangChain/LangSmith read credentials from os.environ, so mirror `.env` values there."""
        pairs = {
            "GOOGLE_API_KEY": self.google_api_key,
            "GROQ_API_KEY": self.groq_api_key,
            "OPENAI_API_KEY": self.openai_api_key,
            "LANGSMITH_API_KEY": self.langsmith_api_key,
            "LANGSMITH_PROJECT": self.langsmith_project,
            "LANGSMITH_ENDPOINT": self.langsmith_endpoint,
        }
        for key, value in pairs.items():
            if value and not os.environ.get(key):
                os.environ[key] = value
        tracing_on = self.langsmith_tracing and bool(self.langsmith_api_key)
        os.environ["LANGSMITH_TRACING"] = "true" if tracing_on else "false"

    @property
    def tracing_enabled(self) -> bool:
        return self.langsmith_tracing and bool(self.langsmith_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
