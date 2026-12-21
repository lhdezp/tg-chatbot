from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.db.repositories import CredentialRepository
from app.db.session import Database
from app.telegram.handlers.onboarding import begin_onboarding
from app.telegram.middlewares import Actor
from app.telegram.texts import t

router = Router(name="common")


@router.message(CommandStart())
async def cmd_start(message: Message, actor: Actor, db: Database, state: FSMContext) -> None:
    await state.clear()
    name = actor.first_name or ("amigo" if actor.language == "es" else "there")
    await message.answer(t(actor.language, "welcome", name=name))
    async with db.session() as session:
        credential = await CredentialRepository(session).get(actor.id)
    if credential is None:
        await begin_onboarding(message, state, actor)


@router.message(Command("help"))
async def cmd_help(message: Message, actor: Actor) -> None:
    text = t(actor.language, "help")
    if actor.is_admin:
        text += t(actor.language, "help_admin")
    await message.answer(text)


@router.message(Command("cancelar"))
async def cmd_cancel(message: Message, actor: Actor, state: FSMContext) -> None:
    await state.clear()
    await message.answer(t(actor.language, "cancelled"))
