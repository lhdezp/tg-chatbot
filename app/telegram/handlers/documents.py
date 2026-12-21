from __future__ import annotations

import hashlib
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.db.models import Document, DocumentStatus
from app.db.repositories import DocumentRepository
from app.db.session import Database
from app.rag.loaders import is_supported
from app.rag.vector_store import RagService
from app.services.background import schedule_background
from app.services.documents import index_document_job
from app.telegram.keyboards import documents_keyboard
from app.telegram.middlewares import Actor
from app.telegram.texts import t

logger = logging.getLogger(__name__)

router = Router(name="documents")


def _status_label(language: str, document: Document) -> str:
    if document.status == DocumentStatus.READY:
        return t(language, "docs_status_ready")
    if document.status == DocumentStatus.PENDING:
        return t(language, "docs_status_pending")
    if document.status == DocumentStatus.INDEXING:
        return t(language, "docs_status_indexing")
    return t(language, "docs_status_failed", error=(document.error or "")[:60])


@router.message(Command("documentos"))
async def cmd_documents(message: Message, actor: Actor, db: Database) -> None:
    async with db.session() as session:
        documents = await DocumentRepository(session).list_for_user(actor.id)
    if not documents:
        await message.answer(t(actor.language, "docs_empty"))
        return
    lines = [t(actor.language, "docs_header")]
    for document in documents:
        lines.append(
            t(
                actor.language,
                "docs_line",
                id=document.id,
                filename=document.filename,
                status=_status_label(actor.language, document),
                chunks=document.chunks_count,
            )
        )
    await message.answer(
        "\n".join(lines),
        reply_markup=documents_keyboard(
            actor.language,
            [
                (document.id, document.filename, document.status)
                for document in documents
            ],
        ),
    )


@router.callback_query(F.data.startswith("doc:retry:"))
async def retry_document(
    callback: CallbackQuery, actor: Actor, db: Database, rag: RagService
) -> None:
    try:
        document_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
        return
    async with db.session() as session:
        repo = DocumentRepository(session)
        document = await repo.get_for_indexing(document_id, actor.id)
        if document is None:
            await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
            return
        if document.status in (
            DocumentStatus.PENDING.value,
            DocumentStatus.INDEXING.value,
        ):
            await callback.answer(
                t(actor.language, "docs_retry_busy"), show_alert=True
            )
            return
        data = document.content
        filename = document.filename
        if not data:
            await callback.answer(
                t(actor.language, "docs_retry_no_content"), show_alert=True
            )
            return
        await repo.set_status(
            document_id,
            DocumentStatus.PENDING.value,
            error=None,
            chunks_count=0,
        )
    await callback.answer()
    await callback.message.answer(
        t(actor.language, "docs_retry_started", filename=filename)
    )
    schedule_background(
        index_document_job(
            bot=callback.bot,
            db=db,
            rag=rag,
            document_id=document_id,
            user_id=actor.id,
            chat_id=actor.id,
            filename=filename,
            data=data,
            language=actor.language,
        )
    )


@router.callback_query(F.data.startswith("doc:del:"))
async def delete_document(
    callback: CallbackQuery, actor: Actor, db: Database
) -> None:
    await callback.answer()
    try:
        document_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        return
    async with db.session() as session:
        deleted = await DocumentRepository(session).delete(document_id, actor.id)
    await callback.message.edit_text(
        t(actor.language, "docs_deleted" if deleted else "cancelled")
    )


@router.callback_query(F.data == "doc:close")
async def close_documents(callback: CallbackQuery, actor: Actor) -> None:
    await callback.answer()
    await callback.message.edit_text(t(actor.language, "list_closed"))


@router.message(F.document)
async def handle_document(
    message: Message,
    actor: Actor,
    db: Database,
    settings: Settings,
    rag: RagService,
) -> None:
    document = message.document
    if document is None:
        return
    filename = (document.file_name or "documento").strip() or "documento"
    if not is_supported(filename):
        await message.answer(t(actor.language, "docs_unsupported"))
        return
    size = document.file_size or 0
    max_bytes = settings.max_document_size_mb * 1024 * 1024
    if size > max_bytes:
        await message.answer(
            t(actor.language, "docs_too_large", mb=settings.max_document_size_mb)
        )
        return

    async with db.session() as session:
        count = await DocumentRepository(session).count_for_user(actor.id)
    if count >= settings.max_documents_per_user:
        await message.answer(
            t(
                actor.language,
                "docs_too_many",
                max=settings.max_documents_per_user,
            )
        )
        return

    try:
        buffer = await message.bot.download(document.file_id)
        data = buffer.read() if buffer is not None else b""
    except Exception:  # noqa: BLE001
        logger.exception("Failed to download document from Telegram")
        data = b""
    if not data:
        await message.answer(t(actor.language, "docs_download_failed"))
        return
    if len(data) > max_bytes:
        await message.answer(
            t(actor.language, "docs_too_large", mb=settings.max_document_size_mb)
        )
        return

    try:
        async with db.session() as session:
            created = await DocumentRepository(session).create(
                user_id=actor.id,
                filename=filename,
                mime=document.mime_type,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                content=data,
            )
            document_id = created.id
    except Exception:  # noqa: BLE001
        logger.exception("Failed to create document row")
        await message.answer(t(actor.language, "docs_download_failed"))
        return

    await message.answer(t(actor.language, "docs_received", filename=filename))
    schedule_background(
        index_document_job(
            bot=message.bot,
            db=db,
            rag=rag,
            document_id=document_id,
            user_id=actor.id,
            chat_id=message.chat.id,
            filename=filename,
            data=data,
            language=actor.language,
        )
    )
