from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.core.security import hash_password, new_widget_key
from app.db.models import Tenant, User
from app.schemas import TenantOut, TenantUpdateIn, UserCreateIn, UserOut

router = APIRouter(prefix="/tenant", tags=["tenant"])


@router.get("", response_model=TenantOut)
async def get_tenant(user: CurrentUser, session: SessionDep) -> Tenant:
    tenant = await session.get(Tenant, user.tenant_id)
    assert tenant is not None
    return tenant


@router.patch("", response_model=TenantOut)
async def update_tenant(body: TenantUpdateIn, user: AdminUser, session: SessionDep) -> Tenant:
    tenant = await session.get(Tenant, user.tenant_id)
    assert tenant is not None
    if body.name:
        tenant.name = body.name.strip()
    if body.settings:
        tenant.settings = {**tenant.settings, **body.settings.model_dump()}
    await session.commit()
    await session.refresh(tenant)
    return tenant


@router.post("/rotate-widget-key", response_model=TenantOut)
async def rotate_widget_key(user: AdminUser, session: SessionDep) -> Tenant:
    tenant = await session.get(Tenant, user.tenant_id)
    assert tenant is not None
    tenant.widget_key = new_widget_key()
    await session.commit()
    await session.refresh(tenant)
    return tenant


@router.get("/users", response_model=list[UserOut])
async def list_users(user: CurrentUser, session: SessionDep) -> list[User]:
    rows = await session.execute(
        select(User).where(User.tenant_id == user.tenant_id).order_by(User.created_at)
    )
    return list(rows.scalars().all())


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreateIn, user: AdminUser, session: SessionDep) -> User:
    email = body.email.lower()
    if (await session.execute(select(User.id).where(User.email == email))).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    member = User(
        tenant_id=user.tenant_id,
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
    )
    session.add(member)
    await session.commit()
    return member
