"""PydanticAI quality investigator over the four validated JSON-backed tools."""
import argparse
import asyncio
from calendar import monthrange
from datetime import datetime
from functools import wraps
import json
import os
from pathlib import Path
import re
import unicodedata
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
        year = ctx.deps.reference_date.year
        months = "; ".join(f"{year}-{m:02d}-01..{year}-{m:02d}-{monthrange(year, m)[1]}" for m in range(1, 13))
        return f"Reference date (Europe/Madrid): {ctx.deps.reference_date.isoformat()}\nValid inclusive month boundaries for reference year: {months}"

    @agent.output_validator
    def require_evidence_metadata(ctx: RunContext[ReportingDeps], answer: str) -> str:
        # Check this turn's successful retrievals, not unrelated old sources.
        # Follow-up reuse is governed by instructions; this checks metadata only.
        metadata = set()
        current_returns = []
        question = ""
        for message in reversed(ctx.messages):
            if any(isinstance(p, UserPromptPart) for p in message.parts):
                question = " ".join(p.content for p in message.parts if isinstance(p, UserPromptPart) and isinstance(p.content, str))
                break
            for part in message.parts:
                if isinstance(part, ToolReturnPart):
                    current_returns.append(part)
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
        current_returns.reverse()
        if current_returns and current_returns[-1].outcome != "success":
            raise ModelRetry("The last tool failed. An error does not establish missing data. Correct its arguments or retrieve valid evidence with an appropriate tool before answering.")
        available = [p for m in ctx.messages for p in m.parts if isinstance(p, ToolReturnPart) and p.outcome == "success" and isinstance(p.content, dict)]
        requested_of = re.findall(r"\b(?:of|fitxa|ordre de fabricació)\s*#?\s*(\d+)\b", question, re.IGNORECASE)
        if requested_of and not any(p.tool_name in {"analyze_quality", "get_quality_evidence", "find_quality_precedents"} for p in available):
            raise ModelRetry("Retrieve the requested OF with analyze_quality and filters.fitxes before making case-specific claims.")
        folded = "".join(c for c in unicodedata.normalize("NFKD", question.casefold()) if not unicodedata.combining(c))
        investigating = any(word in folded for word in ("per que", "why", "causa", "cause", "detall", "detail", "antecedent", "precedent", "investig", "explain", "explica", "podrien", "incloses"))
        analyses = [p.content for p in current_returns if p.outcome == "success" and p.tool_name == "analyze_quality" and isinstance(p.content, dict)]
        evidence_refs = {p.content.get("query_ref") for p in available if p.tool_name == "get_quality_evidence"}
        if investigating and (analyses or requested_of):
            relevant = analyses or [p.content for p in available if p.tool_name == "analyze_quality"]
            missing_refs = [r["query_ref"] for r in relevant if r.get("query_ref") not in evidence_refs]
            if not relevant or missing_refs:
                raise ModelRetry("This is an investigation: use analyze_quality for the requested OF/population, then get_quality_evidence with its exact query_ref before answering. Retrieve source records and documents, not only totals.")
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
