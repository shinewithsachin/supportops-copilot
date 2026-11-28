"""Public endpoints used by the embeddable chat widget.

Auth: the business's public widget key (X-Widget-Key) identifies the tenant; each conversation
also has a secret token (X-Conversation-Token) so one customer cannot read another's chat.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import select

from app.api.deps import (
    SessionDep,
    WidgetConversation,
    WidgetTenant,
    rate_limit_chat,
)
from app.core.security import new_conversation_token
from app.db.models import Conversation, Message, Tenant
from app.db.session import session_factory
from app.schemas import (
    ChatIn,
    ChatOut,
    FeedbackIn,
    PublicMessageOut,
    WidgetConfigOut,
    WidgetStartIn,
    WidgetStartOut,
)
from app.services.chat import run_turn, stream_turn
from app.services.observability import send_feedback

router = APIRouter(prefix="/widget", tags=["widget (public)"])


@router.get("/config", response_model=WidgetConfigOut)
async def widget_config(tenant: WidgetTenant) -> WidgetConfigOut:
    return WidgetConfigOut(
        business_name=tenant.name,
        welcome_message=tenant.settings.get("welcome_message", "Hi! How can we help?"),
        brand_color=tenant.settings.get("brand_color", "#2f6f5e"),
    )


@router.post("/conversations", response_model=WidgetStartOut, status_code=201)
async def start_conversation(
    body: WidgetStartIn, tenant: WidgetTenant, session: SessionDep
) -> WidgetStartOut:
    conversation = Conversation(
        tenant_id=tenant.id,
        channel=body.channel,
        customer_name=body.customer_name,
        customer_contact=body.customer_contact,
        access_token=new_conversation_token(),
    )
    session.add(conversation)
    await session.commit()
    return WidgetStartOut(
        conversation_id=conversation.id,
        conversation_token=conversation.access_token,
        welcome_message=tenant.settings.get("welcome_message", "Hi! How can we help?"),
    )


@router.get("/conversations/{conversation_id}/messages", response_model=list[PublicMessageOut])
async def list_messages(
    conversation: WidgetConversation,
    session: SessionDep,
    after: Annotated[datetime | None, Query()] = None,
) -> list[Message]:
    """Poll for new messages (refund decisions and team replies arrive asynchronously)."""
    stmt = select(Message).where(Message.conversation_id == conversation.id)
    if after is not None:
        stmt = stmt.where(Message.created_at > after)
    rows = await session.execute(stmt.order_by(Message.created_at))
    return list(rows.scalars().all())


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ChatOut,
    dependencies=[Depends(rate_limit_chat)],
)
async def send_message(
    body: ChatIn, conversation: WidgetConversation, tenant: WidgetTenant, session: SessionDep
) -> ChatOut:
    customer_message, reply = await run_turn(session, tenant, conversation, body.content)
    return ChatOut(
        customer_message=PublicMessageOut.model_validate(customer_message),
        reply=PublicMessageOut.model_validate(reply),
        conversation_status=conversation.status,
    )


@router.post(
    "/conversations/{conversation_id}/messages/stream",
    response_class=EventSourceResponse,
    dependencies=[Depends(rate_limit_chat)],
)
async def stream_message(
    body: ChatIn, conversation: WidgetConversation, tenant: WidgetTenant
) -> AsyncIterator[ServerSentEvent]:
    """Server-Sent Events: `message`, `tool`, `token` (repeated) and `done`."""
    conversation_id, tenant_id = conversation.id, tenant.id
    async with session_factory()() as session:
        fresh_tenant = await session.get(Tenant, tenant_id)
        fresh_conversation = await session.get(Conversation, conversation_id)
        assert fresh_tenant is not None and fresh_conversation is not None
        async for event in stream_turn(session, fresh_tenant, fresh_conversation, body.content):
            yield ServerSentEvent(event=event["event"], data=event["data"])


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def message_feedback(
    message_id: uuid.UUID,
    body: FeedbackIn,
    conversation: WidgetConversation,
    session: SessionDep,
    background: BackgroundTasks,
) -> None:
    message = await session.get(Message, message_id)
    if message is None or message.conversation_id != conversation.id or message.role != "assistant":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    message.feedback_score = body.score
    message.feedback_comment = body.comment
    await session.commit()
    if message.run_id:
        background.add_task(send_feedback, message.run_id, body.score, body.comment)
