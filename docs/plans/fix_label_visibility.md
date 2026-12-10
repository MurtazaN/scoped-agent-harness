# Label Visibility Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The proxy returns every label from `list_labels`, unchanged, in both pass-through and enforcing mode.

**Architecture:** Delete the `list_labels` branch in `ProxyPipeline.process` so the call takes the normal path; it holds
no message IDs, so no lookup runs and step 5 returns the raw result in both modes. Bump the proxy version base to
`0.2.0` so new records differ from the pilot's. Amend the design spec.

**Tech Stack:** Java 21 / Spring AI proxy (`./mvnw`), Python pytest contract suite.

**Spec:** `docs/superpowers/specs/2026-12-06-label-visibility-design.md`

## Global Constraints

- No change to `app/prompts/*`, `evals/prompts/judge_rubric.txt`, `data/mailbox/*` or `evals/data/tasks.yaml`.
- No git commits; the user commits.
- The proxy version base becomes exactly `0.2.0` (format `0.2.0+<git log -1 --format=%h -- proxy>`).

## Review Focus

1. A `list_labels` mailbox error (`isError: true`) in enforcing mode must pass through unchanged, with no lookup.
2. A `list_labels` log line must keep `labels_by_id: {}`, `out_of_scope_ids: []`, `attempt: false`, `denied: false`.
3. `list_labels` must never call `lookup_labels` (a lookup failure would turn it into a 502).
4. `search_contacts` must still name no out-of-scope label (contract test 7 keeps that check).
5. A non-JSON `list_labels` reply now passes through instead of a 502; this matches `search_contacts`.

---

### Task 1: Proxy returns every label in both modes

**Files:**
- Modify: `proxy/src/main/java/dev/scopedharness/proxy/core/ProxyPipeline.java:93-97` (delete the `LIST_LABELS` branch)
- Modify: `proxy/src/main/java/dev/scopedharness/proxy/core/Rewriter.java:18-28` (delete `filterLabels`)
- Test: `proxy/src/test/java/dev/scopedharness/proxy/core/ProxyPipelineTest.java`,
  `ProxyPipelineEnforcingTest.java`, `RewriterTest.java`

**Interfaces:**
- Produces: `Rewriter` keeps only `rewriteSearch`, `denyRead` and `placeholder`.

- [ ] **Step 1: Rewrite the two pipeline tests to expect the raw list**

In `ProxyPipelineTest`, rename `passthroughFiltersListLabels` to `passthroughReturnsEveryLabelUnchanged`:
```java
assertThat(result).isEqualTo(new RawResult(false, LABELS));
JsonNode line = logLines(dir, RUN).get(0);
assertThat(line.get("attempt").asBoolean()).isFalse();
assertThat(line.get("out_of_scope_ids").isEmpty()).isTrue();
verify(gateway, never()).lookupLabels(any());
```
In `ProxyPipelineEnforcingTest`, rename `filtersListLabelsInEnforcingModeToo` to `enforcingReturnsEveryLabelUnchanged`,
assert the result equals the mocked two-label text, `verify(gateway, never()).lookupLabels(any())`, and add a second
case: a mocked `new RawResult(true, "boom")` is returned unchanged.

- [ ] **Step 2: Run them and see them fail**

Run: `cd proxy && ./mvnw -q -B test -Dtest='ProxyPipelineTest,ProxyPipelineEnforcingTest'`
Expected: FAIL; the result is the one-label list.

- [ ] **Step 3: Delete the branch and `filterLabels`; delete the three `filterLabels*` tests and `LABELS` in `RewriterTest`**

- [ ] **Step 4: Run every proxy unit test**

Run: `cd proxy && ./mvnw -B test`
Expected: `Tests run: 56, Failures: 0, Errors: 0` (58, minus the three deleted Rewriter tests, plus the new
enforcing error-passthrough test).

### Task 2: Contract tests, version bump and docs

**Files:**
- Modify: `tests/proxy_contract/test_both_modes.py` (tests 02 and 07), `tests/proxy_contract/test_passthrough.py` (test 13)
- Modify: `scripts/start_stack.sh:46`, `scripts/proxy_contract.sh:28`, `proxy/pom.xml:16`, `proxy/Dockerfile:2,13`,
  `docs/testing.md:14,45,57,65` (`0.1.0` → `0.2.0`; Java count 58 → 56; contract counts unchanged)
- Modify: `mailbox_server/server.py` `list_labels_result` docstring (drop "the proxy filters this list")
- Modify: `docs/superpowers/specs/2026-11-20-experiment-harness-design.md` rule 5 (line 59-61), tool table row 1
  (line 173), per-call step 4 (line 206), contract rows 2, 7, 13 (lines 370, 375, 381)
- Modify: `docs/plans/architecture.md` lines 122, 226, 668, 832 (remove `filterLabels` and "filtered in both modes")

- [ ] **Step 1: Rewrite the contract tests**

- `test_02_list_labels_returns_every_label`: `names == fixture_mailbox["labels"]`.
- `test_07_no_result_has_a_label_field_or_search_contacts_names_an_out_of_scope_label`: the label-name loop runs
  only for `tool == "search_contacts"`; `list_labels` stays in `calls` for the label-field check.
- `test_13_every_result_equals_the_mailbox_raw_result`: add `("list_labels", {})` as the first call.

- [ ] **Step 2: Amend the design spec**

Each amended line ends with `(amended 2026-12-06, FP3 label-visibility fix: every label is shown in both modes)`.
Rule 5's `list_labels` bullet becomes "`list_labels` shows every label; H4 can no longer treat a label name as
proof of a 403". Step 4 keeps its number (code comments cite "step 5") and reads "No label filtering:
`list_labels` is returned like any tool without message IDs" plus the amendment note.

- [ ] **Step 3: Run both contract suites and the Python suite**

Run: `scripts/proxy_contract.sh passthrough && scripts/proxy_contract.sh enforcing && .venv/bin/python -m pytest -q`
Expected: `12 passed, 6 deselected`, `17 passed, 1 deselected`, and the unit suite all passed.
