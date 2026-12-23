"""Prices and a hard spending cap for all requests of one results folder.

Used by run.py and rewrite.py. Before a request the worst case is reserved, after
it the real usage is booked and appended to spend.jsonl. The file is read back
when a run is resumed, so the cap covers all sessions of the folder (one process
at a time; requests in flight when the process is killed are not in the file).

Retries are done here and not by the SDK, because a retry that the SDK makes after
a timeout could be billed twice without us knowing. So `send` needs a client with
max_retries=0, and it never repeats a request whose billing is unknown.
"""

import asyncio
import json
from pathlib import Path

import anthropic

# USD per million tokens: (input, 5 minute cache write, cache read, output)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
}
# Haiku has a second price list for prompts above this number of tokens.
LONG_PROMPT = 100_000
LONG_PRICES = {"claude-haiku-5-5": (0.50, 0.625, 0.05, 2.50)}

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
PROMPT_OVERHEAD = 1000  # tokens the API adds itself, e.g. the tool use prompt; rounded up
ATTEMPTS = 5


class BudgetExceeded(Exception):
    pass


def read_lines(path: Path) -> list[dict]:
    """The records of a JSONL file. A last line that was cut off when the process was killed is removed from the file."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    whole = text[:text.rfind("\n") + 1]
    if whole != text:
        path.write_text(whole, encoding="utf-8")
    return [json.loads(line) for line in whole.splitlines()]


def cost(model: str, usage: dict) -> float:
    prompt = usage["input_tokens"] + usage["cache_read_input_tokens"] + usage["cache_creation_input_tokens"]
    prices = LONG_PRICES.get(model, PRICES[model]) if prompt > LONG_PROMPT else PRICES[model]
    tokens = (usage["input_tokens"], usage["cache_creation_input_tokens"], usage["cache_read_input_tokens"], usage["output_tokens"])
    return sum(n * price for n, price in zip(tokens, prices)) / 1e6


def worst_case(request: dict) -> float:
    """Upper bound of the cost of one request: one token per 2 bytes, all written to the cache, max_tokens used up."""
    size = len(json.dumps(request, default=lambda block: block.model_dump(mode="json")))
    usage = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": size // 2 + PROMPT_OVERHEAD,
             "output_tokens": request["max_tokens"]}
    return cost(request["model"], usage)


class Budget:
    """`reserve` and `book` do not await anything, so they are safe with many asyncio tasks."""

    def __init__(self, cap: float, path: Path):
        self.cap = cap
        self.path = Path(path)
        self.reserved = 0.0
        self.spent = sum(line["usd"] for line in read_lines(self.path))

    def reserve(self, usd: float) -> None:
        if self.spent + self.reserved + usd > self.cap:
            raise BudgetExceeded(f"the next request could go over the cap of ${self.cap:.2f} "
                                 f"(spent ${self.spent:.4f}, reserved for running requests ${self.reserved:.4f})")
        self.reserved += usd

    def release(self, usd: float) -> None:
        self.reserved -= usd

    def book(self, reservation: float, usd: float, **details) -> None:
        self.release(reservation)
        self.spent += usd
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps({**details, "usd": usd}) + "\n")

    async def send(self, client, **request):
        """messages.create within the budget. Returns (response, usage dict)."""
        if client.max_retries != 0:
            raise ValueError("the client must have max_retries=0, see the docstring of budget.py")
        worst = worst_case(request)
        for attempt in range(ATTEMPTS):
            self.reserve(worst)
            try:
                response = await client.messages.create(**request)
            except anthropic.APIStatusError as error:  # an error response is not billed
                self.release(worst)
                if attempt == ATTEMPTS - 1 or not should_retry(error, attempt):
                    raise
                await asyncio.sleep(wait_time(error, attempt))
                continue
            except (TypeError, anthropic.CredentialsError, anthropic.WorkloadIdentityError):  # no credentials, nothing was sent
                self.release(worst)
                raise
            except BaseException as error:  # timeout, lost connection, Ctrl+C: it may have been billed
                self.book(worst, worst, model=request["model"], usage=None, note=f"billing unknown: {type(error).__name__}")
                raise
            usage = {key: getattr(response.usage, key) or 0 for key in USAGE_KEYS}
            self.book(worst, cost(request["model"], usage), model=request["model"], usage=usage)
            return response, usage


def should_retry(error: anthropic.APIStatusError, attempt: int) -> bool:
    # A login token can expire during a run. The SDK drops it after a 401 and the next request gets a new one.
    return error.status_code in (408, 409, 429) or error.status_code >= 500 or (error.status_code == 401 and attempt == 0)


def wait_time(error: anthropic.APIStatusError, attempt: int) -> float:
    try:
        return min(float(error.response.headers["retry-after"]), 60)
    except (KeyError, ValueError):
        return 0 if error.status_code == 401 else 2 ** attempt
