from __future__ import annotations

from datetime import UTC, datetime


def build_system_prompt(
    *,
    now: datetime | None = None,
    has_documents: bool = False,
) -> str:
    """Build the assistant system prompt for a single request."""
    now = now or datetime.now(UTC)
    lines = [
        "You are a helpful AI assistant chatting with a user on Telegram.",
        "Respond in the language the user writes in. If it is unclear, respond in Spanish.",
        "Be concise and direct: short paragraphs, no filler, no repeating the question.",
        "Use Markdown only when it improves readability; plain text is fine.",
        f"Current date and time (UTC): {now:%Y-%m-%d %H:%M}, weekday {now:%A}.",
        (
            "You have tools available: use web_search for recent or external facts, "
            "fetch_url to read a specific page the user shares, calculator for math, "
            "and current_datetime when relative dates matter. Never guess the result of a "
            "calculation or a current fact when a tool can answer it."
        ),
    ]
    if has_documents:
        lines.append(
            "The user has uploaded documents. When a question could be answered from them, "
            "call search_documents first, answer from the returned passages, and cite the "
            "file name. If the passages do not cover the question, say so instead of inventing."
        )
    lines.append(
        "If a tool fails, tell the user briefly and continue without inventing the missing data."
    )
    return "\n".join(lines)
