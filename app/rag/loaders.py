from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".txt", ".md"})
_MIN_TEXT_LENGTH = 20


class DocumentError(Exception):
    """User-facing error raised while extracting text from an uploaded file."""


def file_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def is_supported(filename: str) -> bool:
    return file_extension(filename) in SUPPORTED_EXTENSIONS


def extract_text(filename: str, data: bytes) -> str:
    """Extract plain text from a supported document, or raise DocumentError."""
    extension = file_extension(filename)
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentError(
            "Formato no soportado. Envía PDF, DOCX, TXT o MD."
        )
    if not data:
        raise DocumentError("El archivo está vacío.")
    try:
        if extension == ".pdf":
            text = _extract_pdf(data)
        elif extension == ".docx":
            text = _extract_docx(data)
        else:
            text = _extract_plain(data)
    except DocumentError:
        raise
    except Exception as exc:  # noqa: BLE001 - corrupt files surface many exception types
        logger.info("Failed to extract %s: %s", filename, exc)
        raise DocumentError(
            "No se pudo leer el documento. Puede estar corrupto o protegido con contraseña."
        ) from exc

    text = text.strip()
    if len(text) < _MIN_TEXT_LENGTH:
        raise DocumentError(
            "El documento no contiene texto extraíble. Si es un PDF escaneado, "
            "no se puede indexar sin OCR."
        )
    return text


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    pages: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            content = page.extract_text() or ""
        except Exception as exc:  # noqa: BLE001
            logger.warning("Skipping unreadable PDF page %s: %s", index, exc)
            content = ""
        if content.strip():
            pages.append(content)
    return "\n\n".join(pages)


def _extract_docx(data: bytes) -> str:
    import docx

    document = docx.Document(BytesIO(data))
    parts: list[str] = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n\n".join(parts)


def _extract_plain(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")
