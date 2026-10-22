"""Configuration centralisée, lue depuis les variables d'environnement."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ChunkStrategy = Literal["fixed", "recursive", "section"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    admin_api_key: str = Field(default="change-me", repr=False)

    database_url: str = "sqlite:///./data/devsupport.db"
    qdrant_url: str = ""
    qdrant_collection: str = "devsupport_chunks"

    upload_dir: str = "data/raw"
    max_upload_mb: int = Field(default=20, ge=1, le=500)
    allowed_extensions: str = "pdf,md,txt,log"
    chunk_strategy: ChunkStrategy = "recursive"
    chunk_size: int = Field(default=800, ge=100)
    chunk_overlap: int = Field(default=100, ge=0)

    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    retrieval_top_k: int = Field(default=6, ge=1, le=50)
    hybrid_alpha: float = Field(default=0.5, ge=0.0, le=1.0)
    relevance_threshold: float = Field(default=0.0, ge=0.0)
    reranker_enabled: bool = False

    llm_provider: str = "ollama"
    ollama_base_url: str = "https://ollama.com"
    ollama_api_key: str = Field(default="", repr=False)
    llm_model: str = "gpt-oss:20b"
    llm_timeout_seconds: int = Field(default=60, ge=1)

    otel_enabled: bool = False
    phoenix_collector_endpoint: str = "http://localhost:6006"
    trace_redaction: bool = True

    @field_validator("chunk_overlap")
    @classmethod
    def _overlap_lt_size(cls, v: int, info) -> int:  # noqa: ANN001
        size = info.data.get("chunk_size")
        if size is not None and v >= size:
            raise ValueError("chunk_overlap doit être strictement inférieur à chunk_size")
        return v

    @property
    def allowed_extension_set(self) -> frozenset[str]:
        return frozenset(
            e.strip().lower().lstrip(".") for e in self.allowed_extensions.split(",") if e.strip()
        )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
