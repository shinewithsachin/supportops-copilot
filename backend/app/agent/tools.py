"""Tools available to the customer-facing agent.

Tenant and conversation ids come from the run config (`configurable`), never from the model,
so a prompt cannot make a tool read another business's data. Tool outputs are written as
plain sentences the agent can relay.
"""

from __future__ import annotations

import uuid
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.core.config import get_settings
from app.db.session import session_factory
from app.services import commerce
from app.services.vector_store import hybrid_search

SOURCE_SEPARATOR = "\n\n-----\n\n"
VERIFY_FAILED = (
    "Verification failed: no order matches that order number and phone number. Ask the "
    "customer to re-check the order number and the last 4 digits of the phone used at checkout."
)


def _ctx(config: RunnableConfig) -> tuple[uuid.UUID, uuid.UUID | None]:
    configurable = config.get("configurable") or {}
    tenant_id = uuid.UUID(str(configurable["tenant_id"]))
    conversation = configurable.get("conversation_id")
    return tenant_id, uuid.UUID(str(conversation)) if conversation else None


@tool(response_format="content_and_artifact")
async def search_knowledge_base(
    query: str, config: RunnableConfig
) -> tuple[str, list[dict[str, Any]]]:
    """Search the business's knowledge base (policies, shipping, refunds, product care guides,
    FAQs). Use for any question about products, policies, payments or shipping."""
    tenant_id, _ = _ctx(config)
    async with session_factory()() as session:
        chunks = await hybrid_search(session, tenant_id, query, k=get_settings().retrieval_top_k)
    if not chunks:
        return "No relevant information found in the knowledge base.", []
    blocks = [f"[{i}] {c.title}\n{c.content}" for i, c in enumerate(chunks, start=1)]
    sources = [
        {"title": c.title, "document_id": str(c.document_id), "score": c.score} for c in chunks
    ]
    return SOURCE_SEPARATOR.join(blocks), sources


@tool
async def get_order_status(order_number: str, phone_last4: str, config: RunnableConfig) -> str:
    """Look up an order's status and shipment tracking. Requires the order number (e.g.
    RC-1042) and the last 4 digits of the phone number used at checkout."""
    tenant_id, _ = _ctx(config)
    async with session_factory()() as session:
        order = await commerce.verify_order(session, tenant_id, order_number, phone_last4)
        if order is None:
            return VERIFY_FAILED
        return commerce.describe_order_status(order)


@tool
async def request_refund(
    order_number: str,
    phone_last4: str,
    reason: str,
    video_confirmed: bool,
    config: RunnableConfig,
) -> str:
    """Create a refund request for a damaged, broken or wrong item. The team reviews every
    request; this tool never approves refunds. `video_confirmed` must be true only if the
    customer says they shared the unboxing video on WhatsApp."""
    from app.agent.refund_workflow import thread_config
    from app.agent.runtime import runtime

    tenant_id, conversation_id = _ctx(config)
    if not video_confirmed:
        return (
            "Refund not created yet: our policy needs the unboxing video. Ask the customer to "
            "share it on WhatsApp and confirm here, then try again."
        )
    async with session_factory()() as session:
        order = await commerce.verify_order(session, tenant_id, order_number, phone_last4)
        if order is None:
            return VERIFY_FAILED
        existing = await commerce.open_refund_for_order(session, tenant_id, order.id)
        if existing is not None:
            return (
                f"A refund request ({commerce.short_ref('REF', existing.id)}) for order "
                f"{order.order_number} is already with our team for review."
            )
        refund = await commerce.create_refund_request(
            session,
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            order=order,
            reason=reason,
            video_confirmed=video_confirmed,
        )
        await session.commit()
        refund_id, order_no = refund.id, order.order_number

    # Start the durable workflow; it runs the policy check and pauses for a human decision.
    await runtime.refund_graph.ainvoke(
        {"refund_id": str(refund_id), "tenant_id": str(tenant_id)}, thread_config(refund_id)
    )
    return (
        f"Refund request {commerce.short_ref('REF', refund_id)} for order {order_no} was "
        "created and sent to the team for review. The customer will get an update in this "
        "chat, usually within 24 hours."
    )


@tool
async def escalate_to_human(
    subject: str, summary: str, priority: str, config: RunnableConfig
) -> str:
    """Hand the conversation to a human team member. `priority` is low, normal or high.
    `summary` should let a teammate act without reading the whole chat."""
    tenant_id, conversation_id = _ctx(config)
    async with session_factory()() as session:
        ticket = await commerce.create_ticket(
            session,
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            subject=subject,
            summary=summary,
            priority=priority,
        )
        await session.commit()
        ref = commerce.short_ref("T", ticket.id)
    return f"Escalated as ticket {ref}. A team member will reply in this chat soon."


CUSTOMER_TOOLS = [search_knowledge_base, get_order_status, request_refund, escalate_to_human]
