"""Run the benchmark and append one record per task run to results/<name>/runs.jsonl.

    python -m toolgrader.run --name pilot --models claude-haiku-5-5 --tasks 10 --dry-run
    python -m toolgrader.run --name pilot --models claude-haiku-5-5 --tasks 10 --max-cost 1.00
    python -m toolgrader.run --name test --models claude-haiku-5-5 --split held_out --descriptions results/rewrite/best.json --max-cost 1.00

Run the same command again to resume: finished runs are skipped and --max-cost is
the total for the results folder, including earlier sessions.
"""

import argparse
import asyncio
import json
import random
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import anthropic
from mcp.server.mcpserver.exceptions import ToolError

from .agent import SYSTEM_PROMPT, call_tool, connect, run_task, tool_definitions
from .budget import PRICES, USAGE_KEYS, Budget, BudgetExceeded, cost, read_lines
from .descriptions import STYLES
from .server import TOOL_NAMES, Tools
from .tasks import TASKS, Task

RESULTS = Path("results")
MAX_FAILED = 5  # stop when this many runs failed for an API reason

# Assumptions of the dry run
CHARS_PER_TOKEN = 3
TOOL_PROMPT_TOKENS = 290
# name: (calls compared to the reference solution, output tokens per request)
SCENARIOS = {"low": (1.0, 150), "likely": (1.5, 250), "high": (2.5, 600)}


def pick_tasks(tasks: list[Task], number: int) -> list[Task]:
    """The first task of every template, then the second ones and so on. A round that is not complete is spread evenly."""
    templates = {}
    for task in tasks:
        templates.setdefault(task.template, []).append(task)
    picked = []
    for i in range(max(map(len, templates.values()), default=0)):
        tasks_i = [group[i] for group in templates.values() if i < len(group)]
        missing = min(number - len(picked), len(tasks_i))
        picked += [tasks_i[k * len(tasks_i) // missing] for k in range(missing)]
    return picked


def make_jobs(tasks: list[Task], styles: list[str], models: list[str], repeats: int) -> list[tuple]:
    """Jobs (task, style, model, repeat) in a fixed random order.

    All styles of one task and model come right after each other, so slow changes of
    the API hit every style alike and a run that stops early is still balanced.
    """
    rng = random.Random(0)
    jobs = []
    for repeat in range(repeats):
        blocks = [(task, model) for task in tasks for model in models]
        rng.shuffle(blocks)
        for task, model in blocks:
            jobs += [(task, style, model, repeat) for style in rng.sample(styles, len(styles))]
    return jobs


def explain(error: Exception) -> str | None:
    """A message for errors that every following request would run into as well, else None."""
    if isinstance(error, BudgetExceeded):
        return f"Budget: {error}. Run the same command with a higher --max-cost to continue."
    no_login = isinstance(error, (anthropic.AuthenticationError, anthropic.CredentialsError, anthropic.WorkloadIdentityError))
    if no_login or (isinstance(error, TypeError) and "authentication" in str(error)):
        return "Authentication failed: run `ant auth login` or set ANTHROPIC_API_KEY."
    if isinstance(error, anthropic.APIStatusError) and error.status_code < 500 and error.status_code not in (408, 409, 429):
        return f"The API rejected the request: {error}"
    return None


async def run_jobs(client, jobs: list[tuple], descriptions: dict, budget: Budget, path: Path, workers: int,
                   keep_transcript=False) -> str | None:
    """Run all jobs that are not in `path` yet. Returns None when every job is done, else the reason why not."""
    done = {(r["task"], r["style"], r["model"], r["repeat"]) for r in read_lines(path)}
    waiting = [job for job in jobs if (job[0].id, *job[1:]) not in done]
    print(f"{len(jobs)} runs, {len(jobs) - len(waiting)} already done")
    path.parent.mkdir(parents=True, exist_ok=True)
    queue = iter(waiting)
    stop = None
    failed = 0

    async def worker():
        nonlocal stop, failed
        for task, style, model, repeat in queue:
            label = f"{task.id} {style} {model} #{repeat}"
            try:
                record = await run_task(client, model, task, descriptions[style], budget)
            except (BudgetExceeded, anthropic.AnthropicError, TypeError) as error:
                reason = explain(error)
                if reason is None and not isinstance(error, anthropic.AnthropicError):
                    raise
                if reason:
                    stop = stop or reason
                else:
                    failed += 1
                    print(f"{label}: not recorded, {type(error).__name__}: {error}")
                    if failed == MAX_FAILED:
                        stop = stop or f"{failed} runs failed because of API errors."
            else:
                record = {**record, "style": style, "repeat": repeat}
                if not keep_transcript:
                    del record["transcript"]
                with path.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(record) + "\n")
                print(f"{label}: {'ok' if record['success'] else 'failed'} ({record['stop']}), total ${budget.spent:.4f}")
            if stop:
                return

    await asyncio.gather(*(worker() for _ in range(workers)))
    if stop is None and failed:
        stop = f"{failed} runs failed because of API errors. Run the same command again to retry them."
    return stop


def save_config(folder: Path, args: argparse.Namespace, **fixed) -> None:
    """Add this session to config.json. The values in `fixed` must be the same in every session of the folder."""
    path = folder / "config.json"
    sessions = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    for key, value in fixed.items():
        if value is not None and any(session.get(key) not in (None, value) for session in sessions):
            raise SystemExit(f"{folder} was made with different {key}. Use another --name.")
    versions = {package: version(package) for package in ("anthropic", "mcp")}
    sessions.append({"date": datetime.now().isoformat(timespec="seconds"), "arguments": vars(args), "versions": versions, **fixed})
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sessions, indent=1), encoding="utf-8")


def load_descriptions(path: str) -> dict[str, str]:
    descriptions = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(descriptions) != set(TOOL_NAMES):
        raise SystemExit(f"{path} must have a description for exactly these tools: {', '.join(TOOL_NAMES)}")
    return descriptions


async def replay(task: Task, descriptions: dict[str, str]) -> tuple[int, list[int]]:
    """Replay the reference solution over MCP. Returns the characters of the first prompt and of every tool call with its result."""
    calls = []
    async with connect(Tools(), descriptions) as mcp_client:
        definitions = await tool_definitions(mcp_client)

        async def call(name, **args):
            text, is_error = await call_tool(mcp_client, name, args)
            calls.append(len(text))
            if is_error:
                raise ToolError(text)
            return json.loads(text)

        await task.reference(call)
    return len(json.dumps(definitions)) + len(SYSTEM_PROMPT) + len(task.prompt), calls


def estimate(model: str, prompt_chars: int, result_chars: list[int], factor: float, output_tokens: int) -> float:
    """Cost of one run in USD. Every request reads the earlier history from the cache and writes the new part."""
    calls = len(result_chars) * factor
    result_tokens = sum(result_chars) / max(len(result_chars), 1) / CHARS_PER_TOKEN
    new = prompt_chars / CHARS_PER_TOKEN + TOOL_PROMPT_TOKENS
    cached = usd = 0.0
    requests = calls + 1
    while requests > 0:
        usage = dict(zip(USAGE_KEYS, (0, output_tokens, cached, new)))
        usd += cost(model, usage) * min(requests, 1)  # the number of requests can have a fraction
        cached += new
        new = output_tokens + result_tokens
        requests -= 1
    return usd


async def dry_run(jobs: list[tuple], descriptions: dict) -> None:
    replays = {}
    for task, style, _, _ in jobs:
        if (task.id, style) not in replays:
            replays[task.id, style] = await replay(task, descriptions[style])
    print(f"{len(jobs)} runs, no API calls made. Estimated cost in USD:")
    totals = dict.fromkeys(SCENARIOS, 0.0)
    for model in sorted({job[2] for job in jobs}):
        mine = [replays[task.id, style] for task, style, m, _ in jobs if m == model]
        costs = {name: sum(estimate(model, *sizes, *scenario) for sizes in mine) for name, scenario in SCENARIOS.items()}
        totals = {name: totals[name] + costs[name] for name in SCENARIOS}
        print(f"  {model}: {len(mine)} runs, " + ", ".join(f"{name} {usd:.3f}" for name, usd in costs.items()))
    print("  total: " + ", ".join(f"{name} {usd:.3f}" for name, usd in totals.items()))
    print(f"Assumptions: {CHARS_PER_TOKEN} characters per token, {TOOL_PROMPT_TOKENS} extra tokens for the tool prompt, "
          "one call per request, history read from the cache.")
    for name, (factor, output_tokens) in SCENARIOS.items():
        print(f"  {name}: {factor} x the calls of the reference solution, {output_tokens} output tokens (with thinking) per request")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the benchmark.")
    parser.add_argument("--name", required=True, help="results folder")
    parser.add_argument("--models", nargs="+", choices=PRICES, default=["claude-haiku-5-5"])
    parser.add_argument("--styles", nargs="+", choices=STYLES, help="default: all four, or none with --descriptions")
    parser.add_argument("--descriptions", help="JSON file {tool: description}, run as style 'rewritten'")
    parser.add_argument("--split", choices=["dev", "held_out"], help="default: both")
    parser.add_argument("--tasks", type=int, help="number of tasks, spread over the templates (default: all)")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-cost", type=float, help="cap in USD for all sessions of this results folder")
    parser.add_argument("--dry-run", action="store_true", help="only estimate the cost, no API calls")
    args = parser.parse_args()
    if args.max_cost is None and not args.dry_run:
        parser.error("--max-cost is required (or use --dry-run)")

    descriptions = dict(STYLES)
    rewritten = load_descriptions(args.descriptions) if args.descriptions else None
    styles = args.styles or ([] if rewritten else list(STYLES))
    if rewritten:
        descriptions["rewritten"] = rewritten
        styles = styles + ["rewritten"]
    tasks = [task for task in TASKS if args.split in (None, task.split)]
    if args.tasks:
        tasks = pick_tasks(tasks, args.tasks)
    jobs = make_jobs(tasks, styles, args.models, args.repeats)
    if args.dry_run:
        asyncio.run(dry_run(jobs, descriptions))
        return

    folder = RESULTS / args.name
    save_config(folder, args, rewritten=rewritten)
    budget = Budget(args.max_cost, folder / "spend.jsonl")

    async def run():
        async with anthropic.AsyncAnthropic(max_retries=0) as client:
            return await run_jobs(client, jobs, descriptions, budget, folder / "runs.jsonl", args.workers)

    stop = asyncio.run(run())
    print(f"Spent ${budget.spent:.4f} of ${budget.cap:.2f}.")
    if stop:
        raise SystemExit(f"Stopped. {stop}")


if __name__ == "__main__":
    main()
