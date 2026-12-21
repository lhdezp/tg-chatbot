from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings
from app.db.session import Database
from app.llm.factory import ModelConfig
from app.rag.vector_store import RagService


@dataclass(frozen=True)
class AgentContext:
    """Per-request data the agent graph needs, passed through the LangGraph runtime."""

    user_id: int
    model_config: ModelConfig
    db: Database
    rag: RagService
    settings: Settings
    has_documents: bool = False
