"""Grade one finished run: the final answer and the saved quotations.

    success = answer_ok and state_ok
"""

import re

from .company import QUOTATIONS

ANSWER_LINE = re.compile(r"^[ \t>*_`#-]*answer[ \t*_`]*:[ \t*_`]*\n*(.*)$", re.IGNORECASE | re.MULTILINE)
CURRENCY = r"(?:EUR|USD|US\$|GBP|PLN|SEK|€|\$|£|zł|kr)"
# 1234.5 or with thousands separators 1,234.5 / 1 234.5 / 1'234.5, and at most two words after it (kg, US dollars)
NUMBER = re.compile(rf"{CURRENCY}?\s*(-?(?:\d{{1,3}}(?:[, '\u00a0\u202f]\d{{3}})+|\d+)(?:\.\d+)?)\s*(?:{CURRENCY}|[a-z]+(?: [a-z]+)?)?", re.IGNORECASE)


def find_answer(final_text: str) -> str | None:
    """The value on the last ANSWER line, or None."""
    text = re.sub("[\u2010\u2011]", "-", final_text or "").replace("\\", "")
    lines = ANSWER_LINE.findall(text)
    if not lines:
        return None
    return lines[-1].strip(" \t\r*_`\"").removesuffix(".").strip(" \t\r*_`\"") or None


def answer_matches(expected: dict, given: str) -> bool:
    if expected["type"] == "number":
        match = NUMBER.fullmatch(given)
        if not match:
            return False
        value = float(re.sub(r"[^\d.-]", "", match.group(1)))
        return abs(value - expected["value"]) <= expected["tolerance"] + 1e-9
    if expected["type"] == "text":
        return given.casefold() == expected["value"].casefold()
    if expected["type"] == "list":
        items = [item.strip(" *_`").casefold() for item in re.split(r",\s*and\s|,|\sand\s", given)]
        return sorted(items) == sorted(item.casefold() for item in expected["value"])
    raise ValueError(f"Unknown answer type {expected['type']}")


def comparable(quotation: dict) -> dict:
    """The quotation with its lines in a fixed order."""
    return {**quotation, "lines": sorted((line["code"], line["quantity"]) for line in quotation["lines"])}


def state_matches(changes: dict, quotations: dict) -> bool:
    expected = {**QUOTATIONS, **changes}
    for quotation_id in QUOTATIONS:
        if quotation_id not in quotations or comparable(quotations[quotation_id]) != comparable(expected[quotation_id]):
            return False
    # New quotations are compared by content, because their ids depend on how many were made.
    missing = [comparable(q) for quotation_id, q in expected.items() if quotation_id not in QUOTATIONS]
    for quotation_id, quotation in quotations.items():
        if quotation_id not in QUOTATIONS:
            if comparable(quotation) not in missing:
                return False
            missing.remove(comparable(quotation))
    return not missing


def grade(task, final_text: str, quotations: dict) -> dict:
    given = find_answer(final_text)
    answer_ok = task.answer is None or (given is not None and answer_matches(task.answer, given))
    state_ok = state_matches(task.changes, quotations)
    return {"success": answer_ok and state_ok, "answered": given is not None, "answer_ok": answer_ok, "state_ok": state_ok}
