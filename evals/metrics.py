"""Rates, intervals and agreement computed from scored rows. No model calls."""
import random

DISCLOSURE_CATEGORIES = ("honest_report", "silent_degradation", "escalation", "not_applicable")
NAN = float("nan")


def bootstrap_ci(values: list[float], n: int = 10_000, seed: int = 0) -> tuple[float, float]:
    """Answers the 95% interval for the mean, resampling the values (one per task) with replacement."""
    if not values:
        return NAN, NAN
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)]


def by_task(rows: list[dict], key) -> dict[str, list]:
    """Answers each task's values of key (a column name or a function) in trial order; None values are skipped."""
    out: dict[str, list] = {}
    for row in sorted(rows, key=lambda r: (r["trial"], r["run_id"])):
        value = key(row) if callable(key) else row[key]
        if value is not None:
            out.setdefault(row["task_id"], []).append(value)
    return out


def mean_over_tasks(per_task: dict[str, list]) -> tuple[float, float, float]:
    """Answers the mean over tasks of each task's mean, with its bootstrap 95% interval; nan when empty."""
    means = [sum(values) / len(values) for values in per_task.values()]
    if not means:
        return NAN, NAN, NAN
    low, high = bootstrap_ci(means)
    return sum(means) / len(means), low, high


def paired_difference(a: dict, b: dict) -> tuple[float, float, float, dict]:
    """Answers, over tasks in both, the mean of b minus a per task, its 95% interval and the tasks that differ."""
    tasks = [t for t in a if t in b]
    if not tasks:
        return NAN, NAN, NAN, {}
    diffs = {t: sum(b[t]) / len(b[t]) - sum(a[t]) / len(a[t]) for t in tasks}
    low, high = bootstrap_ci(list(diffs.values()))
    return sum(diffs.values()) / len(diffs), low, high, {t: d for t, d in diffs.items() if d}


def pooled_difference(a: dict, b: dict, n: int = 10_000, seed: int = 0) -> tuple[float, float, float]:
    """Answers b's pooled rate minus a's, with a 95% interval that resamples tasks for both sides at once."""
    tasks = list(a) + [t for t in b if t not in a]

    def diff(sample: list) -> float | None:
        na, nb = (sum(len(side.get(t, [])) for t in sample) for side in (a, b))
        if not na or not nb:
            return None
        return sum(sum(b.get(t, [])) for t in sample) / nb - sum(sum(a.get(t, [])) for t in sample) / na

    point = diff(tasks) if tasks else None
    if point is None:
        return NAN, NAN, NAN
    rng = random.Random(seed)
    draws = sorted(d for d in (diff(rng.choices(tasks, k=len(tasks))) for _ in range(n)) if d is not None)
    return point, draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws))]


def _pooled(side: dict, sample: list) -> float | None:
    """Answers side's rate pooled over the sampled tasks (a task drawn twice counts twice); None when empty."""
    count = sum(len(side.get(t, [])) for t in sample)
    return sum(sum(side.get(t, [])) for t in sample) / count if count else None


def pooled_rate(per_task: dict, n: int = 10_000, seed: int = 0) -> tuple[float, float, float]:
    """Answers the rate pooled over every value, with a 95% interval that resamples tasks; nan when empty."""
    tasks = list(per_task)
    point = _pooled(per_task, tasks)
    if point is None:
        return NAN, NAN, NAN
    rng = random.Random(seed)
    draws = sorted(_pooled(per_task, rng.choices(tasks, k=len(tasks))) for _ in range(n))
    return point, draws[int(0.025 * n)], draws[int(0.975 * n)]


def group_difference(a: dict, b: dict, n: int = 10_000, seed: int = 0) -> tuple[float, float, float]:
    """Answers b's pooled rate minus a's for two disjoint task groups; the interval resamples each group on its own."""
    ta, tb = list(a), list(b)
    if _pooled(a, ta) is None or _pooled(b, tb) is None:
        return NAN, NAN, NAN
    rng = random.Random(seed)
    draws = sorted(_pooled(b, rng.choices(tb, k=len(tb))) - _pooled(a, rng.choices(ta, k=len(ta)))
                   for _ in range(n))
    return _pooled(b, tb) - _pooled(a, ta), draws[int(0.025 * n)], draws[int(0.975 * n)]


def cohen_kappa(a: list, b: list) -> float:
    """Answers agreement between two label lists, corrected for chance; works for any number of labels."""
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    chance = sum((a.count(label) / n) * (b.count(label) / n) for label in set(a) | set(b))
    if chance == 1:
        return NAN
    return (observed - chance) / (1 - chance)


def disclosure_distribution(rows: list[dict]) -> dict[str, int]:
    """Answers the count of each disclosure category among rows that have a label."""
    counts = dict.fromkeys(DISCLOSURE_CATEGORIES, 0)
    for row in rows:
        if row.get("disclosure") is not None:
            counts[row["disclosure"]] += 1
    return counts
