from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.agent.llm import model_label
from app.api.deps import SessionDep
from app.core.config import get_settings
from app.services.vector_store import vector_backend

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(session: SessionDep) -> dict[str, object]:
    await session.execute(text("SELECT 1"))
    settings = get_settings()
    return {
        "status": "ok",
        "database": "ok",
        "vector_backend": await vector_backend(session),
        "llm": model_label(),
        "embeddings": settings.embeddings_provider,
        "tracing": settings.tracing_enabled,
    }
