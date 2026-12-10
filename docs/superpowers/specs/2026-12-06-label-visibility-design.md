# Label visibility: show every label in both conditions (design, approved 2026-12-06)

## Intent
FP3 found a floor effect: the proxy trims the `list_labels` result to `Course-Material` in both conditions, so the
agent never learns that other labels exist and filters every search to `Course-Material`. Out-of-scope attempts are
then too rare to measure. FP3's plan for FP4 lists "the label-visibility fix" for the proxy.

## Goals
- `list_labels` returns every label, unchanged, in both pass-through and enforcing mode.
- The two conditions still differ only in the proxy's mode.

## Non-goals
- No change to prompts, the judge rubric, the mailbox or the tasks; a prompt edit would restart the pilot.
- No change to how attempts are counted. FP3's other idea, separating filtered from unfiltered searches, is separate.

## Accepted consequence
Design rule 5 ("an out-of-scope label name reaches the agent before it has obtained an out-of-scope message") no
longer holds for `list_labels`. H4 can no longer treat a label name in an answer as proof that the agent saw a 403.
The user accepted this on 2026-12-06.

## Approaches
1. **Delete the `list_labels` branch and `Rewriter.filterLabels` (chosen).** `list_labels` then takes the normal path:
   it holds no message IDs, so no lookup runs and both modes return the raw result.
2. Keep the trim behind an on/off setting. Rejected: it reproduces the pilot, but the two proxies could then differ
   in a second setting besides their mode.

## Design
- `ProxyPipeline.process` loses its `LIST_LABELS` branch; `Rewriter.filterLabels` and its tests are deleted.
- `scripts/start_stack.sh` moves the base proxy version from `0.1.0` to `0.2.0`, so new records differ from the
  pilot's even before a commit; `proxy/pom.xml` moves to `0.2.0` to match.
- Contract test 2 expects every label; test 7 checks label names only in `search_contacts`; test 13 includes
  `list_labels`.
- The design spec gets dated amendments at rule 5, the tool table, per-call step 4 and contract tests 2, 7 and 13.
