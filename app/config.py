from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram
    bot_token: str
    telegram_admin_ids: Annotated[list[int], NoDecode] = []

    # PostgreSQL. Plain libpq URI; SQLAlchemy adapts it to the psycopg3 driver.
    database_url: str

    # Fernet key used to encrypt users' provider API keys at rest.
    master_key: str

    # LLM defaults applied when a user finishes onboarding.
    default_max_tokens: int = 2048
    default_temperature: float = 0.7
    max_history_messages: int = 40

    # Local embeddings and RAG.
    embedding_model: str = "intfloat/multilingual-e5-small"
    rag_chunk_size: int = 1000
    rag_chunk_overlap: int = 150
    rag_top_k: int = 5
    rag_min_score: float = 0.25

    # Per-user limits.
    daily_message_limit: int = 100
    message_cooldown_seconds: float = 1.5
    max_document_size_mb: int = 20
    max_documents_per_user: int = 20

    # Connection pools.
    db_pool_size: int = 5
    db_max_overflow: int = 5
    checkpointer_pool_size: int = 4

    # Broadcast.
    broadcast_concurrency: int = 20
    broadcast_retry_attempts: int = 3
    broadcast_schedule_poll_seconds: int = 5

    @field_validator("telegram_admin_ids", mode="before")
    @classmethod
    def _split_admin_ids(cls, value: object) -> object:
        if isinstance(value, str):
            return [int(part.strip()) for part in value.split(",") if part.strip()]
        return value

    @property
    def admin_set(self) -> set[int]:
        return set(self.telegram_admin_ids)

    @property
    def sqlalchemy_url(self) -> str:
        """Database URL adapted to the SQLAlchemy psycopg3 async driver."""
        for prefix in ("postgresql://", "postgres://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url[len(prefix):]
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
