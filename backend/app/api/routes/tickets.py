from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.db.models import Ticket
from app.schemas import TicketOut, TicketUpdateIn
from app.services.commerce import short_ref

router = APIRouter(prefix="/tickets", tags=["tickets"])


def to_out(ticket: Ticket) -> TicketOut:
    return TicketOut(
        id=ticket.id,
        reference=short_ref("T", ticket.id),
        conversation_id=ticket.conversation_id,
        subject=ticket.subject,
        summary=ticket.summary,
        priority=ticket.priority,
        status=ticket.status,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


@router.get("", response_model=list[TicketOut])
async def list_tickets(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> list[TicketOut]:
    stmt = select(Ticket).where(Ticket.tenant_id == user.tenant_id)
    if status_filter:
        stmt = stmt.where(Ticket.status == status_filter)
    rows = await session.execute(stmt.order_by(Ticket.created_at.desc()).limit(200))
    return [to_out(t) for t in rows.scalars().all()]


@router.patch("/{ticket_id}", response_model=TicketOut)
async def update_ticket(
    ticket_id: uuid.UUID, body: TicketUpdateIn, user: CurrentUser, session: SessionDep
) -> TicketOut:
    ticket = await session.get(Ticket, ticket_id)
    if ticket is None or ticket.tenant_id != user.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    if body.status:
        ticket.status = body.status
    if body.priority:
        ticket.priority = body.priority
    await session.commit()
    await session.refresh(ticket)
    return to_out(ticket)
