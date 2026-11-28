"""Process-wide agent runtime: compiled graphs and the Postgres checkpointer pool."""

from __future__ import annotations

import logging
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class AgentRuntime:
    def __init__(self) -> None:
        self._pool: AsyncConnectionPool | None = None
        self.checkpointer: Any = None
        self.chat_graph: Any = None
        self.refund_graph: Any = None

    async def startup(self, *, durable: bool = True) -> None:
        from app.agent.graph import build_chat_graph
        from app.agent.refund_workflow import build_refund_graph

        if durable:
            settings = get_settings()
            self._pool = AsyncConnectionPool(
                settings.psycopg_url,
                min_size=1,
                max_size=4,
                open=False,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            )
            await self._pool.open()
            saver = AsyncPostgresSaver(self._pool)  # type: ignore[arg-type]
            await saver.setup()
            self.checkpointer = saver
        else:
            self.checkpointer = InMemorySaver()
        self.chat_graph = build_chat_graph()
        self.refund_graph = build_refund_graph(self.checkpointer)
        logger.info("Agent runtime ready (durable=%s)", durable)

    async def shutdown(self) -> None:
        if self._pool is not None:
            await self._pool.close()
        self._pool = None


runtime = AgentRuntime()
