"""Turn uploaded files or pasted text into embedded, searchable chunks."""

from __future__ import annotations

import io
import uuid

from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Document, DocumentChunk
from app.services import vector_store
from app.services.embeddings import get_embedder

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".pdf"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class IngestionError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    lower = filename.lower()
    ext = lower[lower.rfind(".") :] if "." in lower else ""
    if ext not in SUPPORTED_EXTENSIONS:
        raise IngestionError(f"Unsupported file type '{ext or filename}'. Use .txt, .md or .pdf.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise IngestionError("File is larger than 5 MB.")
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        text = data.decode("utf-8", errors="replace")
    text = text.strip()
    if not text:
        raise IngestionError("No readable text found in the file.")
    return text


def split_text(content: str) -> list[str]:
    settings = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n## ", "\n### ", "\n\n", "\n", ". ", " "],
    )
    return [c.strip() for c in splitter.split_text(content) if c.strip()]


async def ingest_document(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    title: str,
    content: str,
    source: str = "text",
) -> Document:
    chunks = split_text(content)
    if not chunks:
        raise IngestionError("Document is empty.")
    embedder = get_embedder()
    # Prefix the title so short chunks keep their context (e.g. "Refund policy: ...").
    embeddings = await embedder.embed_documents([f"{title}\n{chunk}" for chunk in chunks])
    document = Document(
        tenant_id=tenant_id,
        title=title.strip()[:200],
        source=source,
        content=content,
        chunk_count=len(chunks),
        embedding_model=embedder.model_name,
    )
    session.add(document)
    await session.flush()
    await vector_store.add_chunks(
        session,
        tenant_id=tenant_id,
        document_id=document.id,
        chunks=chunks,
        embeddings=embeddings,
    )
    return document


async def reindex_document(session: AsyncSession, document: Document) -> None:
    """Re-embed a document, e.g. after switching embedding provider."""
    await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    chunks = split_text(document.content)
    embedder = get_embedder()
    embeddings = await embedder.embed_documents([f"{document.title}\n{c}" for c in chunks])
    await vector_store.add_chunks(
        session,
        tenant_id=document.tenant_id,
        document_id=document.id,
        chunks=chunks,
        embeddings=embeddings,
    )
    document.chunk_count = len(chunks)
    document.embedding_model = embedder.model_name
