from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, SessionDep
from app.db.models import Conversation, Message
from app.schemas import (
    AgentReplyIn,
    ConversationDetail,
    ConversationOut,
    ConversationUpdateIn,
    MessageOut,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


async def _get_owned(session, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None or conversation.tenant_id != tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conversation


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    feedback: Annotated[str | None, Query(pattern="^(negative)$")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[ConversationOut]:
    stmt = select(Conversation).where(Conversation.tenant_id == user.tenant_id)
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)
    if feedback == "negative":
        negative = select(Message.conversation_id).where(
            Message.tenant_id == user.tenant_id, Message.feedback_score == 0
        )
        stmt = stmt.where(Conversation.id.in_(negative))
    conversations = list(
        (await session.execute(stmt.order_by(Conversation.last_message_at.desc()).limit(limit)))
        .scalars()
        .all()
    )
    ids = [c.id for c in conversations]
    counts: dict[uuid.UUID, int] = {}
    last: dict[uuid.UUID, str] = {}
    if ids:
        for conversation_id, count in await session.execute(
            select(Message.conversation_id, func.count())
            .where(Message.conversation_id.in_(ids))
            .group_by(Message.conversation_id)
        ):
            counts[conversation_id] = count
        for conversation_id, content in await session.execute(
            select(Message.conversation_id, Message.content)
            .where(Message.conversation_id.in_(ids))
            .distinct(Message.conversation_id)
            .order_by(Message.conversation_id, Message.created_at.desc())
        ):
            last[conversation_id] = content[:160]
    return [
        ConversationOut.model_validate(c).model_copy(
            update={"message_count": counts.get(c.id, 0), "last_message": last.get(c.id)}
        )
        for c in conversations
    ]


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ConversationDetail:
    conversation = await _get_owned(session, user.tenant_id, conversation_id)
    messages = (
        (
            await session.execute(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at)
            )
        )
        .scalars()
        .all()
    )
    base = ConversationOut.model_validate(conversation)
    return ConversationDetail(
        **base.model_dump(exclude={"message_count", "last_message"}),
        message_count=len(messages),
        last_message=messages[-1].content[:160] if messages else None,
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: uuid.UUID, body: ConversationUpdateIn, user: CurrentUser, session: SessionDep
) -> Conversation:
    conversation = await _get_owned(session, user.tenant_id, conversation_id)
    conversation.status = body.status
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.post(
    "/{conversation_id}/reply", response_model=MessageOut, status_code=status.HTTP_201_CREATED
)
async def reply_as_team(
    conversation_id: uuid.UUID, body: AgentReplyIn, user: CurrentUser, session: SessionDep
) -> Message:
    """A team member replies in the customer's chat (after an escalation)."""
    conversation = await _get_owned(session, user.tenant_id, conversation_id)
    message = Message(
        tenant_id=user.tenant_id,
        conversation_id=conversation.id,
        role="human_agent",
        content=body.content.strip(),
        model=user.full_name,
    )
    session.add(message)
    conversation.last_message_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(message)
    return message
