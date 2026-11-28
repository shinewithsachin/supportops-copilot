"""Seed two demo businesses: `python -m app.seed [--reset]`.

The Rooh & Clay policies and orders in `seed_data/` are DEMO content for development and
evals. Replace them with the real policies before using the copilot with real customers.
Demo widget keys are fixed so the playground works out of the box; never seed production.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.models import Order, Tenant, User
from app.db.session import dispose_engine, session_factory
from app.schemas import TenantSettings
from app.services.ingestion import ingest_document

SEED_DIR = Path(__file__).resolve().parent.parent / "seed_data"
DEMO_PASSWORD = "demo12345"

TENANTS: list[dict[str, Any]] = [
    {
        "slug": "rooh-and-clay",
        "name": "Rooh & Clay",
        "widget_key": "wk_demo_rooh_and_clay",
        "owner": ("Rooh & Clay Owner", "rooh.owner@example.com"),
        "folder": "rooh-and-clay",
        "settings": TenantSettings(
            welcome_message="Namaste! Ask me about our handmade pieces, your order or refunds.",
            brand_color="#9a5b3c",
            refund_window_days=2,
            support_hours="Mon-Sat, 10am-7pm IST",
        ),
    },
    {
        "slug": "bright-minds",
        "name": "Bright Minds Coaching",
        "widget_key": "wk_demo_bright_minds",
        "owner": ("Bright Minds Admin", "coach.owner@example.com"),
        "folder": "bright-minds",
        "settings": TenantSettings(
            welcome_message="Hi! Ask me about batches, fees or demo classes.",
            brand_color="#3b5bdb",
            refund_window_days=7,
        ),
    },
]


def demo_orders(now: datetime) -> list[dict[str, Any]]:
    day = timedelta(days=1)
    speed_post = {
        "carrier": "India Post Speed Post",
        "tracking_url": "https://www.indiapost.gov.in",
    }
    return [
        {
            "order_number": "RC-1042",
            "customer_name": "Ananya Sharma",
            "customer_phone": "9876544417",
            "status": "shipped",
            "total_amount": "1299",
            "items": [{"name": "Shila Coaster Set (4)", "qty": 1}],
            "placed_at": now - 4 * day,
            "shipped_at": now - 2 * day,
            "tracking_number": "EE123456789IN",
            **speed_post,
        },
        {
            "order_number": "RC-1043",
            "customer_name": "Rahul Verma",
            "customer_phone": "9123452290",
            "status": "delivered",
            "total_amount": "1598",
            "items": [{"name": "Lau Custom Candle", "qty": 2}],
            "placed_at": now - 7 * day,
            "shipped_at": now - 4 * day,
            "delivered_at": now - day,
            "tracking_number": "EE223456789IN",
            **speed_post,
        },
        {
            "order_number": "RC-1044",
            "customer_name": "Priya Nair",
            "customer_phone": "9988771234",
            "status": "paid",
            "total_amount": "2149",
            "items": [
                {"name": "Mrittika Clay Handi", "qty": 1},
                {"name": "Mitti Water Bottle", "qty": 1},
            ],
            "placed_at": now - day,
        },
        {
            "order_number": "RC-1045",
            "customer_name": "Arjun Mehta",
            "customer_phone": "9012345678",
            "status": "delivered",
            "total_amount": "899",
            "items": [{"name": "Shila Tray", "qty": 1}],
            "placed_at": now - 16 * day,
            "shipped_at": now - 13 * day,
            "delivered_at": now - 10 * day,
            "tracking_number": "EE323456789IN",
            **speed_post,
        },
        {
            "order_number": "RC-1046",
            "customer_name": "Sneha Kapoor",
            "customer_phone": "9090901111",
            "status": "pending",
            "total_amount": "799",
            "items": [{"name": "Lau Candle", "qty": 1}],
            "placed_at": now - timedelta(hours=1),
        },
        {
            "order_number": "RC-1047",
            "customer_name": "Vikram Singh",
            "customer_phone": "9811122233",
            "status": "shipped",
            "total_amount": "1899",
            "items": [{"name": "Mrittika Kadhai", "qty": 1}],
            "placed_at": now - 3 * day,
            "shipped_at": now - timedelta(hours=5),
            "tracking_number": "EE423456789IN",
            **speed_post,
        },
        {
            "order_number": "RC-1048",
            "customer_name": "Meera Iyer",
            "customer_phone": "9765432100",
            "status": "delivered",
            "total_amount": "1398",
            "items": [{"name": "Shila Planter", "qty": 2}],
            "placed_at": now - 6 * day,
            "shipped_at": now - 4 * day,
            "delivered_at": now - timedelta(hours=20),
            "tracking_number": "EE523456789IN",
            **speed_post,
        },
    ]


async def seed_demo(session: AsyncSession, *, reset: bool = False) -> dict[str, Tenant]:
    created: dict[str, Tenant] = {}
    now = datetime.now(UTC)
    for spec in TENANTS:
        existing = (
            await session.execute(select(Tenant).where(Tenant.slug == spec["slug"]))
        ).scalar_one_or_none()
        if existing is not None and not reset:
            created[spec["slug"]] = existing
            continue
        if existing is not None:
            await session.execute(delete(Tenant).where(Tenant.id == existing.id))
            await session.flush()

        tenant = Tenant(
            name=spec["name"],
            slug=spec["slug"],
            widget_key=spec["widget_key"],
            settings=spec["settings"].model_dump(),
        )
        session.add(tenant)
        await session.flush()
        full_name, email = spec["owner"]
        session.add(
            User(
                tenant_id=tenant.id,
                email=email,
                full_name=full_name,
                password_hash=hash_password(DEMO_PASSWORD),
                role="owner",
            )
        )
        for path in sorted((SEED_DIR / spec["folder"]).glob("*.md")):
            content = path.read_text(encoding="utf-8")
            title = content.splitlines()[0].lstrip("# ").strip()
            await ingest_document(
                session, tenant_id=tenant.id, title=title, content=content, source="seed"
            )
        if spec["slug"] == "rooh-and-clay":
            for order in demo_orders(now):
                session.add(
                    Order(
                        tenant_id=tenant.id,
                        **{**order, "total_amount": Decimal(order["total_amount"])},
                    )
                )
        created[spec["slug"]] = tenant
    await session.commit()
    return created


async def _main(reset: bool) -> None:
    async with session_factory()() as session:
        tenants = await seed_demo(session, reset=reset)
    await dispose_engine()
    for slug, tenant in tenants.items():
        print(f"{slug}: widget key {tenant.widget_key}")
    print(
        f"Demo logins: rooh.owner@example.com / coach.owner@example.com, password {DEMO_PASSWORD}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo tenants")
    parser.add_argument("--reset", action="store_true", help="delete and recreate demo tenants")
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.run(_main(args.reset), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(_main(args.reset))
