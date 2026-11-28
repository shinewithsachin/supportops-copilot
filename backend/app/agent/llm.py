"""Chat model factory with an optional fallback provider.

`with_fallbacks` retries the same request on the fallback model when the primary raises
(rate limit 429, timeout, outage), which matters on free tiers.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable

from app.agent.scripted import ScriptedChatModel
from app.core.config import LLMProvider, get_settings


def _make(provider: LLMProvider, model: str) -> BaseChatModel:
    settings = get_settings()
    if provider == "scripted":
        return ScriptedChatModel()
    from langchain.chat_models import init_chat_model

    return init_chat_model(
        model,
        model_provider=provider,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        max_retries=1,
    )


def build_tool_model(tools: Sequence[Any]) -> Runnable[Any, Any]:
    settings = get_settings()
    primary = _make(settings.llm_provider, settings.llm_model).bind_tools(tools)
    if settings.llm_fallback_provider and settings.llm_fallback_model:
        fallback = _make(settings.llm_fallback_provider, settings.llm_fallback_model).bind_tools(
            tools
        )
        return primary.with_fallbacks([fallback])
    return primary


def model_label() -> str:
    settings = get_settings()
    if settings.llm_provider == "scripted":
        return "scripted"
    return f"{settings.llm_provider}:{settings.llm_model}"
