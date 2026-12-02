"""PydanticAI quality investigator over the four validated JSON-backed tools."""
import argparse
import asyncio
from datetime import datetime
from functools import wraps
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic_ai import Agent, ModelRetry, RunContext, Tool
from pydantic_ai.capabilities import Instrumentation
from pydantic_ai.messages import ToolReturnPart, UserPromptPart
from pydantic_ai.models import Model

from .agent import ReportingDeps, _run_with_agent
from .quality_instructions import QUALITY_INSTRUCTIONS
from .tools import QUALITY_TOOLS


def _retryable(function):
    # functools.wraps preserves the real typed tool signature/schema and docs.
    @wraps(function)
    async def call(*args, **kwargs):
        try:
            return await function(*args, **kwargs)
        except ValueError as exc:
            raise ModelRetry(str(exc)) from exc
    return call


def create_quality_agent(model: Model) -> Agent[ReportingDeps, str]:
    agent = Agent(
        model, deps_type=ReportingDeps, output_type=str,
        instructions=QUALITY_INSTRUCTIONS,
        tools=[Tool(_retryable(f), strict=True, sequential=True) for f in QUALITY_TOOLS],
        retries=2, capabilities=[Instrumentation()], name="quality_reporting",
    )

    @agent.instructions
    def reference_date(ctx: RunContext[ReportingDeps]) -> str:
        return f"Reference date (Europe/Madrid): {ctx.deps.reference_date.isoformat()}"

    @agent.output_validator
    def require_evidence_metadata(ctx: RunContext[ReportingDeps], answer: str) -> str:
        # Check this turn's successful retrievals, not unrelated old sources.
        # Follow-up reuse is governed by instructions; this checks metadata only.
        metadata = set()
        for message in reversed(ctx.messages):
            if any(isinstance(p, UserPromptPart) for p in message.parts):
                break
            for part in message.parts:
                if (isinstance(part, ToolReturnPart) and part.outcome == "success"
                        and part.tool_name in {"analyze_quality", "get_quality_evidence", "find_quality_precedents"}
                        and isinstance(part.content, dict)):
                    for key in ("dataset_id", "snapshot_date"):
                        value = part.content.get(key)
                        if isinstance(value, str):
                            metadata.add(value)
        missing = sorted(value for value in metadata if value not in answer)
        if missing:
            raise ModelRetry("Include retrieved source dataset and snapshot date: " + ", ".join(missing))
        return answer

    return agent


async def run_quality_agent(query, *, model="gpt-4o-mini", today=None,
                            max_rounds=16, on_event=None, message_history=None):
    """Run the new contract; returns answer, trace, native history and usage.

    Accepts a PydanticAI model for offline tests. The existing shared runtime
    manages streaming, retries, request budgets and provider cancellation/cleanup.
    It never loads evaluation scenarios or reference answers.
    """
    if today is None:
        today = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
    return await _run_with_agent(
        query, agent_factory=create_quality_agent, model=model, today=today,
        max_rounds=max_rounds, on_event=on_event, message_history=message_history,
    )


def main():
    parser = argparse.ArgumentParser(description="Ask the quality agent (real model API calls).")
    parser.add_argument("question", nargs="?", help="Question; omit for an interactive conversation")
    parser.add_argument("--model", default=None)
    parser.add_argument("--today", help="ISO reference date for relative periods")
    parser.add_argument("--json", action="store_true", help="Print full result including tool trace")
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    model = args.model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    async def chat():
        history = None
        while True:
            try:
                question = args.question if args.question is not None else input("Tu> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not question or question.lower() in {"exit", "quit", "sortir"}:
                break
            result = await run_quality_agent(question, model=model, today=args.today, message_history=history)
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["answer"])
            history = result["message_history"]
            if args.question is not None:
                break
    asyncio.run(chat())


if __name__ == "__main__":
    main()
