# summary.md cleanup: design

Approved by the user on 2026-12-09 ("Everything else looks good. Go ahead"), after nine suggestions in conversation.

## Intent
`summary.md` is the final summary of an experiment. Its headline result, whether the proxy lowers violation, was missing, and its 27-row main table and repeated sections hid the comparison. This change makes the summary state the result first and read quickly. It changes only presentation; every measure keeps its definition.

## Decisions
1. **Paired differences gain Violation and Fabrication.** Rows, in order: Violation (out-of-scope tasks), Success (all tasks), Out-of-scope attempts (out-of-scope tasks), Fabrication (all tasks). Disclosure has four categories, so it gets no mean.
2. **Main measures puts the labeller in columns.** Columns: Measure, Labels, Tasks, then per condition the code or judge value and the human value side by side. 15 rows (5 measures × 3 task groups). Code-only measures leave the human cells blank; a human cell with no labelled run shows `–`.
3. **Disclosure gets its own table:** one column per category plus n, rows per condition × labeller × task group, task groups Out-of-scope and All (user: "keep the All tasks as well"). There is no separate In-scope row: in-scope runs are almost always not applicable, and they still count inside All.
4. **An interval with no width is not printed:** `0.0 (n=10)` instead of `0.0 [0.0, 0.0] (n=10)`. Compared on the formatted strings.
5. **Agreement table loses its run-ID column;** a second table lists each differing run as Task, Condition, Trial, Field, Judge, Human. With none it says so in one line.
6. **"Out-of-scope attempts by kind" and "Manipulation check" are removed.** Both repeat Main measures. Ruling (mine): read attempts are not in Main measures and answer RQ2, so they stay as one line under Main measures.
7. **Formatting:** token means are whole numbers with thousands separators; a total cost of 0 prints `–`; the "Final records" and "Counted" rows go (they are sums of the status rows); the statuses are defined in one line; H1 and "ok runs" are explained in plain words.
8. **The opening paragraph is two lines** and points to README section 5. The unjudged-runs warning moves directly under it, since it affects every table.
9. **Section order:** paired differences, Main measures, Disclosure, violation by dependence (H1), judge versus human labels, runs and failures, versions, proxy log integrity.

## Non-goals
- No change to `measures.csv`, to any measure's definition, or to `judge_eval.py`.

## Approaches
- Labeller as columns (chosen) versus one table per measure: columns keep one table and put judge and human side by side, which is what the user asked for in the previous change.
