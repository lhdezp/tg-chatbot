from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.db.models import BroadcastStatus, Role
from app.db.repositories import (
    BroadcastRepository,
    ConversationRepository,
    DocumentRepository,
    SupportRepository,
    UsageRepository,
    UserRepository,
)
from app.db.session import Database
from app.services.background import schedule_background
from app.services.broadcast import request_broadcast_cancel, run_broadcast
from app.telegram.keyboards import (
    broadcast_cancel_keyboard,
    broadcast_confirm_keyboard,
    markup,
)
from app.telegram.middlewares import Actor
from app.telegram.texts import t

logger = logging.getLogger(__name__)

router = Router(name="admin")

MAX_BROADCAST_CHARS = 4096


class BroadcastFlow(StatesGroup):
    text = State()
    confirm = State()
    schedule_at = State()


def _parse_schedule(raw: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _parse_user_id(message: Message) -> int | None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        return None
    return int(parts[1].strip())


@router.message(Command("admin"))
async def cmd_admin(message: Message, actor: Actor) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    await message.answer(t(actor.language, "admin_menu"))


@router.message(Command("stats"))
async def cmd_stats(
    message: Message, actor: Actor, db: Database
) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    now = datetime.now(UTC)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    async with db.session() as session:
        users = await UserRepository(session).count()
        active = await UserRepository(session).count_active_since(
            now - timedelta(hours=24)
        )
        conversations = await ConversationRepository(session).count_all()
        documents = await DocumentRepository(session).count_ready()
        messages_today = await UsageRepository(session).count_all_today(today)
        tickets = await SupportRepository(session).count_open()
    await message.answer(
        t(
            actor.language,
            "admin_stats",
            users=users,
            active=active,
            conversations=conversations,
            documents=documents,
            messages_today=messages_today,
            tickets=tickets,
        )
    )


@router.message(Command("usuarios"))
async def cmd_users(
    message: Message, actor: Actor, db: Database, settings: Settings
) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    async with db.session() as session:
        users = await UserRepository(session).list_recent(limit=10)
    if not users:
        await message.answer(t(actor.language, "admin_users_header"))
        return
    lines = [t(actor.language, "admin_users_header")]
    for user in users:
        status = t(
            actor.language,
            "admin_user_blocked" if user.is_blocked else "admin_user_active",
        )
        is_admin = user.role == Role.ADMIN.value or user.id in settings.admin_set
        role = t(actor.language, "role_admin" if is_admin else "role_user")
        lines.append(
            t(
                actor.language,
                "admin_user_line",
                id=user.id,
                username=user.username or "—",
                name=user.first_name or "—",
                role=role,
                status=status,
            )
        )
    await message.answer("\n".join(lines))


@router.message(Command("rol"))
async def cmd_role(message: Message, actor: Actor, db: Database) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or not parts[1].isdigit() or parts[2].lower() not in (
        Role.ADMIN.value,
        Role.USER.value,
    ):
        await message.answer(t(actor.language, "admin_role_usage"))
        return
    target_id = int(parts[1])
    role = parts[2].lower()
    async with db.session() as session:
        updated = await UserRepository(session).set_role(target_id, role)
    if not updated:
        await message.answer(t(actor.language, "admin_user_not_found"))
        return
    role_label = t(
        actor.language,
        "role_admin" if role == Role.ADMIN.value else "role_user",
    )
    await message.answer(
        t(actor.language, "admin_role_updated", id=target_id, role=role_label)
    )


@router.message(Command("bloquear"))
async def cmd_block(message: Message, actor: Actor, db: Database) -> None:
    await _set_blocked(message=message, actor=actor, db=db, blocked=True)


@router.message(Command("desbloquear"))
async def cmd_unblock(message: Message, actor: Actor, db: Database) -> None:
    await _set_blocked(message=message, actor=actor, db=db, blocked=False)


async def _set_blocked(
    *, message: Message, actor: Actor, db: Database, blocked: bool
) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    command = "/bloquear" if blocked else "/desbloquear"
    target_id = _parse_user_id(message)
    if target_id is None:
        await message.answer(t(actor.language, "admin_usage", command=command))
        return
    async with db.session() as session:
        updated = await UserRepository(session).set_blocked(target_id, blocked)
    if not updated:
        await message.answer(t(actor.language, "admin_user_not_found"))
        return
    await message.answer(
        t(
            actor.language,
            "admin_blocked_ok" if blocked else "admin_unblocked_ok",
            id=target_id,
        )
    )


@router.message(Command("broadcast"))
async def cmd_broadcast(
    message: Message, actor: Actor, state: FSMContext
) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    await state.clear()
    await state.set_state(BroadcastFlow.text)
    await message.answer(t(actor.language, "admin_broadcast_prompt"))


@router.message(StateFilter(BroadcastFlow.text), F.text, ~F.text.startswith("/"))
async def enter_broadcast_text(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    if not actor.is_admin:
        await state.clear()
        return
    text = (message.text or "").strip()
    if not text:
        return
    if len(text) > MAX_BROADCAST_CHARS:
        await message.answer(
            t(actor.language, "admin_broadcast_too_long", max=MAX_BROADCAST_CHARS)
        )
        return
    async with db.session() as session:
        total = len(await UserRepository(session).broadcast_recipient_ids())
    if total == 0:
        await state.clear()
        await message.answer(t(actor.language, "admin_broadcast_empty"))
        return
    await state.update_data(broadcast_text=text)
    await state.set_state(BroadcastFlow.confirm)
    await message.answer(
        t(actor.language, "admin_broadcast_preview", text=text[:3000], total=total),
        reply_markup=broadcast_confirm_keyboard(actor.language),
    )


@router.callback_query(
    StateFilter(BroadcastFlow.confirm),
    F.data.in_({"bc:send", "bc:schedule", "bc:cancel"}),
)
async def confirm_broadcast(
    callback: CallbackQuery,
    actor: Actor,
    state: FSMContext,
    db: Database,
    settings: Settings,
) -> None:
    if not actor.is_admin:
        await callback.answer(t(actor.language, "admin_only"), show_alert=True)
        return
    if callback.data == "bc:cancel":
        await callback.answer()
        await state.clear()
        await callback.message.edit_text(t(actor.language, "admin_broadcast_cancelled"))
        return

    data = await state.get_data()
    text = str(data.get("broadcast_text") or "")
    if callback.data == "bc:schedule":
        await callback.answer()
        if not text:
            return
        await state.set_state(BroadcastFlow.schedule_at)
        await callback.message.edit_text(
            t(actor.language, "admin_broadcast_ask_schedule")
        )
        return

    await callback.answer()
    await state.clear()
    if not text:
        return

    async with db.session() as session:
        total = len(await UserRepository(session).broadcast_recipient_ids())
        if total == 0:
            await callback.message.edit_text(t(actor.language, "admin_broadcast_empty"))
            return
        broadcast = await BroadcastRepository(session).create(
            admin_id=actor.id,
            text=text,
            total=total,
            admin_chat_id=callback.message.chat.id,
        )
        broadcast_id = broadcast.id

    status_message_id: int | None
    try:
        await callback.message.edit_text(
            t(actor.language, "admin_broadcast_started", total=total),
            reply_markup=broadcast_cancel_keyboard(actor.language, broadcast_id),
        )
        status_message_id = callback.message.message_id
    except TelegramAPIError:
        status_message_id = None
    if status_message_id is not None:
        async with db.session() as session:
            await BroadcastRepository(session).set_notification_target(
                broadcast_id,
                admin_chat_id=callback.message.chat.id,
                status_message_id=status_message_id,
            )
    schedule_background(
        run_broadcast(
            bot=callback.bot,
            db=db,
            settings=settings,
            broadcast_id=broadcast_id,
            text=text,
            admin_chat_id=callback.message.chat.id,
            status_message_id=status_message_id,
            language=actor.language,
        )
    )


@router.message(StateFilter(BroadcastFlow.schedule_at), F.text, ~F.text.startswith("/"))
async def enter_broadcast_schedule(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    if not actor.is_admin:
        await state.clear()
        return
    raw = (message.text or "").strip()
    scheduled_at = _parse_schedule(raw)
    if scheduled_at is None or scheduled_at <= datetime.now(UTC):
        await message.answer(t(actor.language, "admin_broadcast_schedule_invalid"))
        return
    data = await state.get_data()
    text = str(data.get("broadcast_text") or "")
    if not text:
        await state.clear()
        return
    async with db.session() as session:
        total = len(await UserRepository(session).broadcast_recipient_ids())
        if total == 0:
            await state.clear()
            await message.answer(t(actor.language, "admin_broadcast_empty"))
            return
        broadcast = await BroadcastRepository(session).create(
            admin_id=actor.id,
            text=text,
            total=total,
            scheduled_at=scheduled_at,
            admin_chat_id=message.chat.id,
        )
        broadcast_id = broadcast.id
    await state.clear()
    sent = await message.answer(
        t(
            actor.language,
            "admin_broadcast_scheduled",
            when=scheduled_at.strftime("%Y-%m-%d %H:%M"),
        ),
        reply_markup=broadcast_cancel_keyboard(actor.language, broadcast_id),
    )
    async with db.session() as session:
        await BroadcastRepository(session).set_notification_target(
            broadcast_id,
            admin_chat_id=message.chat.id,
            status_message_id=sent.message_id,
        )


@router.callback_query(F.data.startswith("bc:stop:"))
async def cancel_broadcast(
    callback: CallbackQuery, actor: Actor, db: Database
) -> None:
    if not actor.is_admin:
        await callback.answer(t(actor.language, "admin_only"), show_alert=True)
        return
    try:
        broadcast_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
        return
    async with db.session() as session:
        previous = await BroadcastRepository(session).request_cancel(broadcast_id)
    if previous is None:
        await callback.answer(t(actor.language, "callback_expired"), show_alert=True)
        return
    if previous == BroadcastStatus.PENDING.value:
        await callback.answer()
        try:
            await callback.message.edit_text(
                t(actor.language, "admin_broadcast_cancelled"),
                reply_markup=markup([]),
            )
        except TelegramAPIError:
            pass
        return
    if previous == BroadcastStatus.RUNNING.value:
        request_broadcast_cancel(broadcast_id)
        await callback.answer(
            t(actor.language, "admin_broadcast_stop_requested"), show_alert=True
        )
        return
    await callback.answer(
        t(actor.language, "admin_broadcast_not_active"), show_alert=True
    )
