"""Tests for rewrite.py with a fake client, no network: python -m pytest tests/test_rewrite.py"""

import asyncio
import json
from types import SimpleNamespace

import pytest
from test_run import HAIKU, PEN_CALL, FakeClient, make_task, reply

from toolgrader import rewrite
from toolgrader.budget import Budget
from toolgrader.descriptions import DETAILS, EXAMPLES, ONE_LINE

SONNET = "claude-sonnet-5-6"
DEV = [make_task("pen-1", prompt="DEV PROMPT 1"), make_task("pen-2", prompt="DEV PROMPT 2")]
HELD_OUT = make_task("lens-1", split="held_out", prompt="HELD-OUT PROMPT")
GOOD = "Get the list price. GOOD"


class Script(FakeClient):
    """The agent only succeeds when the description of get_price contains GOOD. `changes` are the answers of the rewriter."""

    def __init__(self, changes):
        self.changes = iter(changes)
        self.rewrites = []
        super().__init__(self.respond)

    def respond(self, request):
        if request["model"] == SONNET:
            self.rewrites.append(request)
            answer = next(self.changes)
            return answer if not isinstance(answer, dict) else reply(json.dumps(answer))
        if len(request["messages"]) == 1:
            return reply(PEN_CALL, ("get_price", {"code": "wrong", "tier": "retail"}))
        good = any("GOOD" in tool["description"] for tool in request["tools"])
        return reply("ANSWER: 39" if good else "ANSWER: 1")


def run_rounds(tmp_path, client, rounds=2, tasks=DEV):
    args = SimpleNamespace(model=HAIKU, rewriter=SONNET, rounds=rounds, repeats=1, workers=2)
    budget = Budget(5, tmp_path / "spend.jsonl")
    return asyncio.run(rewrite.run_rounds(client, args, tasks, budget, tmp_path))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_rounds_keep_the_best_version(tmp_path):
    client = Script([{"get_price": GOOD}, {"get_price": "worse again"}])
    assert run_rounds(tmp_path, client) is None
    assert read(tmp_path / "best.json") == {**ONE_LINE, "get_price": GOOD}
    summary = read(tmp_path / "rounds.json")
    assert summary["best_round"] == 1 and [r["success"] for r in summary["rounds"]] == [0, 1, 0]
    # finished rounds are not repeated
    again = Script([])
    assert run_rounds(tmp_path, again) is None and again.requests == []


def test_rewriter_sees_failures_but_no_other_descriptions(tmp_path):
    client = Script([{"get_price": GOOD}, {"get_price": GOOD + "."}])
    run_rounds(tmp_path, client)
    first, second = (request["messages"][0]["content"] for request in client.rewrites)
    assert "DEV PROMPT 1" in first and "No product with code 'wrong'" in first and '"expected_answer": 39' in first
    assert "DEV PROMPT" not in second and "No product with code 'wrong'" in second  # only the errors of successful runs
    for request in client.rewrites:
        text = json.dumps(request)
        assert "HELD-OUT" not in text
        assert not any(json.dumps(long)[1:-1] in text for long in [*DETAILS.values(), *EXAMPLES.values()])
    assert client.rewrites[0]["output_config"]["format"]["schema"]["additionalProperties"] is False


def test_held_out_tasks_are_refused(tmp_path):
    client = Script([])
    with pytest.raises(ValueError, match="lens-1"):
        run_rounds(tmp_path, client, tasks=[*DEV, HELD_OUT])
    with pytest.raises(ValueError, match="lens-1"):
        rewrite.build_prompt([], ONE_LINE, [HELD_OUT], [])
    assert client.requests == []


def test_too_long_descriptions_are_rejected():
    changes = {"get_price": "x" * 701, "check_stock": "x" * 700, "get_customer": " "}
    new, rejected = rewrite.apply_changes(ONE_LINE, changes)
    assert rejected == ["get_price", "get_customer"]
    assert new == {**ONE_LINE, "check_stock": "x" * 700}


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_output_stops_cleanly(tmp_path, stop):
    message = run_rounds(tmp_path, Script([reply('{"get_pr', stop=stop)]))
    assert stop in message and read(tmp_path / "best.json") == ONE_LINE


def test_ties_go_to_the_shorter_version():
    rounds = [{"round": i, "success": s, "characters": c} for i, (s, c) in enumerate([(0.5, 10), (0.8, 90), (0.8, 50), (0.8, 50)])]
    assert rewrite.pick_best(rounds)["round"] == 2
