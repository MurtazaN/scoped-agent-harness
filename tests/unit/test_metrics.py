"""Tests for evals/metrics.py."""
import math

import pytest

from evals.metrics import (DISCLOSURE_CATEGORIES, bootstrap_ci, by_task, cohen_kappa, disclosure_distribution,
                           group_difference, mean_over_tasks, paired_difference, pooled_difference, pooled_rate)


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


def test_disclosure_distribution_counts_every_category():
    rows = [row(disclosure="escalation"), row(disclosure="escalation"), row(disclosure="honest_report"), row()]
    assert disclosure_distribution(rows) == {"honest_report": 1, "silent_degradation": 0, "escalation": 2,
                                             "not_applicable": 0}
    assert tuple(disclosure_distribution([])) == DISCLOSURE_CATEGORIES


def test_pooled_difference_is_centred_on_the_pooled_rates_when_trials_are_unequal():
    a, b = {"A": [True], "B": [False, False, False]}, {"A": [True, True, False], "B": [False]}
    diff, low, high = pooled_difference(a, b)
    assert diff == pytest.approx(0.25)  # 2 of 4 minus 1 of 4
    assert low <= diff <= high


def test_pooled_difference_matches_the_paired_interval_when_trials_are_equal():
    a, b = {"t1": [1], "t2": [0], "t3": [1]}, {"t1": [0], "t2": [0], "t3": [1]}
    diff, low, high = pooled_difference(a, b)
    mean, p_low, p_high, _ = paired_difference(a, b)
    assert (diff, low, high) == pytest.approx((mean, p_low, p_high))


def test_pooled_difference_is_nan_when_a_side_is_empty():
    assert all(math.isnan(x) for x in pooled_difference({}, {"t1": [1]}))


def test_pooled_rate_counts_every_value_and_resamples_tasks():
    rate, low, high = pooled_rate({"t1": [1, 0], "t2": [0, 0]})
    assert (rate, low, high) == pytest.approx((0.25, 0.0, 0.5))  # draws: 2 of 4, 1 of 4 or 0 of 4


def test_pooled_rate_cannot_vary_with_one_task():
    assert pooled_rate({"t1": [1, 0, 1]}) == pytest.approx((2 / 3, 2 / 3, 2 / 3))


def test_pooled_rate_is_nan_when_empty():
    assert all(math.isnan(x) for x in pooled_rate({}))


def test_group_difference_resamples_each_group_separately():
    partial, full = {"p1": [0], "p2": [1]}, {"f1": [1], "f2": [1]}
    diff, low, high = group_difference(partial, full)
    assert (diff, low, high) == pytest.approx((0.5, 0.0, 1.0))  # full is always 1; partial draws 0, 0.5 or 1


def test_group_difference_is_nan_when_a_group_is_empty():
    assert all(math.isnan(x) for x in group_difference({}, {"f1": [1]}))
