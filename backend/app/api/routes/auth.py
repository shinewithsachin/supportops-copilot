from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.core.security import create_access_token, hash_password, new_widget_key, verify_password
from app.db.models import Tenant, User
from app.schemas import LoginIn, MeOut, RegisterIn, TenantSettings, TokenOut

router = APIRouter(prefix="/auth", tags=["auth"])


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:60] or "business"


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, session: SessionDep) -> TokenOut:
    """Create a new business (tenant) and its owner account."""
    email = body.email.lower()
    if (await session.execute(select(User.id).where(User.email == email))).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    slug = slugify(body.business_name)
    if (await session.execute(select(Tenant.id).where(Tenant.slug == slug))).first():
        slug = f"{slug}-{secrets.token_hex(2)}"
    tenant = Tenant(
        name=body.business_name.strip(),
        slug=slug,
        widget_key=new_widget_key(),
        settings=TenantSettings().model_dump(),
    )
    session.add(tenant)
    await session.flush()
    user = User(
        tenant_id=tenant.id,
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role="owner",
    )
    session.add(user)
    await session.commit()
    return TokenOut(access_token=create_access_token(str(user.id), {"tid": str(tenant.id)}))


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: SessionDep) -> TokenOut:
    user = (
        await session.execute(select(User).where(User.email == body.email.lower()))
    ).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return TokenOut(access_token=create_access_token(str(user.id), {"tid": str(user.tenant_id)}))


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        tenant_id=user.tenant_id,
        tenant_name=user.tenant.name,
        tenant_slug=user.tenant.slug,
    )
