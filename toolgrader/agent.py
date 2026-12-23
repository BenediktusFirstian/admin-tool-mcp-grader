"""One task run: the model works on a task with the tools of the MCP server.

There is no fallback model on purpose. If the model refuses, the run counts as
unsuccessful; an answer from another model would contaminate the measurement.
The same holds for max_tokens and for tasks that need more than MAX_REQUESTS.
"""

import time
from contextlib import asynccontextmanager

from mcp import Client, MCPError

from .budget import USAGE_KEYS, Budget, cost
from .grade import grade
from .server import Tools, build_server
from .tasks import Task

SYSTEM_PROMPT = """You are an assistant of the Tarnholt AV sales team. Use the tools to do the task you are given.

Nobody is available to answer questions, so finish the task on your own.

End your final message with a line of the form
ANSWER: <value>"""

MAX_REQUESTS = 20
MAX_TOKENS = 8000


@asynccontextmanager
async def connect(tools: Tools, descriptions: dict[str, str]):
    """An MCP client connected to a new server in this process.

    The client wraps exceptions raised inside its `async with` block in exception groups. Here they come out as they were.
    """
    try:
        async with Client(build_server(tools, descriptions)) as mcp_client:
            yield mcp_client
    except BaseExceptionGroup as group:
        error = group
        while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        raise error


async def tool_definitions(mcp_client: Client) -> list[dict]:
    """The tools in the format of the Messages API, as the MCP server lists them."""
    definitions = []
    for tool in (await mcp_client.list_tools()).tools:
        definition = {"name": tool.name, "input_schema": tool.input_schema}
        if tool.description:
            definition["description"] = tool.description
        definitions.append(definition)
    return definitions


async def call_tool(mcp_client: Client, name: str, args: dict) -> tuple[str, bool]:
    """Returns the text of the result and whether it is an error."""
    try:
        result = await mcp_client.call_tool(name, args)
    except MCPError as error:
        return str(error), True
    return "\n".join(block.text for block in result.content if block.type == "text"), result.is_error


async def count_reference_calls(task: Task) -> int:
    tools = Tools()
    count = 0

    async def call(name, **args):
        nonlocal count
        count += 1
        return getattr(tools, name)(**args)

    await task.reference(call)
    return count


async def run_task(client, model: str, task: Task, descriptions: dict[str, str], budget: Budget) -> dict:
    """One record for runs.jsonl without style and repeat. The extra key `transcript` has the tool results."""
    start = time.perf_counter()
    tools = Tools()
    messages = [{"role": "user", "content": task.prompt}]
    transcript = []
    total = dict.fromkeys(USAGE_KEYS, 0)
    usd = 0.0

    async with connect(tools, descriptions) as mcp_client:
        definitions = await tool_definitions(mcp_client)
        for request_number in range(1, MAX_REQUESTS + 1):
            response, usage = await budget.send(
                client,
                model=model,
                max_tokens=MAX_TOKENS,
                # Two cache breakpoints: tools and system prompt (shared by all runs of a style), and the end of the history.
                system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
                tools=definitions,
                messages=messages,
                thinking={"type": "adaptive"},
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
            )
            total = {key: total[key] + usage[key] for key in USAGE_KEYS}
            usd += cost(model, usage)
            if response.stop_reason != "tool_use":
                stop = response.stop_reason
                break
            if request_number == MAX_REQUESTS:
                stop = "max_turns"
                break

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                text, is_error = await call_tool(mcp_client, block.name, block.input)
                transcript.append({"tool": block.name, "args": block.input, "result": text, "is_error": is_error})
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": is_error})
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": results})

    final_text = "\n".join(block.text for block in response.content if block.type == "text")
    grades = grade(task, final_text, tools.quotations)
    return {
        "task": task.id,
        "template": task.template,
        "split": task.split,
        "kind": task.kind,
        "facts": list(task.facts),
        "model": model,
        **grades,
        "success": grades["success"] and stop == "end_turn",
        "stop": stop,
        "calls": [{"tool": c["tool"], "args": c["args"], "error": c["result"] if c["is_error"] else None} for c in transcript],
        "n_calls": len(transcript),
        "n_errors": sum(c["is_error"] for c in transcript),
        "reference_calls": await count_reference_calls(task),
        "requests": request_number,
        "usage": total,
        "cost_usd": usd,
        "seconds": round(time.perf_counter() - start, 2),
        "final_text": final_text,
        "transcript": transcript,
    }
