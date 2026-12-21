from __future__ import annotations

import logging
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.core.crypto import DecryptionError, SecretBox
from app.db.repositories import ConversationRepository, CredentialRepository
from app.db.session import Database
from app.llm.providers import Provider
from app.services.chat import ChatError, ChatService
from app.services.transcription import TranscriptionError, transcribe_audio
from app.telegram.keyboards import conversations_keyboard
from app.telegram.middlewares import Actor
from app.telegram.texts import t

logger = logging.getLogger(__name__)

router = Router(name="chat")

MAX_MESSAGE_CHARS = 4096
STREAM_CHUNK_CHARS = 3900
STREAM_EDIT_INTERVAL = 1.2
MAX_VOICE_SECONDS = 300


def split_telegram_text(text: str, limit: int = STREAM_CHUNK_CHARS) -> list[str]:
    """Split a long reply into chunks, preferring line or space boundaries."""
    chunks: list[str] = []
    remaining = text.strip()
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = window.rfind("\n")
        if cut < limit // 2:
            cut = window.rfind(" ")
        if cut <= 0:
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks or [""]


async def _safe_edit(message: Message, text: str) -> None:
    try:
        await message.edit_text(text[:MAX_MESSAGE_CHARS])
    except TelegramBadRequest:
        pass  # message not modified or already deleted
    except TelegramAPIError as exc:
        logger.debug("Could not edit streamed message: %s", exc)


@router.message(Command("nuevo"))
async def cmd_new(
    message: Message, actor: Actor, db: Database, state: FSMContext
) -> None:
    await state.clear()
    async with db.session() as session:
        await ConversationRepository(session).create(
            actor.id, title=t(actor.language, "default_conversation_title")
        )
    await message.answer(t(actor.language, "chat_new_conversation"))


@router.message(Command("conversaciones"))
async def cmd_conversations(message: Message, actor: Actor, db: Database) -> None:
    async with db.session() as session:
        conversations = await ConversationRepository(session).list_for_user(
            actor.id, limit=10
        )
    if not conversations:
        await message.answer(t(actor.language, "chat_conversations_empty"))
        return
    items = [
        (
            conversation.id,
            conversation.title,
            conversation.last_activity_at.strftime("%d/%m %H:%M"),
        )
        for conversation in conversations
    ]
    await message.answer(
        t(actor.language, "chat_conversations_title"),
        reply_markup=conversations_keyboard(actor.language, items),
    )


@router.callback_query(F.data.startswith("conv:"))
async def select_conversation(
    callback: CallbackQuery, actor: Actor, db: Database
) -> None:
    await callback.answer()
    value = (callback.data or "").split(":", 1)[1]
    if value == "close":
        await callback.message.edit_text(t(actor.language, "list_closed"))
        return
    try:
        conversation_id = int(value)
    except ValueError:
        return
    async with db.session() as session:
        repo = ConversationRepository(session)
        conversation = await repo.get(conversation_id, actor.id)
        if conversation is None:
            await callback.message.edit_text(t(actor.language, "cancelled"))
            return
        await repo.touch(conversation_id)
        title = conversation.title
    await callback.message.edit_text(
        t(actor.language, "chat_conversation_active", title=title)
    )


@router.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def handle_text(
    message: Message,
    actor: Actor,
    db: Database,
    chat: ChatService,
    settings: Settings,
) -> None:
    await _process_text(
        message=message,
        actor=actor,
        db=db,
        chat=chat,
        settings=settings,
        text=(message.text or "").strip(),
    )


async def _process_text(
    *,
    message: Message,
    actor: Actor,
    db: Database,
    chat: ChatService,
    settings: Settings,
    text: str,
) -> None:
    if not text:
        return

    async with db.session() as session:
        credential = await CredentialRepository(session).get(actor.id)
        if credential is None:
            await message.answer(t(actor.language, "chat_needs_credentials"))
            return
        repo = ConversationRepository(session)
        default_title = t(actor.language, "default_conversation_title")
        conversation = await repo.latest_for_user(actor.id)
        if conversation is None:
            conversation = await repo.create(actor.id, title=text[:60])
        else:
            if conversation.title in (default_title, "Nueva conversación"):
                await repo.rename(conversation.id, text[:60])
            await repo.touch(conversation.id)
        thread_id = conversation.thread_id

    if await chat.remaining_today(actor.id) <= 0:
        await message.answer(
            t(
                actor.language,
                "chat_quota_exceeded",
                limit=settings.daily_message_limit,
            )
        )
        return

    placeholder = await message.answer(t(actor.language, "chat_thinking"))
    accumulated = ""
    last_edit_at = 0.0
    try:
        async for piece in chat.stream_reply(
            user_id=actor.id,
            credential=credential,
            thread_id=thread_id,
            text=text,
        ):
            accumulated += piece
            now = time.monotonic()
            if now - last_edit_at >= STREAM_EDIT_INTERVAL:
                last_edit_at = now
                await _safe_edit(placeholder, accumulated + "▍")
    except ChatError as exc:
        await _safe_edit(placeholder, f"⚠️ {exc.message}")
        return

    if not accumulated.strip():
        await _safe_edit(placeholder, t(actor.language, "chat_empty_reply"))
        return

    chunks = split_telegram_text(accumulated)
    await _safe_edit(placeholder, chunks[0])
    for extra in chunks[1:]:
        await message.answer(extra)


@router.message(StateFilter(None), F.voice)
async def handle_voice(
    message: Message,
    actor: Actor,
    db: Database,
    chat: ChatService,
    settings: Settings,
    crypto: SecretBox,
) -> None:
    voice = message.voice
    if voice is None:
        return
    async with db.session() as session:
        credential = await CredentialRepository(session).get(actor.id)
    if credential is None:
        await message.answer(t(actor.language, "chat_needs_credentials"))
        return
    if credential.provider != Provider.OPENAI_COMPATIBLE.value or not credential.base_url:
        await message.answer(t(actor.language, "chat_transcription_unsupported"))
        return
    if voice.duration > MAX_VOICE_SECONDS:
        await message.answer(t(actor.language, "chat_voice_too_long"))
        return

    status = await message.answer(t(actor.language, "chat_transcribing"))
    try:
        api_key = crypto.decrypt(credential.api_key_encrypted)
    except DecryptionError:
        await _safe_edit(status, t(actor.language, "credential_decrypt_error"))
        return

    try:
        buffer = await message.bot.download(voice.file_id)
        audio = buffer.read() if buffer is not None else b""
        if not audio:
            raise TranscriptionError(t(actor.language, "chat_transcription_failed"))
        text = await transcribe_audio(credential, api_key, audio)
    except TranscriptionError as exc:
        await _safe_edit(status, str(exc))
        return
    except Exception:  # noqa: BLE001
        logger.exception("Voice download or transcription failed")
        await _safe_edit(status, t(actor.language, "chat_transcription_failed"))
        return

    await status.delete()
    await _process_text(
        message=message,
        actor=actor,
        db=db,
        chat=chat,
        settings=settings,
        text=text,
    )
