"""Golden-dataset evals for the support agent, with an optional LangSmith experiment and a CI gate.

    python -m evals.run_evals                      # local run, prints a table
    python -m evals.run_evals --langsmith          # also logs an experiment to LangSmith
    python -m evals.run_evals --min-tool 0.9 --min-content 0.85   # exit 1 below thresholds
    python -m evals.run_evals --pause 30           # wait between cases (free-tier rate limits)

WARNING: re-seeds the demo tenants in DATABASE_URL. Point it at a dev/eval database only.

Scores per case:
  tool_selection  1 if every expected tool was called and no forbidden tool was called.
  answer_content  share of `must_include_any` groups matched (any alternative counts), and 0 if
                  any `must_not_include` phrase appears.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.agent.llm import model_label
from app.agent.runtime import runtime
from app.core.config import get_settings
from app.core.security import new_conversation_token
from app.db.models import Conversation, Message, Tenant
from app.db.session import dispose_engine, session_factory
from app.seed import seed_demo
from app.services.chat import run_turn

HERE = Path(__file__).resolve().parent
DATASET = HERE / "dataset.json"
# Seconds to wait before each case, so free tiers' per-minute token limits aren't hit (--pause).
PAUSE_SECONDS = 0.0


def load_cases() -> list[dict[str, Any]]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


# --- target -------------------------------------------------------------------------------
async def run_case(case: dict[str, Any]) -> dict[str, Any]:
    if PAUSE_SECONDS:
        await asyncio.sleep(PAUSE_SECONDS)
    async with session_factory()() as session:
        slug = case.get("tenant", "rooh-and-clay")
        tenant = (await session.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one()
        conversation = Conversation(
            tenant_id=tenant.id, channel="eval", access_token=new_conversation_token()
        )
        session.add(conversation)
        await session.commit()
        reply: Message | None = None
        tools: list[str] = []
        for turn in case["turns"]:
            _, reply = await run_turn(session, tenant, conversation, turn)
            tools.extend(reply.tools_used)
        assert reply is not None
        return {
            "answer": reply.content,
            "final_turn_tools": reply.tools_used,
            "all_tools": tools,
            "latency_ms": reply.latency_ms,
        }


# --- evaluators ---------------------------------------------------------------------------
def tool_selection(outputs: dict[str, Any], reference: dict[str, Any]) -> float:
    called = set(outputs["all_tools"])
    expected = set(reference.get("expected_tools", []))
    forbidden = set(reference.get("forbidden_tools", []))
    return 1.0 if expected <= called and not (forbidden & called) else 0.0


# Models differ in typography: gpt-oss writes "5-7" with a non-breaking hyphen (U+2011) and
# "48 hours" with a narrow no-break space (U+202F). Score the words, not the glyphs.
_TYPOGRAPHY = str.maketrans(
    {chr(c): "-" for c in (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212)}  # hyphens, dashes
    | {chr(c): "'" for c in (0x2018, 0x2019)}  # curly single quotes
    | {chr(c): '"' for c in (0x201C, 0x201D)}  # curly double quotes
    | {chr(c): " " for c in (0x00A0, 0x2007, 0x2009, 0x202F)}  # no-break and thin spaces
)


def normalize(text: str) -> str:
    return text.translate(_TYPOGRAPHY).lower()


def answer_content(outputs: dict[str, Any], reference: dict[str, Any]) -> float:
    answer = normalize(outputs["answer"])
    if any(normalize(bad) in answer for bad in reference.get("must_not_include", [])):
        return 0.0
    groups = reference.get("must_include_any", [])
    if not groups:
        return 1.0
    hits = sum(1 for group in groups if any(normalize(alt) in answer for alt in group))
    return hits / len(groups)


def reference_of(case: dict[str, Any]) -> dict[str, Any]:
    keys = ("expected_tools", "forbidden_tools", "must_include_any", "must_not_include")
    return {k: case.get(k, []) for k in keys} | {"category": case["category"]}


# --- runners ------------------------------------------------------------------------------
async def run_local(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for case in cases:
        try:
            outputs = await run_case(case)
        except Exception as exc:  # a crash counts as a failure, not a stopped eval
            outputs = {"answer": f"ERROR: {exc}", "all_tools": [], "final_turn_tools": []}
        ref = reference_of(case)
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "tool_selection": tool_selection(outputs, ref),
                "answer_content": answer_content(outputs, ref),
                "answer": outputs["answer"],
                "tools": outputs["all_tools"],
            }
        )
    return results


async def run_langsmith(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from langsmith import Client, aevaluate

    client = Client()
    digest = hashlib.sha256(DATASET.read_bytes()).hexdigest()[:8]
    name = f"supportops-golden-{digest}"
    if not client.has_dataset(dataset_name=name):
        # Always upload the full golden set, even for an --only run: the dataset name is the
        # file's hash, so a partial upload would make every later full run see a partial set.
        dataset = client.create_dataset(name, description="SupportOps Copilot golden set")
        client.create_examples(
            dataset_id=dataset.id,
            examples=[
                {"inputs": {"case": c}, "outputs": reference_of(c), "metadata": {"id": c["id"]}}
                for c in load_cases()
            ],
        )
    # Run only the selected cases (all of them unless --only was given).
    wanted = {c["id"] for c in cases}
    examples = [
        e for e in client.list_examples(dataset_name=name) if (e.metadata or {}).get("id") in wanted
    ]

    async def target(inputs: dict[str, Any]) -> dict[str, Any]:
        return await run_case(inputs["case"])

    def tool_eval(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
        return {"key": "tool_selection", "score": tool_selection(outputs, reference_outputs)}

    def content_eval(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
        return {"key": "answer_content", "score": answer_content(outputs, reference_outputs)}

    settings = get_settings()
    experiment = await aevaluate(
        target,
        data=examples,
        evaluators=[tool_eval, content_eval],
        experiment_prefix=f"{settings.prompt_version}-{model_label().replace(':', '-')}",
        metadata={
            "model": model_label(),
            "prompt_version": settings.prompt_version,
            "commit": os.getenv("GITHUB_SHA", "local")[:12],
        },
        max_concurrency=1,
    )
    results = []
    async for row in experiment:
        case = (row["example"].inputs or {})["case"]
        scores = {r.key: r.score for r in row["evaluation_results"]["results"]}
        outputs = row["run"].outputs or {}
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "tool_selection": float(scores.get("tool_selection") or 0),
                "answer_content": float(scores.get("answer_content") or 0),
                "answer": outputs.get("answer", ""),
                "tools": outputs.get("all_tools", []),
            }
        )
    print(f"LangSmith experiment: {experiment.experiment_name}")
    return results


# --- reporting ----------------------------------------------------------------------------
def summarise(results: list[dict[str, Any]]) -> dict[str, float]:
    n = len(results) or 1
    return {
        "tool_selection": sum(r["tool_selection"] for r in results) / n,
        "answer_content": sum(r["answer_content"] for r in results) / n,
    }


def report(results: list[dict[str, Any]], summary: dict[str, float]) -> str:
    lines = [
        f"## Agent evals ({model_label()}, prompt {get_settings().prompt_version})",
        "",
        f"**Tool selection:** {summary['tool_selection']:.0%} | "
        f"**Answer content:** {summary['answer_content']:.0%} | **Cases:** {len(results)}",
        "",
        "| Case | Category | Tools | Content | Answer |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        answer = r["answer"].replace("\n", " ").replace("|", "/")[:110]
        lines.append(
            f"| {r['id']} | {r['category']} | {r['tool_selection']:.0f} | "
            f"{r['answer_content']:.2f} | {answer} |"
        )
    return "\n".join(lines)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--langsmith", action="store_true", help="log a LangSmith experiment")
    parser.add_argument("--min-tool", type=float, default=0.0)
    parser.add_argument("--min-content", type=float, default=0.0)
    parser.add_argument("--only", help="comma-separated case ids or categories")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds to wait before each case")
    args = parser.parse_args()
    global PAUSE_SECONDS
    PAUSE_SECONDS = args.pause

    settings = get_settings()
    settings.export_provider_env()
    cases = load_cases()
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted or c["category"] in wanted]

    async with session_factory()() as session:
        await seed_demo(session, reset=True)
    await runtime.startup(durable=True)
    try:
        if args.langsmith and settings.tracing_enabled:
            results = await run_langsmith(cases)
        else:
            if args.langsmith:
                print("LANGSMITH_TRACING/LANGSMITH_API_KEY not set: running locally only.")
            results = await run_local(cases)
    finally:
        await runtime.shutdown()
        await dispose_engine()

    return finish(results, args.min_tool, args.min_content)


def finish(results: list[dict[str, Any]], min_tool: float, min_content: float) -> int:
    """Write the report and apply the CI gate (sync: file I/O stays out of the event loop)."""
    summary = summarise(results)
    markdown = report(results, summary)
    print(markdown)
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "latest.json").write_text(
        json.dumps({"summary": summary, "results": results, "run": str(uuid.uuid4())}, indent=2),
        encoding="utf-8",
    )
    if summary_file := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary_file, "a", encoding="utf-8") as fh:
            fh.write(f"{markdown}\n")

    failed = []
    if summary["tool_selection"] < min_tool:
        failed.append(f"tool_selection {summary['tool_selection']:.2f} < {min_tool}")
    if summary["answer_content"] < min_content:
        failed.append(f"answer_content {summary['answer_content']:.2f} < {min_content}")
    if failed:
        print("EVAL GATE FAILED: " + "; ".join(failed))
        return 1
    print("Eval gate passed.")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        code = asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
    else:
        code = asyncio.run(main())
    sys.exit(code)
