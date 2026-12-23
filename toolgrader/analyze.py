"""Tables, intervals and figures for a finished run.

python -m toolgrader.analyze results/full
python -m toolgrader.analyze results/full --rewritten results/rewritten
"""

import argparse
import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .budget import PRICES

STYLES = ["name_only", "one_line", "detailed", "examples"]
COMPARISONS = [("one_line", "name_only"), ("detailed", "one_line"), ("examples", "detailed"), ("detailed", "name_only")]
REWRITTEN_COMPARISONS = [("rewritten", "one_line"), ("rewritten", "detailed")]
DRAWS = 10_000
SEED = 7


def input_tokens(r):
    u = r["usage"]
    return u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"]


def cost_no_cache(r):
    price, _, _, output_price = PRICES[r["model"]]
    return (input_tokens(r) * price + r["usage"]["output_tokens"] * output_price) / 1e6


def cost_from_usage(r):
    """Cost at the base list price. The usage is a sum over requests, so the price for long prompts cannot be applied here."""
    u = r["usage"]
    tokens = (u["input_tokens"], u["cache_creation_input_tokens"], u["cache_read_input_tokens"], u["output_tokens"])
    return sum(n * price for n, price in zip(tokens, PRICES[r["model"]])) / 1e6


# Every metric is sum(numerator) / sum(denominator) over runs.
METRICS = {
    "success_rate": lambda r: (r["success"], 1),
    "answered_rate": lambda r: (r["answered"], 1),
    "calls_per_run": lambda r: (r["n_calls"], 1),
    "errors_per_run": lambda r: (r["n_errors"], 1),
    "runs_with_error": lambda r: (r["n_errors"] > 0, 1),
    "calls_vs_reference": lambda r: (r["n_calls"], r["reference_calls"]),
    "changed_on_read": lambda r: (r["kind"] == "read" and not r["state_ok"], r["kind"] == "read"),
    "wrong_state_on_write": lambda r: (r["kind"] == "write" and not r["state_ok"], r["kind"] == "write"),
    "input_tokens": lambda r: (input_tokens(r), 1),
    "output_tokens": lambda r: (r["usage"]["output_tokens"], 1),
    "cost_billed": lambda r: (r["cost_usd"], 1),
    "cost_no_cache": lambda r: (cost_no_cache(r), 1),
    "cost_billed_per_success": lambda r: (r["cost_usd"], r["success"]),
    "cost_no_cache_per_success": lambda r: (cost_no_cache(r), r["success"]),
}
DIFFERENCE_METRICS = ["success_rate", "errors_per_run", "input_tokens", "cost_billed", "cost_no_cache"]


# ---- loading ----

def load(folder):
    records = []
    path = Path(folder) / "runs.jsonl"
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"{path.name} line {number} is not valid JSON: {error}") from None
    return records


def check_records(records):
    if not records:
        raise ValueError("no runs found")
    counts = Counter((r["task"], r["repeat"], r["model"], r["style"]) for r in records)
    duplicates = [key for key, count in counts.items() if count > 1]
    if duplicates:
        raise ValueError(f"{len(duplicates)} duplicate (task, repeat, model, style) combinations, for example {duplicates[0]}")
    unknown = {r["style"] for r in records} - set(STYLES) - {"rewritten"}
    if unknown:
        raise ValueError(f"unknown styles: {sorted(unknown)}")
    unknown = {r["model"] for r in records} - set(PRICES)
    if unknown:
        raise ValueError(f"no list price for: {sorted(unknown)}")


def check_costs(records):
    """Number of runs whose billed cost is not what the base list price gives for the recorded tokens."""
    return sum(abs(cost_from_usage(r) - r["cost_usd"]) > 2e-6 for r in records)


def complete(records, styles):
    """Keep (task, repeat, model) combinations that have all styles. Returns the kept records and the drop counts."""
    seen = {}
    for r in records:
        if r["style"] in styles:
            seen.setdefault((r["task"], r["repeat"], r["model"]), set()).add(r["style"])
    keep = {key for key, found in seen.items() if found == set(styles)}
    kept = [r for r in records if r["style"] in styles and (r["task"], r["repeat"], r["model"]) in keep]
    n_records = sum(r["style"] in styles for r in records)
    # combinations of a task, repeat and model that occur in the file, but never together
    grid = len({k[0] for k in seen}) * len({k[1] for k in seen}) * len({k[2] for k in seen})
    return kept, {"combinations_kept": len(keep), "combinations_dropped": len(seen) - len(keep),
                  "runs_dropped": n_records - len(kept), "combinations_without_any_run": grid - len(seen)}


# ---- statistics ----

def totals(records, metric):
    """Sum of numerator and denominator over runs, None if the ratio is undefined."""
    pairs = [METRICS[metric](r) for r in records]
    top, bottom = sum(float(p[0]) for p in pairs), sum(float(p[1]) for p in pairs)
    return top / bottom if bottom else None


def template_sums(records, metric, templates):
    """Array (2, templates) with the numerator and denominator sums of each template."""
    index = {t: i for i, t in enumerate(templates)}
    sums = np.zeros((2, len(templates)))
    for r in records:
        sums[:, index[r["template"]]] += METRICS[metric](r)
    return sums


def bootstrap_weights(n_templates, draws=DRAWS, seed=SEED):
    """How often each template is drawn, one row per bootstrap draw."""
    rng = np.random.default_rng(seed)
    return rng.multinomial(n_templates, np.full(n_templates, 1 / n_templates), size=draws).astype(float)


def interval(values):
    return [float(v) for v in np.percentile(values, [2.5, 97.5])]


def ratio_interval(sums, weights):
    return interval((weights @ sums[0]) / (weights @ sums[1]))


def difference(sums_b, sums_a, weights):
    """b - a with a paired interval: both use the same template draws."""
    estimate = sums_b[0].sum() / sums_b[1].sum() - sums_a[0].sum() / sums_a[1].sum()
    draws = (weights @ sums_b[0]) / (weights @ sums_b[1]) - (weights @ sums_a[0]) / (weights @ sums_a[1])
    return {"difference": float(estimate), "ci95": interval(draws)}


def sign_flip_p(differences, draws=100_000, seed=SEED):
    """Two-sided p-value for the sum of the template differences. Exact with up to 20 non-zero differences."""
    d = np.asarray(differences, float)
    d = d[d != 0]
    observed = abs(d.sum()) - 1e-9
    if len(d) <= 20:
        flipped = np.zeros(1)
        for value in d:
            flipped = np.concatenate([flipped + value, flipped - value])
        return float(np.mean(np.abs(flipped) >= observed))
    signs = np.random.default_rng(seed).choice([-1.0, 1.0], size=(draws, len(d)))
    return float((np.sum(np.abs(signs @ d) >= observed) + 1) / (draws + 1))


def holm(p_values):
    adjusted, running = [0.0] * len(p_values), 0.0
    for rank, i in enumerate(sorted(range(len(p_values)), key=lambda i: p_values[i])):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


# ---- analysis ----

def select(records, **fields):
    return [r for r in records if all(r[k] == v for k, v in fields.items())]


def order(values, reference):
    return [v for v in reference if v in values]


def describe(records, styles):
    """One row per model and style with every metric and an interval for the success rate."""
    rows = []
    for model in order({r["model"] for r in records}, PRICES):
        of_model = select(records, model=model)
        templates = sorted({r["template"] for r in of_model})
        weights = bootstrap_weights(len(templates))
        for style in styles:
            runs = select(of_model, style=style)
            row = {"model": model, "style": style, "runs": len(runs), "templates": len(templates)}
            row.update({metric: totals(runs, metric) for metric in METRICS})
            row["success_ci95"] = ratio_interval(template_sums(runs, "success_rate", templates), weights)
            rows.append(row)
    return rows


def compare(records, comparisons, metrics, p_values=False):
    """Paired differences. `records` must be complete, so both styles have the same tasks and repeats."""
    rows = []
    for model in order({r["model"] for r in records}, PRICES):
        of_model = select(records, model=model)
        templates = sorted({r["template"] for r in of_model})
        weights = bootstrap_weights(len(templates))
        for b, a in comparisons:
            runs_b, runs_a = select(of_model, style=b), select(of_model, style=a)
            if not runs_b or not runs_a:
                continue
            row = {"model": model, "comparison": f"{b} - {a}", "pairs": len(runs_b), "templates": len(templates)}
            for metric in metrics:
                sums_b, sums_a = template_sums(runs_b, metric, templates), template_sums(runs_a, metric, templates)
                row[metric] = difference(sums_b, sums_a, weights)
                if metric == "success_rate" and p_values:
                    row[metric]["p"] = sign_flip_p(sums_b[0] - sums_a[0])
            rows.append(row)
    if p_values:
        for row, p in zip(rows, holm([row["success_rate"]["p"] for row in rows])):
            row["success_rate"]["p_holm"] = p
    return rows


def subgroup(records, styles):
    if not records:
        return None
    return {"cells": describe(records, styles), "differences": compare(records, COMPARISONS, ["success_rate", "errors_per_run"])}


def per_template(records, styles):
    rows = []
    for model in order({r["model"] for r in records}, PRICES):
        for template in sorted({r["template"] for r in select(records, model=model)}):
            runs = select(records, model=model, template=template)
            row = {"model": model, "template": template, "split": runs[0]["split"], "kind": runs[0]["kind"],
                   "facts": sorted({f for r in runs for f in r["facts"]}), "runs_per_style": len(select(runs, style=styles[0]))}
            row["success_rate"] = {s: totals(select(runs, style=s), "success_rate") for s in styles}
            rows.append(row)
    return rows


def analyze(records, rewritten=()):
    """All numbers as one dict. `rewritten` are records from the second folder; only style "rewritten" is used from it."""
    rewritten = list(rewritten)
    ignored = sum(r["style"] != "rewritten" for r in rewritten)
    records = list(records) + select(rewritten, style="rewritten")
    check_records(records)

    main = [r for r in records if r["style"] != "rewritten"]
    styles = order({r["style"] for r in main}, STYLES)
    kept, dropped = complete(main, styles)
    if not kept:
        raise ValueError("no (task, repeat, model) combination has all styles")
    result = {
        "styles": styles, "styles_missing": [s for s in STYLES if s not in styles],
        "tasks": len({r["task"] for r in kept}), "templates": len({r["template"] for r in kept}),
        "repeats": len({r["repeat"] for r in kept}), "completeness": dropped,
        "runs_not_at_base_price": check_costs(kept), "stop_reasons": dict(Counter(r["stop"] for r in kept)),
        "bootstrap": {"draws": DRAWS, "seed": SEED, "unit": "template"},
        "cells": describe(kept, styles),
        "differences": compare(kept, COMPARISONS, DIFFERENCE_METRICS, p_values=True),
        "subgroups": {
            "tasks that need a fact": subgroup([r for r in kept if r["facts"]], styles),
            "tasks that need no fact": subgroup([r for r in kept if not r["facts"]], styles),
            "read tasks": subgroup(select(kept, kind="read"), styles),
            "write tasks": subgroup(select(kept, kind="write"), styles),
        },
        "per_template": per_template(kept, styles),
        "rewritten": None,
    }

    new = select(records, style="rewritten")
    if new or rewritten:
        models = {r["model"] for r in new}
        held_out = [r for r in records if r["split"] == "held_out" and r["model"] in models]
        both, dropped = complete(held_out, ["one_line", "detailed", "rewritten"])
        if not both:
            raise ValueError("no held-out (task, repeat, model) combination has one_line, detailed and rewritten")
        result["rewritten"] = {
            "tasks": len({r["task"] for r in both}), "templates": len({r["template"] for r in both}), "completeness": dropped,
            "dev_runs_left_out": len(select(new, split="dev")), "other_styles_ignored_in_second_folder": ignored,
            "runs_not_at_base_price": check_costs(both),
            "cells": describe(both, ["one_line", "detailed", "rewritten"]),
            "differences": compare(both, REWRITTEN_COMPARISONS, DIFFERENCE_METRICS, p_values=True),
        }
    return result


# ---- summary.md ----

FORMATS = {
    "success_rate": lambda v: f"{100 * v:.1f}%",
    "answered_rate": lambda v: f"{100 * v:.1f}%",
    "calls_per_run": lambda v: f"{v:.2f}",
    "errors_per_run": lambda v: f"{v:.2f}",
    "runs_with_error": lambda v: f"{100 * v:.1f}%",
    "calls_vs_reference": lambda v: f"{v:.2f}",
    "changed_on_read": lambda v: f"{100 * v:.1f}%",
    "wrong_state_on_write": lambda v: f"{100 * v:.1f}%",
    "input_tokens": lambda v: f"{v:,.0f}",
    "output_tokens": lambda v: f"{v:,.0f}",
}
# unit and factor for differences
UNITS = {
    "success_rate": ("Success (points)", 100, 1),
    "errors_per_run": ("Error calls per run", 1, 2),
    "input_tokens": ("Input tokens per run", 1, 0),
    "cost_billed": ("Billed cost (US cents per run)", 100, 3),
    "cost_no_cache": ("Cost without caching (US cents per run)", 100, 3),
}


def show(metric, value):
    if value is None:
        return "n/a"
    return FORMATS[metric](value) if metric in FORMATS else f"{100 * value:.3f}"


def show_difference(metric, d):
    _, factor, digits = UNITS[metric]
    low, high = d["ci95"]
    # adding 0.0 after rounding turns -0.0 into 0.0
    value, low, high = (round(factor * v, digits) + 0.0 for v in (d["difference"], low, high))
    return f"{value:+,.{digits}f} [{low:+,.{digits}f}, {high:+,.{digits}f}]"


def show_p(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def cell_table(cells, columns):
    header = ["Model", "Style", "Runs"] + [title for title, _ in columns]
    return table(header, [[c["model"], c["style"], c["runs"]] + [show(metric, c[metric]) for _, metric in columns] for c in cells])


def success_table(cells):
    rows = [[c["model"], c["style"], c["runs"], c["templates"], show("success_rate", c["success_rate"]),
             "{:.1f} to {:.1f}".format(*(100 * v for v in c["success_ci95"])), show("errors_per_run", c["errors_per_run"])] for c in cells]
    return table(["Model", "Style", "Runs", "Templates", "Success", "95% interval", "Error calls per run"], rows)


def difference_table(rows, metrics, p_values=False):
    header = ["Model", "Comparison"] + [UNITS[m][0] for m in metrics] + (["p", "p (Holm)"] if p_values else [])
    lines = []
    for row in rows:
        line = [row["model"], row["comparison"]] + [show_difference(m, row[m]) for m in metrics]
        if p_values:
            line += [show_p(row["success_rate"]["p"]), show_p(row["success_rate"]["p_holm"])]
        lines.append(line)
    return table(header, lines)


def completeness_text(c):
    return (f"{c['combinations_kept']} (task, repeat, model) combinations have all compared styles and are used. "
            f"{c['combinations_dropped']} incomplete combinations ({c['runs_dropped']} runs) were dropped, and "
            f"{c['combinations_without_any_run']} combinations of these tasks, repeats and models have no run at all. A task without any run is not counted here.")


BEHAVIOUR = [("Answered", "answered_rate"), ("Calls per run", "calls_per_run"), ("Error calls per run", "errors_per_run"),
             ("Runs with an error call", "runs_with_error"), ("Calls / reference calls", "calls_vs_reference"),
             ("Changed data, read tasks", "changed_on_read"), ("Wrong final data, write tasks", "wrong_state_on_write")]
COSTS = [("Input tokens", "input_tokens"), ("Output tokens", "output_tokens"), ("Billed", "cost_billed"),
         ("Billed per success", "cost_billed_per_success"), ("No caching", "cost_no_cache"),
         ("No caching per success", "cost_no_cache_per_success")]


def summary(m):
    n_tests = len(m["differences"])
    parts = [
        "# Results", "Generated by `python -m toolgrader.analyze`. Do not edit by hand.",
        f"{m['tasks']} tasks from {m['templates']} templates, up to {m['repeats']} repeats. " + completeness_text(m["completeness"]),
    ]
    if m["styles_missing"]:
        parts.append("Styles without any run: " + ", ".join(m["styles_missing"]) + ".")
    parts.append("How the runs ended: " + ", ".join(f"{k} {v}" for k, v in sorted(m["stop_reasons"].items())) + ".")
    parts += [
        "## Success", success_table(m["cells"]),
        "A run succeeds when the final answer is right and the quotations are in the expected state.",
        "![Success rate](figures/success_rate.png)",
        "## Tool use", cell_table(m["cells"], BEHAVIOUR),
        "Error calls are tool calls that returned an error. Calls / reference calls is the total number of calls divided by the total "
        "of the reference solutions. On read tasks nothing may change, so any change is unwanted. On write tasks the final data is "
        "wrong when a quotation differs from the expected one; this includes missing changes as well as unwanted ones.",
        "## Tokens and cost", cell_table(m["cells"], COSTS),
        "Costs are in US cents. Tokens and the columns without \"per success\" are means per run. Input tokens count uncached tokens, "
        "cache reads and cache writes. Cost per success is the cost of all runs divided by the number of successful runs.",
        "Cost is given twice because caching depends on the order and timing of the runs: the first runs with a style pay for writing the "
        "shared prompt start to the cache, and later runs read it cheaply if they come within its lifetime. \"No caching\" prices the same "
        "tokens as if every input token were uncached, which does not depend on run order.",
    ]
    if m["runs_not_at_base_price"]:
        parts.append(f"For {m['runs_not_at_base_price']} runs the billed cost is not the base list price of the recorded tokens. "
                     "The higher price for long prompts is one possible reason. The cost without caching uses the base price, so it can "
                     "be too low there.")
    parts += [
        "![Cost](figures/cost.png)",
        "## Differences between styles", difference_table(m["differences"], ["success_rate"], p_values=True),
        difference_table(m["differences"], DIFFERENCE_METRICS[1:]),
        "![Differences](figures/differences.png)",
        "A positive number means the first style of the comparison has the higher value. Brackets are 95% percentile intervals from a "
        f"bootstrap with {DRAWS:,} draws that resamples whole templates. All tasks, repeats and styles of a template move together, "
        "so the differences are paired.",
        f"With only {m['templates']} templates such intervals can be somewhat too narrow. If two styles have the same result in every "
        "template, the interval is [0, 0]; that describes these templates and does not show that the styles are equal in general. "
        "The same holds for the interval of a success rate of 0% or 100%.",
        "p-values are for success only: a two-sided sign-flip permutation test on the template differences, exact with up to 20 non-zero "
        f"differences and Monte Carlo above that. Holm corrects for the {n_tests} comparisons in the table. A large p-value does not show "
        "that there is no difference; the interval gives the range that fits the data.",
        "## Tasks with and without a needed fact",
        "Some tasks depend on a fact that the detailed and examples descriptions state. With the shorter styles the assistant has to "
        "find it elsewhere, for example in the handbook. The two groups contain different tasks, so "
        "compare styles within a group, not the groups.",
    ]
    for name, group in m["subgroups"].items():
        if name == "read tasks":
            parts += ["![Success with and without a needed fact](figures/success_by_facts.png)", "## Read and write tasks"]
        parts.append(f"### {name.capitalize()}")
        if group is None:
            parts.append("No such tasks in these runs.")
        else:
            parts += [success_table(group["cells"]), difference_table(group["differences"], ["success_rate", "errors_per_run"])]
    parts.append("The groups are smaller than the full set. Their intervals are not corrected for the number of comparisons.")

    parts += ["## Success per template", "Each number rests on few runs; the table shows where the styles differ, not how certain that is."]
    rows = [[t["model"], t["template"], t["split"], t["kind"], ", ".join(t["facts"]) or "-", t["runs_per_style"]]
            + [f"{100 * t['success_rate'][s]:.0f}%" for s in m["styles"]] for t in m["per_template"]]
    parts.append(table(["Model", "Template", "Split", "Kind", "Facts", "Runs per style"] + m["styles"], rows))

    w = m["rewritten"]
    if w:
        parts += [
            "## Rewritten descriptions, held-out tasks only",
            f"{w['tasks']} held-out tasks from {w['templates']} templates. " + completeness_text(w["completeness"])
            + f" {w['dev_runs_left_out']} rewritten runs on dev tasks and {w['other_styles_ignored_in_second_folder']} runs of "
            "other styles in the second folder are not used. Costs are in US cents.",
            success_table(w["cells"]), cell_table(w["cells"], BEHAVIOUR), cell_table(w["cells"], COSTS),
            difference_table(w["differences"], ["success_rate"], p_values=True),
            difference_table(w["differences"], DIFFERENCE_METRICS[1:]),
            "![Rewritten](figures/rewritten.png)",
            f"Same methods as above, with {w['templates']} templates, so the intervals can be too narrow and small differences are hard to "
            f"see. Holm corrects for the {len(w['differences'])} comparisons in this table, separately from the main analysis.",
        ]
        if w["runs_not_at_base_price"]:
            parts.append(f"For {w['runs_not_at_base_price']} of these runs the billed cost is not the base list price.")
    return "\n\n".join(parts) + "\n"


# ---- figures ----

COLORS = {"claude-haiku-5-5": ("#257de0", "o"), "claude-sonnet-5-6": ("#f47230", "s")}
GREY = "#666666"


def tidy(ax, grid):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis=grid, color="#e4e4e4", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def save(fig, path):
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def draw_success(ax, cells, styles):
    models = order({c["model"] for c in cells}, PRICES)
    for i, model in enumerate(models):
        color, marker = COLORS[model]
        rows = [c for c in cells if c["model"] == model]
        x = np.arange(len(rows)) + 0.24 * (i - (len(models) - 1) / 2)
        y = np.array([100 * c["success_rate"] for c in rows])
        low, high = np.array([c["success_ci95"] for c in rows]).T * 100
        ax.vlines(x, low, high, color=color, linewidth=2)
        ax.plot(x, y, marker, color=color, markersize=8, markeredgecolor="white", label=model)
        for xi, yi in zip(x, y):
            side = -1 if i == 0 and len(models) > 1 else 1
            ax.annotate(f"{yi:.0f}", (xi, yi), (8 * side, 0), textcoords="offset points", va="center",
                        ha="right" if side < 0 else "left", fontsize=9)
    ax.set_xticks(range(len(styles)), styles)
    ax.set_xlim(-0.5, len(styles) - 0.5)
    ax.set_ylim(0, 104)
    tidy(ax, "y")


def success_figure(cells, styles, title, path):
    fig, ax = plt.subplots(figsize=(7, 4.4), layout="constrained")
    draw_success(ax, cells, styles)
    ax.set_ylabel("Successful runs (%)")
    ax.set_title(title, loc="left", fontsize=11)
    fig.legend(*ax.get_legend_handles_labels(), loc="outside lower center", ncols=2, frameon=False)
    save(fig, path)


def facts_figure(groups, styles, path):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True, layout="constrained")
    shown = None
    for ax, name in zip(axes, ["tasks that need a fact", "tasks that need no fact"]):
        ax.set_title(name.capitalize(), loc="left", fontsize=11)
        if groups[name] is None:
            ax.text(0.5, 0.5, "no such tasks", transform=ax.transAxes, ha="center")
        else:
            draw_success(ax, groups[name]["cells"], styles)
            shown = ax
    axes[0].set_ylabel("Successful runs (%), 95% interval")
    fig.legend(*shown.get_legend_handles_labels(), loc="outside lower center", ncols=2, frameon=False)
    save(fig, path)


def cost_figure(cells, styles, path):
    models = order({c["model"] for c in cells}, PRICES)
    fig, axes = plt.subplots(1, len(models), figsize=(5.5 * len(models), 4.4), squeeze=False, layout="constrained")
    for ax, model in zip(axes[0], models):
        rows = [c for c in cells if c["model"] == model]
        for offset, metric, color, label in [(-0.2, "cost_billed", "#0f4a96", "billed, with caching"),
                                             (0.2, "cost_no_cache", "#84b9f3", "list price without caching")]:
            values = [100 * c[metric] for c in rows]
            bars = ax.bar(np.arange(len(rows)) + offset, values, 0.37, color=color, label=label)
            digits = 3 if max(values) < 1 else 2
            ax.bar_label(bars, [f"{v:.{digits}f}" for v in values], padding=2, fontsize=8.5)
        ax.set_xticks(range(len(styles)), styles)
        ax.set_title(model, loc="left", fontsize=11)
        ax.margins(y=0.12)
        tidy(ax, "y")
    axes[0][0].set_ylabel("Mean cost per run (US cents)")
    fig.supxlabel("The panels have different scales.", fontsize=9, color=GREY)
    fig.legend(*axes[0][0].get_legend_handles_labels(), loc="outside upper center", ncols=2, frameon=False)
    save(fig, path)


def differences_figure(rows, path):
    models = order({r["model"] for r in rows}, PRICES)
    metrics = ["success_rate", "errors_per_run", "input_tokens", "cost_billed"]
    fig, axes = plt.subplots(len(models), 4, figsize=(13, 0.9 + 2.5 * len(models)), squeeze=False, layout="constrained")
    for row, (line, model) in enumerate(zip(axes, models)):
        of_model = [r for r in rows if r["model"] == model]
        y = np.arange(len(of_model))[::-1]
        for ax, metric in zip(line, metrics):
            title, factor, _ = UNITS[metric]
            low, high = np.array([r[metric]["ci95"] for r in of_model]).T * factor
            ax.axvline(0, color=GREY, linewidth=1)
            ax.hlines(y, low, high, color=COLORS[model][0], linewidth=2)
            ax.plot([factor * r[metric]["difference"] for r in of_model], y, COLORS[model][1], color=COLORS[model][0], markersize=6)
            ax.set_yticks(y, [r["comparison"] for r in of_model] if ax is line[0] else [""] * len(y))
            ax.set_ylim(-0.6, len(y) - 0.4)
            ax.xaxis.set_major_locator(plt.MaxNLocator(4))
            ax.margins(x=0.1)
            tidy(ax, "x")
            if row == 0:
                ax.set_title(title, loc="left", fontsize=10)
        line[0].set_ylabel(model)
    fig.supxlabel("Difference and 95% interval; right of zero means the first style has the higher value. "
                  "The panels have different scales.", fontsize=9, color=GREY)
    save(fig, path)


def write_results(m, folder):
    folder = Path(folder)
    figures = folder / "figures"
    figures.mkdir(exist_ok=True)
    (folder / "metrics.json").write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    (folder / "summary.md").write_text(summary(m), encoding="utf-8")
    success_figure(m["cells"], m["styles"], "Success rate by description style, 95% interval", figures / "success_rate.png")
    facts_figure(m["subgroups"], m["styles"], figures / "success_by_facts.png")
    cost_figure(m["cells"], m["styles"], figures / "cost.png")
    if m["differences"]:
        differences_figure(m["differences"], figures / "differences.png")
    if m["rewritten"]:
        success_figure(m["rewritten"]["cells"], ["one_line", "detailed", "rewritten"],
                       "Success rate on held-out tasks, 95% interval", figures / "rewritten.png")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyse the runs in a results folder.")
    parser.add_argument("folder")
    parser.add_argument("--rewritten", help="second results folder with the rewritten descriptions")
    args = parser.parse_args(argv)
    try:
        result = analyze(load(args.folder), load(args.rewritten) if args.rewritten else ())
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(f"error: {error}")
    write_results(result, args.folder)
    print(completeness_text(result["completeness"]))
    if result["styles_missing"]:
        print("Styles without any run:", ", ".join(result["styles_missing"]))
    if result["runs_not_at_base_price"]:
        print(f"{result['runs_not_at_base_price']} runs were not billed at the base list price, see summary.md.")
    if result["rewritten"]:
        w = result["rewritten"]
        print("Rewritten, held-out tasks:", completeness_text(w["completeness"]))
        print(f"Not used: {w['dev_runs_left_out']} rewritten runs on dev tasks, "
              f"{w['other_styles_ignored_in_second_folder']} runs of other styles in the second folder.")
    print("Wrote metrics.json, summary.md and figures/ to", args.folder)


if __name__ == "__main__":
    main()
