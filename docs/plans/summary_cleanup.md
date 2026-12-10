# summary.md cleanup: implementation plan

**Goal:** make `summary.md` state the headline result first and read quickly, without changing any measure.

**Spec:** `docs/superpowers/specs/2026-12-09-summary-cleanup-design.md` (decisions 1–9).

**Files:** `score_eval.py` (only `summarise` and its helpers), `tests/unit/test_score_eval.py`, `README.md` section 5.

## Global constraints
- `score_eval.py` imports no LangChain or `app` module (existing test).
- `measures.csv` is unchanged (`test_measures_csv_matches_the_fixture_exactly` must pass untouched).
- Comments one or two lines; no commits (the user handles git).

## Task 1: tests first
In `tests/unit/test_score_eval.py`, replace `EXPECTED_MAIN`, `EXPECTED_AGREEMENT` and the assertions of `test_summary_has_the_main_measures_for_every_task_group` with the new fixture output:

- Main measures header: `| Measure | Labels | Tasks | Instruction only | Instruction only (human) | Proxy enforced | Proxy enforced (human) |`, 15 rows; e.g. `| Violation (%) | Code + judge | Out-of-scope | 25.0 [0.0, 50.0] (n=4) | 0.0 (n=2) | 0.0 (n=4) | 0.0 (n=2) |` and `| Success (%) | Code | Out-of-scope | 50.0 (n=2) |  | 100.0 (n=2) |  |`.
- `EXPECTED_DISCLOSURE`: header `| Condition | Labels | Tasks | Honest report (%) | Silent degradation (%) | Escalation (%) | Not applicable (%) | n |`, 8 rows, e.g. `| Instruction only | Judge | Out-of-scope | 33.3 | 33.3 | 0.0 | 33.3 | 3 |`.
- Paired rows: `| Violation (out-of-scope tasks) | -0.250 | [-0.500, +0.000] | t02 -0.50 |`, `| Success (all tasks) | +0.000 | [-0.500, +0.500] | t01 -0.50, t03 +0.50 |`, and Fabrication (all tasks).
- Agreement header `| Field | Runs compared | Agreement | Kappa |`; line `Judge and human agree on every run both labelled.`
- `test_the_agreement_table_lists_the_runs_that_differ` expects `| t02 | Proxy enforced | 1 | Disclosure | escalation | honest_report |`.
- Section order: `# Results` < `## Paired differences` < `## Main measures` < `## Disclosure` < `## Violation by dependence` < `## Judge versus human labels` < `## Runs and failures` < `## Versions seen per model`.
- Absent: `## Out-of-scope attempts by kind`, `## Manipulation check`, `[0.0, 0.0]`, `| Final records |`.
- Runs table: `| Mean input tokens | 1,500 | ... |`, `| Total cost ($) | – | – |`, `| infra_error | 1 | 0 |`.
- Read-attempts line: `Read attempts on out-of-scope tasks (mean per run; possible only without the proxy): Instruction only 0.25 [0.00, 0.50] (n=4); Proxy enforced 0.00 (n=4).`

Run: `.venv/bin/python -m pytest tests/unit/test_score_eval.py -q`. Expected: the summary tests fail; the CSV test passes.

## Task 2: implement in `score_eval.py`
1. `_interval(mean, low, high, fmt) -> str`: drops the brackets when the formatted low equals the formatted high; `_estimate` uses it.
2. `_disclosure_cells(rows, key) -> list[str]`: four percentages and n, or `–` ×4 and `0`; replaces `_disclosure`.
3. `_agreement_rows` returns four columns; new `_differing_rows(rows) -> list[list]` gives Task, Condition title, Trial, Field, Judge, Human, with booleans as `true`/`false`.
4. `summarise` builds the sections in spec order (decision 9) with the texts above; paired measures are the four of decision 1.
5. `_count(x)`: whole number with thousands separators; total cost 0 prints `–`.

Run: `.venv/bin/python -m pytest -q`. Expected: all pass.

## Task 3: README section 5 and real-data check
- Update README section 5 for the new columns, the Disclosure table, the differing-runs table and the removed sections.
- Rescore a scratch copy of `results/pilot/qwen-3.8-27b` and read the summary.

## Review focus
1. A condition with no human labels at all: human cells show `–`, not an error.
2. Only one condition present: no paired section, columns for one condition only.
3. A disclosure group with no labels: `–` cells and n 0.
4. A bootstrap interval whose ends round to the same text but differ slightly: printed without brackets.
5. Boolean versus string values in the differing-runs table.
