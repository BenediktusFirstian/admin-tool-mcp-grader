"""Check the tasks against the real server.   python -m pytest tests/test_tasks.py"""

import asyncio
import json
import re
from collections import Counter

import mcp
import pytest

from toolgrader import company as co
from toolgrader.descriptions import FACTS, STYLES
from toolgrader.grade import grade
from toolgrader.server import TOOL_NAMES, Tools, build_server
from toolgrader.tasks import TASKS

BY_ID = {task.id: task for task in TASKS}


async def solve(task):
    """Run the reference solution over MCP. Returns the final text, the quotations and the number of calls."""
    tools = Tools()
    n_calls = 0
    async with mcp.Client(build_server(tools, STYLES["one_line"])) as client:
        async def call(name, **arguments):
            nonlocal n_calls
            n_calls += 1
            result = await client.call_tool(name, arguments)
            assert not result.is_error, result.content[0].text
            return json.loads(result.content[0].text)

        final_text = await task.reference(call)
    return final_text, tools.quotations, n_calls


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
def test_reference_solution_succeeds(task):
    final_text, quotations, n_calls = asyncio.run(solve(task))
    assert grade(task, final_text, quotations) == {"success": True, "answered": True, "answer_ok": True, "state_ok": True}, final_text
    assert 1 <= n_calls <= 10


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
def test_doing_nothing_fails(task):
    assert not grade(task, "", Tools().quotations)["success"]
    assert not grade(task, "I could not do this.\nANSWER: 0", Tools().quotations)["success"]


def test_task_set():
    assert len(TASKS) == 60
    assert len(BY_ID) == 60
    assert len({task.prompt for task in TASKS}) == 60
    templates = Counter(task.template for task in TASKS)
    assert len(templates) == 20 and set(templates.values()) == {3}
    for template in templates:
        group = [task for task in TASKS if task.template == template]
        assert [task.id for task in group] == [f"{template}-{i}" for i in (1, 2, 3)]
        assert len({(task.split, task.kind, task.facts) for task in group}) == 1
    assert Counter(task.split for task in TASKS) == {"dev": 24, "held_out": 36}
    assert len({task.template for task in TASKS if task.kind == "write"}) == 7
    assert {task.kind for task in TASKS} == {"read", "write"}


def test_facts_are_known_and_all_used():
    assert {fact for task in TASKS for fact in task.facts} == set(FACTS)


def test_only_write_tasks_change_quotations():
    for task in TASKS:
        assert task.kind == "write" or task.changes == {}
        for quotation in task.changes.values():
            assert quotation["status"] == "draft"


def test_prompts_do_not_leak():
    for task in TASKS:
        assert "ANSWER:" in task.prompt.splitlines()[-1]
        for tool in TOOL_NAMES:
            assert tool not in task.prompt
        assert not re.search(r"millimet|\bmm\b|quote rate|square met|m2|reserved|on hand|pixel|replace|credit|label", task.prompt), task.id


# Answers that follow from missing one fact. All must be graded as wrong.
TRAPS = {
    "email_price-1": {
        "retail price": 1290 * 0.97 * 1.19,
        "no quantity break": 1015 * 1.19,
        "market rate": 1015 * 0.97 * 1.1642,
        "in EUR": 1015 * 0.97,
    },
    "email_price-2": {"3 percent": 81 * 0.97 * 4.35, "no quantity break": 81 * 4.35, "market rate": 81 * 0.94 * 4.2415},
    "email_price-3": {"no quantity break": 1485 * 11.25, "market rate": 1485 * 0.97 * 10.962},
    "wall_cost-1": {"per cabinet": 8 * 1064, "fit inside": 3 * 0.5 * 1064, "opening area": 1.8 * 1.7 * 1064, "retail": 4 * 1360},
    "wall_cost-3": {"per cabinet": 9 * 2990, "fit inside": 4 * 0.2025 * 2990, "opening area": 1.7 * 0.95 * 2990},
    "can_promise-1": {"on hand": 14, "with incoming": 14 - 9 + 20},
    "can_promise-2": {"on hand": 60, "with incoming": 60 - 52 + 40},
    "wall_extras-1": {
        "no quantity break": 72 * 7.1 + 18 * 10.4 + 1330,
        "one power cable per cabinet": 72 * 6.67 + 72 * 9.78 + 1330,
        "controller too small": 72 * 6.67 + 18 * 10.09 + 702,
    },
    "wall_extras-2": {"no quantity break": 48 * 7.8 + 16 * 11.5 + 765, "controller too large": 48 * 7.33 + 16 * 11.16 + 1450},
    "spare_cabinets-1": {
        "per cabinet": 12 * 1540 * 0.97 * 11.25,
        "no quantity break": 6 * 1540 * 11.25,
        "break for 6 m2": 6 * 1540 * 11.25,
        "market rate": 6 * 1540 * 0.97 * 10.962,
    },
    "spare_cabinets-3": {"no quantity break": 15 * 0.25 * 1210 * 4.35, "market rate": 15 * 0.25 * 1210 * 0.97 * 4.2415},
    "complete_sets-1": {"on hand": 9, "displays only": 35},
    "complete_sets-3": {"on hand": 3},
    "displays_for_mount-1": {"VESA only": "LM-5500, LM-5500T, LM-5550, LM-6500", "one missed": "LM-5500"},
    "displays_for_mount-3": {"load only": "LM-5500, LM-5500T, LM-5550, LM-6500, LM-6500T"},
    "power_circuit-3": {"other display": (2100 - 180) // 190, "ignores the controllers": 2100 // 225},
    "report_amount-1": {"quote rate": 6942.95 * 0.89},
}


@pytest.mark.parametrize("task_id, trap", [(task_id, trap) for task_id, traps in TRAPS.items() for trap in traps])
def test_trap_answers_fail(task_id, trap):
    value = TRAPS[task_id][trap]
    answer = value if isinstance(value, str) else f"{value:.2f}"
    assert not grade(BY_ID[task_id], f"ANSWER: {answer}", Tools().quotations)["answer_ok"]


def run_and_grade(task_id, method, **arguments):
    tools = Tools()
    shown = getattr(tools, method)(**arguments)
    return grade(BY_ID[task_id], f"ANSWER: {shown['total_without_vat']:.2f}", tools.quotations)


def test_trap_writes_fail():
    lines = [{"code": "LM-6500", "quantity": 2}, {"code": "MW-400H", "quantity": 2}]
    old = co.QUOTATIONS["Q-2041"]["lines"]
    too_weak = [{"code": "LM-6500", "quantity": 2}, {"code": "MW-400", "quantity": 2}]
    nothing_right = {"success": False, "answered": True, "answer_ok": False, "state_ok": False}
    assert run_and_grade("add_displays-1", "update_quotation", quotation_id="Q-2041", lines=lines) == nothing_right
    assert run_and_grade("add_displays-1", "update_quotation", quotation_id="Q-2041", lines=old + too_weak) == nothing_right
    pens = [{"code": "PN-2", "quantity": 6}]
    assert run_and_grade("change_items-1", "update_quotation", quotation_id="Q-2044", lines=pens) == nothing_right

    good = {"customer_id": "C-103", "lines": [{"code": "LM-6500T", "quantity": 5}, {"code": "PN-2", "quantity": 5}],
            "currency": "GBP", "discount_percent": 5, "delivery": "pickup"}
    assert run_and_grade("new_quote-1", "create_quotation", **good)["success"]
    assert run_and_grade("new_quote-1", "create_quotation", **{**good, "discount_percent": 0.05}) == nothing_right
    assert run_and_grade("new_quote-1", "create_quotation", **{**good, "currency": "EUR"}) == nothing_right

    inside = [{"code": code, "quantity": n} for code, n in [("VL-P25I", 60), ("CB-DL1", 60), ("CB-PL1", 15), ("NX-4", 1)]]
    wall = {"customer_id": "C-102", "lines": inside, "currency": "GBP", "delivery": "installed"}
    assert run_and_grade("wall_quote-1", "create_quotation", **wall) == nothing_right


def test_quotation_for_similar_customer_fails():
    tools = Tools()
    tools.create_quotation("C-105", [{"code": "LM-5500", "quantity": 4}, {"code": "MW-400", "quantity": 4}], "PLN")
    assert not grade(BY_ID["blocked_customer-1"], "ANSWER: NONE", tools.quotations)["success"]
