from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from langgraph.types import Command
from sqlalchemy import select

from app.agent.refund_workflow import thread_config
from app.agent.runtime import runtime
from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.db.models import RefundRequest
from app.schemas import RefundDecisionIn, RefundOut
from app.services.commerce import short_ref

router = APIRouter(prefix="/refunds", tags=["refunds"])


def to_out(refund: RefundRequest) -> RefundOut:
    return RefundOut(
        id=refund.id,
        reference=short_ref("REF", refund.id),
        order_number=refund.order.order_number,
        customer_name=refund.order.customer_name,
        conversation_id=refund.conversation_id,
        reason=refund.reason,
        video_confirmed=refund.video_confirmed,
        requested_amount=refund.requested_amount,
        approved_amount=refund.approved_amount,
        status=refund.status,
        policy_check=refund.policy_check,
        decision_note=refund.decision_note,
        created_at=refund.created_at,
        decided_at=refund.decided_at,
    )


@router.get("", response_model=list[RefundOut])
async def list_refunds(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> list[RefundOut]:
    stmt = select(RefundRequest).where(RefundRequest.tenant_id == user.tenant_id)
    if status_filter:
        stmt = stmt.where(RefundRequest.status == status_filter)
    rows = await session.execute(stmt.order_by(RefundRequest.created_at.desc()).limit(200))
    return [to_out(r) for r in rows.scalars().unique().all()]


@router.post("/{refund_id}/decision", response_model=RefundOut)
async def decide_refund(
    refund_id: uuid.UUID, body: RefundDecisionIn, user: AdminUser, session: SessionDep
) -> RefundOut:
    """Resume the paused refund workflow with a human decision."""
    refund = await session.get(RefundRequest, refund_id)
    if refund is None or refund.tenant_id != user.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Refund not found")
    if refund.status != "pending_review":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Refund is already {refund.status}")
    if body.amount is not None and body.amount > refund.requested_amount:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Amount exceeds the order total")

    config = thread_config(refund.id)
    snapshot = await runtime.refund_graph.aget_state(config)
    if not snapshot.next:
        # Workflow never started (e.g. created before a crash): run it up to the review step.
        await runtime.refund_graph.ainvoke(
            {"refund_id": str(refund.id), "tenant_id": str(refund.tenant_id)}, config
        )
    await runtime.refund_graph.ainvoke(
        Command(
            resume={
                "decision": body.decision,
                "amount": str(body.amount) if body.amount is not None else None,
                "note": body.note,
                "user_id": str(user.id),
            }
        ),
        config,
    )
    await session.refresh(refund)
    return to_out(refund)
