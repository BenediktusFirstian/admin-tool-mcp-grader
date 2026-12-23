"""Let a model improve the tool descriptions from the failures on the dev tasks.

    python -m toolgrader.rewrite --name rewrite --model claude-haiku-5-5 --rewriter claude-sonnet-5-6 --rounds 3 --repeats 2 --max-cost 3.00

Round 0 scores the one_line descriptions. Every later round asks the rewriter for
new descriptions and scores them. The version with the highest success on the dev
tasks is saved as results/<name>/best.json. The rewriter only sees dev tasks, and
neither the longer description styles nor the handbook (except for sections that the
model looked up in a dev run). Score the result on the held-out tasks with

    python -m toolgrader.run --name held_out --split held_out --styles one_line detailed --descriptions results/rewrite/best.json --max-cost 3

Run the same command again to resume. Rounds and runs that are finished are kept.
"""

import argparse
import asyncio
import json
from pathlib import Path

import anthropic

from .agent import connect, tool_definitions
from .budget import PRICES, Budget, read_lines
from .descriptions import ONE_LINE
from .run import RESULTS, explain, make_jobs, run_jobs, save_config
from .server import TOOL_NAMES, Tools
from .tasks import TASKS, Task

MAX_CHARS = 700
MAX_TOKENS = 16000

INSTRUCTIONS = f"""You improve the tool descriptions of an MCP server that a sales assistant uses. The assistant is a language model. \
It sees the tool names, the input schemas and the descriptions, and nothing else about the tools.

You get the tools with their current descriptions, the runs in which the assistant failed, and tool calls that returned an error. \
Find out what the assistant misunderstood and write descriptions that prevent it.

- Return new descriptions only for the tools that need one. The others keep their description.
- A new description replaces the old one completely, so repeat what is still useful.
- State general facts about how a tool works, not the answers to these tasks. The descriptions will be used for other tasks.
- State only what the runs show. Do not guess.
- At most {MAX_CHARS} characters per description. A longer one is thrown away."""

SCHEMA = {
    "type": "object",
    "properties": {name: {"type": "string"} for name in TOOL_NAMES},
    "additionalProperties": False,
}


class NoRewrite(Exception):
    pass


def check_dev(tasks: list[Task]) -> None:
    wrong = [task.id for task in tasks if task.split != "dev"]
    if wrong:
        raise ValueError(f"not dev tasks: {wrong}")


def build_prompt(tools: list[dict], descriptions: dict[str, str], tasks: list[Task], records: list[dict]) -> str:
    """The message for the rewriter. `records` are runs of `tasks`, with transcripts."""
    check_dev(tasks)
    by_id = {task.id: task for task in tasks}
    failed_runs, other_errors = [], []
    for record in records:
        task = by_id[record["task"]]
        if record["success"]:
            other_errors += [call for call in record["transcript"] if call["is_error"]]
        else:
            failed_runs.append({
                "task": task.prompt,
                "calls": record["transcript"],
                "final_text": record["final_text"],
                "stop": record["stop"],
                "answer_ok": record["answer_ok"],
                "saved_quotations_ok": record["state_ok"],
                "expected_answer": task.answer and task.answer["value"],
                "expected_new_or_changed_quotations": task.changes,
            })
    tools = [{"name": t["name"], "input_schema": t["input_schema"], "description": descriptions[t["name"]]} for t in tools]
    return "\n\n".join(
        f"<{tag}>\n{json.dumps(content, indent=1)}\n</{tag}>"
        for tag, content in [("tools", tools), ("failed_runs", failed_runs), ("errors_in_successful_runs", other_errors)]
    )


def apply_changes(descriptions: dict[str, str], changes: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Returns the new descriptions and the tools whose new text was rejected (empty or too long)."""
    rejected = [name for name, text in changes.items() if not text.strip() or len(text) > MAX_CHARS]
    return {**descriptions, **{name: text for name, text in changes.items() if name not in rejected}}, rejected


async def rewrite(client, rewriter: str, descriptions: dict[str, str], tasks: list[Task], records: list[dict],
                  budget: Budget) -> dict[str, str]:
    if all(record["success"] and not record["n_errors"] for record in records):
        raise NoRewrite("no failed runs or calls left to learn from")
    async with connect(Tools(), descriptions) as mcp_client:
        tools = await tool_definitions(mcp_client)
    response, _ = await budget.send(
        client,
        model=rewriter,
        max_tokens=MAX_TOKENS,
        system=INSTRUCTIONS,
        messages=[{"role": "user", "content": build_prompt(tools, descriptions, tasks, records)}],
        thinking={"type": "adaptive"},
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if response.stop_reason != "end_turn":  # refusal, max_tokens or schema_enforcement_failed
        raise NoRewrite(f"the rewriter gave no usable output (stop_reason {response.stop_reason})")
    changes = json.loads(next(block.text for block in reversed(response.content) if block.type == "text"))
    new, rejected = apply_changes(descriptions, changes)
    if rejected:
        print(f"rejected, empty or over {MAX_CHARS} characters: {', '.join(rejected)}")
    if new == descriptions:
        raise NoRewrite("the rewriter changed nothing")
    return new


def write_json(path: Path, content) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=1), encoding="utf-8")


def pick_best(rounds: list[dict]) -> dict:
    """Highest success, then fewer characters, then the earlier round."""
    return max(rounds, key=lambda r: (r["success"], -r["characters"]))


async def run_rounds(client, args: argparse.Namespace, tasks: list[Task], budget: Budget, folder: Path) -> str | None:
    """Returns None when all rounds are done, else the reason why not."""
    check_dev(tasks)
    jobs = make_jobs(tasks, ["rewritten"], [args.model], args.repeats)
    rounds = []
    for number in range(args.rounds + 1):
        path = folder / f"round-{number}"
        file = path / "descriptions.json"
        if file.exists():
            descriptions = json.loads(file.read_text(encoding="utf-8"))
        elif number == 0:
            descriptions = ONE_LINE
        else:
            try:
                descriptions = await rewrite(client, args.rewriter, descriptions, tasks, records, budget)
            except NoRewrite as error:
                return f"Round {number}: {error}."
            except Exception as error:
                if reason := explain(error):
                    return reason
                if isinstance(error, anthropic.APIError):
                    return f"Round {number}: {type(error).__name__}: {error}"
                raise
        write_json(file, descriptions)

        print(f"round {number}")
        stop = await run_jobs(client, jobs, {"rewritten": descriptions}, budget, path / "runs.jsonl", args.workers, keep_transcript=True)
        if stop:
            return stop
        records = read_lines(path / "runs.jsonl")
        rounds.append({
            "round": number,
            "success": sum(r["success"] for r in records) / len(records),
            "characters": sum(map(len, descriptions.values())),
            "runs": len(records),
            "descriptions": descriptions,
        })
        best = pick_best(rounds)
        write_json(folder / "rounds.json", {"best_round": best["round"], "rounds": rounds})
        write_json(folder / "best.json", best["descriptions"])
        print(f"round {number}: dev success {rounds[-1]['success']:.3f}, best is round {best['round']}")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Improve the tool descriptions on the dev tasks.")
    parser.add_argument("--name", default="rewrite", help="results folder")
    parser.add_argument("--model", choices=PRICES, default="claude-haiku-5-5", help="model that does the tasks")
    parser.add_argument("--rewriter", choices=PRICES, default="claude-sonnet-5-6")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-cost", type=float, required=True, help="cap in USD for all sessions of this results folder")
    args = parser.parse_args()

    folder = RESULTS / args.name
    save_config(folder, args, model=args.model, rewriter=args.rewriter, repeats=args.repeats)
    budget = Budget(args.max_cost, folder / "spend.jsonl")

    async def run():
        async with anthropic.AsyncAnthropic(max_retries=0) as client:
            return await run_rounds(client, args, [task for task in TASKS if task.split == "dev"], budget, folder)

    stop = asyncio.run(run())
    print(f"Spent ${budget.spent:.4f} of ${budget.cap:.2f}.")
    if stop:
        raise SystemExit(f"Stopped. {stop}")


if __name__ == "__main__":
    main()
