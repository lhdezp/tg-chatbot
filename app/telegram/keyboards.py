from __future__ import annotations

import math

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.llm.providers import BASE_URL_PRESETS, PROVIDERS
from app.telegram.texts import t

MODELS_PER_PAGE = 8


def markup(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
            for row in rows
            if row
        ]
    )


def providers_keyboard(language: str) -> InlineKeyboardMarkup:
    rows = [[(info.label, f"onb:provider:{info.provider.value}")] for info in PROVIDERS]
    rows.append([(t(language, "cancel_button"), "onb:cancel")])
    return markup(rows)


def base_url_keyboard(language: str) -> InlineKeyboardMarkup:
    rows = [
        [(f"{label} — {url}", f"onb:url:{index}")]
        for index, (label, url) in enumerate(BASE_URL_PRESETS)
    ]
    rows.append([(t(language, "onb_base_url_custom_button"), "onb:url:custom")])
    rows.append([(t(language, "cancel_button"), "onb:cancel")])
    return markup(rows)


def model_page_keyboard(
    language: str, models: list[str], page: int, page_size: int = MODELS_PER_PAGE
) -> InlineKeyboardMarkup:
    pages = max(1, math.ceil(len(models) / page_size))
    page = max(0, min(page, pages - 1))
    start = page * page_size
    rows: list[list[tuple[str, str]]] = [
        [(name, f"onb:model:{start + offset}")]
        for offset, name in enumerate(models[start : start + page_size])
    ]
    rows.append([(t(language, "onb_other_model"), "onb:model:custom")])
    navigation: list[tuple[str, str]] = []
    if page > 0:
        navigation.append((t(language, "onb_prev"), f"onb:page:{page - 1}"))
    if page < pages - 1:
        navigation.append((t(language, "onb_next"), f"onb:page:{page + 1}"))
    if navigation:
        rows.append(navigation)
    rows.append([(t(language, "cancel_button"), "onb:cancel")])
    return markup(rows)


def conversations_keyboard(language: str, conversations: list[tuple[int, str, str]]) -> InlineKeyboardMarkup:
    rows = [
        [(f"{title} · {when}", f"conv:{conversation_id}")]
        for conversation_id, title, when in conversations
    ]
    rows.append([(t(language, "cancel_button"), "conv:close")])
    return markup(rows)


def conversation_actions_keyboard(
    language: str, conversation_id: int
) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (t(language, "chat_rename_button"), f"conv:rename:{conversation_id}"),
                (t(language, "chat_delete_button"), f"conv:delete:{conversation_id}"),
            ]
        ]
    )


def conversation_delete_confirm_keyboard(
    language: str, conversation_id: int
) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (
                    t(language, "chat_delete_confirm_button"),
                    f"conv:delete_ok:{conversation_id}",
                ),
                (t(language, "cancel_button"), f"conv:actions:{conversation_id}"),
            ]
        ]
    )


def documents_keyboard(
    language: str, documents: list[tuple[int, str, str]]
) -> InlineKeyboardMarkup:
    rows: list[list[tuple[str, str]]] = []
    for document_id, _filename, status in documents:
        row: list[tuple[str, str]] = []
        if status == "failed":
            row.append(
                (
                    t(language, "docs_retry_button", id=document_id),
                    f"doc:retry:{document_id}",
                )
            )
        elif status == "ready":
            row.append(
                (
                    t(language, "docs_reindex_button", id=document_id),
                    f"doc:retry:{document_id}",
                )
            )
        row.append(
            (
                f"{t(language, 'docs_delete_button')} #{document_id}",
                f"doc:del:{document_id}",
            )
        )
        rows.append(row)
    rows.append([(t(language, "cancel_button"), "doc:close")])
    return markup(rows)


def support_reply_keyboard(language: str, ticket_id: int) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (t(language, "support_reply_button"), f"support:reply:{ticket_id}"),
                (t(language, "support_view_button", id=ticket_id), f"support:view:{ticket_id}"),
            ]
        ]
    )


def support_tickets_keyboard(
    language: str, tickets: list[tuple[int, str]]
) -> InlineKeyboardMarkup:
    rows = [
        [
            (t(language, "support_view_button", id=ticket_id), f"support:view:{ticket_id}"),
            (t(language, "support_ticket_reply_button", id=ticket_id), f"support:reply:{ticket_id}"),
            (f"{t(language, 'support_close_button')} #{ticket_id}", f"support:close:{ticket_id}"),
        ]
        for ticket_id, _status in tickets
    ]
    return markup(rows)


def support_ticket_actions_keyboard(language: str, ticket_id: int) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (t(language, "support_reply_button"), f"support:reply:{ticket_id}"),
                (f"{t(language, 'support_close_button')} #{ticket_id}", f"support:close:{ticket_id}"),
            ]
        ]
    )


def broadcast_confirm_keyboard(language: str) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (t(language, "admin_broadcast_confirm"), "bc:send"),
                (t(language, "admin_broadcast_schedule_button"), "bc:schedule"),
            ],
            [(t(language, "admin_broadcast_cancel"), "bc:cancel")],
        ]
    )


def broadcast_cancel_keyboard(language: str, broadcast_id: int) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (
                    t(language, "admin_broadcast_cancel_button"),
                    f"bc:stop:{broadcast_id}",
                )
            ]
        ]
    )


def settings_keyboard(language: str) -> InlineKeyboardMarkup:
    return markup(
        [
            [
                (t(language, "settings_temperature_button"), "set:temperature"),
                (t(language, "settings_max_tokens_button"), "set:max_tokens"),
            ],
            [(t(language, "cancel_button"), "set:cancel")],
        ]
    )
