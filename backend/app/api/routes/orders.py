from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AdminUser, CurrentUser, SessionDep
from app.db.models import Order
from app.schemas import ImportResult, OrderIn, OrderOut
from app.services.commerce import normalise_order_number

router = APIRouter(prefix="/orders", tags=["orders"])

_ITEM_RE = re.compile(r"^(?P<name>.+?)\s*[xX×]\s*(?P<qty>\d+)$")  # noqa: RUF001


@router.get("", response_model=list[OrderOut])
async def list_orders(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    q: str | None = None,
) -> list[Order]:
    stmt = select(Order).where(Order.tenant_id == user.tenant_id)
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Order.order_number.ilike(like), Order.customer_name.ilike(like)))
    rows = await session.execute(stmt.order_by(Order.placed_at.desc()).limit(200))
    return list(rows.scalars().all())


async def upsert_orders(session: AsyncSession, tenant_id, orders: list[OrderIn]) -> ImportResult:
    created = updated = 0
    for incoming in orders:
        number = normalise_order_number(incoming.order_number)
        existing = (
            await session.execute(
                select(Order).where(Order.tenant_id == tenant_id, Order.order_number == number)
            )
        ).scalar_one_or_none()
        values = incoming.model_dump(mode="python", exclude={"order_number", "items"})
        values["items"] = [item.model_dump(mode="json") for item in incoming.items]
        if existing is None:
            session.add(Order(tenant_id=tenant_id, order_number=number, **values))
            created += 1
        else:
            for key, value in values.items():
                setattr(existing, key, value)
            updated += 1
    await session.commit()
    return ImportResult(created=created, updated=updated)


@router.post("/import", response_model=ImportResult)
async def import_orders(
    orders: list[OrderIn], user: AdminUser, session: SessionDep
) -> ImportResult:
    """Upsert orders by order number (JSON). Use this to sync from your store."""
    return await upsert_orders(session, user.tenant_id, orders)


def _parse_items(raw: str) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for part in filter(None, (p.strip() for p in raw.split(";"))):
        match = _ITEM_RE.match(part)
        if match:
            items.append({"name": match["name"].strip(), "qty": int(match["qty"])})
        else:
            items.append({"name": part, "qty": 1})
    return items


@router.post("/import-csv", response_model=ImportResult)
async def import_orders_csv(
    user: AdminUser, session: SessionDep, file: Annotated[UploadFile, File()]
) -> ImportResult:
    """CSV columns: order_number, customer_name, customer_phone, total_amount, status,
    placed_at, items ("Shila Coaster x2; Lau Candle x1"), carrier, tracking_number,
    tracking_url, shipped_at, delivered_at."""
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    orders: list[OrderIn] = []
    for line_no, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        clean = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        try:
            orders.append(
                OrderIn(
                    order_number=clean["order_number"],
                    customer_name=clean["customer_name"],
                    customer_phone=clean["customer_phone"],
                    customer_email=clean.get("customer_email") or None,
                    items=_parse_items(clean.get("items", "")),
                    total_amount=Decimal(clean["total_amount"]),
                    status=clean.get("status") or "paid",
                    carrier=clean.get("carrier") or None,
                    tracking_number=clean.get("tracking_number") or None,
                    tracking_url=clean.get("tracking_url") or None,
                    placed_at=datetime.fromisoformat(clean["placed_at"]),
                    shipped_at=datetime.fromisoformat(clean["shipped_at"])
                    if clean.get("shipped_at")
                    else None,
                    delivered_at=datetime.fromisoformat(clean["delivered_at"])
                    if clean.get("delivered_at")
                    else None,
                )
            )
        except (KeyError, ValueError, InvalidOperation, ValidationError) as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Row {line_no}: {exc}"
            ) from exc
    return await upsert_orders(session, user.tenant_id, orders)
