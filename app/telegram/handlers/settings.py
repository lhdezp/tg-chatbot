from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.db.repositories import CredentialRepository
from app.db.session import Database
from app.telegram.keyboards import settings_keyboard
from app.telegram.middlewares import Actor
from app.telegram.texts import t

router = Router(name="settings")

MIN_TEMPERATURE = 0.0
MAX_TEMPERATURE = 2.0
MIN_MAX_TOKENS = 64
MAX_MAX_TOKENS = 8192


class SettingsFlow(StatesGroup):
    temperature = State()
    max_tokens = State()


@router.message(Command("ajustes"))
async def cmd_settings(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    await state.clear()
    async with db.session() as session:
        credential = await CredentialRepository(session).get(actor.id)
    if credential is None:
        await message.answer(t(actor.language, "chat_needs_credentials"))
        return
    await message.answer(
        t(
            actor.language,
            "settings_title",
            temperature=credential.temperature,
            max_tokens=credential.max_tokens,
        ),
        reply_markup=settings_keyboard(actor.language),
    )


@router.callback_query(F.data.startswith("set:"))
async def settings_action(
    callback: CallbackQuery, actor: Actor, state: FSMContext
) -> None:
    action = (callback.data or "").split(":", 1)[1]
    if action == "cancel":
        await callback.answer()
        await state.clear()
        await callback.message.edit_text(t(actor.language, "cancelled"))
        return
    if action == "temperature":
        await callback.answer()
        await state.set_state(SettingsFlow.temperature)
        await callback.message.edit_text(
            t(
                actor.language,
                "settings_ask_temperature",
                min=MIN_TEMPERATURE,
                max=MAX_TEMPERATURE,
            )
        )
        return
    if action == "max_tokens":
        await callback.answer()
        await state.set_state(SettingsFlow.max_tokens)
        await callback.message.edit_text(
            t(
                actor.language,
                "settings_ask_max_tokens",
                min=MIN_MAX_TOKENS,
                max=MAX_MAX_TOKENS,
            )
        )
        return
    await callback.answer(t(actor.language, "callback_expired"))


@router.message(
    StateFilter(SettingsFlow.temperature), F.text, ~F.text.startswith("/")
)
async def enter_temperature(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    raw = (message.text or "").strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        value = None
    if value is None or not (MIN_TEMPERATURE <= value <= MAX_TEMPERATURE):
        await message.answer(
            t(
                actor.language,
                "settings_invalid_temperature",
                min=MIN_TEMPERATURE,
                max=MAX_TEMPERATURE,
            )
        )
        return
    async with db.session() as session:
        updated = await CredentialRepository(session).update_generation(
            actor.id, temperature=round(value, 2)
        )
    await state.clear()
    if not updated:
        await message.answer(t(actor.language, "chat_needs_credentials"))
        return
    await message.answer(
        t(actor.language, "settings_saved_temperature", value=round(value, 2))
    )


@router.message(
    StateFilter(SettingsFlow.max_tokens), F.text, ~F.text.startswith("/")
)
async def enter_max_tokens(
    message: Message, actor: Actor, state: FSMContext, db: Database
) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer(
            t(
                actor.language,
                "settings_invalid_max_tokens",
                min=MIN_MAX_TOKENS,
                max=MAX_MAX_TOKENS,
            )
        )
        return
    value = int(raw)
    if not (MIN_MAX_TOKENS <= value <= MAX_MAX_TOKENS):
        await message.answer(
            t(
                actor.language,
                "settings_invalid_max_tokens",
                min=MIN_MAX_TOKENS,
                max=MAX_MAX_TOKENS,
            )
        )
        return
    async with db.session() as session:
        updated = await CredentialRepository(session).update_generation(
            actor.id, max_tokens=value
        )
    await state.clear()
    if not updated:
        await message.answer(t(actor.language, "chat_needs_credentials"))
        return
    await message.answer(
        t(actor.language, "settings_saved_max_tokens", value=value)
    )
