from __future__ import annotations

import asyncio
import logging
import time

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)

from app.config import Settings
from app.db.repositories import BroadcastRepository, UserRepository
from app.db.session import Database
from app.telegram.texts import normalize_language, t

logger = logging.getLogger(__name__)

_BATCH_SIZE = 100
_PROGRESS_INTERVAL_SECONDS = 2.5


async def run_broadcast(
    *,
    bot: Bot,
    db: Database,
    settings: Settings,
    broadcast_id: int,
    text: str,
    admin_chat_id: int,
    status_message_id: int,
    language: str,
) -> None:
    """Deliver a broadcast to every active user, throttled and with retries."""
    lang = normalize_language(language)
    async with db.session() as session:
        recipients = await UserRepository(session).broadcast_recipient_ids()
        await BroadcastRepository(session).update_progress(broadcast_id, sent=0, failed=0)

    total = len(recipients)
    sent = 0
    failed = 0
    semaphore = asyncio.Semaphore(max(1, settings.broadcast_concurrency))
    attempts = max(1, settings.broadcast_retry_attempts)
    last_progress_at = 0.0

    async def send_one(user_id: int) -> tuple[int, bool, str | None]:
        async with semaphore:
            for attempt in range(1, attempts + 1):
                try:
                    await bot.send_message(user_id, text)
                    return user_id, True, None
                except TelegramRetryAfter as exc:
                    if attempt >= attempts:
                        return user_id, False, "rate_limit"
                    await asyncio.sleep(float(exc.retry_after) + 1.0)
                except TelegramForbiddenError:
                    return user_id, False, "blocked"
                except TelegramBadRequest as exc:
                    return user_id, False, f"bad_request: {exc}"[:250]
                except TelegramAPIError as exc:
                    if attempt >= attempts:
                        return user_id, False, type(exc).__name__
                    await asyncio.sleep(min(2.0 * attempt, 10.0))
            return user_id, False, "failed"

    async def report_progress(*, force: bool = False) -> None:
        nonlocal last_progress_at
        now = time.monotonic()
        if not force and now - last_progress_at < _PROGRESS_INTERVAL_SECONDS:
            return
        last_progress_at = now
        await _safe_edit(
            bot,
            admin_chat_id,
            status_message_id,
            t(
                lang,
                "admin_broadcast_progress",
                sent=sent,
                total=total,
                failed=failed,
            ),
        )

    pending_deliveries: list[tuple[int, bool, str | None]] = []
    try:
        for offset in range(0, total, _BATCH_SIZE):
            batch = recipients[offset : offset + _BATCH_SIZE]
            results = await asyncio.gather(*(send_one(user_id) for user_id in batch))
            for user_id, ok, error in results:
                if ok:
                    sent += 1
                else:
                    failed += 1
                pending_deliveries.append((user_id, ok, error))
            async with db.session() as session:
                repo = BroadcastRepository(session)
                await repo.add_deliveries(broadcast_id, pending_deliveries)
                await repo.update_progress(broadcast_id, sent=sent, failed=failed)
            pending_deliveries.clear()
            await report_progress()

        async with db.session() as session:
            await BroadcastRepository(session).finish(
                broadcast_id, sent=sent, failed=failed
            )
        await _safe_edit(
            bot,
            admin_chat_id,
            status_message_id,
            t(lang, "admin_broadcast_done", sent=sent, failed=failed, total=total),
        )
        logger.info(
            "Broadcast %s finished: sent=%s failed=%s total=%s",
            broadcast_id, sent, failed, total,
        )
    except Exception as exc:  # noqa: BLE001 - background job must report failure
        logger.exception("Broadcast %s failed", broadcast_id)
        try:
            async with db.session() as session:
                repo = BroadcastRepository(session)
                await repo.add_deliveries(broadcast_id, pending_deliveries)
                await repo.finish(broadcast_id, sent=sent, failed=failed)
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist broadcast %s state", broadcast_id)
        await _safe_edit(
            bot,
            admin_chat_id,
            status_message_id,
            t(lang, "admin_broadcast_failed", error=type(exc).__name__),
        )


async def _safe_edit(bot: Bot, chat_id: int, message_id: int, text: str) -> None:
    try:
        await bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=text)
    except TelegramBadRequest:
        pass  # message not modified or already deleted
    except TelegramAPIError as exc:
        logger.debug("Could not edit broadcast progress: %s", exc)
