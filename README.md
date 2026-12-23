# How much should a tool description spell out?

A language model that works with tools sees three things about each tool: its name, its input schema
and a description. This project asks how much the description matters. A sales assistant gets the same
13 tools over [MCP](https://modelcontextprotocol.io) in four versions, from no description at all to a
detailed one with an example, and has to solve 60 office tasks that are checked by code.

**Why I built it.** I work as an AI Specialist at ZKDIGIMAX, where I build an AI tool hub for the sales
team. Its assistant answers questions from product data, and I wanted a way to grade how well an
assistant works with tools, starting with the tool descriptions. This repository is a separate, public
version of that question: the company, products, prices and tasks are invented, and it contains no
ZKDIGIMAX code or data. The results are about this benchmark, not a measurement of the hub itself.

**Status:** Claude Haiku 5.5 has been run on all 60 tasks. Claude Sonnet 5.6 has only been run on a
10-task pilot, and the rewriting part has not been run.

## Results so far

Claude Haiku 5.5, 60 tasks, 3 repeats, 180 runs per style, $0.58 in total.

| Style | Success (95% interval) | Error calls per run | Calls per run | Input tokens per run |
|---|---|---|---|---|
| `name_only` | 96.7% (92.2 to 100) | 0.81 | 6.5 | 14,765 |
| `one_line` | 93.9% (85.6 to 100) | 0.87 | 6.7 | 15,172 |
| `detailed` | 100% | 0.18 | 5.7 | 16,202 |
| `examples` | 100% | 0.19 | 5.5 | 19,027 |

- **Success: no significant difference.** Detailed minus one line is +6.1 points (0.0 to 14.4, p = 0.25
  before correction). All 17 failures are in the two short styles, but they come from only 4 of the 20
  templates.
- **Error calls: a clear difference.** Detailed descriptions led to 0.69 fewer error calls per run than
  one line (0.27 to 1.27 fewer). On the six templates that need no special rule there were almost no
  error calls in any style.
- **Examples added nothing measurable** over the detailed text, and cost about 2,800 more input tokens
  per run.
- **15 of the 17 failures are one mistake.** The currency tool uses the market rate by default, but
  prices for customers need the quote rate. The tool gives no error when the wrong rate is used. Wrong
  price tiers were far more common, but those return an error that lists the valid tiers, and the model
  recovered.

The last point was noticed after looking at the results and rests on one rule in two templates. It
suggests a hypothesis, not a conclusion: descriptions matter most for rules that a tool does not enforce.

In the pilot (10 tasks, one run each) both models solved every task in every style. All tables are in
[results/full/summary.md](results/full/summary.md).

## Setup

Everything is about Tarnholt AV, a made-up reseller of displays and LED walls. Its products, prices,
stock, customers and rules are invented. The tools search products, look up specs, stock and prices,
convert currencies, size LED walls, list accessories, find customers, search the sales handbook, and
create and change draft quotations.

| Style | What the model reads | Characters, all tools |
|---|---|---|
| `name_only` | nothing besides name and schema | 0 |
| `one_line` | "Get the list price of a product." | 375 |
| `detailed` | the same line plus units, limits and rules | 4,098 |
| `examples` | the detailed text plus one example call | 5,543 |

Only the description text changes. Names, schemas, results and error messages are identical, and a
test checks that.

**Tasks.** 20 templates with 3 tasks each. Seven templates are about saving or changing a quotation and
are graded on what is saved at the end, not only on the answer. In one of them the customer is on credit
hold, so nothing may be saved. The tasks contain ordinary traps: a wall
given in metres and a tool that works in millimetres, codes that differ by one letter, customer levels
that are named differently from price tiers, LED panels that are priced per square metre, and
warehouse labels that do not match the product codes.

**Avoiding a circular result.** If a rule is written only in the long descriptions, they win by
construction. So every such rule is also in the handbook, which the model can search in every style,
and some appear in error messages too. 14 templates depend on at least one of these rules and 6 on
none, and the two groups are reported separately. The example calls use a customer, a quotation and a
product that no task is about, so they do not give away answers.

**Every task can be solved.** Each one has a scripted solution that runs through the real MCP server
and has to pass the grader. The expected answers are computed separately from the data, not with the
server's functions.

## Method

- **Models.** Claude Haiku 5.5 and, as the stronger model, Claude Sonnet 5.6, both at medium effort.
  Each task is repeated, because the same model does not always do the same thing.
- **Measures.** Success, tool calls that return an error, tool calls compared to the scripted solution,
  tokens and cost.
- **Uncertainty.** Tasks from one template are related, so the bootstrap draws whole templates. All
  comparisons between styles are paired. Success differences also get a permutation test with Holm
  correction.
- **Second part.** Sonnet rewrites the one-line descriptions after seeing where Haiku failed or got
  errors on the 8 development templates, with the expected answers of those tasks. The best version on
  the development tasks is then compared with the one-line and detailed versions on the 12 held-out
  templates, in one interleaved run.

## Run it

Python 3.11 or newer. These commands are free and need no account.

```bash
pip install -r requirements.txt

python -m pytest
python -m toolgrader.run --name pilot --models claude-haiku-5-5 claude-sonnet-5-6 --tasks 10 --dry-run
```

The dry run prints a cost estimate. The next commands make paid API calls. Sign in first with
`ant auth login` ([CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)) or set
`ANTHROPIC_API_KEY`.

```bash
# pilot: 10 tasks, 4 styles, 2 models
python -m toolgrader.run --name pilot --models claude-haiku-5-5 claude-sonnet-5-6 --tasks 10 --max-cost 3

# all tasks, 3 repeats
python -m toolgrader.run --name full --models claude-haiku-5-5 claude-sonnet-5-6 --repeats 3 --max-cost 40
python -m toolgrader.analyze results/full

# rewrite the descriptions on the development tasks, score them on the held-out tasks
python -m toolgrader.rewrite --name rewrite --max-cost 3
python -m toolgrader.run --name held_out --split held_out --styles one_line detailed \
    --descriptions results/rewrite/best.json --repeats 3 --max-cost 3
python -m toolgrader.analyze results/held_out
```

`--max-cost` is a hard limit in USD for a results folder. Before each request the worst possible cost is
reserved, and the run stops if that could go over the limit. Running the same command again continues
where it stopped. One exception: if the process is killed (not with Ctrl+C), the requests that were
running at that moment, at most one per worker, are not counted.

To use the tools in an MCP client, start the server with `python -m toolgrader.server --style detailed`.

| Path | What |
|---|---|
| `toolgrader/company.py` | the invented company: products, prices, stock, customers, handbook |
| `toolgrader/server.py` | the 13 tools and the MCP server |
| `toolgrader/descriptions.py` | the four description styles |
| `toolgrader/tasks.py` | tasks, expected answers and scripted solutions |
| `toolgrader/grade.py` | grader |
| `toolgrader/agent.py`, `run.py`, `budget.py` | model loop, resumable runner, spending limit |
| `toolgrader/rewrite.py` | rewriting the descriptions |
| `toolgrader/analyze.py` | tables, intervals and figures |

## Limitations

- One small invented company and 20 templates, all written by the same author as the descriptions.
  With this few templates, only large differences can be shown.
- Tool and parameter names are clear and stay the same in every style, so `name_only` is not a tool
  without documentation. Badly named tools might need their descriptions more.
- Error messages are helpful in every style. For some rules a short description will probably cost an
  extra call rather than a wrong answer.
- The detailed descriptions state the rules that the tagged tasks need. In practice an author does not
  know in advance which rules will matter.
- Two rules (sent quotations cannot be changed, no quotations for customers on credit hold) are needed
  only in held-out tasks. The rewriting step can see them only if Haiku happened to open that handbook
  section in a development task.
- In the three credit hold tasks the right result is always to save nothing.
- The answer has to be on a final `ANSWER:` line. Runs without one count as failures and are also
  counted separately.

## Licence

MIT. A personal project, not an official ZKDIGIMAX product. Tarnholt AV is not a real company.
