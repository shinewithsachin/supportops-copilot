"""Runs one customer turn through the agent graph and records it.

PII is masked before the text reaches the model or LangSmith. The original text is stored in
the business's own database only. Every run carries tenant/conversation metadata and a fixed
`run_id`, so user feedback can be attached to the exact LangSmith trace.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.guardrails import mask_pii
from app.agent.llm import model_label
from app.agent.runtime import runtime
from app.core.config import get_settings
from app.db.models import Conversation, Message, Tenant

logger = logging.getLogger(__name__)

FALLBACK_ANSWER = (
    "Sorry, I'm having trouble answering right now. I've noted your message and our team "
    "will get back to you here."
)
TOOL_LABELS = {
    "search_knowledge_base": "Checking our help articles",
    "get_order_status": "Looking up your order",
    "request_refund": "Raising a refund request",
    "escalate_to_human": "Connecting you with our team",
}


def message_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    parts = []
    for part in content:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("type") == "text":
            parts.append(str(part.get("text", "")))
    return "".join(parts)


@dataclass
class TurnOutcome:
    answer: str
    tools_used: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str | None = None
    guardrail_flag: str | None = None


def summarise_new_messages(new_messages: list[BaseMessage], flag: str | None) -> TurnOutcome:
    outcome = TurnOutcome(answer="", guardrail_flag=flag)
    seen_titles: set[str] = set()
    for msg in new_messages:
        if isinstance(msg, AIMessage):
            outcome.tools_used.extend(tc["name"] for tc in msg.tool_calls)
            usage: dict[str, Any] = dict(msg.usage_metadata or {})
            outcome.input_tokens += int(usage.get("input_tokens", 0))
            outcome.output_tokens += int(usage.get("output_tokens", 0))
            outcome.model = msg.response_metadata.get("model_name") or outcome.model
            text = message_text(msg).strip()
            if text and not msg.tool_calls:
                outcome.answer = text
        elif isinstance(msg, ToolMessage) and msg.name == "search_knowledge_base":
            for source in msg.artifact or []:
                if source["title"] not in seen_titles:
                    seen_titles.add(source["title"])
                    outcome.sources.append(source)
    if not outcome.answer:
        outcome.answer = FALLBACK_ANSWER
    # Show the documents the answer actually cites; otherwise the top retrieved one.
    cited = [s for s in outcome.sources if s["title"].lower() in outcome.answer.lower()]
    outcome.sources = cited or outcome.sources[:1]
    return outcome


async def load_history(
    session: AsyncSession, conversation_id: uuid.UUID, exclude_id: uuid.UUID | None = None
) -> list[BaseMessage]:
    limit = get_settings().history_window
    rows = (
        (
            await session.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc())
                .limit(limit + 1)
            )
        )
        .scalars()
        .all()
    )
    history: list[BaseMessage] = []
    for row in reversed(rows):
        if row.id == exclude_id:
            continue
        if row.role == "customer":
            history.append(HumanMessage(content=mask_pii(row.content)))
        elif row.role == "human_agent":
            history.append(AIMessage(content=f"[Team member] {row.content}"))
        else:
            history.append(AIMessage(content=row.content))
    return history[-limit:]


def run_config(tenant: Tenant, conversation: Conversation, run_id: uuid.UUID) -> dict[str, Any]:
    settings = get_settings()
    return {
        "run_id": run_id,
        "run_name": "support_chat",
        "tags": ["support-chat", f"channel:{conversation.channel}", f"tenant:{tenant.slug}"],
        "metadata": {
            "tenant_id": str(tenant.id),
            "tenant_slug": tenant.slug,
            "conversation_id": str(conversation.id),
            "prompt_version": settings.prompt_version,
            "model": model_label(),
        },
        "configurable": {
            "tenant_id": str(tenant.id),
            "tenant_name": tenant.name,
            "tenant_settings": tenant.settings,
            "conversation_id": str(conversation.id),
        },
        "recursion_limit": 16,
    }


async def _save_customer_message(
    session: AsyncSession, conversation: Conversation, text: str
) -> Message:
    message = Message(
        tenant_id=conversation.tenant_id,
        conversation_id=conversation.id,
        role="customer",
        content=text,
    )
    session.add(message)
    conversation.last_message_at = datetime.now(UTC)
    if conversation.status == "resolved":
        conversation.status = "open"
    await session.flush()
    return message


async def _save_assistant_message(
    session: AsyncSession,
    conversation: Conversation,
    outcome: TurnOutcome,
    run_id: uuid.UUID,
    latency_ms: int,
) -> Message:
    message = Message(
        tenant_id=conversation.tenant_id,
        conversation_id=conversation.id,
        role="assistant",
        content=outcome.answer,
        tools_used=outcome.tools_used,
        sources=outcome.sources,
        run_id=run_id,
        model=outcome.model or model_label(),
        latency_ms=latency_ms,
        input_tokens=outcome.input_tokens,
        output_tokens=outcome.output_tokens,
        guardrail_flag=outcome.guardrail_flag,
    )
    session.add(message)
    conversation.last_message_at = datetime.now(UTC)
    await session.flush()
    return message


async def _prepare(
    session: AsyncSession, conversation: Conversation, text: str
) -> tuple[Message, list[BaseMessage]]:
    customer_message = await _save_customer_message(session, conversation, text)
    await session.commit()  # tools use their own sessions and must see this conversation
    history = await load_history(session, conversation.id, exclude_id=customer_message.id)
    return customer_message, [*history, HumanMessage(content=mask_pii(text))]


async def run_turn(
    session: AsyncSession, tenant: Tenant, conversation: Conversation, text: str
) -> tuple[Message, Message]:
    """Non-streaming turn. Returns (customer_message, assistant_message)."""
    customer_message, inputs = await _prepare(session, conversation, text)
    run_id = uuid.uuid4()
    started = time.perf_counter()
    try:
        state = await runtime.chat_graph.ainvoke(
            {"messages": inputs}, run_config(tenant, conversation, run_id)
        )
        outcome = summarise_new_messages(
            state["messages"][len(inputs) :], state.get("guardrail_flag")
        )
    except Exception:
        logger.exception("agent run failed")
        outcome = TurnOutcome(answer=FALLBACK_ANSWER, guardrail_flag="agent_error")
    latency_ms = int((time.perf_counter() - started) * 1000)
    await session.refresh(conversation)
    assistant = await _save_assistant_message(session, conversation, outcome, run_id, latency_ms)
    await session.commit()
    return customer_message, assistant


async def stream_turn(
    session: AsyncSession, tenant: Tenant, conversation: Conversation, text: str
) -> AsyncIterator[dict[str, Any]]:
    """Streaming turn. Yields {'event': ..., 'data': ...} dicts: `message` (customer message
    saved), `tool` (agent is using a tool), `token` (answer text), `done` (final message)."""
    customer_message, inputs = await _prepare(session, conversation, text)
    yield {"event": "message", "data": {"id": str(customer_message.id)}}

    run_id = uuid.uuid4()
    started = time.perf_counter()
    new_messages: list[BaseMessage] = []
    flag: str | None = None
    streamed = ""
    try:
        async for mode, payload in runtime.chat_graph.astream(
            {"messages": inputs},
            run_config(tenant, conversation, run_id),
            stream_mode=["messages", "updates"],
        ):
            if mode == "messages":
                chunk, meta = payload
                if meta.get("langgraph_node") == "agent" and isinstance(chunk, AIMessage):
                    piece = message_text(chunk)
                    if piece and not chunk.tool_calls:
                        streamed += piece
                        yield {"event": "token", "data": {"text": piece}}
            elif mode == "updates":
                for node, update in (payload or {}).items():
                    if not isinstance(update, dict):
                        continue
                    if node == "guard":
                        flag = update.get("guardrail_flag")
                    node_messages = update.get("messages") or []
                    new_messages.extend(node_messages)
                    if node == "agent":
                        for msg in node_messages:
                            if isinstance(msg, AIMessage) and msg.tool_calls:
                                names = [tc["name"] for tc in msg.tool_calls]
                                yield {
                                    "event": "tool",
                                    "data": {
                                        "names": names,
                                        "label": TOOL_LABELS.get(names[0], "Working on it"),
                                    },
                                }
        outcome = summarise_new_messages(new_messages, flag)
    except Exception:
        logger.exception("agent stream failed")
        outcome = TurnOutcome(answer=FALLBACK_ANSWER, guardrail_flag="agent_error")

    if not streamed:
        # Non-streaming models, guardrail refusals and errors: send the full answer once.
        yield {"event": "token", "data": {"text": outcome.answer}}
    latency_ms = int((time.perf_counter() - started) * 1000)
    await session.refresh(conversation)
    assistant = await _save_assistant_message(session, conversation, outcome, run_id, latency_ms)
    await session.commit()
    yield {
        "event": "done",
        "data": {
            "id": str(assistant.id),
            "content": assistant.content,
            "tools_used": assistant.tools_used,
            "sources": assistant.sources,
            "latency_ms": latency_ms,
            "conversation_status": conversation.status,
        },
    }
