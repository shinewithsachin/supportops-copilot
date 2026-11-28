from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import delete, select

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.db.models import Document
from app.schemas import DocumentOut, DocumentTextIn, SearchHit, SearchIn
from app.services.ingestion import IngestionError, extract_text, ingest_document, reindex_document
from app.services.vector_store import hybrid_search

router = APIRouter(prefix="/documents", tags=["knowledge base"])


@router.get("", response_model=list[DocumentOut])
async def list_documents(user: CurrentUser, session: SessionDep) -> list[Document]:
    rows = await session.execute(
        select(Document)
        .where(Document.tenant_id == user.tenant_id)
        .order_by(Document.created_at.desc())
    )
    return list(rows.scalars().all())


@router.post("/text", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def add_text_document(body: DocumentTextIn, user: AdminUser, session: SessionDep) -> Document:
    try:
        document = await ingest_document(
            session, tenant_id=user.tenant_id, title=body.title, content=body.content
        )
    except IngestionError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await session.commit()
    return document


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    user: AdminUser,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form()] = None,
) -> Document:
    data = await file.read()
    filename = file.filename or "upload.txt"
    try:
        content = extract_text(filename, data)
        document = await ingest_document(
            session,
            tenant_id=user.tenant_id,
            title=title or filename.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").title(),
            content=content,
            source="file",
        )
    except IngestionError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await session.commit()
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: uuid.UUID, user: AdminUser, session: SessionDep) -> None:
    result = await session.execute(
        delete(Document).where(Document.id == document_id, Document.tenant_id == user.tenant_id)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    await session.commit()


@router.post("/search", response_model=list[SearchHit])
async def search(body: SearchIn, user: CurrentUser, session: SessionDep) -> list[SearchHit]:
    """Inspect what the agent would retrieve for a query (debugging retrieval quality)."""
    hits = await hybrid_search(session, user.tenant_id, body.query, k=body.k)
    return [
        SearchHit(
            title=h.title,
            content=h.content,
            score=h.score,
            vector_rank=h.vector_rank,
            keyword_rank=h.keyword_rank,
        )
        for h in hits
    ]


@router.post("/reindex", response_model=list[DocumentOut])
async def reindex(user: AdminUser, session: SessionDep) -> list[Document]:
    """Re-embed every document, e.g. after switching EMBEDDINGS_PROVIDER."""
    documents = list(
        (await session.execute(select(Document).where(Document.tenant_id == user.tenant_id)))
        .scalars()
        .all()
    )
    for document in documents:
        await reindex_document(session, document)
    await session.commit()
    return documents
