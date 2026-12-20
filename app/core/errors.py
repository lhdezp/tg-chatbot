from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class ProviderError(Exception):
    """A model provider failure translated into a message safe to show to a user."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


def describe_provider_error(exc: BaseException) -> str:
    """Map SDK-specific exceptions to a short, actionable user-facing message."""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    text = str(exc).lower()

    if (
        status in (401, 403)
        or "authentication" in name
        or "permissiondenied" in name
        or "invalid_api_key" in text
        or "invalid api key" in text
        or "unauthorized" in text
    ):
        return (
            "El proveedor rechazó tu API key. Revisa que sea correcta, que tenga "
            "saldo y que esté habilitada para este modelo. Usa /config para cambiarla."
        )
    if status == 404 or "notfound" in name:
        return (
            "El modelo o la URL configurada no existe en el proveedor. "
            "Usa /modelo para elegir otro o /config para revisar la URL base."
        )
    if status == 429 or "ratelimit" in name or "resourceexhausted" in name or "rate limit" in text:
        return (
            "El proveedor está limitando las solicitudes o te quedaste sin cuota. "
            "Espera un momento y vuelve a intentar."
        )
    if status in (400, 413, 422) or "badrequest" in name:
        logger.warning("Provider rejected request: %s", exc)
        return (
            "El proveedor rechazó la solicitud. Puede que el modelo no acepte el "
            "formato actual o que el mensaje sea demasiado largo."
        )
    if "timeout" in name or "timeout" in text:
        return "El proveedor tardó demasiado en responder. Inténtalo de nuevo."
    if "connection" in name or "connect" in text:
        return (
            "No se pudo conectar con el proveedor. Revisa la URL base o tu conexión "
            "e inténtalo de nuevo."
        )
    logger.exception("Unhandled provider error", exc_info=exc)
    return "Ocurrió un error con el proveedor del modelo. Inténtalo de nuevo."


def describe_http_status(status: int, body: str = "") -> ProviderError:
    """Translate an HTTP status from a provider API into a ProviderError."""
    snippet = body.strip()[:200]
    if status in (401, 403):
        return ProviderError(
            "El proveedor rechazó la API key. Revisa que sea correcta y tenga saldo."
        )
    if status == 404:
        return ProviderError("La URL base o el modelo no existe en el proveedor.")
    if status == 429:
        return ProviderError(
            "El proveedor está limitando las solicitudes o te quedaste sin cuota. "
            "Inténtalo de nuevo en un momento.",
            retryable=True,
        )
    logger.warning("Provider returned HTTP %s: %s", status, snippet)
    return ProviderError(f"El proveedor respondió con un error (HTTP {status}).")
