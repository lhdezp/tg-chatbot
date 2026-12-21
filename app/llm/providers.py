from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Provider(StrEnum):
    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"


class CredentialError(Exception):
    """Raised when a stored credential is incomplete or cannot be used."""


@dataclass(frozen=True)
class ProviderInfo:
    provider: Provider
    label: str
    needs_base_url: bool
    default_base_url: str | None


PROVIDERS: tuple[ProviderInfo, ...] = (
    ProviderInfo(
        provider=Provider.OPENAI_COMPATIBLE,
        label="OpenAI compatible (OpenAI, OpenRouter, Groq, Ollama…)",
        needs_base_url=True,
        default_base_url=None,
    ),
    ProviderInfo(
        provider=Provider.ANTHROPIC,
        label="Anthropic (Claude)",
        needs_base_url=False,
        default_base_url=None,
    ),
    ProviderInfo(
        provider=Provider.GOOGLE,
        label="Google (Gemini)",
        needs_base_url=False,
        default_base_url=None,
    ),
)

PROVIDER_BY_ID: dict[str, ProviderInfo] = {info.provider.value: info for info in PROVIDERS}

# Quick picks for OpenAI-compatible base URLs, referenced by index in callbacks.
BASE_URL_PRESETS: tuple[tuple[str, str], ...] = (
    ("OpenAI", "https://api.openai.com/v1"),
    ("OpenRouter", "https://openrouter.ai/api/v1"),
    ("Groq", "https://api.groq.com/openai/v1"),
    ("DeepSeek", "https://api.deepseek.com/v1"),
    ("Ollama (local)", "http://localhost:11434/v1"),
)


def normalize_base_url(url: str) -> str:
    url = url.strip()
    if not url:
        raise CredentialError("La URL base no puede estar vacía.")
    if not url.startswith(("http://", "https://")):
        raise CredentialError("La URL base debe empezar con http:// o https://")
    return url.rstrip("/")
