"""MCP server exposing admin/ops tools to Claude Desktop, Cursor or any MCP client.

Run over stdio:  python -m app.mcp_server
Scope: one business, chosen with SUPPORTOPS_TENANT_SLUG (default: rooh-and-clay).
Tools are read-only except `search_knowledge_base`, which is also read-only: decisions such as
approving refunds stay in the dashboard where they are audited.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select

from app.db.models import Conversation, Message, Order, RefundRequest, Tenant, Ticket
from app.db.session import session_factory
from app.services.commerce import describe_items, short_ref
from app.services.vector_store import hybrid_search

server = MCPServer(
    name="supportops-copilot",
    instructions=(
        "Ops tools for a small online business's support desk: pending shipments, refund "
        "queue, open tickets, conversations customers rated unhelpful, and knowledge base search."
    ),
)
_tenant_cache: dict[str, uuid.UUID] = {}


async def _tenant_id() -> uuid.UUID:
    slug = os.getenv("SUPPORTOPS_TENANT_SLUG", "rooh-and-clay")
    if slug not in _tenant_cache:
        async with session_factory()() as session:
            tenant = (
                await session.execute(select(Tenant).where(Tenant.slug == slug))
            ).scalar_one_or_none()
        if tenant is None:
            raise ValueError(f"No business with slug '{slug}'. Set SUPPORTOPS_TENANT_SLUG.")
        _tenant_cache[slug] = tenant.id
    return _tenant_cache[slug]


@server.tool()
async def list_pending_shipments() -> list[dict[str, Any]]:
    """Orders that are paid but not shipped yet, oldest first."""
    tid = await _tenant_id()
    async with session_factory()() as session:
        rows = await session.execute(
            select(Order)
            .where(Order.tenant_id == tid, Order.status == "paid")
            .order_by(Order.placed_at)
        )
        return [
            {
                "order_number": o.order_number,
                "customer": o.customer_name,
                "items": describe_items(o),
                "total": float(o.total_amount),
                "placed_at": o.placed_at.isoformat(),
                "waiting_days": round((datetime.now(UTC) - o.placed_at).total_seconds() / 86400, 1),
            }
            for o in rows.scalars()
        ]


@server.tool()
async def list_pending_refunds() -> list[dict[str, Any]]:
    """Refund requests waiting for a human decision, with the automatic policy check."""
    tid = await _tenant_id()
    async with session_factory()() as session:
        rows = await session.execute(
            select(RefundRequest)
            .where(RefundRequest.tenant_id == tid, RefundRequest.status == "pending_review")
            .order_by(RefundRequest.created_at)
        )
        return [
            {
                "reference": short_ref("REF", r.id),
                "order_number": r.order.order_number,
                "amount": float(r.requested_amount),
                "reason": r.reason,
                "policy_passed": r.policy_check.get("passed"),
                "checks": r.policy_check.get("checks", []),
            }
            for r in rows.scalars().unique()
        ]


@server.tool()
async def list_open_tickets() -> list[dict[str, Any]]:
    """Escalations that still need a human."""
    tid = await _tenant_id()
    async with session_factory()() as session:
        rows = await session.execute(
            select(Ticket)
            .where(Ticket.tenant_id == tid, Ticket.status != "closed")
            .order_by(Ticket.created_at)
        )
        return [
            {
                "reference": short_ref("T", t.id),
                "subject": t.subject,
                "summary": t.summary,
                "priority": t.priority,
                "status": t.status,
            }
            for t in rows.scalars()
        ]


@server.tool()
async def get_failed_conversations(days: int = 7) -> list[dict[str, Any]]:
    """Answers customers rated as not helpful in the last `days` days. Use these to find
    knowledge-base gaps and to build new eval cases."""
    tid = await _tenant_id()
    since = datetime.now(UTC) - timedelta(days=max(1, min(days, 90)))
    async with session_factory()() as session:
        rows = await session.execute(
            select(Message, Conversation)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.tenant_id == tid,
                Message.feedback_score == 0,
                Message.created_at >= since,
            )
            .order_by(Message.created_at.desc())
        )
        results = []
        for message, conversation in rows:
            question = (
                await session.execute(
                    select(Message.content)
                    .where(
                        Message.conversation_id == conversation.id,
                        Message.role == "customer",
                        Message.created_at < message.created_at,
                    )
                    .order_by(Message.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            results.append(
                {
                    "conversation_id": str(conversation.id),
                    "customer_question": question,
                    "bot_answer": message.content,
                    "tools_used": message.tools_used,
                    "comment": message.feedback_comment,
                    "langsmith_run_id": str(message.run_id) if message.run_id else None,
                }
            )
        return results


@server.tool()
async def search_knowledge_base(query: str) -> list[dict[str, Any]]:
    """Search the business's knowledge base exactly as the customer agent does."""
    tid = await _tenant_id()
    async with session_factory()() as session:
        hits = await hybrid_search(session, tid, query, k=4)
    return [{"title": h.title, "content": h.content, "score": h.score} for h in hits]


if __name__ == "__main__":
    server.run("stdio")
