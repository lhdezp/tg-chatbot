from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.db.models import TicketStatus
from app.db.repositories import SupportRepository, UserRepository
from app.db.session import Database
from app.telegram.keyboards import (
    support_reply_keyboard,
    support_ticket_actions_keyboard,
    support_tickets_keyboard,
)
from app.telegram.middlewares import Actor
from app.telegram.texts import normalize_language, t

logger = logging.getLogger(__name__)

router = Router(name="support")

_STATUS_KEYS = {
    TicketStatus.OPEN.value: "support_status_open",
    TicketStatus.ANSWERED.value: "support_status_answered",
    TicketStatus.CLOSED.value: "support_status_closed",
}


def _status_label(language: str, status: str) -> str:
    return t(language, _STATUS_KEYS.get(status, "support_status_open"))


class SupportFlow(StatesGroup):
    talking = State()
    admin_reply = State()


@router.message(Command("soporte"))
async def cmd_support(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    await state.clear()
    await state.set_state(SupportFlow.talking)
    async with db.session() as session:
        await SupportRepository(session).get_or_create_open_ticket(actor.id)
    await message.answer(t(actor.language, "support_intro"))


@router.message(StateFilter(SupportFlow.talking), Command("salir"))
async def exit_support(
    message: Message, actor: Actor, state: FSMContext
) -> None:
    await state.clear()
    await message.answer(t(actor.language, "support_exit"))


@router.message(StateFilter(SupportFlow.talking), F.text, ~F.text.startswith("/"))
async def support_message(
    message: Message,
    actor: Actor,
    state: FSMContext,
    db: Database,
    settings: Settings,
) -> None:
    text = (message.text or "").strip()
    if not text:
        return
    async with db.session() as session:
        repo = SupportRepository(session)
        ticket = await repo.get_or_create_open_ticket(actor.id)
        await repo.add_message(
            ticket_id=ticket.id, author="user", author_id=actor.id, text=text
        )
        ticket_id = ticket.id
        admin_ids = settings.admin_set | set(await UserRepository(session).admin_ids())

    await message.answer(t(actor.language, "support_sent"))
    header = t(
        "es",
        "support_user_header",
        ticket_id=ticket_id,
        user_label=actor.label,
        text=text[:3500],
    )
    for admin_id in admin_ids:
        try:
            await message.bot.send_message(
                admin_id,
                header,
                reply_markup=support_reply_keyboard("es", ticket_id),
            )
        except TelegramAPIError as exc:
            logger.info("Could not notify admin %s: %s", admin_id, exc)


@router.callback_query(F.data.startswith("support:reply:"))
async def start_admin_reply(
    callback: CallbackQuery, actor: Actor, state: FSMContext
) -> None:
    if not actor.is_admin:
        await callback.answer(t(actor.language, "admin_only"), show_alert=True)
        return
    await callback.answer()
    try:
        ticket_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        return
    await state.set_state(SupportFlow.admin_reply)
    await state.update_data(ticket_id=ticket_id)
    await callback.message.answer(
        t(actor.language, "support_ask_reply", ticket_id=ticket_id)
    )


@router.message(StateFilter(SupportFlow.admin_reply), F.text, ~F.text.startswith("/"))
async def send_admin_reply(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    if not actor.is_admin:
        await state.clear()
        return
    data = await state.get_data()
    ticket_id = data.get("ticket_id")
    text = (message.text or "").strip()
    if not isinstance(ticket_id, int) or not text:
        return

    async with db.session() as session:
        repo = SupportRepository(session)
        ticket = await repo.get(ticket_id)
        if ticket is None:
            await state.clear()
            await message.answer(t(actor.language, "admin_user_not_found"))
            return
        await repo.add_message(
            ticket_id=ticket_id, author="admin", author_id=actor.id, text=text
        )
        await repo.set_status(ticket_id, TicketStatus.ANSWERED)
        user_id = ticket.user_id
        user = await UserRepository(session).get(user_id)
        user_language = normalize_language(user.language_code if user else None)
    await state.clear()

    try:
        await message.bot.send_message(
            user_id,
            t(user_language, "support_user_reply_header", text=text[:3500]),
        )
    except TelegramAPIError as exc:
        logger.info("Support reply to %s failed: %s", user_id, exc)
        await message.answer(t(actor.language, "support_reply_delivery_failed"))
        return
    await message.answer(t(actor.language, "support_reply_sent", user_id=user_id))


@router.message(Command("tickets"))
async def cmd_tickets(message: Message, actor: Actor, db: Database) -> None:
    if not actor.is_admin:
        await message.answer(t(actor.language, "admin_only"))
        return
    async with db.session() as session:
        tickets = await SupportRepository(session).list_tickets(
            [TicketStatus.OPEN.value, TicketStatus.ANSWERED.value], limit=15
        )
    if not tickets:
        await message.answer(t(actor.language, "support_no_tickets"))
        return
    lines = [t(actor.language, "support_tickets_header")]
    for ticket in tickets:
        lines.append(
            t(
                actor.language,
                "support_ticket_line",
                id=ticket.id,
                user_id=ticket.user_id,
                status=_status_label(actor.language, ticket.status),
                when=ticket.updated_at.strftime("%d/%m %H:%M"),
            )
        )
    await message.answer(
        "\n".join(lines),
        reply_markup=support_tickets_keyboard(
            actor.language, [(ticket.id, ticket.status) for ticket in tickets]
        ),
    )


@router.callback_query(F.data.startswith("support:view:"))
async def view_ticket(callback: CallbackQuery, actor: Actor, db: Database) -> None:
    if not actor.is_admin:
        await callback.answer(t(actor.language, "admin_only"), show_alert=True)
        return
    try:
        ticket_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        await callback.answer(t(actor.language, "callback_expired"))
        return
    async with db.session() as session:
        repo = SupportRepository(session)
        ticket = await repo.get(ticket_id)
        if ticket is None:
            await callback.answer()
            await callback.message.answer(t(actor.language, "support_ticket_not_found"))
            return
        messages = await repo.list_messages(ticket_id, limit=50)
        user = await UserRepository(session).get(ticket.user_id)
    await callback.answer()

    if user is not None:
        user_label = (
            f"@{user.username}"
            if user.username
            else (user.first_name or str(ticket.user_id))
        )
    else:
        user_label = str(ticket.user_id)
    header = t(
        actor.language,
        "support_history_header",
        id=ticket.id,
        user_id=ticket.user_id,
        user_label=user_label,
        status=_status_label(actor.language, ticket.status),
    )
    if not messages:
        await callback.message.answer(
            f"{header}\n\n{t(actor.language, 'support_history_empty')}",
            reply_markup=support_ticket_actions_keyboard(actor.language, ticket.id),
        )
        return

    budget = 3900 - len(header) - 80
    entries: list[str] = []
    skipped = 0
    for item in reversed(messages):
        text = item.text
        if len(text) > 300:
            text = text[:300] + "…"
        author = t(
            actor.language,
            "support_author_admin" if item.author == "admin" else "support_author_user",
        )
        entry = t(
            actor.language,
            "support_history_line",
            author=author,
            when=item.created_at.strftime("%d/%m %H:%M"),
            text=text,
        )
        if len(entry) + 2 > budget:
            skipped += 1
            continue
        budget -= len(entry) + 2
        entries.append(entry)
    entries.reverse()
    parts = [header]
    if skipped:
        parts.append(t(actor.language, "support_history_truncated", count=skipped))
    parts.extend(entries)
    await callback.message.answer(
        "\n\n".join(parts),
        reply_markup=support_ticket_actions_keyboard(actor.language, ticket.id),
    )


@router.callback_query(F.data.startswith("support:close:"))
async def close_ticket(
    callback: CallbackQuery, actor: Actor, db: Database
) -> None:
    if not actor.is_admin:
        await callback.answer(t(actor.language, "admin_only"), show_alert=True)
        return
    await callback.answer()
    try:
        ticket_id = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        return
    async with db.session() as session:
        await SupportRepository(session).set_status(ticket_id, TicketStatus.CLOSED)
    await callback.message.edit_text(
        t(actor.language, "support_ticket_closed", id=ticket_id)
    )
