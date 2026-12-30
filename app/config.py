"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

QdrantMode = Literal["local", "memory", "remote"]
LLMProvider = Literal[
    "openai",
    "gemini",
    "anthropic",
    "ollama",
    "openai_compatible",
    "rule_based",
]


class Settings(BaseSettings):
    """Strongly-typed application settings backed by environment / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Decision Memory"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_base_url: str = "http://localhost:8000"

    # Database (PostgreSQL primary; SQLite fallback for local dev/testing)
    database_url: str = "sqlite:///./data/runtime/decision_memory.db"

    # Vector Database (Qdrant)
    qdrant_mode: QdrantMode = "local"
    qdrant_path: str = "./data/runtime/qdrant_storage"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "decision_memory_chunks"

    # Embeddings
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_device: str = "auto"

    # LLM Provider
    llm_provider: LLMProvider = "rule_based"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=1500, ge=128, le=16000)
    llm_timeout_seconds: int = Field(default=60, ge=5, le=300)

    # Provider-specific API keys (fallback if llm_api_key is unset)
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""

    # Storage & Ingestion
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = Field(default=25, ge=1, le=200)
    chunk_size: int = Field(default=900, ge=200, le=4000)
    chunk_overlap: int = Field(default=150, ge=0, le=1000)

    # Retrieval
    top_k_vector: int = Field(default=8, ge=1, le=50)
    top_k_final: int = Field(default=6, ge=1, le=30)

    # CORS
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def resolve_llm_api_key(self) -> str:
        """Return the active API key for the configured LLM provider."""
        if self.llm_api_key:
            return self.llm_api_key
        if self.llm_provider == "openai":
            return self.openai_api_key
        if self.llm_provider == "gemini":
            return self.gemini_api_key
        if self.llm_provider == "anthropic":
            return self.anthropic_api_key
        return ""

    def ensure_runtime_dirs(self) -> None:
        """Create required local directories if they do not exist."""
        Path(self.upload_dir).mkdir(parents=True, exist_ok=True)
        Path("./data/runtime").mkdir(parents=True, exist_ok=True)
        if self.qdrant_mode == "local":
            Path(self.qdrant_path).mkdir(parents=True, exist_ok=True)
        if self.is_sqlite and self.database_url.startswith("sqlite:///"):
            db_path = self.database_url.replace("sqlite:///", "", 1)
            if db_path and db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton settings instance."""
    settings = Settings()
    settings.ensure_runtime_dirs()
    return settings
