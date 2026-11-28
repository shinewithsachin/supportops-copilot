"""Shared FastAPI dependencies: staff auth, roles, widget auth and rate limiting."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.models import Conversation, Tenant, User
from app.db.session import get_session

SessionDep = Annotated[AsyncSession, Depends(get_session)]
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: str):
    async def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for your role")
        return user

    return checker


AdminUser = Annotated[User, Depends(require_roles("owner", "admin"))]


async def get_widget_tenant(
    session: SessionDep,
    x_widget_key: Annotated[str | None, Header()] = None,
) -> Tenant:
    if not x_widget_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing X-Widget-Key header")
    tenant = (
        await session.execute(select(Tenant).where(Tenant.widget_key == x_widget_key))
    ).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown widget key")
    return tenant


WidgetTenant = Annotated[Tenant, Depends(get_widget_tenant)]


async def get_widget_conversation(
    conversation_id: uuid.UUID,
    tenant: WidgetTenant,
    session: SessionDep,
    x_conversation_token: Annotated[str | None, Header()] = None,
) -> Conversation:
    conversation = await session.get(Conversation, conversation_id)
    if (
        conversation is None
        or conversation.tenant_id != tenant.id
        or not x_conversation_token
        or conversation.access_token != x_conversation_token
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conversation


WidgetConversation = Annotated[Conversation, Depends(get_widget_conversation)]


class SlidingWindowLimiter:
    """In-process limiter (per widget key + client IP). Swap for Redis when scaling out."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True


limiter = SlidingWindowLimiter()


async def rate_limit_chat(request: Request, tenant: WidgetTenant) -> None:
    client = request.client.host if request.client else "unknown"
    if not limiter.check(f"{tenant.id}:{client}", get_settings().widget_rate_limit_per_minute):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many messages. Please wait a minute."
        )
