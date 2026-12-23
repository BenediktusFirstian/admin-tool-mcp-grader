"""Tests for budget.py, agent.py and run.py with a fake client, no network: python -m pytest tests/test_run.py"""

import asyncio
import copy
import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic.types import Message

from toolgrader import agent, run
from toolgrader.budget import Budget, BudgetExceeded, cost, worst_case
from toolgrader.descriptions import STYLES
from toolgrader.server import Tools
from toolgrader.tasks import Task
from toolgrader.tasks import TASKS as REAL_TASKS

HAIKU = "claude-haiku-5-5"
REQUEST = {"model": HAIKU, "max_tokens": 1000, "messages": [{"role": "user", "content": "hi"}]}


async def pen_reference(call):
    price = await call("get_price", code="PN-2", tier="retail")
    return f"ANSWER: {price['price']}"


def make_task(id="pen_price-1", split="dev", prompt="What is the retail price of the touch pens?", value=39, reference=pen_reference):
    return Task(id=id, template=id.rsplit("-", 1)[0], split=split, kind="read", facts=(), prompt=prompt,
                answer={"type": "number", "value": value, "tolerance": 0.01}, changes={}, reference=reference)


def reply(*content, stop="end_turn", output_tokens=100):
    """A response with text (str) and tool calls (name, args)."""
    blocks = [{"type": "text", "text": c} if isinstance(c, str) else {"type": "tool_use", "id": f"toolu_{i}", "name": c[0], "input": c[1]}
              for i, c in enumerate(content)]
    if any(not isinstance(c, str) for c in content) and stop == "end_turn":
        stop = "tool_use"
    usage = {"input_tokens": 50, "output_tokens": output_tokens, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200}
    return Message.model_validate({"id": "msg_1", "type": "message", "role": "assistant", "model": HAIKU, "content": blocks,
                                   "stop_reason": stop, "stop_sequence": None, "usage": usage})


def status_error(status):
    response = httpx2.Response(status, headers={"retry-after": "0"}, request=httpx2.Request("POST", "http://test.invalid"))
    kind = anthropic.AuthenticationError if status == 401 else anthropic.APIStatusError
    return kind("scripted", response=response, body=None)


def timeout_error():
    return anthropic.APITimeoutError(request=httpx2.Request("POST", "http://test.invalid"))


class FakeClient:
    """`answer(request)` returns a response or an exception. Pass a list to answer in that order."""

    max_retries = 0

    def __init__(self, answer):
        self.answer = answer if callable(answer) else (lambda request, script=iter(answer): next(script))
        self.requests = []
        self.messages = SimpleNamespace(create=self.create)

    async def create(self, **request):
        self.requests.append(copy.deepcopy(request))
        await asyncio.sleep(0.001)
        answer = self.answer(request)
        if isinstance(answer, BaseException):
            raise answer
        return answer


PEN_CALL = ("get_price", {"code": "PN-2", "tier": "retail"})


def pen_script(request):
    return reply(PEN_CALL) if len(request["messages"]) == 1 else reply("The pens are 39 EUR.\nANSWER: 39")


def run_one(tmp_path, client, task=None, style="one_line"):
    budget = Budget(1, tmp_path / "spend.jsonl")
    return asyncio.run(agent.run_task(client, HAIKU, task or make_task(), STYLES[style], budget)), budget


# agent.py

def test_reference_solution_succeeds(tmp_path):
    client = FakeClient(pen_script)
    record, budget = run_one(tmp_path, client)
    assert record["success"] and record["stop"] == "end_turn"
    assert record["calls"] == [{"tool": "get_price", "args": {"code": "PN-2", "tier": "retail"}, "error": None}]
    assert (record["n_calls"], record["n_errors"], record["reference_calls"], record["requests"]) == (1, 0, 1, 2)
    assert record["usage"]["cache_read_input_tokens"] == 2000
    assert record["cost_usd"] == pytest.approx(budget.spent)
    first, second = client.requests
    assert first["cache_control"] == {"type": "ephemeral"} and first["output_config"] == {"effort": "medium"}
    assert first["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert second["messages"][:1] == first["messages"]
    assert second["messages"][1]["content"] == reply(PEN_CALL).content
    assert second["tools"] == first["tools"]


def test_reference_solution_of_a_real_write_task_succeeds(tmp_path):
    task = next(task for task in REAL_TASKS if task.changes)
    tools, script = Tools(), []

    async def call(name, **args):
        script.append(reply((name, args)))
        return getattr(tools, name)(**args)

    script.append(reply(asyncio.run(task.reference(call))))
    record, _ = run_one(tmp_path, FakeClient(script), task=task)
    assert record["success"] and record["n_calls"] == record["reference_calls"] == len(script) - 1


def test_parallel_calls_and_tool_errors(tmp_path):
    calls = [
        ("update_quotation", {"quotation_id": "Q-2041", "discount_percent": 4}),
        ("update_quotation", {"quotation_id": "Q-2041", "discount_percent": 7}),
        ("get_price", {"code": "nothing", "tier": "retail"}),
        ("get_price", {}),
        ("no_such_tool", {}),
    ]
    client = FakeClient([reply(*calls), reply("ANSWER: 39")])
    record, _ = run_one(tmp_path, client)
    results = client.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == [f"toolu_{i}" for i in range(5)]
    assert [r["is_error"] for r in results] == [False, False, True, True, True]
    assert '"discount_percent":7' in results[1]["content"].replace(" ", "").replace("7.0", "7")
    assert record["n_errors"] == 3 and "No product with code" in record["calls"][2]["error"]
    assert not record["state_ok"] and not record["success"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_other_stops_are_failures_and_run_no_tools(tmp_path, stop):
    record, _ = run_one(tmp_path, FakeClient([reply(PEN_CALL, "ANSWER: 39", stop=stop)]))
    assert record["stop"] == stop and not record["success"] and record["n_calls"] == 0


def test_max_turns(tmp_path):
    client = FakeClient(lambda request: reply(PEN_CALL))
    record, _ = run_one(tmp_path, client)
    assert record["stop"] == "max_turns" and not record["success"]
    assert len(client.requests) == record["requests"] == agent.MAX_REQUESTS


def test_empty_descriptions_are_left_out(tmp_path):
    for style, expected in [("name_only", False), ("detailed", True)]:
        client = FakeClient(pen_script)
        run_one(tmp_path, client, style=style)
        assert len(client.requests[0]["tools"]) == 13
        assert all(("description" in tool) == expected for tool in client.requests[0]["tools"])


# budget.py

def test_cost_uses_the_long_prompt_prices():
    usage = {"input_tokens": 1e5, "output_tokens": 1e6, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    assert cost(HAIKU, usage) == pytest.approx(0.01 + 0.5)
    assert cost(HAIKU, {**usage, "cache_read_input_tokens": 1e6}) == pytest.approx(0.05 + 0.05 + 2.5)
    assert cost("claude-sonnet-5-6", {**usage, "cache_creation_input_tokens": 1e6}) == pytest.approx(0.2 + 2.5 + 10)


def test_cap_holds_with_many_requests_and_after_resume(tmp_path):
    worst = worst_case(REQUEST)
    cap = 4.5 * worst
    billed = 0.0

    def answer(request):
        nonlocal billed
        response = reply("ok", output_tokens=900)
        billed += cost(HAIKU, {key: getattr(response.usage, key) for key in run.USAGE_KEYS})
        return response

    async def flood(budget, client):
        return await asyncio.gather(*(budget.send(client, **REQUEST) for _ in range(20)), return_exceptions=True)

    for _ in range(4):
        budget = Budget(cap, tmp_path / "spend.jsonl")
        assert budget.spent == pytest.approx(billed)
        results = asyncio.run(flood(budget, FakeClient(answer)))
        assert any(isinstance(r, BudgetExceeded) for r in results)
        assert budget.reserved == pytest.approx(0)
        assert billed == pytest.approx(budget.spent) and billed <= cap
    assert billed > cap - worst


def test_unknown_billing_books_the_reservation(tmp_path):
    client = FakeClient([timeout_error()])
    budget = Budget(1, tmp_path / "spend.jsonl")
    with pytest.raises(anthropic.APITimeoutError):
        asyncio.run(budget.send(client, **REQUEST))
    assert len(client.requests) == 1
    assert budget.spent == pytest.approx(worst_case(REQUEST)) and budget.reserved == pytest.approx(0)
    assert Budget(1, tmp_path / "spend.jsonl").spent == pytest.approx(budget.spent)


def test_cancelled_request_books_the_reservation(tmp_path):
    budget = Budget(1, tmp_path / "spend.jsonl")

    async def cancel():
        await asyncio.wait_for(budget.send(SimpleNamespace(max_retries=0, messages=SimpleNamespace(create=slow)), **REQUEST), 0.01)

    async def slow(**request):
        await asyncio.sleep(10)

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(cancel())
    assert budget.spent == pytest.approx(worst_case(REQUEST))


def test_status_errors_release_the_reservation(tmp_path):
    budget = Budget(1, tmp_path / "spend.jsonl")
    client = FakeClient([status_error(529), status_error(429), reply("ok")])
    _, usage = asyncio.run(budget.send(client, **REQUEST))
    assert len(client.requests) == 3
    assert budget.spent == pytest.approx(cost(HAIKU, usage)) and budget.reserved == pytest.approx(0)
    with pytest.raises(anthropic.APIStatusError):
        asyncio.run(budget.send(FakeClient([status_error(400)]), **REQUEST))
    assert budget.spent == pytest.approx(cost(HAIKU, usage)) and budget.reserved == pytest.approx(0)


def test_client_with_sdk_retries_is_refused(tmp_path):
    client = FakeClient([])
    client.max_retries = 2
    with pytest.raises(ValueError):
        asyncio.run(Budget(1, tmp_path / "spend.jsonl").send(client, **REQUEST))


# run.py

TASKS = [make_task(f"{template}-{n}") for template in "abcdef" for n in (1, 2, 3)]


def run_all(tmp_path, client, cap=1.0, tasks=TASKS[:4], workers=3):
    budget = Budget(cap, tmp_path / "spend.jsonl")
    jobs = run.make_jobs(tasks, ["name_only", "one_line"], [HAIKU], 1)
    stop = asyncio.run(run.run_jobs(client, jobs, STYLES, budget, tmp_path / "runs.jsonl", workers))
    return stop, run.read_lines(tmp_path / "runs.jsonl"), budget


def test_resume_skips_finished_runs(tmp_path):
    stop, records, _ = run_all(tmp_path, FakeClient(pen_script), tasks=TASKS[:2])
    assert stop is None and len(records) == 4
    client = FakeClient(pen_script)
    stop, records, _ = run_all(tmp_path, client)
    assert stop is None and len(client.requests) == 8
    assert len({(r["task"], r["style"]) for r in records}) == len(records) == 8
    assert "transcript" not in records[0]


def test_budget_stops_cleanly_and_can_continue(tmp_path):
    stop, records, budget = run_all(tmp_path, FakeClient(pen_script), cap=0.013)
    assert "--max-cost" in stop and len(records) < 8 and budget.spent <= 0.013
    stop, records, budget = run_all(tmp_path, FakeClient(pen_script))
    assert stop is None and len(records) == 8


def test_failed_requests_are_not_recorded(tmp_path):
    failures = iter([timeout_error()])
    stop, records, _ = run_all(tmp_path, FakeClient(lambda request: next(failures, None) or pen_script(request)))
    assert "again" in stop and len(records) == 7
    stop, records, _ = run_all(tmp_path, FakeClient(pen_script))
    assert stop is None and len(records) == 8


@pytest.mark.parametrize("error", [status_error(401), TypeError("Could not resolve authentication method.")])
def test_no_login_stops_at_once(tmp_path, error):
    client = FakeClient(lambda request: error)
    stop, records, budget = run_all(tmp_path, client, workers=1)
    assert "ant auth login" in stop and "\n" not in stop
    assert records == [] and budget.spent == 0 and len(client.requests) <= 2


def test_pick_tasks_spreads_over_templates():
    picked = run.pick_tasks(TASKS, 3)
    assert [t.id for t in picked] == ["a-1", "c-1", "e-1"]
    assert len({t.template for t in run.pick_tasks(TASKS, 8)}) == 6
    assert len(run.pick_tasks(TASKS, 100)) == len(TASKS)


def test_jobs_keep_the_styles_of_a_task_together():
    jobs = run.make_jobs(TASKS, list(STYLES), [HAIKU], 2)
    assert jobs == run.make_jobs(TASKS, list(STYLES), [HAIKU], 2) and len(jobs) == len(TASKS) * 8
    for i in range(0, len(jobs), 4):
        assert {job[1] for job in jobs[i:i + 4]} == set(STYLES) and len({job[0].id for job in jobs[i:i + 4]}) == 1
    assert len({job[1] for job in jobs[::4]}) > 1


def test_dry_run_needs_no_client(capsys):
    asyncio.run(run.dry_run(run.make_jobs(TASKS[:2], list(STYLES), [HAIKU], 1), STYLES))
    assert "8 runs" in capsys.readouterr().out
    prompt, results = asyncio.run(run.replay(TASKS[0], STYLES["one_line"]))
    low, likely, high = (run.estimate(HAIKU, prompt, results, *s) for s in run.SCENARIOS.values())
    assert len(results) == 1 and 0 < low < likely < high


def test_other_descriptions_need_another_folder(tmp_path):
    args = SimpleNamespace(name="x")
    run.save_config(tmp_path, args, rewritten=None)
    run.save_config(tmp_path, args, rewritten={"a": "1"})
    with pytest.raises(SystemExit):
        run.save_config(tmp_path, args, rewritten={"a": "2"})
    assert len(json.loads((tmp_path / "config.json").read_text())) == 2


def test_cut_off_last_line_is_dropped(tmp_path):
    path = tmp_path / "spend.jsonl"
    path.write_text('{"usd": 0.5}\n{"usd": 0.', encoding="utf-8")
    assert Budget(1.0, path).spent == 0.5
    assert path.read_text(encoding="utf-8") == '{"usd": 0.5}\n'
