from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.agents.graph import build_agent_graph
from app.config import Settings, get_settings
from app.core.crypto import SecretBox
from app.db.session import Database
from app.rag.embeddings import Embedder
from app.rag.vector_store import RagService
from app.services.broadcast import run_broadcast_scheduler
from app.services.chat import ChatService
from app.telegram.middlewares import UserMiddleware
from app.telegram.routers import build_root_router

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


def build_commands() -> list[BotCommand]:
    return [
        BotCommand(command="start", description="Inicio"),
        BotCommand(command="help", description="Ayuda"),
        BotCommand(command="config", description="Configurar proveedor y API key"),
        BotCommand(command="modelo", description="Cambiar de modelo"),
        BotCommand(command="ajustes", description="Temperatura y máximo de tokens"),
        BotCommand(command="nuevo", description="Nueva conversación"),
        BotCommand(command="conversaciones", description="Cambiar de conversación"),
        BotCommand(command="documentos", description="Mis documentos"),
        BotCommand(command="soporte", description="Hablar con soporte"),
        BotCommand(command="cancelar", description="Cancelar la operación actual"),
    ]


async def create_checkpointer(
    settings: Settings,
) -> tuple[AsyncConnectionPool, AsyncPostgresSaver]:
    """Dedicated small pool for LangGraph checkpoints (autocommit + dict rows)."""
    pool = AsyncConnectionPool(
        conninfo=settings.database_url,
        min_size=1,
        max_size=settings.checkpointer_pool_size,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open()
    saver = AsyncPostgresSaver(pool)
    await saver.setup()
    return pool, saver


async def main() -> None:
    configure_logging()
    settings = get_settings()

    db = Database(
        settings.sqlalchemy_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    crypto = SecretBox(settings.master_key)

    embedder = Embedder(settings.embedding_model)
    rag = RagService(
        embedder,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )

    checkpointer_pool, saver = await create_checkpointer(settings)
    graph = build_agent_graph(saver)
    chat = ChatService(settings, db, rag, graph, crypto)

    bot = Bot(token=settings.bot_token)
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher["settings"] = settings
    dispatcher["db"] = db
    dispatcher["crypto"] = crypto
    dispatcher["rag"] = rag
    dispatcher["chat"] = chat

    user_middleware = UserMiddleware()
    dispatcher.message.outer_middleware(user_middleware)
    dispatcher.callback_query.outer_middleware(user_middleware)
    dispatcher.include_router(build_root_router())

    scheduler_task = asyncio.create_task(
        run_broadcast_scheduler(bot=bot, db=db, settings=settings)
    )

    try:
        await bot.set_my_commands(build_commands())
        try:
            await embedder.warmup()
        except Exception:  # noqa: BLE001 - lazy loading will retry on first use
            logger.exception("Embedding model warmup failed; will load on first use")
        logger.info("Bot starting with polling")
        await dispatcher.start_polling(
            bot, allowed_updates=dispatcher.resolve_used_update_types()
        )
    finally:
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task
        await bot.session.close()
        await checkpointer_pool.close()
        await db.dispose()
        logger.info("Bot stopped")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot interrupted")
