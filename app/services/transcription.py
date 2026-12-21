from __future__ import annotations

import logging

import httpx

from app.core.errors import ProviderError, describe_http_status
from app.db.models import UserCredential
from app.llm.providers import Provider

logger = logging.getLogger(__name__)


class TranscriptionError(Exception):
    """User-facing error when a voice note cannot be transcribed."""


async def transcribe_audio(
    credential: UserCredential,
    api_key: str,
    audio: bytes,
    *,
    filename: str = "voice.ogg",
) -> str:
    """Transcribe a voice note with an OpenAI-compatible /audio/transcriptions endpoint."""
    if credential.provider != Provider.OPENAI_COMPATIBLE.value or not credential.base_url:
        raise TranscriptionError(
            "Tu proveedor no permite transcribir notas de voz. "
            "Envíame el mensaje escrito o configura un proveedor compatible con OpenAI."
        )
    url = f"{credential.base_url.rstrip('/')}/audio/transcriptions"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0)) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": (filename, audio, "audio/ogg")},
                data={"model": "whisper-1"},
            )
    except httpx.HTTPError as exc:
        logger.info("Transcription request failed: %s", exc)
        raise TranscriptionError(
            "No se pudo conectar con el servicio de transcripción. Inténtalo de nuevo."
        ) from exc

    if response.status_code >= 400:
        error: ProviderError = describe_http_status(response.status_code, response.text)
        raise TranscriptionError(error.message)

    try:
        payload = response.json()
        text = str(payload.get("text", "")).strip()
    except (ValueError, AttributeError) as exc:
        raise TranscriptionError(
            "El proveedor no devolvió una transcripción válida. "
            "Puede que no soporte el modelo de audio."
        ) from exc
    if not text:
        raise TranscriptionError("No se pudo entender el audio. Inténtalo de nuevo.")
    return text
