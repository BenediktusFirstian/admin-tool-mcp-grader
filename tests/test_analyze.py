"""Tests for the analysis. All records here are made up inside the tests and never written to results/."""

import json

import numpy as np
import pytest

from toolgrader import analyze as an

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"


def record(template="t0", number=1, style="one_line", model=HAIKU, repeat=0, success=True, **changes):
    r = {
        "task": f"{template}-{number}", "template": template, "split": "held_out", "kind": "read", "facts": [], "style": style,
        "model": model, "repeat": repeat, "success": success, "answered": True, "answer_ok": success, "state_ok": True,
        "stop": "end_turn", "calls": [], "n_calls": 3, "n_errors": 0, "reference_calls": 2, "requests": 4,
        "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 500},
        "seconds": 1.0, "final_text": "ANSWER: 1",
    }
    r.update(changes)
    r.setdefault("cost_usd", an.cost_from_usage(r))
    return r


def grid(styles=an.STYLES, templates=6, models=(HAIKU,), success=lambda t, s, n: True, **changes):
    """Two tasks and two repeats per template."""
    return [record(f"t{t}", n, s, m, rep, success(t, s, n), split="held_out" if t % 2 else "dev",
                   facts=["price_tier"] if t % 3 == 0 else [], kind="write" if t in (1, 2) else "read", **changes)
            for m in models for t in range(templates) for n in (1, 2) for rep in (0, 1) for s in styles]


def row(rows, **fields):
    return next(r for r in rows if all(r[k] == v for k, v in fields.items()))


def test_means_of_known_records():
    runs = [
        record("a", success=True, n_calls=2, n_errors=0, reference_calls=2),
        record("b", success=False, n_calls=6, n_errors=2, reference_calls=2, state_ok=False, answered=False),
        record("c", success=True, n_calls=4, n_errors=1, reference_calls=4, kind="write", state_ok=False),
        record("d", success=True, n_calls=4, n_errors=1, reference_calls=4, kind="write"),
    ]
    cell = an.describe(runs, ["one_line"])[0]
    assert cell["runs"] == 4
    assert cell["success_rate"] == 0.75 and cell["answered_rate"] == 0.75
    assert cell["calls_per_run"] == 4 and cell["errors_per_run"] == 1 and cell["runs_with_error"] == 0.75
    assert cell["calls_vs_reference"] == pytest.approx(16 / 12)
    assert cell["changed_on_read"] == 0.5 and cell["wrong_state_on_write"] == 0.5
    assert cell["input_tokens"] == 4500 and cell["output_tokens"] == 200


def test_costs_by_hand():
    # Haiku: 1000 * 0.10 + 500 * 0.125 + 3000 * 0.01 + 200 * 0.50 = 292.5 billed; 4500 * 0.10 + 200 * 0.50 = 550 without caching
    runs = [record("a"), record("b", success=False)]
    cell = an.describe(runs, ["one_line"])[0]
    assert cell["cost_billed"] == pytest.approx(292.5e-6)
    assert cell["cost_no_cache"] == pytest.approx(550e-6)
    assert cell["cost_billed_per_success"] == pytest.approx(585e-6)
    assert cell["cost_no_cache_per_success"] == pytest.approx(1100e-6)
    # Sonnet: 4500 * 2 + 200 * 10 = 11000
    assert an.cost_no_cache(record(model=SONNET)) == pytest.approx(0.011)
    assert an.check_costs(runs) == 0
    assert an.check_costs(runs + [record("c", cost_usd=0.5)]) == 1


def test_no_success_has_no_cost_per_success():
    cell = an.describe([record(success=False)], ["one_line"])[0]
    assert cell["cost_billed_per_success"] is None
    assert an.show("cost_billed_per_success", None) == "n/a"


def test_difference_is_known_and_paired():
    # the template decides the level, detailed is better by one task of two everywhere
    runs = grid(success=lambda t, s, n: n == 1 or (s == "detailed"))
    rows = an.compare(runs, an.COMPARISONS, ["success_rate"])
    gain = row(rows, comparison="detailed - one_line")["success_rate"]
    assert gain["difference"] == 0.5
    assert gain["ci95"] == [0.5, 0.5]

    # large differences between templates, none between styles
    runs = grid(success=lambda t, s, n: t % 2 == 0)
    cell = row(an.describe(runs, an.STYLES), style="one_line")
    assert cell["success_ci95"][1] - cell["success_ci95"][0] > 0.4
    for r in an.compare(runs, an.COMPARISONS, an.DIFFERENCE_METRICS):
        assert all(r[m]["difference"] == 0 and r[m]["ci95"] == [0, 0] for m in an.DIFFERENCE_METRICS)


def test_bootstrap_draws_whole_templates():
    weights = an.bootstrap_weights(5, draws=500)
    assert (weights.sum(axis=1) == 5).all()
    assert (weights == an.bootstrap_weights(5, draws=500)).all()
    # two templates, one all right and one all wrong: a draw can only give 0, 0.5 or 1, however many runs there are
    runs = [record(t, n, repeat=rep, success=t == "a") for t in "ab" for n in (1, 2, 3) for rep in range(5)]
    sums = an.template_sums(runs, "success_rate", ["a", "b"])
    assert sums.tolist() == [[15, 0], [15, 15]]
    w = an.bootstrap_weights(2, draws=500)
    assert set(((w @ sums[0]) / (w @ sums[1])).tolist()) == {0, 0.5, 1}


def test_interval_coverage():
    # 20 templates with their own true effect around 0.1; the interval should contain 0.1 in roughly 95% of the samples
    rng = np.random.default_rng(1)
    weights = an.bootstrap_weights(20, draws=1000)
    ones = np.full(20, 12.0)
    hits = 0
    for _ in range(400):
        level = rng.normal(0.5, 0.3, 20)
        a = np.array([12 * level, ones])
        b = np.array([12 * (level + rng.normal(0.1, 0.2, 20)), ones])
        low, high = an.difference(b, a, weights)["ci95"]
        hits += low <= 0.1 <= high
    assert 0.88 <= hits / 400 <= 0.98


def test_sign_flip_by_hand():
    assert an.sign_flip_p([1, 1, 1]) == 0.25  # only +++ and --- of 8 are as extreme
    assert an.sign_flip_p([3, 1]) == 0.5
    assert an.sign_flip_p([2, -1]) == 1.0  # sums 1, 3, -3, -1, all at least 1
    assert an.sign_flip_p([0, 0, 1, 1, 1]) == 0.25  # zeros do not matter
    assert an.sign_flip_p([0, 0]) == 1.0
    assert an.sign_flip_p([1] * 20) == 2 / 2**20
    assert an.sign_flip_p([1, -1] * 15) == 1.0  # Monte Carlo


def test_holm():
    assert an.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert an.holm([0.6, 0.9]) == [1.0, 1.0]


def test_holm_covers_all_models_and_comparisons():
    runs = grid(models=(HAIKU, SONNET), success=lambda t, s, n: s != "name_only")
    rows = an.analyze(runs)["differences"]
    assert len(rows) == 8
    # 6 templates, all improved: p = 2/64; four such tests are the smallest of the eight
    first = row(rows, model=HAIKU, comparison="one_line - name_only")["success_rate"]
    assert first["p"] == 2 / 64 and first["p_holm"] == pytest.approx(8 * 2 / 64)


def test_incomplete_combinations_are_dropped():
    runs = grid()
    # t0-1 repeat 0 loses one style, t1-1 repeat 0 loses all
    runs = [r for r in runs if not (r["task"] == "t0-1" and r["repeat"] == 0 and r["style"] == "examples")]
    runs = [r for r in runs if not (r["task"] == "t1-1" and r["repeat"] == 0)]
    result = an.analyze(runs)
    assert result["completeness"] == {
        "combinations_kept": 22, "combinations_dropped": 1, "runs_dropped": 3, "combinations_without_any_run": 1}
    assert {c["runs"] for c in result["cells"]} == {22}
    assert "1 incomplete combinations (3 runs) were dropped" in an.summary(result)


def test_duplicates_are_rejected():
    runs = grid()
    with pytest.raises(ValueError, match="duplicate"):
        an.analyze(runs + [runs[0]])
    new = grid(styles=["rewritten"])
    with pytest.raises(ValueError, match="duplicate"):
        an.analyze(runs + new, new)


def test_rewritten_uses_held_out_only():
    # rewritten looks perfect on dev and always fails on held-out; its run for t1-1 repeat 0 is missing
    new = grid(styles=["rewritten"], success=lambda t, s, n: t % 2 == 0)
    new = [r for r in new if not (r["task"] == "t1-1" and r["repeat"] == 0)]
    for args in [(grid() + new,), (grid(), new)]:
        result = an.analyze(*args)["rewritten"]
        assert result["templates"] == 3 and result["dev_runs_left_out"] == 12
        assert result["completeness"]["combinations_kept"] == 11 and result["completeness"]["combinations_dropped"] == 1
        assert row(result["cells"], style="rewritten")["success_rate"] == 0
        assert {c["runs"] for c in result["cells"]} == {11}
        assert [r["success_rate"]["difference"] for r in result["differences"]] == [-1, -1]
    # the main analysis is not changed by rewritten runs
    assert an.analyze(grid(), new)["cells"] == an.analyze(grid())["cells"]


def test_subgroups():
    result = an.analyze(grid(success=lambda t, s, n: t % 3 != 0 or s in ("detailed", "examples")))
    needs = row(result["subgroups"]["tasks that need a fact"]["differences"], comparison="detailed - one_line")
    without = row(result["subgroups"]["tasks that need no fact"]["differences"], comparison="detailed - one_line")
    assert (needs["templates"], needs["success_rate"]["difference"]) == (2, 1)
    assert (without["templates"], without["success_rate"]["difference"]) == (4, 0)
    assert {c["runs"] for c in result["subgroups"]["write tasks"]["cells"]} == {8}
    assert row(result["per_template"], template="t0")["success_rate"] == {"name_only": 0, "one_line": 0, "detailed": 1, "examples": 1}


def test_end_to_end(tmp_path, capsys):
    main_folder, new_folder = tmp_path / "full", tmp_path / "rewritten"
    for folder, runs in [(main_folder, grid(models=(HAIKU, SONNET), success=lambda t, s, n: (t + n + len(s)) % 3 > 0)),
                         (new_folder, grid(styles=["rewritten"]))]:
        folder.mkdir()
        (folder / "runs.jsonl").write_text("\n".join(json.dumps(r) for r in runs) + "\n", encoding="utf-8")
    an.main([str(main_folder), "--rewritten", str(new_folder)])
    metrics = json.loads((main_folder / "metrics.json").read_text(encoding="utf-8"))
    assert len(metrics["cells"]) == 8 and metrics["rewritten"]["templates"] == 3
    names = {"success_rate.png", "success_by_facts.png", "cost.png", "differences.png", "rewritten.png"}
    assert {p.name for p in (main_folder / "figures").iterdir()} == names
    text = (main_folder / "summary.md").read_text(encoding="utf-8")
    assert all(f"figures/{name}" in text for name in names)
    assert "too narrow" in text and "nan" not in text
    assert "0 incomplete combinations" in capsys.readouterr().out


def test_one_style_only(tmp_path):
    (tmp_path / "runs.jsonl").write_text(json.dumps(record()) + "\n", encoding="utf-8")
    an.main([str(tmp_path)])
    assert "Styles without any run: name_only, detailed, examples" in (tmp_path / "summary.md").read_text(encoding="utf-8")
