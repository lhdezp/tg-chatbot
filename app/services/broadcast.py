from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardMarkup

from app.config import Settings
from app.db.models import BroadcastStatus
from app.db.repositories import BroadcastRepository, UserRepository
from app.db.session import Database
from app.services.background import schedule_background
from app.telegram.keyboards import broadcast_cancel_keyboard, markup
from app.telegram.texts import normalize_language, t

logger = logging.getLogger(__name__)

_BATCH_SIZE = 100
_PROGRESS_INTERVAL_SECONDS = 2.5
_CLEAR_KEYBOARD = markup([])

_CANCEL_EVENTS: dict[int, asyncio.Event] = {}


def request_broadcast_cancel(broadcast_id: int) -> None:
    """Signal an in-flight broadcast to stop as soon as possible."""
    event = _CANCEL_EVENTS.get(broadcast_id)
    if event is not None:
        event.set()


async def run_broadcast(
    *,
    bot: Bot,
    db: Database,
    settings: Settings,
    broadcast_id: int,
    text: str,
    admin_chat_id: int,
    status_message_id: int | None,
    language: str,
) -> None:
    """Deliver a broadcast to every active user, throttled and with retries."""
    lang = normalize_language(language)
    cancel_event = asyncio.Event()
    _CANCEL_EVENTS[broadcast_id] = cancel_event
    sent = 0
    failed = 0
    total = 0
    pending_deliveries: list[tuple[int, bool, str | None]] = []
    semaphore = asyncio.Semaphore(max(1, settings.broadcast_concurrency))
    attempts = max(1, settings.broadcast_retry_attempts)
    last_progress_at = 0.0

    async def is_cancelled() -> bool:
        if cancel_event.is_set():
            return True
        async with db.session() as session:
            requested = await BroadcastRepository(session).is_cancel_requested(
                broadcast_id
            )
        if requested:
            cancel_event.set()
        return requested

    async def send_one(user_id: int) -> tuple[int, str, str | None]:
        async with semaphore:
            if cancel_event.is_set():
                return user_id, "cancelled", None
            for attempt in range(1, attempts + 1):
                try:
                    await bot.send_message(user_id, text)
                    return user_id, "sent", None
                except TelegramRetryAfter as exc:
                    if cancel_event.is_set():
                        return user_id, "cancelled", None
                    if attempt >= attempts:
                        return user_id, "failed", "rate_limit"
                    await asyncio.sleep(float(exc.retry_after) + 1.0)
                except TelegramForbiddenError:
                    return user_id, "failed", "blocked"
                except TelegramBadRequest as exc:
                    return user_id, "failed", f"bad_request: {exc}"[:250]
                except TelegramAPIError as exc:
                    if attempt >= attempts:
                        return user_id, "failed", type(exc).__name__
                    await asyncio.sleep(min(2.0 * attempt, 10.0))
            return user_id, "failed", "failed"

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
            reply_markup=broadcast_cancel_keyboard(lang, broadcast_id),
        )

    try:
        async with db.session() as session:
            recipients = await UserRepository(session).broadcast_recipient_ids()
            await BroadcastRepository(session).update_progress(
                broadcast_id, sent=0, failed=0
            )
        total = len(recipients)

        if await is_cancelled():
            async with db.session() as session:
                await BroadcastRepository(session).finish(
                    broadcast_id,
                    sent=0,
                    failed=0,
                    status=BroadcastStatus.CANCELLED,
                )
            await _safe_edit(
                bot,
                admin_chat_id,
                status_message_id,
                t(lang, "admin_broadcast_stopped", sent=0, failed=0, total=total),
                reply_markup=_CLEAR_KEYBOARD,
            )
            return

        await report_progress(force=True)
        for offset in range(0, total, _BATCH_SIZE):
            if await is_cancelled():
                break
            batch = recipients[offset : offset + _BATCH_SIZE]
            results = await asyncio.gather(*(send_one(user_id) for user_id in batch))
            for user_id, outcome, error in results:
                if outcome == "sent":
                    sent += 1
                    pending_deliveries.append((user_id, True, None))
                elif outcome == "failed":
                    failed += 1
                    pending_deliveries.append((user_id, False, error))
            async with db.session() as session:
                repo = BroadcastRepository(session)
                await repo.add_deliveries(broadcast_id, pending_deliveries)
                await repo.update_progress(broadcast_id, sent=sent, failed=failed)
            pending_deliveries.clear()
            if await is_cancelled():
                break
            await report_progress()

        if await is_cancelled():
            async with db.session() as session:
                await BroadcastRepository(session).finish(
                    broadcast_id,
                    sent=sent,
                    failed=failed,
                    status=BroadcastStatus.CANCELLED,
                )
            await _safe_edit(
                bot,
                admin_chat_id,
                status_message_id,
                t(
                    lang,
                    "admin_broadcast_stopped",
                    sent=sent,
                    failed=failed,
                    total=total,
                ),
                reply_markup=_CLEAR_KEYBOARD,
            )
            logger.info(
                "Broadcast %s cancelled: sent=%s failed=%s total=%s",
                broadcast_id, sent, failed, total,
            )
            return

        async with db.session() as session:
            await BroadcastRepository(session).finish(
                broadcast_id, sent=sent, failed=failed
            )
        await _safe_edit(
            bot,
            admin_chat_id,
            status_message_id,
            t(lang, "admin_broadcast_done", sent=sent, failed=failed, total=total),
            reply_markup=_CLEAR_KEYBOARD,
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
                await repo.finish(
                    broadcast_id,
                    sent=sent,
                    failed=failed,
                    status=BroadcastStatus.FAILED,
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist broadcast %s state", broadcast_id)
        await _safe_edit(
            bot,
            admin_chat_id,
            status_message_id,
            t(lang, "admin_broadcast_failed", error=type(exc).__name__),
            reply_markup=_CLEAR_KEYBOARD,
        )
    finally:
        _CANCEL_EVENTS.pop(broadcast_id, None)


async def dispatch_due_broadcasts(
    *, bot: Bot, db: Database, settings: Settings
) -> int:
    """Start every scheduled broadcast whose time has come."""
    now = datetime.now(UTC)
    languages: dict[int, str] = {}
    async with db.session() as session:
        repo = BroadcastRepository(session)
        claimed = await repo.claim_due(now)
        for broadcast in claimed:
            admin = await UserRepository(session).get(broadcast.admin_id)
            languages[broadcast.id] = normalize_language(
                admin.language_code if admin else None
            )
    for broadcast in claimed:
        schedule_background(
            run_broadcast(
                bot=bot,
                db=db,
                settings=settings,
                broadcast_id=broadcast.id,
                text=broadcast.text,
                admin_chat_id=broadcast.admin_chat_id or broadcast.admin_id,
                status_message_id=broadcast.status_message_id,
                language=languages.get(broadcast.id, "es"),
            )
        )
    if claimed:
        logger.info("Dispatched %s scheduled broadcast(s)", len(claimed))
    return len(claimed)


async def run_broadcast_scheduler(
    *, bot: Bot, db: Database, settings: Settings
) -> None:
    """Poll for due scheduled broadcasts until cancelled."""
    try:
        async with db.session() as session:
            interrupted = await BroadcastRepository(session).fail_interrupted()
        if interrupted:
            logger.warning(
                "Marked %s interrupted broadcast(s) as failed", interrupted
            )
    except Exception:  # noqa: BLE001 - startup cleanup must not kill the loop
        logger.exception("Could not clean up interrupted broadcasts")
    interval = max(1, settings.broadcast_schedule_poll_seconds)
    logger.info("Broadcast scheduler started (poll every %ss)", interval)
    while True:
        try:
            await dispatch_due_broadcasts(bot=bot, db=db, settings=settings)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - keep polling after transient failures
            logger.exception("Broadcast scheduler iteration failed")
        await asyncio.sleep(interval)


async def _safe_edit(
    bot: Bot,
    chat_id: int,
    message_id: int | None,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    if message_id is None:
        return
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=text,
            reply_markup=reply_markup,
        )
    except TelegramBadRequest:
        pass  # message not modified or already deleted
    except TelegramAPIError as exc:
        logger.debug("Could not edit broadcast progress: %s", exc)
