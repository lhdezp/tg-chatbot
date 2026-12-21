from __future__ import annotations

import asyncio
import logging
import math
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import BaseFilter, Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.core.crypto import DecryptionError, SecretBox
from app.db.repositories import ConversationRepository, CredentialRepository
from app.db.session import Database
from app.llm.providers import Provider
from app.services.chat import ChatError, ChatService
from app.services.transcription import TranscriptionError, transcribe_audio
from app.telegram.keyboards import (
    conversation_actions_keyboard,
    conversation_delete_confirm_keyboard,
    conversations_keyboard,
)
from app.telegram.middlewares import Actor
from app.telegram.texts import t

logger = logging.getLogger(__name__)

router = Router(name="chat")

MAX_MESSAGE_CHARS = 4096
STREAM_CHUNK_CHARS = 3900
STREAM_EDIT_INTERVAL = 1.2
MAX_VOICE_SECONDS = 300
MAX_CONVERSATION_TITLE = 120


class ConversationFlow(StatesGroup):
    rename = State()


class _SelectConversationFilter(BaseFilter):
    async def __call__(self, callback: CallbackQuery) -> bool:
        data = callback.data or ""
        if data == "conv:close":
            return True
        return data.startswith("conv:") and data.removeprefix("conv:").isdigit()


_user_locks: dict[int, asyncio.Lock] = {}
_last_chat_at: dict[int, float] = {}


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


async def _claim_chat_slot(
    message: Message, actor: Actor, settings: Settings
) -> asyncio.Lock | None:
    """Acquire the per-user chat lock and enforce the minimum cooldown."""
    lock = _user_locks.setdefault(actor.id, asyncio.Lock())
    if lock.locked():
        await message.answer(t(actor.language, "chat_busy"))
        return None
    await lock.acquire()
    now = time.monotonic()
    cooldown = max(0.0, settings.message_cooldown_seconds)
    last = _last_chat_at.get(actor.id)
    if cooldown > 0 and last is not None and now - last < cooldown:
        remaining = max(1, math.ceil(cooldown - (now - last)))
        await message.answer(t(actor.language, "chat_cooldown", seconds=remaining))
        lock.release()
        return None
    _last_chat_at[actor.id] = now
    return lock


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


@router.callback_query(_SelectConversationFilter())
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
        t(actor.language, "chat_conversation_active", title=title),
        reply_markup=conversation_actions_keyboard(actor.language, conversation_id),
    )


@router.callback_query(F.data.startswith("conv:actions:"))
async def show_conversation_actions(
    callback: CallbackQuery, actor: Actor, db: Database
) -> None:
    await callback.answer()
    try:
        conversation_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        return
    async with db.session() as session:
        conversation = await ConversationRepository(session).get(
            conversation_id, actor.id
        )
        title = conversation.title if conversation is not None else None
    if title is None:
        await callback.message.edit_text(t(actor.language, "cancelled"))
        return
    await callback.message.edit_text(
        t(actor.language, "chat_conversation_active", title=title),
        reply_markup=conversation_actions_keyboard(actor.language, conversation_id),
    )


@router.callback_query(F.data.startswith("conv:rename:"))
async def start_rename_conversation(
    callback: CallbackQuery,
    actor: Actor,
    state: FSMContext,
    db: Database,
) -> None:
    try:
        conversation_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
        return
    await callback.answer()
    async with db.session() as session:
        conversation = await ConversationRepository(session).get(
            conversation_id, actor.id
        )
        title = conversation.title if conversation is not None else None
    if title is None:
        await callback.message.edit_text(t(actor.language, "cancelled"))
        return
    await state.set_state(ConversationFlow.rename)
    await state.update_data(conversation_id=conversation_id)
    await callback.message.edit_text(
        t(
            actor.language,
            "chat_ask_rename",
            title=title,
            max=MAX_CONVERSATION_TITLE,
        )
    )


@router.message(StateFilter(ConversationFlow.rename), F.text, ~F.text.startswith("/"))
async def enter_conversation_title(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    data = await state.get_data()
    conversation_id = data.get("conversation_id")
    if not isinstance(conversation_id, int):
        await state.clear()
        return
    title = " ".join((message.text or "").split())
    if not title or len(title) > MAX_CONVERSATION_TITLE:
        await message.answer(
            t(actor.language, "chat_rename_invalid", max=MAX_CONVERSATION_TITLE)
        )
        return
    async with db.session() as session:
        renamed = await ConversationRepository(session).rename(
            conversation_id, actor.id, title
        )
    await state.clear()
    if not renamed:
        await message.answer(t(actor.language, "cancelled"))
        return
    await message.answer(t(actor.language, "chat_renamed", title=title))


@router.callback_query(F.data.startswith("conv:delete:"))
async def confirm_delete_conversation(
    callback: CallbackQuery, actor: Actor, db: Database
) -> None:
    try:
        conversation_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
        return
    await callback.answer()
    async with db.session() as session:
        conversation = await ConversationRepository(session).get(
            conversation_id, actor.id
        )
        title = conversation.title if conversation is not None else None
    if title is None:
        await callback.message.edit_text(t(actor.language, "cancelled"))
        return
    await callback.message.edit_text(
        t(actor.language, "chat_confirm_delete", title=title),
        reply_markup=conversation_delete_confirm_keyboard(
            actor.language, conversation_id
        ),
    )


@router.callback_query(F.data.startswith("conv:delete_ok:"))
async def delete_conversation(
    callback: CallbackQuery, actor: Actor, db: Database, chat: ChatService
) -> None:
    try:
        conversation_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
        return
    await callback.answer()
    async with db.session() as session:
        repo = ConversationRepository(session)
        conversation = await repo.get(conversation_id, actor.id)
        if conversation is None:
            thread_id = None
            deleted = False
        else:
            thread_id = conversation.thread_id
            deleted = await repo.delete(conversation_id, actor.id)
    if not deleted:
        await callback.message.edit_text(t(actor.language, "cancelled"))
        return
    if thread_id:
        try:
            await chat.delete_thread(thread_id)
        except Exception:  # noqa: BLE001 - cleanup must not block deletion
            logger.exception("Could not delete checkpoint thread %s", thread_id)
    await callback.message.edit_text(t(actor.language, "chat_deleted"))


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
    slot_held: bool = False,
) -> None:
    if not text:
        return

    lock: asyncio.Lock | None = None
    if not slot_held:
        lock = await _claim_chat_slot(message, actor, settings)
        if lock is None:
            return
    try:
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
                    await repo.rename(conversation.id, actor.id, text[:60])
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
    finally:
        if lock is not None:
            lock.release()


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
    lock = await _claim_chat_slot(message, actor, settings)
    if lock is None:
        return
    try:
        async with db.session() as session:
            credential = await CredentialRepository(session).get(actor.id)
        if credential is None:
            await message.answer(t(actor.language, "chat_needs_credentials"))
            return
        if (
            credential.provider != Provider.OPENAI_COMPATIBLE.value
            or not credential.base_url
        ):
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
            slot_held=True,
        )
    finally:
        lock.release()
