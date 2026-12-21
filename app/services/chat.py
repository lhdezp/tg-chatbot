from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph

from app.agents.context import AgentContext
from app.config import Settings
from app.core.crypto import DecryptionError, SecretBox
from app.core.errors import describe_provider_error
from app.db.models import UserCredential
from app.db.repositories import DocumentRepository, UsageRepository
from app.db.session import Database
from app.llm.factory import ModelConfig
from app.llm.providers import CredentialError, Provider
from app.rag.vector_store import RagService

logger = logging.getLogger(__name__)


class ChatError(Exception):
    """User-facing error raised while producing an assistant reply."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def message_text(message: AIMessage) -> str:
    """Extract plain text from an AI message whose content may be a block list."""
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                block_type = block.get("type")
                if block_type == "text" or (block_type is None and "text" in block):
                    parts.append(str(block.get("text", "")))
        return "".join(parts)
    return ""


class ChatService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        rag: RagService,
        graph: CompiledStateGraph,
        crypto: SecretBox,
    ) -> None:
        self._settings = settings
        self._db = db
        self._rag = rag
        self._graph = graph
        self._crypto = crypto

    async def remaining_today(self, user_id: int) -> int:
        since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        async with self._db.session() as session:
            used = await UsageRepository(session).count_today(user_id, since)
        return max(0, self._settings.daily_message_limit - used)

    def _model_config(self, credential: UserCredential) -> ModelConfig:
        try:
            api_key = self._crypto.decrypt(credential.api_key_encrypted)
        except DecryptionError as exc:
            raise ChatError(
                "No se pudo descifrar tu API key. Usa /config para guardarla de nuevo."
            ) from exc
        try:
            provider = Provider(credential.provider)
        except ValueError as exc:
            raise ChatError("Tu proveedor guardado no es válido. Usa /config.") from exc
        if provider is Provider.OPENAI_COMPATIBLE and not credential.base_url:
            raise ChatError("Falta configurar la URL base del proveedor. Usa /config.")
        try:
            return ModelConfig(
                provider=provider,
                api_key=api_key,
                model=credential.model,
                base_url=credential.base_url,
                temperature=credential.temperature,
                max_tokens=credential.max_tokens,
            )
        except CredentialError as exc:
            raise ChatError(str(exc)) from exc

    async def _build_context(
        self, *, user_id: int, credential: UserCredential
    ) -> AgentContext:
        model_config = self._model_config(credential)
        async with self._db.session() as session:
            has_documents = await DocumentRepository(session).count_ready_for_user(user_id) > 0
        return AgentContext(
            user_id=user_id,
            model_config=model_config,
            db=self._db,
            rag=self._rag,
            settings=self._settings,
            has_documents=has_documents,
        )

    async def delete_thread(self, thread_id: str) -> None:
        """Remove persisted checkpoint state for a deleted conversation."""
        checkpointer = getattr(self._graph, "checkpointer", None)
        deleter = getattr(checkpointer, "adelete_thread", None)
        if deleter is None:
            logger.warning(
                "Checkpointer does not support deleting threads; state for %s was kept",
                thread_id,
            )
            return
        await deleter(thread_id)

    async def stream_reply(
        self,
        *,
        user_id: int,
        credential: UserCredential,
        thread_id: str,
        text: str,
    ) -> AsyncIterator[str]:
        """Yield reply fragments for one user message and log usage afterwards."""
        context = await self._build_context(user_id=user_id, credential=credential)
        config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}
        started = time.perf_counter()
        failed: str | None = None

        try:
            async for chunk, metadata in self._graph.astream(
                {"messages": [HumanMessage(content=text)]},
                config=config,
                context=context,
                stream_mode="messages",
            ):
                if metadata.get("langgraph_node") != "assistant":
                    continue
                if isinstance(chunk, AIMessage):
                    piece = message_text(chunk)
                    if piece:
                        yield piece
        except ChatError:
            failed = "chat_error"
            raise
        except Exception as exc:  # noqa: BLE001 - map every provider failure
            failed = f"{type(exc).__name__}: {exc}"[:500]
            raise ChatError(describe_provider_error(exc)) from exc
        finally:
            await self._record_usage(
                user_id=user_id,
                model=context.model_config.model,
                config=config,
                latency_ms=int((time.perf_counter() - started) * 1000),
                failed=failed,
            )

    async def _record_usage(
        self,
        *,
        user_id: int,
        model: str,
        config: dict[str, Any],
        latency_ms: int,
        failed: str | None,
    ) -> None:
        prompt_tokens = completion_tokens = 0
        if failed is None:
            try:
                snapshot = await self._graph.aget_state(config)
                messages = snapshot.values.get("messages") or []
                for message in reversed(messages):
                    if isinstance(message, AIMessage):
                        usage = message.usage_metadata
                        if usage:
                            prompt_tokens = int(usage.get("input_tokens", 0))
                            completion_tokens = int(usage.get("output_tokens", 0))
                        break
            except Exception:  # noqa: BLE001 - usage accounting must never break the reply
                logger.debug("Could not read usage metadata", exc_info=True)
        try:
            async with self._db.session() as session:
                await UsageRepository(session).log(
                    user_id=user_id,
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=latency_ms,
                    ok=failed is None,
                    error=failed,
                )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to write usage log")
