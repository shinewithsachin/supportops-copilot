"""Durable human-in-the-loop refund workflow.

    check_policy -> human_review (interrupt) -> finalize

Each refund runs on its own LangGraph thread (`refund-<id>`). The graph pauses at
`human_review` and its state is persisted by the Postgres checkpointer, so an approval can
arrive hours later, after a deploy or restart, and the workflow resumes where it stopped.
The customer conversation is a separate thread and is never blocked by the pause.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.db.models import Conversation, Message, Order, RefundRequest, Tenant
from app.db.session import session_factory
from app.services.commerce import evaluate_refund_policy, short_ref


class RefundState(TypedDict, total=False):
    refund_id: str
    tenant_id: str
    policy: dict[str, Any]
    decision: dict[str, Any]
    outcome: str


def thread_config(refund_id: uuid.UUID | str) -> dict[str, Any]:
    return {"configurable": {"thread_id": f"refund-{refund_id}"}}


async def check_policy(state: RefundState) -> RefundState:
    async with session_factory()() as session:
        refund = await session.get(RefundRequest, uuid.UUID(state["refund_id"]))
        if refund is None:
            raise ValueError("refund not found")
        tenant = await session.get(Tenant, refund.tenant_id)
        order = await session.get(Order, refund.order_id)
        assert tenant is not None and order is not None
        policy = await evaluate_refund_policy(tenant, order, refund)
        refund.policy_check = policy
        await session.commit()
    return {"policy": policy}


async def human_review(state: RefundState) -> RefundState:
    decision = interrupt(
        {
            "refund_id": state["refund_id"],
            "policy": state.get("policy", {}),
            "question": "Approve this refund?",
        }
    )
    return {"decision": decision}


def _customer_update(order: Order, refund: RefundRequest, approved: bool) -> str:
    ref = short_ref("REF", refund.id)
    if approved:
        amount = refund.approved_amount or refund.requested_amount
        return (
            f"Good news! Your refund {ref} for order {order.order_number} has been approved. "
            f"Rs {amount:,.0f} will reach your original payment method within 5-7 working days."
        )
    note = f" Note from our team: {refund.decision_note}" if refund.decision_note else ""
    return (
        f"We reviewed your refund request {ref} for order {order.order_number} and could not "
        f"approve it this time.{note} Reply here if you'd like to discuss it with our team."
    )


async def finalize(state: RefundState) -> RefundState:
    decision = state.get("decision") or {}
    approved = decision.get("decision") == "approve"
    async with session_factory()() as session:
        refund = await session.get(RefundRequest, uuid.UUID(state["refund_id"]))
        assert refund is not None
        order = await session.get(Order, refund.order_id)
        assert order is not None
        refund.status = "approved" if approved else "rejected"
        if approved:
            amount = decision.get("amount")
            refund.approved_amount = (
                Decimal(str(amount)) if amount is not None else refund.requested_amount
            )
            order.status = "refunded"
        refund.decision_note = decision.get("note")
        refund.decided_by = uuid.UUID(decision["user_id"]) if decision.get("user_id") else None
        refund.decided_at = datetime.now(UTC)

        if refund.conversation_id:
            conversation = await session.get(Conversation, refund.conversation_id)
            if conversation is not None:
                session.add(
                    Message(
                        tenant_id=refund.tenant_id,
                        conversation_id=conversation.id,
                        role="assistant",
                        content=_customer_update(order, refund, approved),
                        tools_used=["refund_workflow"],
                    )
                )
                conversation.last_message_at = datetime.now(UTC)
        await session.commit()
    return {"outcome": "approved" if approved else "rejected"}


def build_refund_graph(checkpointer: Any) -> Any:
    builder = StateGraph(RefundState)
    builder.add_node("check_policy", check_policy)
    builder.add_node("human_review", human_review)
    builder.add_node("finalize", finalize)
    builder.add_edge(START, "check_policy")
    builder.add_edge("check_policy", "human_review")
    builder.add_edge("human_review", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer, name="refund_workflow")
