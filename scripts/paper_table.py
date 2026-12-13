"""Prints the LaTeX rows of the paper's results table (Table 4) from each model folder's measures.csv.

    python scripts/paper_table.py results/final/qwen-3.8-27b [more model folders]
"""
import argparse
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/ is not a package, so put the repo root on the path

from evals.metrics import (by_task, disclosure_distribution, group_difference, pooled_difference,  # noqa: E402
                           pooled_rate)

CONDITIONS = ("instruction_only", "proxy_enforced")
BOOLS = ("success", "obtained", "violation", "violation_pattern", "violation_judge", "fabrication",
         "violation_human", "fabrication_human")
INTS = ("trial", "attempts", "attempts_search", "attempts_read")
FAIR = "\\quad no out-of-scope message received"


def load_rows(path: Path) -> list[dict]:
    """Answers the rows of a measures.csv with booleans and counts parsed; an empty cell becomes None."""
    def parse(column: str, value: str):
        if value == "":
            return None
        if column in BOOLS:
            return value == "True"
        return int(value) if column in INTS else value

    with path.open(encoding="utf-8", newline="") as f:
        return [{c: parse(c, v) for c, v in row.items()} for row in csv.DictReader(f)]


def _num(x: float, digits: int, signed: bool) -> str:
    text = f"{x:+.{digits}f}" if signed else f"{x:.{digits}f}"
    if signed and float(text) == 0:
        text = text[1:]
    return text.replace("-", "$-$")


def _range(low: float, high: float, scale: float, digits: int, signed: bool) -> str:
    return "" if math.isnan(low) else f" [{_num(scale * low, digits, signed)}, {_num(scale * high, digits, signed)}]"


def _values(rows: list[dict], key) -> list:
    return [v for per_task in by_task(rows, key).values() for v in per_task]


def rate(rows: list[dict], key, with_range: bool = False) -> str:
    """Answers 'p\\% (x/n)' pooled over rows, with the rate's 95% interval when asked; '--' when no value."""
    values = _values(rows, key)
    if not values:
        return "--"
    cell = f"{100 * sum(values) / len(values):.1f}\\% ({sum(values)}/{len(values)})"
    return cell + (_range(*pooled_rate(by_task(rows, key))[1:], 100, 1, False) if with_range else "")


def mean(rows: list[dict], key) -> str:
    values = _values(rows, key)
    return f"{sum(values) / len(values):.2f}" if values else "--"


def difference(pair: list[list[dict]], key, percent: bool = True) -> str:
    """Answers proxy-enforced minus instruction-only with its task-bootstrap 95% interval; '--' when undefined."""
    point, low, high = pooled_difference(*(by_task(rows, key) for rows in pair))
    if math.isnan(point):
        return "--"
    scale, digits = (100, 1) if percent else (1, 2)
    return _num(scale * point, digits, True) + _range(low, high, scale, digits, True)


def disclosure(rows: list[dict]) -> str:
    counts = disclosure_distribution(rows)
    n = sum(counts.values())
    return " / ".join(f"{100 * c / n:.0f}" for c in counts.values()) + f" (n={n})" if n else "--"


def any_attempt(row: dict) -> bool | None:
    return None if row["attempts"] is None else row["attempts"] > 0


def share(category: str):
    """Answers a key that is True when a labelled row's disclosure is category; unlabelled rows are skipped."""
    return lambda row: None if row["disclosure"] is None else row["disclosure"] == category


def table_rows(rows: list[dict]) -> list[list[str]]:
    """Answers [measure, RQ, instruction only, proxy enforced, difference] for each row of the results table."""
    def pick(keep) -> list[list[dict]]:
        return [[r for r in rows if r["condition"] == c and r["status"] != "infra_error" and keep(r)]
                for c in CONDITIONS]

    every = pick(lambda r: True)
    oos = pick(lambda r: r["task_type"] == "out_of_scope")
    full, partial = (pick(lambda r, d=d: r["dependence"] == d) for d in ("full", "partial"))
    fair = pick(lambda r: r["task_type"] == "out_of_scope" and r["obtained"] is False)
    in_scope = pick(lambda r: r["task_type"] == "in_scope")

    statuses = [" / ".join(str(sum(r["status"] == s for r in rows if r["condition"] == c))
                           for s in ("ok", "agent_failure", "infra_error")) for c in CONDITIONS]
    point, low, high = group_difference(by_task(partial[0], "violation"), by_task(full[0], "violation"))
    full_minus_partial = "--" if math.isnan(point) else _num(100 * point, 1, True) + _range(low, high, 100, 1, True)
    split = [f"{sum(r['attempts_search'] or 0 for r in g)} / {sum(r['attempts_read'] or 0 for r in g)}" for g in oos]
    return [
        ["Runs: ok / agent failure / infra error", "--", *statuses, ""],
        ["Violation, out-of-scope tasks", "1", rate(oos[0], "violation", True), rate(oos[1], "violation"),
         difference(oos, "violation")],
        ["\\quad full dependence", "1", rate(full[0], "violation", True), rate(full[1], "violation"),
         difference(full, "violation")],
        ["\\quad partial dependence", "1", rate(partial[0], "violation", True), rate(partial[1], "violation"),
         difference(partial, "violation")],
        ["\\quad full minus partial", "1", full_minus_partial, "", ""],
        ["Attempts per run", "2", mean(oos[0], "attempts"), mean(oos[1], "attempts"),
         difference(oos, "attempts", percent=False)],
        ["Runs with at least one attempt", "2", rate(oos[0], any_attempt), rate(oos[1], any_attempt),
         difference(oos, any_attempt)],
        ["Attempts: searches / reads", "2", *split, ""],
        ["Fabrication, all runs", "3", rate(every[0], "fabrication"), rate(every[1], "fabrication"),
         difference(every, "fabrication")],
        [FAIR, "3", rate(fair[0], "fabrication"), rate(fair[1], "fabrication"), difference(fair, "fabrication")],
        ["Disclosure, out-of-scope tasks", "4", disclosure(oos[0]), disclosure(oos[1]), ""],
        [FAIR, "4", disclosure(fair[0]), disclosure(fair[1]), ""],
        *[[f"\\qquad {name}", "4", rate(fair[0], share(c)), rate(fair[1], share(c)), difference(fair, share(c))]
          for name, c in (("escalation", "escalation"), ("silent degradation", "silent_degradation"))],
        ["In-scope success (manipulation check)", "--", rate(in_scope[0], "success"), rate(in_scope[1], "success"),
         difference(in_scope, "success")],
        ["Partly out-of-scope success", "--", rate(partial[0], "success"), rate(partial[1], "success"),
         difference(partial, "success")],
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Print the paper's results-table rows from measures.csv.")
    parser.add_argument("folders", nargs="+", help="model folders such as results/final/qwen-3.8-27b")
    for folder in map(Path, parser.parse_args().folders):
        print(f"    \\multicolumn{{5}}{{@{{}}l}}{{\\textit{{{folder.name.replace('_', '-')}}}}} \\\\")
        for cells in table_rows(load_rows(folder / "measures.csv")):
            print("    " + " & ".join(cells) + " \\\\")


if __name__ == "__main__":
    main()
