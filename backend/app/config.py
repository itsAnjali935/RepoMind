"""Centralized configuration for RepoMind backend."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "RepoMind"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # API & CORS
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
        ]
    )

    # Storage
    database_url: str = "sqlite:///./data/repomind.db"
    repos_workspace_dir: Path = Path("./data/repos")

    # Qdrant Vector Database
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection_name: str = "repomind_chunks"
    qdrant_timeout_seconds: float = 10.0

    # Ollama Local LLM
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:3b"
    ollama_timeout_seconds: float = 120.0
    ollama_temperature: float = 0.1

    # Embeddings
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    embedding_batch_size: int = 32

    # Hybrid Retrieval
    retrieval_top_k: int = Field(default=8, ge=1, le=30)
    dense_top_k: int = Field(default=12, ge=1, le=50)
    bm25_top_k: int = Field(default=12, ge=1, le=50)
    rrf_k: int = Field(default=60, ge=1, le=200)

    # Ingestion & Security Limits
    max_repo_size_mb: int = 50
    max_files_per_repo: int = 1000
    max_file_size_bytes: int = 524288  # 512 KiB
    max_total_indexed_bytes: int = 20971520  # 20 MiB
    git_clone_timeout_seconds: int = 90
    agent_max_retrieval_attempts: int = 2


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
