from __future__ import annotations

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.loaders import DocumentError


def split_text(
    text: str,
    *,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
    max_chunks: int = 2000,
) -> list[str]:
    """Split a document into overlapping chunks ready for embedding."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
        keep_separator=True,
    )
    chunks = [chunk.strip() for chunk in splitter.split_text(text) if chunk.strip()]
    if not chunks:
        raise DocumentError("El documento no contiene texto suficiente para indexar.")
    if len(chunks) > max_chunks:
        raise DocumentError(
            f"El documento genera {len(chunks)} fragmentos y el límite es {max_chunks}. "
            "Divide el archivo o envíalo en partes más pequeñas."
        )
    return chunks


def estimate_tokens(text: str) -> int:
    """Cheap token estimate; good enough for usage reporting."""
    return max(1, len(text) // 4)
