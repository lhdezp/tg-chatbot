from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from app.telegram.middlewares import Actor
from app.telegram.texts import t

router = Router(name="fallback")


@router.callback_query()
async def stale_callback(callback: CallbackQuery, actor: Actor) -> None:
    await callback.answer(t(actor.language, "callback_expired"), show_alert=False)


@router.message(F.text.startswith("/"))
async def unknown_command(message: Message, actor: Actor) -> None:
    await message.answer(t(actor.language, "unknown_command"))


@router.message(F.text)
async def unexpected_text(message: Message, actor: Actor) -> None:
    await message.answer(t(actor.language, "unknown_input"))


@router.message()
async def unsupported_input(message: Message, actor: Actor) -> None:
    await message.answer(t(actor.language, "unsupported_input"))
