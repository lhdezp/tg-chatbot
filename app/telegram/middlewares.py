from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User as TelegramUser

from app.config import Settings
from app.db.models import Role
from app.db.repositories import UserRepository
from app.db.session import Database
from app.telegram.texts import normalize_language


@dataclass(frozen=True)
class Actor:
    """Snapshot of the Telegram user taken before a handler runs."""

    id: int
    username: str | None
    first_name: str
    language: str
    is_admin: bool
    is_blocked: bool

    @property
    def label(self) -> str:
        if self.username:
            return f"@{self.username}"
        return self.first_name or str(self.id)


class UserMiddleware(BaseMiddleware):
    """Upsert the user and inject an Actor; drop updates from blocked users."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user: TelegramUser | None = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            data["actor"] = None
            return None

        db: Database = data["db"]
        settings: Settings = data["settings"]
        language = normalize_language(tg_user.language_code)
        async with db.session() as session:
            repo = UserRepository(session)
            user = await repo.get_or_create(
                user_id=tg_user.id,
                username=tg_user.username,
                first_name=(tg_user.first_name or "")[:128],
                language_code=language,
            )
            await repo.touch(tg_user.id)
            env_admin = tg_user.id in settings.admin_set
            if env_admin and user.role != Role.ADMIN.value:
                await repo.set_role(tg_user.id, Role.ADMIN.value)
                user.role = Role.ADMIN.value
            is_admin = env_admin or user.role == Role.ADMIN.value
            if user.is_blocked and not is_admin:
                return None
            data["actor"] = Actor(
                id=tg_user.id,
                username=tg_user.username,
                first_name=user.first_name,
                language=language,
                is_admin=is_admin,
                is_blocked=user.is_blocked,
            )
        return await handler(event, data)
