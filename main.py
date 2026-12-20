from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool

from config import settings
from graph import BotGraph
from handlers import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def main() -> None:
    pool = AsyncConnectionPool(conninfo=settings.database_url, open=False)
    await pool.open()

    saver = AsyncPostgresSaver(pool)
    await saver.setup()
    logger.info("Checkpointer Postgres configurado.")

    bot_graph = BotGraph(settings)
    bot_graph.build(saver)

    bot = Bot(token=settings.bot_token)
    dp = Dispatcher()
    dp["settings"] = settings
    dp["bot_graph"] = bot_graph
    dp.include_router(router)

    try:
        logger.info("Bot iniciado. Polling activo...")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        await pool.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot detenido.")