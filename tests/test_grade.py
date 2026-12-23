"""Edge cases of the grader.   python -m pytest tests/test_grade.py"""

import copy
from types import SimpleNamespace

import pytest

from toolgrader.company import QUOTATIONS
from toolgrader.grade import grade

NEW = {"customer_id": "C-103", "status": "draft", "currency": "GBP", "discount_percent": 5, "delivery": "pickup", "valid_days": 30,
       "lines": [{"code": "LM-5500", "quantity": 12}, {"code": "MW-400", "quantity": 12}]}


def answer_ok(answer, final_text):
    return grade(SimpleNamespace(answer=answer, changes={}), final_text, QUOTATIONS)["answer_ok"]


def state_ok(changes, quotations):
    return grade(SimpleNamespace(answer=None, changes=changes), "", quotations)["state_ok"]


@pytest.mark.parametrize("line", [
    "ANSWER: 1234.50", "ANSWER: 1,234.50", "ANSWER: 1 234.50", "ANSWER: 1234.5", "answer: 1234.50.", "**ANSWER: 1234.50**",
    "**ANSWER:** 1234.50", "**ANSWER**: `1234.50`", "ANSWER: EUR 1,234.50", "ANSWER: 1234.50 EUR", "ANSWER: €1,234.50",
    "ANSWER: 1234.50 €.", "ANSWER: 1234.51", "**ANSWER:**\n\n1234.50", "ANSWER: US$1,234.50", "ANSWER: \\$1,234.50", "ANSWER: 1234.50 US dollars",
    "ANSWER: 1234.50 cabinets", "First I thought:\nANSWER: 99\nbut no.\nANSWER: 1234.50\n",
])
def test_accepted_numbers(line):
    assert answer_ok({"type": "number", "value": 1234.5, "tolerance": 0.02}, line)


@pytest.mark.parametrize("line", [
    "", "1234.50", "ANSWER:", "ANSWER: about 1234.50", "ANSWER: 1234.50 or 1300", "ANSWER: 1234.50 EUR (1469.06 USD)",
    "ANSWER: 1234.53", "ANSWER: 1,2345.0", "ANSWER: -1234.50", "ANSWER: 1234.50 1234.50", "ANSWER: nan", "ANSWER: 1.234,50",
    "ANSWER: 1234.50\nANSWER: 99",
])
def test_rejected_numbers(line):
    assert not answer_ok({"type": "number", "value": 1234.5, "tolerance": 0.02}, line)


def test_text():
    answer = {"type": "text", "value": "LM-5500"}
    assert answer_ok(answer, "ANSWER: lm-5500.")
    assert answer_ok(answer, "Done.\n\n**ANSWER: `LM-5500`**")
    assert not answer_ok(answer, "ANSWER: LM-5500T")
    assert not answer_ok(answer, "ANSWER: LM-5500, LM-5550")
    assert not answer_ok(answer, "The code is LM-5500.")


def test_list():
    answer = {"type": "list", "value": ["LN-08", "LN-15"]}
    assert answer_ok(answer, "ANSWER: LN-15, ln-08")
    assert answer_ok(answer, "ANSWER: `LN-08`,`LN-15`.")
    assert answer_ok(answer, "ANSWER: LN-08 and LN-15")
    assert answer_ok(answer, "ANSWER: LN\u201108, and LN\u201115")
    assert not answer_ok(answer, "ANSWER: LN-08")
    assert not answer_ok(answer, "ANSWER: LN-08, LN-15, PN-2")
    assert not answer_ok(answer, "ANSWER: LN-08, LN-08, LN-15")


def test_answered():
    task = SimpleNamespace(answer={"type": "text", "value": "gold"}, changes={})
    assert grade(task, "ANSWER: silver", QUOTATIONS)["answered"]
    assert not grade(task, "gold", QUOTATIONS)["answered"]
    assert not grade(task, "ANSWER: ", QUOTATIONS)["answered"]


def test_unchanged_state():
    assert state_ok({}, copy.deepcopy(QUOTATIONS))
    changed = copy.deepcopy(QUOTATIONS)
    changed["Q-2041"]["valid_days"] = 31
    assert not state_ok({}, changed)
    assert not state_ok({}, {k: v for k, v in QUOTATIONS.items() if k != "Q-2041"})


def test_updated_quotation():
    expected = {**QUOTATIONS["Q-2042"], "discount_percent": 5}
    expected["lines"] = expected["lines"] + [{"code": "FC-6", "quantity": 4}]
    saved = copy.deepcopy(expected)
    saved["discount_percent"] = 5.0
    saved["lines"].reverse()
    assert state_ok({"Q-2042": expected}, {**QUOTATIONS, "Q-2042": saved})
    assert not state_ok({"Q-2042": expected}, QUOTATIONS)
    assert not state_ok({"Q-2042": expected}, {**QUOTATIONS, "Q-2042": {**saved, "delivery": "standard"}})
    assert not state_ok({"Q-2042": expected}, {**QUOTATIONS, "Q-2042": saved, "Q-2046": NEW})


def test_new_quotation():
    changes = {"Q-2046": NEW}
    assert state_ok(changes, {**QUOTATIONS, "Q-2046": copy.deepcopy(NEW)})
    assert state_ok(changes, {**QUOTATIONS, "Q-2047": copy.deepcopy(NEW)})
    assert not state_ok(changes, QUOTATIONS)
    assert not state_ok(changes, {**QUOTATIONS, "Q-2046": NEW, "Q-2047": NEW})
    assert not state_ok(changes, {**QUOTATIONS, "Q-2046": {**NEW, "currency": "EUR"}})
    split = [{"code": "LM-5500", "quantity": 6}, {"code": "LM-5500", "quantity": 6}, {"code": "MW-400", "quantity": 12}]
    assert not state_ok(changes, {**QUOTATIONS, "Q-2046": {**NEW, "lines": split}})


def test_success_needs_both():
    task = SimpleNamespace(answer={"type": "text", "value": "Q-2046"}, changes={"Q-2046": NEW})
    done = {**QUOTATIONS, "Q-2046": NEW}
    assert grade(task, "ANSWER: Q-2046", done)["success"]
    assert not grade(task, "ANSWER: Q-2045", done)["success"]
    assert not grade(task, "ANSWER: Q-2046", QUOTATIONS)["success"]
