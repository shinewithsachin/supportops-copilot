"""Order, refund and ticket operations shared by the agent tools, the admin API and the MCP
server. Every function is tenant-scoped."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Order, RefundRequest, Tenant, Ticket

DEFAULT_REFUND_WINDOW_DAYS = 2


def short_ref(prefix: str, value: uuid.UUID) -> str:
    return f"{prefix}-{str(value)[:8].upper()}"


def normalise_order_number(order_number: str) -> str:
    return order_number.strip().upper().replace(" ", "")


async def find_order(
    session: AsyncSession, tenant_id: uuid.UUID, order_number: str
) -> Order | None:
    return (
        await session.execute(
            select(Order).where(
                Order.tenant_id == tenant_id,
                func.upper(Order.order_number) == normalise_order_number(order_number),
            )
        )
    ).scalar_one_or_none()


async def verify_order(
    session: AsyncSession, tenant_id: uuid.UUID, order_number: str, phone_last4: str
) -> Order | None:
    """Return the order only if the phone digits match. Same result for 'not found' and
    'wrong phone' so the endpoint cannot be used to discover valid order numbers."""
    order = await find_order(session, tenant_id, order_number)
    digits = "".join(ch for ch in phone_last4 if ch.isdigit())
    if order is None or len(digits) != 4:
        return None
    if not "".join(ch for ch in order.customer_phone if ch.isdigit()).endswith(digits):
        return None
    return order


def describe_items(order: Order) -> str:
    parts = [f"{item.get('name', 'item')} x{item.get('qty', 1)}" for item in order.items]
    return ", ".join(parts) or "your items"


def describe_order_status(order: Order) -> str:
    items = describe_items(order)
    fmt = "%d %b %Y"
    if order.status == "delivered" and order.delivered_at:
        return (
            f"Order {order.order_number} ({items}) was delivered on "
            f"{order.delivered_at.strftime(fmt)}."
        )
    if order.status == "shipped":
        when = order.shipped_at.strftime(fmt) if order.shipped_at else "recently"
        tracking = (
            f" Tracking number: {order.tracking_number}"
            + (f" (track at {order.tracking_url})" if order.tracking_url else "")
            + "."
            if order.tracking_number
            else ""
        )
        return (
            f"Order {order.order_number} ({items}) was shipped on {when} via "
            f"{order.carrier or 'our courier partner'}.{tracking} Typical delivery is 3-5 days."
        )
    if order.status == "paid":
        return (
            f"Order {order.order_number} ({items}) is confirmed and being handmade/packed. "
            "It usually ships within 2-4 working days."
        )
    if order.status == "pending":
        return f"Order {order.order_number} is awaiting payment confirmation."
    if order.status == "cancelled":
        return f"Order {order.order_number} was cancelled."
    if order.status == "refunded":
        return f"Order {order.order_number} has been refunded."
    return f"Order {order.order_number} status: {order.status}."


async def evaluate_refund_policy(
    tenant: Tenant, order: Order, refund: RefundRequest
) -> dict[str, Any]:
    window_days = int(tenant.settings.get("refund_window_days", DEFAULT_REFUND_WINDOW_DAYS))
    checks: list[dict[str, Any]] = []
    delivered = order.status == "delivered" and order.delivered_at is not None
    checks.append(
        {"check": "Order delivered", "passed": delivered, "detail": f"status = {order.status}"}
    )
    if delivered and order.delivered_at:
        age_days = (refund.created_at - order.delivered_at).total_seconds() / 86400
        checks.append(
            {
                "check": f"Reported within {window_days} days of delivery",
                "passed": age_days <= window_days,
                "detail": f"{age_days:.1f} days after delivery",
            }
        )
    checks.append(
        {
            "check": "Unboxing video shared on WhatsApp",
            "passed": refund.video_confirmed,
            "detail": "customer confirmed" if refund.video_confirmed else "not confirmed",
        }
    )
    passed = all(c["passed"] for c in checks)
    return {
        "passed": passed,
        "checks": checks,
        "recommendation": "approve" if passed else "review carefully",
    }


async def open_refund_for_order(
    session: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID
) -> RefundRequest | None:
    return (
        await session.execute(
            select(RefundRequest).where(
                RefundRequest.tenant_id == tenant_id,
                RefundRequest.order_id == order_id,
                RefundRequest.status == "pending_review",
            )
        )
    ).scalar_one_or_none()


async def create_refund_request(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    order: Order,
    conversation_id: uuid.UUID | None,
    reason: str,
    video_confirmed: bool,
) -> RefundRequest:
    refund = RefundRequest(
        tenant_id=tenant_id,
        order_id=order.id,
        conversation_id=conversation_id,
        reason=reason[:2000],
        video_confirmed=video_confirmed,
        requested_amount=Decimal(order.total_amount),
        status="pending_review",
        created_at=datetime.now(UTC),
    )
    session.add(refund)
    await session.flush()
    return refund


async def create_ticket(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    subject: str,
    summary: str,
    priority: str = "normal",
) -> Ticket:
    ticket = Ticket(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        subject=subject[:200],
        summary=summary,
        priority=priority if priority in {"low", "normal", "high"} else "normal",
    )
    session.add(ticket)
    if conversation_id:
        conversation = await session.get(Conversation, conversation_id)
        if conversation and conversation.tenant_id == tenant_id:
            conversation.status = "escalated"
    await session.flush()
    return ticket
