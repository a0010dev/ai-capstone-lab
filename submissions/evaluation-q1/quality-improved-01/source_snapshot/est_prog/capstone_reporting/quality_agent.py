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

from .runtime import ReportingDeps, _run_with_agent
from .quality_instructions import QUALITY_INSTRUCTIONS
from .quality_view import agent_view
from .tools import QUALITY_TOOLS


def _retryable(function):
    # functools.wraps preserves the real typed tool signature/schema and docs.
    @wraps(function)
    async def call(*args, **kwargs):
        try:
            return agent_view(function.__name__, await function(*args, **kwargs))
        except ValueError as exc:
            raise ModelRetry(str(exc)) from exc
    return call


def _evidence_values(value, *, percentage=False):
    """Collect explicit identifiers/percentages; do not derive new metrics."""
    ids, percentages = set(), []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"record_id", "control_id", "document_id"} and isinstance(item, str):
                ids.add(item)
            more_ids, more_pct = _evidence_values(item, percentage=percentage or "pct" in key)
            ids.update(more_ids); percentages.extend(more_pct)
    elif isinstance(value, list):
        for item in value:
            more_ids, more_pct = _evidence_values(item, percentage=percentage)
            ids.update(more_ids); percentages.extend(more_pct)
    elif percentage and type(value) in (int, float):
        percentages.append(value)
    return ids, percentages


def create_quality_agent(model: Model) -> Agent[ReportingDeps, str]:
    agent = Agent(
        model, deps_type=ReportingDeps, output_type=str,
        instructions=QUALITY_INSTRUCTIONS,
        model_settings={"temperature": 0} if model.model_name == "gpt-4o-mini" else {},
        tools=[Tool(_retryable(f), strict=True, sequential=True) for f in QUALITY_TOOLS],
        retries={"tools": 2, "output": 3}, capabilities=[Instrumentation()], name="quality_reporting",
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
        issues = []
        missing = sorted(value for value in metadata if value not in answer)
        if missing:
            issues.append("Include retrieved source dataset and snapshot date: " + ", ".join(missing))
        current_returns.reverse()
        if current_returns and current_returns[-1].outcome != "success":
            issues.append("The last tool failed. An error does not establish missing data. Correct its arguments or retrieve valid evidence with an appropriate tool before answering.")
        available = [p for m in ctx.messages for p in m.parts if isinstance(p, ToolReturnPart) and p.outcome == "success" and isinstance(p.content, dict)]
        requested_of = re.findall(r"\b(?:of|fitxa|ordre de fabricació)\s*#?\s*(\d+)\b", question, re.IGNORECASE)
        known_of = set()
        for p in available:
            for key in ("fitxes", "denominator_fitxes", "numerator_fitxes"):
                known_of.update(p.content.get(key, []))
            known_of.update(p.content.get("coverage", {}).get("fitxes_without_eligible_te", []))
            if "target_fitxa" in p.content:
                known_of.add(p.content["target_fitxa"])
        if not {int(f) for f in requested_of} <= known_of:
            issues.append("Retrieve the requested OF with analyze_quality and filters.fitxes before making case-specific claims.")
        folded = "".join(c for c in unicodedata.normalize("NFKD", question.casefold()) if not unicodedata.combining(c))
        investigating = any(word in folded for word in ("per que", "why", "causa", "cause", "detall", "detail", "antecedent", "precedent", "investig", "explain", "explica", "podrien", "incloses"))
        analyses = [p.content for p in current_returns if p.outcome == "success" and p.tool_name == "analyze_quality" and isinstance(p.content, dict) and p.content.get("result_type") != "dataset_overview"]
        metadata_only = (not analyses and not requested_of and any(
            p.outcome == "success" and p.tool_name == "analyze_quality" and isinstance(p.content, dict)
            and p.content.get("result_type") == "dataset_overview" for p in current_returns))
        evidence = [p.content for p in available if p.tool_name == "get_quality_evidence"]
        if investigating and (analyses or requested_of):
            # Different breakdown/metric queries can legitimately share population
            # evidence. The backend validates each reference; do not require the
            # evidence to belong to the last analysis or to every query draft.
            if analyses:
                evidence = [p.content for p in current_returns if p.outcome == "success" and p.tool_name == "get_quality_evidence" and isinstance(p.content, dict)]
            evidenced_of = {f for page in evidence for f in page.get("denominator_fitxes", [])}
            if not evidence or not {int(f) for f in requested_of} <= evidenced_of:
                issues.append("This is an investigation: use analyze_quality for the requested OF/population, then get_quality_evidence with its exact query_ref before answering. Retrieve source records and documents, not only totals.")
        known_ids, percentages = set(), [100]  # 100% is the defined occurrence-rate threshold.
        for p in available:
            ids, pct = _evidence_values(p.content)
            known_ids.update(ids); percentages.extend(pct)
        cited = set(re.findall(r"\b(?:DEMO|OBS|ACP)-[A-Za-z0-9-]+\b", answer))
        if cited - known_ids:
            issues.append("Use only exact retrieved record/control/document IDs; these were not retrieved: " + ", ".join(sorted(cited - known_ids)))
        if investigating and not metadata_only and any(p.tool_name == "get_quality_evidence" for p in available) and known_ids and not any(i in answer for i in known_ids):
            issues.append("Cite a retrieved record, control or document ID supporting this investigation.")
        if available:
            for match in re.finditer(r"(?<![\d.,])([+\-−]?\d+(?:[.,]\d+)?)\s*%", answer):
                literal = match.group(1).replace("−", "-").replace(",", ".")
                number = float(literal)
                decimals = len(literal.split(".")[1]) if "." in literal else 0
                tolerance = 0.5 * 10 ** -decimals + 1e-8
                if not any(abs(abs(number) - abs(pct)) <= tolerance for pct in percentages):
                    issues.append(f"Percentage {match.group(0)} was not returned by a tool. Remove it or retrieve the appropriate named metric; do not compute new percentages.")
        if issues:
            raise ModelRetry("\n".join(issues))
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
