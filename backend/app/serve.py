"""Run the API: `python -m app.serve --port 8100`.

On Windows, psycopg's async driver (used by the LangGraph Postgres checkpointer) cannot run
on the default Proactor event loop, so the server is started on a SelectorEventLoop.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SupportOps Copilot API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--reload", action="store_true", help="auto-reload on code changes")
    args = parser.parse_args()

    if args.reload:
        # Reload runs the app in a subprocess, which uvicorn already starts on a selector loop.
        uvicorn.run("app.main:app", host=args.host, port=args.port, reload=True)
        return

    config = uvicorn.Config("app.main:app", host=args.host, port=args.port, loop="none")
    server = uvicorn.Server(config)
    if sys.platform == "win32":
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
