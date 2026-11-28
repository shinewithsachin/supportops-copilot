"""API tests against a real Postgres: auth, tenancy, knowledge base, orders, analytics."""

from __future__ import annotations

import httpx

from tests.conftest import BRIGHT_WIDGET

API = "/api/v1"


async def test_health(client: httpx.AsyncClient) -> None:
    res = await client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["vector_backend"] in {"pgvector", "array"}


async def test_register_login_and_me(client: httpx.AsyncClient) -> None:
    res = await client.post(
        f"{API}/auth/register",
        json={
            "business_name": "Test Pottery",
            "full_name": "Test Owner",
            "email": "owner@testpottery.com",
            "password": "supersecret1",
        },
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    me = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["tenant_name"] == "Test Pottery"
    assert me.json()["role"] == "owner"

    dup = await client.post(
        f"{API}/auth/register",
        json={
            "business_name": "X",
            "full_name": "Y Z",
            "email": "owner@testpottery.com",
            "password": "supersecret1",
        },
    )
    assert dup.status_code in {409, 422}

    bad = await client.post(
        f"{API}/auth/login", json={"email": "owner@testpottery.com", "password": "wrong-pass"}
    )
    assert bad.status_code == 401


async def test_admin_routes_need_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"{API}/conversations")).status_code == 401
    bad = await client.get(f"{API}/conversations", headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401


async def test_hybrid_search_finds_policy(
    client: httpx.AsyncClient, owner_headers: dict[str, str]
) -> None:
    res = await client.post(
        f"{API}/documents/search",
        json={"query": "unboxing video damaged refund", "k": 3},
        headers=owner_headers,
    )
    assert res.status_code == 200
    titles = [hit["title"] for hit in res.json()]
    assert "Refund and Damage Policy" in titles


async def test_knowledge_is_isolated_per_tenant(
    client: httpx.AsyncClient, owner_headers: dict[str, str]
) -> None:
    res = await client.post(
        f"{API}/documents/search", json={"query": "JEE batch timings fees"}, headers=owner_headers
    )
    assert all("Bright Minds" not in hit["title"] for hit in res.json())


async def test_add_text_document_and_search(
    client: httpx.AsyncClient, owner_headers: dict[str, str]
) -> None:
    res = await client.post(
        f"{API}/documents/text",
        json={"title": "Diwali Hampers", "content": "Our Diwali hamper has 2 diyas and a candle."},
        headers=owner_headers,
    )
    assert res.status_code == 201, res.text
    assert res.json()["chunk_count"] == 1
    hits = await client.post(
        f"{API}/documents/search", json={"query": "diwali hamper"}, headers=owner_headers
    )
    assert hits.json()[0]["title"] == "Diwali Hampers"


async def test_order_import_json_and_csv(
    client: httpx.AsyncClient, owner_headers: dict[str, str]
) -> None:
    res = await client.post(
        f"{API}/orders/import",
        json=[
            {
                "order_number": "rc-2001",
                "customer_name": "Test",
                "customer_phone": "9000000001",
                "total_amount": "499",
                "placed_at": "2026-11-20T10:00:00+05:30",
                "items": [{"name": "Lau Candle", "qty": 1}],
            }
        ],
        headers=owner_headers,
    )
    assert res.json() == {"created": 1, "updated": 0}

    csv_body = (
        "order_number,customer_name,customer_phone,total_amount,status,placed_at,items\n"
        "RC-2001,Test,9000000001,599,shipped,2026-11-20T10:00:00+05:30,Lau Candle x2\n"
        "RC-2002,Other,9000000002,899,paid,2026-11-21T10:00:00+05:30,Shila Tray x1\n"
    )
    res = await client.post(
        f"{API}/orders/import-csv",
        files={"file": ("orders.csv", csv_body, "text/csv")},
        headers=owner_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json() == {"created": 1, "updated": 1}
    orders = (await client.get(f"{API}/orders?q=RC-200", headers=owner_headers)).json()
    updated = next(o for o in orders if o["order_number"] == "RC-2001")
    assert updated["status"] == "shipped"
    assert updated["items"] == [{"name": "Lau Candle", "qty": 2, "price": None}]


async def test_widget_requires_valid_key(client: httpx.AsyncClient) -> None:
    res = await client.get(f"{API}/widget/config", headers={"X-Widget-Key": "wk_wrong"})
    assert res.status_code == 401
    ok = await client.get(f"{API}/widget/config", headers=BRIGHT_WIDGET)
    assert ok.json()["business_name"] == "Bright Minds Coaching"


async def test_analytics_summary(
    client: httpx.AsyncClient, owner_headers: dict[str, str], new_chat
) -> None:  # type: ignore[no-untyped-def]
    chat = await new_chat()
    await chat.say("How long does delivery take?")
    res = await client.get(f"{API}/analytics/summary?days=7", headers=owner_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["conversations"] >= 1
    assert body["ai_replies"] >= 1
    assert body["tool_usage"].get("search_knowledge_base", 0) >= 1
    assert body["avg_latency_ms"] is not None
