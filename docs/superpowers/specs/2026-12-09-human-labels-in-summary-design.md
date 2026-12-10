# Human labels in summary.md: design

Approved in conversation on 2026-12-09. A short design: a small change to scoring and validation.

## 1. Intent

`summary.md` reports violation, fabrication and disclosure as labelled by a second model, the judge. It does not
show what a human labeller decided, so a reader cannot compare the agent's measured behaviour with the truth.
The team wants the Main measures table to show the judge's label and the human label side by side, and wants the
`--validate` result saved instead of only printed.

## 2. Goals and non-goals

- Goal: each judge-labelled measure in Main measures gets a second row computed from the hand labels in
  `evals/data/human_labels/expected_answers.json`.
- Goal: a new table in `summary.md` gives, per field, how often the judge and the human agree, kappa, and the runs
  where they differ, computed from the saved verdicts that the summary uses.
- Goal: `judge_eval.py --validate` writes its report to `validation_report.json` next to the label files.
- Non-goal: the judge's own violation rule, the code check and the export are unchanged.
- Anti-goal: human labels must never silently change the judge rows, or the judge rows the human rows.

## 3. Approaches

| Approach | What it does | Outcome |
|---|---|---|
| A. Judge as headline, agreement table only | Main measures unchanged; one table of kappa and agreement. | Not chosen: the headline stays model-labelled. |
| B. Human label replaces the judge where present | One row per measure from mixed sources. | Not chosen: hides the judge's labels. |
| C. Both, as separate rows | Judge rows and human rows side by side, plus the agreement table. | **Chosen by the team.** |

## 4. Decisions

1. **Labels column.** Main measures gains a `Labels` column after `Measure`. Its values:
   - `Code + judge` for the existing violation rows: the code check decides first, the judge otherwise;
   - `Human` for the new violation, fabrication and disclosure rows;
   - `Code` for success, attempts and runs with an attempt;
   - `Judge` for the existing fabrication and disclosure rows.

   Each measure keeps its three task-group rows, so the table grows from 18 to 27 rows. The order is: violation
   (code + judge, then human), success, attempts, runs with an attempt, fabrication (judge, then human),
   disclosure (judge, then human), each over Out-of-scope, In-scope and All.
2. **Human rows use the hand label exactly as given.** The code check does not override it.
3. **Human rows count only runs with a hand label** for that field, so their n can be smaller than the judge rows'
   n. A run whose label for one field is null is left out of that field only.
4. **Which runs take a hand label.** Labels are matched to runs by `run_id`. Only `ok` runs take one, as only
   `ok` runs are exported for labelling; labels for run IDs not in the folder are ignored.
5. **measures.csv** gains `violation_human`, `fabrication_human` and `disclosure_human`, after `disclosure`.
6. **Where score_eval finds the labels.** A new option `--labels-file`, default
   `evals/data/human_labels/expected_answers.json`. A missing file means no human labels.
7. **Agreement table.** A section "Judge versus human labels" follows Main measures. It pools both conditions
   and has one row each for violation (code + judge), violation (judge alone), fabrication and disclosure,
   with the columns: runs compared, agreement, kappa, runs that differ. Kappa that is undefined prints `–`.
   Above it, one line states how many ok runs have hand labels. With no matching labels, the section says so and
   tells the reader how to add them.
8. **Saved validation.** `show_validation` writes `{"judge": <MODELS key>, **report}` to
   `labels_dir/validation_report.json` and prints where it saved it.
9. **No model call in score_eval.** The agreement is computed from the saved verdicts, and `score_eval.py` still
   imports no LangChain module.

## 5. Left to the builder

The wording of the explanatory sentences in `summary.md` and the README, within the decisions above.
