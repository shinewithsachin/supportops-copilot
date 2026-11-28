"""Test setup: a real Postgres database (TEST_DATABASE_URL), the scripted LLM and hash
embeddings, so the suite is deterministic, free and runs offline."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest


def _test_db_from_dotenv() -> str | None:
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return None
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("TEST_DATABASE_URL="):
            return line.split("=", 1)[1].strip() or None
    return None


TEST_DB = (
    os.environ.get("TEST_DATABASE_URL")
    or _test_db_from_dotenv()
    or "postgresql+asyncpg://postgres:postgres@localhost:5432/supportops_test"
)
os.environ.update(
    {
        "DATABASE_URL": TEST_DB,
        "ENVIRONMENT": "test",
        "LLM_PROVIDER": "scripted",
        "LLM_FALLBACK_PROVIDER": "",
        "EMBEDDINGS_PROVIDER": "hash",
        "LANGSMITH_TRACING": "false",
        "JWT_SECRET": "test-secret-that-is-long-enough-for-hs256",
        "WIDGET_RATE_LIMIT_PER_MINUTE": "1000",
    }
)

import httpx  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent

if sys.platform == "win32":
    # psycopg's async driver (LangGraph checkpointer) needs a selector loop on Windows.
    def pytest_asyncio_loop_factories(config, item):  # type: ignore[no-untyped-def]
        return {"selector": asyncio.SelectorEventLoop}


def _reset_database() -> None:
    import asyncpg

    async def reset() -> None:
        conn = await asyncpg.connect(TEST_DB.replace("postgresql+asyncpg://", "postgresql://"))
        try:
            await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        finally:
            await conn.close()

    asyncio.run(reset(), loop_factory=asyncio.SelectorEventLoop)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env={**os.environ},
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"alembic upgrade failed:\n{result.stderr[-3000:]}")


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    _reset_database()


@pytest.fixture(scope="session")
async def app_ctx(database: None) -> AsyncIterator[object]:
    from app.db.session import session_factory
    from app.main import app, lifespan
    from app.seed import seed_demo

    async with lifespan(app):
        async with session_factory()() as session:
            await seed_demo(session, reset=True)
        yield app


@pytest.fixture(scope="session")
async def client(app_ctx: object) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app_ctx)  # type: ignore[arg-type]
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session")
async def owner_headers(client: httpx.AsyncClient) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/login", json={"email": "rooh.owner@example.com", "password": "demo12345"}
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


ROOH_WIDGET = {"X-Widget-Key": "wk_demo_rooh_and_clay"}
BRIGHT_WIDGET = {"X-Widget-Key": "wk_demo_bright_minds"}


class ChatSession:
    def __init__(
        self, client: httpx.AsyncClient, conversation_id: str, token: str, widget: dict[str, str]
    ) -> None:
        self.client = client
        self.id = conversation_id
        self.headers = {**widget, "X-Conversation-Token": token}

    async def say(self, text: str) -> dict:  # type: ignore[type-arg]
        res = await self.client.post(
            f"/api/v1/widget/conversations/{self.id}/messages",
            json={"content": text},
            headers=self.headers,
        )
        assert res.status_code == 200, res.text
        return res.json()


@pytest.fixture
def new_chat(client: httpx.AsyncClient):  # type: ignore[no-untyped-def]
    async def factory(widget: dict[str, str] | None = None) -> ChatSession:
        widget = widget or ROOH_WIDGET
        res = await client.post("/api/v1/widget/conversations", json={}, headers=widget)
        assert res.status_code == 201, res.text
        body = res.json()
        return ChatSession(client, body["conversation_id"], body["conversation_token"], widget)

    return factory
