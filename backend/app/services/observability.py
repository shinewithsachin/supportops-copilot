"""LangSmith helpers: user feedback is attached to the exact trace that produced the answer."""

from __future__ import annotations

import logging
import uuid

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def send_feedback(run_id: uuid.UUID, score: int, comment: str | None) -> None:
    """Runs in a background task; failures never affect the user."""
    if not get_settings().tracing_enabled:
        return
    try:
        from langsmith import Client

        Client().create_feedback(run_id, key="user_score", score=score, comment=comment)
    except Exception:
        logger.warning("Could not send feedback to LangSmith", exc_info=True)


def trace_url_hint() -> str | None:
    settings = get_settings()
    if not settings.tracing_enabled:
        return None
    return f"https://smith.langchain.com (project: {settings.langsmith_project})"
