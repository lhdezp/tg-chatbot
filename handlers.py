from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from config import Settings
from graph import BotGraph

logger = logging.getLogger(__name__)

router = Router()


def donation_text(wallet: str) -> str:
    return (
        "🚀 Esto es solo una <b>prueba de concepto</b>.\n\n"
        "Si te gustaría convertir este bot en un servicio real, "
        "puedes apoyar el proyecto con una donación en\n"
        "<b>USDT (BEP-20)</b> a la siguiente wallet:\n\n"
        f"<code>{wallet}</code>\n\n"
        "¡Gracias por el apoyo! 🙌"
    )


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Hola 👋 Soy un bot de <b>prueba de concepto</b> basado en LangChain y aiogram, "
        "conectado a OpenRouter y con memoria persistente en PostgreSQL.\n\n"
        "Escribe lo que quieras y responderé. (Solo tienes 1 mensaje 😉)",
        parse_mode="HTML",
    )


@router.message(Command("donar"))
async def cmd_donar(message: Message, settings: Settings) -> None:
    await message.answer(
        donation_text(settings.usdt_bep20_wallet),
        parse_mode="HTML",
    )


@router.message(F.text)
async def handle_message(
    message: Message,
    settings: Settings,
    bot_graph: BotGraph,
) -> None:
    if message.text.startswith("/"):
        return

    chat_id = message.chat.id
    is_admin = message.from_user.id in settings.admin_set

    if not is_admin and await bot_graph.has_conversation(chat_id):
        await message.answer(
            donation_text(settings.usdt_bep20_wallet),
            parse_mode="HTML",
        )
        return

    await message.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

    try:
        reply = await bot_graph.invoke(chat_id, message.text)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error procesando mensaje: %s", exc)
        await message.answer("Oops, ocurrió un error inesperado. Inténtalo de nuevo.")
        return

    await message.answer(reply)