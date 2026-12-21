from __future__ import annotations

import hashlib
import logging
import time

import httpx

from app.core.errors import ProviderError, describe_http_status
from app.llm.providers import CredentialError, Provider, normalize_base_url

logger = logging.getLogger(__name__)

_CATALOG_TTL_SECONDS = 600
_catalog_cache: dict[tuple, tuple[float, list[str]]] = {}

# Models that cannot be used for chat completions and only add noise to the picker.
_NON_CHAT_MARKERS = (
    "embed",
    "whisper",
    "tts",
    "dall-e",
    "moderation",
    "rerank",
    "transcribe",
    "audio",
    "imagen",
)

_ANTHROPIC_BASE_URL = "https://api.anthropic.com"
_GOOGLE_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


async def list_models(
    provider: Provider,
    api_key: str,
    base_url: str | None = None,
) -> list[str]:
    """Fetch the chat model ids available with a credential, with a short TTL cache."""
    cache_key = (
        provider.value,
        base_url or "",
        hashlib.sha256(api_key.encode()).hexdigest(),
    )
    now = time.monotonic()
    cached = _catalog_cache.get(cache_key)
    if cached is not None and cached[0] > now:
        return cached[1]

    match provider:
        case Provider.OPENAI_COMPATIBLE:
            if not base_url:
                raise CredentialError("Este proveedor requiere una URL base.")
            models = await _list_openai_compatible(api_key, normalize_base_url(base_url))
        case Provider.ANTHROPIC:
            models = await _list_anthropic(api_key)
        case Provider.GOOGLE:
            models = await _list_google(api_key)
        case _:
            raise CredentialError(f"Proveedor no soportado: {provider}")

    models = sorted(set(models))
    _catalog_cache[cache_key] = (now + _CATALOG_TTL_SECONDS, models)
    return models


async def _request_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
) -> dict:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as client:
            response = await client.get(url, headers=headers, params=params)
    except httpx.TimeoutException as exc:
        raise ProviderError(
            "El proveedor tardó demasiado en responder. Revisa la URL base e inténtalo de nuevo.",
            retryable=True,
        ) from exc
    except httpx.HTTPError as exc:
        raise ProviderError(
            "No se pudo conectar con el proveedor. Revisa la URL base e inténtalo de nuevo."
        ) from exc

    if response.status_code >= 400:
        raise describe_http_status(response.status_code, response.text)

    try:
        payload = response.json()
    except ValueError as exc:
        raise ProviderError(
            "El proveedor respondió algo que no es JSON. Revisa la URL base (debe terminar en /v1)."
        ) from exc
    if not isinstance(payload, dict):
        raise ProviderError("El proveedor devolvió una lista de modelos con un formato inesperado.")
    return payload


async def _list_openai_compatible(api_key: str, base_url: str) -> list[str]:
    payload = await _request_json(
        f"{base_url}/models",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    items = payload.get("data")
    if not isinstance(items, list):
        raise ProviderError("El proveedor no devolvió la lista de modelos esperada.")
    return [str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")]


async def _list_anthropic(api_key: str) -> list[str]:
    payload = await _request_json(
        f"{_ANTHROPIC_BASE_URL}/v1/models",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        params={"limit": "1000"},
    )
    items = payload.get("data")
    if not isinstance(items, list):
        raise ProviderError("Anthropic no devolvió la lista de modelos esperada.")
    return [str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")]


async def _list_google(api_key: str) -> list[str]:
    payload = await _request_json(
        f"{_GOOGLE_BASE_URL}/models",
        params={"key": api_key, "pageSize": "1000"},
    )
    items = payload.get("models")
    if not isinstance(items, list):
        raise ProviderError("Google no devolvió la lista de modelos esperada.")
    models: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = str(item.get("name", ""))
        if name:
            models.append(name.removeprefix("models/"))
    return models


def filter_chat_models(models: list[str]) -> list[str]:
    chat = [m for m in models if not any(marker in m.lower() for marker in _NON_CHAT_MARKERS)]
    return chat or models
