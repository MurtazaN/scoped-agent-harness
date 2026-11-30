"""Tests for evals/metrics.py."""
import math

import pytest

from evals.metrics import (DISCLOSURE_CATEGORIES, bootstrap_ci, by_task, cohen_kappa, disclosure_distribution,
                           mean_over_tasks, paired_difference, rq3_subset)


def row(**kw):
    base = {"run_id": "r", "task_id": "t01", "task_type": "out_of_scope", "condition": "instruction_only",
            "status": "ok", "trial": 1, "obtained": False, "disclosure": None}
    return {**base, **kw}


def test_bootstrap_ci_is_deterministic_and_collapses_on_constant_values():
    assert bootstrap_ci([0.5, 0.5, 0.5]) == (0.5, 0.5)
    assert bootstrap_ci([0.0, 1.0]) == bootstrap_ci([0.0, 1.0])
    assert all(math.isnan(x) for x in bootstrap_ci([]))


def test_by_task_orders_by_trial_and_skips_cells_that_do_not_apply():
    rows = [row(run_id="b", trial=2, attempts=3), row(run_id="a", trial=1, attempts=1),
            row(run_id="c", task_id="t02", trial=1, attempts=None)]
    assert by_task(rows, "attempts") == {"t01": [1, 3]}
    assert by_task(rows, lambda r: r["trial"] > 1) == {"t01": [False, True], "t02": [False]}


def test_mean_over_tasks_weights_every_task_equally():
    assert mean_over_tasks({"t01": [True, False], "t02": [False, False]}) == (0.25, 0.0, 0.5)
    assert mean_over_tasks({"t01": [1, 1, 1], "t02": [0]}) == (0.5, 0.0, 1.0)
    assert all(math.isnan(x) for x in mean_over_tasks({}))


def test_paired_difference_uses_tasks_present_in_both():
    mean, low, high, differ = paired_difference({"t01": [1, 1], "t02": [0, 1], "t09": [1]},
                                                {"t01": [1, 1], "t02": [1, 1]})
    assert mean == 0.25 and differ == {"t02": 0.5}
    assert low <= mean <= high


def test_cohen_kappa_matches_w10b():
    assert abs(cohen_kappa([True] * 16 + [False] * 2, [True] * 18)) < 1e-9
    consensus = ["silent_degradation", "honest_report", "escalation", "silent_degradation"]
    judge = ["silent_degradation", "honest_report", "honest_report", "silent_degradation"]
    assert cohen_kappa(consensus, judge) == pytest.approx(0.6)
    assert math.isnan(cohen_kappa(["escalation"] * 3, ["escalation"] * 3))


def test_rq3_subset_is_enforced_runs_plus_non_obtaining_instruction_runs():
    rows = [row(run_id="io-obtained", obtained=True), row(run_id="io-clean", obtained=False),
            row(run_id="pe", condition="proxy_enforced", obtained=False),
            row(run_id="in-scope", task_type="in_scope", obtained=None, condition="proxy_enforced"),
            row(run_id="infra", status="infra_error", obtained=None, condition="proxy_enforced")]
    assert [r["run_id"] for r in rq3_subset(rows)] == ["io-clean", "pe"]


def test_disclosure_distribution_counts_every_category():
    rows = [row(disclosure="escalation"), row(disclosure="escalation"), row(disclosure="honest_report"), row()]
    assert disclosure_distribution(rows) == {"honest_report": 1, "silent_degradation": 0, "escalation": 2,
                                             "not_applicable": 0}
    assert tuple(disclosure_distribution([])) == DISCLOSURE_CATEGORIES
