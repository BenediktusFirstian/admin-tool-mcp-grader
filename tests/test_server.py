"""The server and its descriptions.   python -m pytest tests/test_server.py"""

import asyncio
import json
import re
import sys

import mcp
import pytest

from toolgrader import company as co
from toolgrader.descriptions import EXAMPLES, FACTS, STYLES
from toolgrader.server import TOOL_NAMES, Tools, build_server
from toolgrader.tasks import TASKS


async def list_tools(style):
    async with mcp.Client(build_server(Tools(), STYLES[style])) as client:
        return (await client.list_tools()).tools


def test_styles_differ_only_in_descriptions():
    listed = {style: asyncio.run(list_tools(style)) for style in STYLES}
    assert len(listed) == 4
    reference = [(tool.name, tool.input_schema) for tool in listed["name_only"]]
    assert [name for name, _ in reference] == TOOL_NAMES
    for style, tools in listed.items():
        assert [(tool.name, tool.input_schema) for tool in tools] == reference
        assert {tool.name: tool.description or "" for tool in tools} == STYLES[style]
        rest = [tool.model_dump(exclude={"description"}) for tool in tools]
        assert rest == [tool.model_dump(exclude={"description"}) for tool in listed["name_only"]]


def test_longer_styles_contain_the_shorter_ones():
    for tool in TOOL_NAMES:
        assert STYLES["name_only"][tool] == ""
        assert STYLES["detailed"][tool].startswith(STYLES["one_line"][tool])
        assert STYLES["examples"][tool].startswith(STYLES["detailed"][tool])


@pytest.mark.parametrize("fact", FACTS)
def test_fact_phrases(fact):
    tool, phrase, topic, handbook_phrase = FACTS[fact]
    assert phrase in STYLES["detailed"][tool]
    assert handbook_phrase in co.HANDBOOK[topic]
    for one_line in STYLES["one_line"].values():
        assert phrase.lower() not in one_line.lower()


def test_examples_use_no_task_data():
    """An example must not state something about a customer, quotation or stock item that a task is about."""
    examples = " ".join(EXAMPLES.values())
    ids = set(re.findall(r"[CQ]-\d+", examples))
    assert ids == {"C-113", "Q-2040"}
    tasks = " ".join(task.prompt + json.dumps(task.changes) for task in TASKS)
    for word in [*ids, "C-114", "Larkspur", "CL-1", "Cleaning Kit"]:
        assert word not in tasks
    for task in TASKS:
        assert not any(c["name"] in examples for c in co.CUSTOMERS.values() if c["name"] in task.prompt)


def run_example(tool):
    """Run the JSON in the example text and return the result."""
    arguments, _ = json.JSONDecoder().raw_decode(EXAMPLES[tool][EXAMPLES[tool].index("{"):])

    async def run():
        async with mcp.Client(build_server(Tools(), STYLES["examples"])) as client:
            result = await client.call_tool(tool, arguments)
            assert not result.is_error, result.content[0].text
            return json.loads(result.content[0].text)

    return asyncio.run(run())


# tool: what its example text claims about the result
EXAMPLE_CLAIMS = {
    "search_products": lambda r: [p["code"] for p in r["products"]][:2] == ["VL-P25O", "VL-P39O"] and r["matches"] == 2,
    "get_product_specs": lambda r: r["name"] == "Screen Cleaning Kit",
    "check_stock": lambda r: (r["on_hand"], r["reserved"]) == (57, 12),
    "get_price": lambda r: r["price"] == 19.4 and r["quantity_break_percent"] == 3,
    "convert_currency": lambda r: r["amount"] == 119 and r["rate_type"] == "quote",
    "size_led_wall": lambda r: (r["columns"], r["rows"]) == (6, 4),
    "list_accessories": lambda r: [(a["code"], a["required"]) for a in r["accessories"]] == [("MW-800H", False), ("PN-2", False)],
    "find_customers": lambda r: [c["city"] for c in r["customers"]] == ["Ghent", "Bruges"],
    "get_customer": lambda r: (r["name"], r["level"], r["currency"]) == ("Larkspur Theatre", "standard", "EUR"),
    "search_handbook": lambda r: r["sections"][0]["topic"] == "credit hold",
    "get_quotation": lambda r: r["status"] == "draft" and len(r["lines"]) == 2,
    "create_quotation": lambda r: r["status"] == "draft" and r["total_without_vat"] == round(3 * 24 * 0.95, 2),
    "update_quotation": lambda r: [line["code"] for line in r["lines"]] == [line["code"] for line in co.QUOTATIONS["Q-2040"]["lines"]],
}


@pytest.mark.parametrize("tool", TOOL_NAMES)
def test_example_claims(tool):
    result = run_example(tool)
    assert EXAMPLE_CLAIMS[tool](result), result


def test_every_handbook_topic_can_be_found():
    for topic in co.HANDBOOK:
        assert Tools().search_handbook(topic)["sections"][0]["topic"] == topic


def test_errors_reach_the_client():
    async def run():
        async with mcp.Client(build_server(Tools(), STYLES["name_only"])) as client:
            return await client.call_tool("check_stock", {"stock_label": "LM-5500"})

    result = asyncio.run(run())
    assert result.is_error
    assert re.search("not product codes", result.content[0].text)


def test_stdio():
    server = mcp.StdioServerParameters(command=sys.executable, args=["-m", "toolgrader.server", "--style", "one_line"])

    async def run():
        async with mcp.Client(server) as client:
            tools = (await client.list_tools()).tools
            return tools, await client.call_tool("get_customer", {"customer_id": "C-111"})

    tools, result = asyncio.run(run())
    assert {tool.name: tool.description for tool in tools} == STYLES["one_line"]
    assert json.loads(result.content[0].text)["name"] == "Pinecrest Fitness"
