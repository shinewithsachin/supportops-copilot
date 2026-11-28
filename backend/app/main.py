"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.runtime import runtime
from app.api.routes import (
    analytics,
    auth,
    conversations,
    health,
    knowledge,
    orders,
    refunds,
    tenant,
    tickets,
    widget,
)
from app.core.config import get_settings
from app.db.session import dispose_engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(name)s: %(message)s")
    settings.export_provider_env()
    await runtime.startup(durable=True)
    try:
        yield
    finally:
        await runtime.shutdown()
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Multi-tenant AI customer support copilot (RAG + LangGraph + MCP).",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    for module in (
        auth,
        tenant,
        knowledge,
        orders,
        conversations,
        refunds,
        tickets,
        analytics,
        widget,
    ):
        app.include_router(module.router, prefix=settings.api_prefix)
    return app


app = create_app()
