from __future__ import annotations

from aiogram import Router

from app.telegram.handlers import (
    admin,
    chat,
    common,
    documents,
    fallback,
    onboarding,
    settings,
    support,
)


def build_root_router() -> Router:
    """Assemble routers. Order matters: stateful/command handlers go first and
    the catch-all chat and fallback handlers go last."""
    root = Router(name="root")
    root.include_router(common.router)
    root.include_router(onboarding.router)
    root.include_router(settings.router)
    root.include_router(support.router)
    root.include_router(documents.router)
    root.include_router(admin.router)
    root.include_router(chat.router)
    root.include_router(fallback.router)
    return root
