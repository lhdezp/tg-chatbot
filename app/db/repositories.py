from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.db.models import (
    Broadcast,
    BroadcastDelivery,
    BroadcastStatus,
    Conversation,
    Document,
    DocumentChunk,
    DocumentStatus,
    Role,
    SupportMessage,
    SupportTicket,
    TicketStatus,
    UsageLog,
    User,
    UserCredential,
)

_KEYWORD_WORD_RE = re.compile(r"\w+", re.UNICODE)
_MAX_KEYWORD_TERMS = 8
_MIN_KEYWORD_TERM_LENGTH = 3


def _keyword_terms(query: str) -> list[str]:
    terms: list[str] = []
    for word in _KEYWORD_WORD_RE.findall(query.lower()):
        if len(word) < _MIN_KEYWORD_TERM_LENGTH or word in terms:
            continue
        terms.append(word)
        if len(terms) >= _MAX_KEYWORD_TERMS:
            break
    return terms


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)

    async def get_or_create(
        self,
        *,
        user_id: int,
        username: str | None,
        first_name: str,
        language_code: str,
    ) -> User:
        stmt = pg_insert(User).values(
            id=user_id,
            username=username,
            first_name=first_name,
            language_code=language_code,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[User.id],
            set_={
                "username": username,
                "first_name": first_name,
                "language_code": language_code,
            },
        )
        await self.session.execute(stmt)
        user = await self.session.get(User, user_id)
        assert user is not None
        return user

    async def touch(self, user_id: int) -> None:
        await self.session.execute(
            update(User).where(User.id == user_id).values(last_seen_at=func.now())
        )

    async def set_blocked(self, user_id: int, blocked: bool) -> bool:
        result = await self.session.execute(
            update(User).where(User.id == user_id).values(is_blocked=blocked)
        )
        return bool(result.rowcount)

    async def set_role(self, user_id: int, role: str) -> bool:
        result = await self.session.execute(
            update(User).where(User.id == user_id).values(role=role)
        )
        return bool(result.rowcount)

    async def admin_ids(self) -> list[int]:
        result = await self.session.scalars(
            select(User.id).where(User.role == Role.ADMIN.value)
        )
        return list(result)

    async def list_recent(self, limit: int = 10) -> list[User]:
        result = await self.session.scalars(
            select(User).order_by(User.last_seen_at.desc()).limit(limit)
        )
        return list(result)

    async def count(self) -> int:
        return int(await self.session.scalar(select(func.count()).select_from(User)) or 0)

    async def count_active_since(self, since: datetime) -> int:
        return int(
            await self.session.scalar(
                select(func.count()).select_from(User).where(User.last_seen_at >= since)
            )
            or 0
        )

    async def broadcast_recipient_ids(self) -> list[int]:
        result = await self.session.scalars(
            select(User.id).where(User.is_blocked.is_(False))
        )
        return list(result)


class CredentialRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: int) -> UserCredential | None:
        return await self.session.get(UserCredential, user_id)

    async def save(
        self,
        user_id: int,
        *,
        provider: str,
        base_url: str | None,
        api_key_encrypted: str,
        api_key_hint: str,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> UserCredential:
        stmt = pg_insert(UserCredential).values(
            user_id=user_id,
            provider=provider,
            base_url=base_url,
            api_key_encrypted=api_key_encrypted,
            api_key_hint=api_key_hint,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[UserCredential.user_id],
            set_={
                "provider": provider,
                "base_url": base_url,
                "api_key_encrypted": api_key_encrypted,
                "api_key_hint": api_key_hint,
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "updated_at": func.now(),
            },
        )
        await self.session.execute(stmt)
        credential = await self.session.get(UserCredential, user_id)
        assert credential is not None
        return credential

    async def update_model(self, user_id: int, model: str) -> bool:
        result = await self.session.execute(
            update(UserCredential)
            .where(UserCredential.user_id == user_id)
            .values(model=model, updated_at=func.now())
        )
        return bool(result.rowcount)

    async def update_generation(
        self,
        user_id: int,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> bool:
        values: dict[str, object] = {"updated_at": func.now()}
        if temperature is not None:
            values["temperature"] = temperature
        if max_tokens is not None:
            values["max_tokens"] = max_tokens
        result = await self.session.execute(
            update(UserCredential)
            .where(UserCredential.user_id == user_id)
            .values(**values)
        )
        return bool(result.rowcount)

    async def delete(self, user_id: int) -> bool:
        result = await self.session.execute(
            delete(UserCredential).where(UserCredential.user_id == user_id)
        )
        return bool(result.rowcount)


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        user_id: int,
        filename: str,
        mime: str | None,
        size_bytes: int,
        sha256: str,
        content: bytes | None = None,
    ) -> Document:
        document = Document(
            user_id=user_id,
            filename=filename[:255],
            mime=mime,
            size_bytes=size_bytes,
            sha256=sha256,
            content=content,
        )
        self.session.add(document)
        await self.session.flush()
        return document

    async def get(self, document_id: int, user_id: int) -> Document | None:
        return await self.session.scalar(
            select(Document).where(Document.id == document_id, Document.user_id == user_id)
        )

    async def get_for_indexing(self, document_id: int, user_id: int) -> Document | None:
        return await self.session.scalar(
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .options(undefer(Document.content))
        )

    async def list_for_user(self, user_id: int) -> list[Document]:
        result = await self.session.scalars(
            select(Document).where(Document.user_id == user_id).order_by(Document.id.desc())
        )
        return list(result)

    async def count_for_user(self, user_id: int) -> int:
        return int(
            await self.session.scalar(
                select(func.count()).select_from(Document).where(Document.user_id == user_id)
            )
            or 0
        )

    async def count_ready_for_user(self, user_id: int) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.user_id == user_id, Document.status == "ready")
            )
            or 0
        )

    async def count_ready(self) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.status == "ready")
            )
            or 0
        )

    async def set_status(
        self,
        document_id: int,
        status: str,
        *,
        error: str | None = None,
        chunks_count: int | None = None,
    ) -> None:
        values: dict[str, object] = {"status": status, "error": error}
        if chunks_count is not None:
            values["chunks_count"] = chunks_count
        await self.session.execute(
            update(Document).where(Document.id == document_id).values(**values)
        )

    async def delete(self, document_id: int, user_id: int) -> bool:
        result = await self.session.execute(
            delete(Document).where(Document.id == document_id, Document.user_id == user_id)
        )
        return bool(result.rowcount)


@dataclass(frozen=True)
class ChunkMatch:
    content: str
    document_id: int
    filename: str
    chunk_index: int
    score: float


class ChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_for_document(
        self,
        *,
        document_id: int,
        user_id: int,
        chunks: list[tuple[int, str, int, list[float]]],
    ) -> int:
        await self.session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )
        if not chunks:
            return 0
        self.session.add_all(
            [
                DocumentChunk(
                    document_id=document_id,
                    user_id=user_id,
                    chunk_index=index,
                    content=content,
                    tokens=tokens,
                    embedding=embedding,
                )
                for index, content, tokens, embedding in chunks
            ]
        )
        await self.session.flush()
        return len(chunks)

    async def search(
        self,
        *,
        user_id: int,
        embedding: list[float],
        limit: int,
        min_score: float,
    ) -> list[ChunkMatch]:
        distance = DocumentChunk.embedding.cosine_distance(embedding)
        stmt = (
            select(
                DocumentChunk.content,
                DocumentChunk.document_id,
                DocumentChunk.chunk_index,
                Document.filename,
                distance.label("distance"),
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.user_id == user_id,
                Document.user_id == user_id,
                Document.status == DocumentStatus.READY.value,
                DocumentChunk.embedding.is_not(None),
                distance <= 1.0 - min_score,
            )
            .order_by(distance)
            .limit(limit)
        )
        rows = (await self.session.execute(stmt)).all()
        return [
            ChunkMatch(
                content=row.content,
                document_id=row.document_id,
                filename=row.filename,
                chunk_index=row.chunk_index,
                score=1.0 - float(row.distance),
            )
            for row in rows
        ]

    async def search_keyword(
        self,
        *,
        user_id: int,
        query: str,
        limit: int,
        min_score: float,
    ) -> list[ChunkMatch]:
        """Search chunks by trigram similarity of the query terms (pg_trgm)."""
        terms = _keyword_terms(query)
        if not terms:
            return []
        score = func.greatest(
            *(func.word_similarity(term, DocumentChunk.content) for term in terms)
        )
        like_filters = [
            DocumentChunk.content.ilike(f"%{_escape_like(term)}%", escape="\\")
            for term in terms
        ]
        stmt = (
            select(
                DocumentChunk.content,
                DocumentChunk.document_id,
                DocumentChunk.chunk_index,
                Document.filename,
                score.label("score"),
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.user_id == user_id,
                Document.user_id == user_id,
                Document.status == DocumentStatus.READY.value,
                or_(*like_filters),
                score >= min_score,
            )
            .order_by(score.desc())
            .limit(limit)
        )
        rows = (await self.session.execute(stmt)).all()
        return [
            ChunkMatch(
                content=row.content,
                document_id=row.document_id,
                filename=row.filename,
                chunk_index=row.chunk_index,
                score=float(row.score),
            )
            for row in rows
        ]

    async def count_for_user(self, user_id: int) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(DocumentChunk)
                .where(DocumentChunk.user_id == user_id)
            )
            or 0
        )


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, user_id: int, title: str = "Nueva conversación") -> Conversation:
        conversation = Conversation(user_id=user_id, title=title[:120])
        self.session.add(conversation)
        await self.session.flush()
        return conversation

    async def get(self, conversation_id: int, user_id: int) -> Conversation | None:
        return await self.session.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user_id
            )
        )

    async def latest_for_user(self, user_id: int) -> Conversation | None:
        return await self.session.scalar(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.last_activity_at.desc(), Conversation.id.desc())
            .limit(1)
        )

    async def list_for_user(self, user_id: int, limit: int = 10) -> list[Conversation]:
        result = await self.session.scalars(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.last_activity_at.desc(), Conversation.id.desc())
            .limit(limit)
        )
        return list(result)

    async def touch(self, conversation_id: int) -> None:
        await self.session.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(last_activity_at=func.now())
        )

    async def rename(self, conversation_id: int, user_id: int, title: str) -> bool:
        result = await self.session.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
            .values(title=title[:120])
        )
        return bool(result.rowcount)

    async def delete(self, conversation_id: int, user_id: int) -> bool:
        result = await self.session.execute(
            delete(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )
        return bool(result.rowcount)

    async def count_all(self) -> int:
        return int(
            await self.session.scalar(select(func.count()).select_from(Conversation)) or 0
        )


class SupportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create_open_ticket(self, user_id: int) -> SupportTicket:
        ticket = await self.session.scalar(
            select(SupportTicket)
            .where(
                SupportTicket.user_id == user_id,
                SupportTicket.status != TicketStatus.CLOSED.value,
            )
            .order_by(SupportTicket.id.desc())
            .limit(1)
        )
        if ticket is not None:
            return ticket
        ticket = SupportTicket(user_id=user_id)
        self.session.add(ticket)
        await self.session.flush()
        return ticket

    async def get(self, ticket_id: int) -> SupportTicket | None:
        return await self.session.get(SupportTicket, ticket_id)

    async def add_message(
        self, *, ticket_id: int, author: str, author_id: int | None, text: str
    ) -> SupportMessage:
        message = SupportMessage(
            ticket_id=ticket_id, author=author, author_id=author_id, text=text
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def set_status(self, ticket_id: int, status: TicketStatus) -> None:
        values: dict[str, object] = {"status": status.value, "updated_at": func.now()}
        if status is TicketStatus.CLOSED:
            values["closed_at"] = func.now()
        await self.session.execute(
            update(SupportTicket).where(SupportTicket.id == ticket_id).values(**values)
        )

    async def list_tickets(self, statuses: list[str], limit: int = 20) -> list[SupportTicket]:
        result = await self.session.scalars(
            select(SupportTicket)
            .where(SupportTicket.status.in_(statuses))
            .order_by(SupportTicket.updated_at.desc())
            .limit(limit)
        )
        return list(result)

    async def list_messages(self, ticket_id: int, limit: int = 50) -> list[SupportMessage]:
        result = await self.session.scalars(
            select(SupportMessage)
            .where(SupportMessage.ticket_id == ticket_id)
            .order_by(SupportMessage.id.desc())
            .limit(limit)
        )
        return list(reversed(list(result)))

    async def count_open(self) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(SupportTicket)
                .where(SupportTicket.status != TicketStatus.CLOSED.value)
            )
            or 0
        )


class BroadcastRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        admin_id: int,
        text: str,
        total: int,
        scheduled_at: datetime | None = None,
        admin_chat_id: int | None = None,
    ) -> Broadcast:
        broadcast = Broadcast(
            admin_id=admin_id,
            text=text,
            total=total,
            scheduled_at=scheduled_at,
            admin_chat_id=admin_chat_id,
        )
        self.session.add(broadcast)
        await self.session.flush()
        return broadcast

    async def get(self, broadcast_id: int) -> Broadcast | None:
        return await self.session.get(Broadcast, broadcast_id)

    async def set_notification_target(
        self, broadcast_id: int, *, admin_chat_id: int, status_message_id: int
    ) -> None:
        await self.session.execute(
            update(Broadcast)
            .where(Broadcast.id == broadcast_id)
            .values(admin_chat_id=admin_chat_id, status_message_id=status_message_id)
        )

    async def update_progress(self, broadcast_id: int, *, sent: int, failed: int) -> None:
        await self.session.execute(
            update(Broadcast)
            .where(Broadcast.id == broadcast_id)
            .values(sent=sent, failed=failed, status=BroadcastStatus.RUNNING.value)
        )

    async def finish(
        self,
        broadcast_id: int,
        *,
        sent: int,
        failed: int,
        status: BroadcastStatus = BroadcastStatus.DONE,
        error: str | None = None,
    ) -> None:
        await self.session.execute(
            update(Broadcast)
            .where(Broadcast.id == broadcast_id)
            .values(
                sent=sent,
                failed=failed,
                status=status.value,
                error=error,
                finished_at=func.now(),
            )
        )

    async def is_cancel_requested(self, broadcast_id: int) -> bool:
        value = await self.session.scalar(
            select(Broadcast.cancel_requested).where(Broadcast.id == broadcast_id)
        )
        return bool(value)

    async def request_cancel(self, broadcast_id: int) -> str | None:
        """Flag a running broadcast for cancellation or cancel a pending one.

        Returns the status the broadcast had before the request, or None if it
        does not exist.
        """
        broadcast = await self.get(broadcast_id)
        if broadcast is None:
            return None
        previous = broadcast.status
        if previous not in (
            BroadcastStatus.PENDING.value,
            BroadcastStatus.RUNNING.value,
        ):
            return previous
        values: dict[str, object] = {"cancel_requested": True}
        if previous == BroadcastStatus.PENDING.value:
            values["status"] = BroadcastStatus.CANCELLED.value
            values["finished_at"] = func.now()
        await self.session.execute(
            update(Broadcast)
            .where(Broadcast.id == broadcast_id, Broadcast.status == previous)
            .values(**values)
        )
        return previous

    async def claim_due(self, now: datetime) -> list[Broadcast]:
        """Claim scheduled broadcasts whose time has come (single runner)."""
        due_ids = list(
            await self.session.scalars(
                select(Broadcast.id)
                .where(
                    Broadcast.status == BroadcastStatus.PENDING.value,
                    Broadcast.scheduled_at.is_not(None),
                    Broadcast.scheduled_at <= now,
                    Broadcast.cancel_requested.is_(False),
                )
                .with_for_update(skip_locked=True)
            )
        )
        if not due_ids:
            return []
        await self.session.execute(
            update(Broadcast)
            .where(Broadcast.id.in_(due_ids))
            .values(status=BroadcastStatus.RUNNING.value)
            .execution_options(synchronize_session=False)
        )
        result = await self.session.scalars(
            select(Broadcast).where(Broadcast.id.in_(due_ids))
        )
        return list(result)

    async def fail_interrupted(self) -> int:
        """Mark broadcasts left unfinished by a previous process as failed."""
        result = await self.session.execute(
            update(Broadcast)
            .where(
                or_(
                    Broadcast.status == BroadcastStatus.RUNNING.value,
                    Broadcast.status == BroadcastStatus.PENDING.value,
                ),
                or_(
                    Broadcast.scheduled_at.is_(None),
                    Broadcast.status == BroadcastStatus.RUNNING.value,
                ),
            )
            .values(
                status=BroadcastStatus.FAILED.value,
                error="Interrupted before completion",
                finished_at=func.now(),
            )
        )
        return int(result.rowcount or 0)

    async def add_deliveries(
        self, broadcast_id: int, deliveries: list[tuple[int, bool, str | None]]
    ) -> None:
        if not deliveries:
            return
        await self.session.execute(
            pg_insert(BroadcastDelivery).values(
                [
                    {"broadcast_id": broadcast_id, "user_id": user_id, "ok": ok, "error": error}
                    for user_id, ok, error in deliveries
                ]
            )
        )


class UsageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def log(
        self,
        *,
        user_id: int,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: int,
        ok: bool,
        error: str | None = None,
    ) -> None:
        self.session.add(
            UsageLog(
                user_id=user_id,
                model=model[:128],
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                ok=ok,
                error=error[:256] if error else None,
            )
        )

    async def count_today(self, user_id: int, since: datetime) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(UsageLog)
                .where(
                    UsageLog.user_id == user_id,
                    UsageLog.created_at >= since,
                    UsageLog.ok.is_(True),
                )
            )
            or 0
        )

    async def count_all_today(self, since: datetime) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(UsageLog)
                .where(UsageLog.created_at >= since, UsageLog.ok.is_(True))
            )
            or 0
        )
