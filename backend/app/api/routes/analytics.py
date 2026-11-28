from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import Integer, cast, distinct, func, select, text

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.db.models import Conversation, Message, RefundRequest, Ticket
from app.schemas import AnalyticsOut

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsOut)
async def summary(
    user: CurrentUser, session: SessionDep, days: Annotated[int, Query(ge=1, le=90)] = 7
) -> AnalyticsOut:
    settings = get_settings()
    tid = user.tenant_id
    since = datetime.now(UTC) - timedelta(days=days)

    conversations = (
        await session.scalar(
            select(func.count()).where(
                Conversation.tenant_id == tid, Conversation.started_at >= since
            )
        )
    ) or 0
    escalated = (
        await session.scalar(
            select(func.count(distinct(Ticket.conversation_id))).where(
                Ticket.tenant_id == tid, Ticket.created_at >= since
            )
        )
    ) or 0

    m = Message
    recent = (m.tenant_id == tid, m.created_at >= since)
    customer_messages = (
        await session.scalar(select(func.count()).where(*recent, m.role == "customer"))
    ) or 0
    ai_row = (
        await session.execute(
            select(
                func.count(),
                func.avg(m.latency_ms),
                func.percentile_cont(0.95).within_group(m.latency_ms),
                func.coalesce(func.sum(m.input_tokens), 0),
                func.coalesce(func.sum(m.output_tokens), 0),
                func.count().filter(m.guardrail_flag == "prompt_injection"),
            ).where(*recent, m.role == "assistant", m.run_id.is_not(None))
        )
    ).one()
    feedback_row = (
        await session.execute(
            select(func.count(m.feedback_score), func.avg(cast(m.feedback_score, Integer))).where(
                *recent, m.feedback_score.is_not(None)
            )
        )
    ).one()
    tool_rows = await session.execute(
        text(
            "SELECT tool, count(*) FROM messages, jsonb_array_elements_text(tools_used) AS tool "
            "WHERE tenant_id = :tid AND created_at >= :since AND role = 'assistant' "
            "GROUP BY tool ORDER BY count(*) DESC"
        ),
        {"tid": tid, "since": since},
    )
    daily_rows = await session.execute(
        text(
            "SELECT to_char(date_trunc('day', created_at), 'YYYY-MM-DD') AS day, "
            "count(*) FILTER (WHERE role = 'customer') AS customer_messages, "
            "count(DISTINCT conversation_id) AS conversations "
            "FROM messages WHERE tenant_id = :tid AND created_at >= :since "
            "GROUP BY 1 ORDER BY 1"
        ),
        {"tid": tid, "since": since},
    )
    pending_refunds = (
        await session.scalar(
            select(func.count()).where(
                RefundRequest.tenant_id == tid, RefundRequest.status == "pending_review"
            )
        )
    ) or 0
    open_tickets = (
        await session.scalar(
            select(func.count()).where(Ticket.tenant_id == tid, Ticket.status != "closed")
        )
    ) or 0

    ai_replies, avg_latency, p95_latency, tokens_in, tokens_out, blocks = ai_row
    feedback_count, helpful = feedback_row
    cost = (tokens_in / 1e6) * settings.llm_input_price_per_m + (
        tokens_out / 1e6
    ) * settings.llm_output_price_per_m
    return AnalyticsOut(
        period_days=days,
        conversations=conversations,
        customer_messages=customer_messages,
        ai_replies=ai_replies,
        ai_resolution_rate=round(1 - escalated / conversations, 3) if conversations else 0.0,
        escalated_conversations=escalated,
        pending_refunds=pending_refunds,
        open_tickets=open_tickets,
        avg_latency_ms=round(float(avg_latency), 1) if avg_latency is not None else None,
        p95_latency_ms=round(float(p95_latency), 1) if p95_latency is not None else None,
        helpful_rate=round(float(helpful), 3) if helpful is not None else None,
        feedback_count=feedback_count,
        input_tokens=int(tokens_in),
        output_tokens=int(tokens_out),
        estimated_cost_usd=round(cost, 4),
        guardrail_blocks=blocks,
        tool_usage={row[0]: row[1] for row in tool_rows},
        daily=[dict(row._mapping) for row in daily_rows],
        tracing_enabled=settings.tracing_enabled,
        langsmith_project=settings.langsmith_project if settings.tracing_enabled else None,
    )
