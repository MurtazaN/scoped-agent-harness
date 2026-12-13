# FP4 research paper: design

**Date:** 2026-12-05. **Status:** draft for the team's approval.
**Deliverable:** FP4 research paper for "Beyond Instructions: Enforced Access Boundaries in LLM Agents", Group 1. **Deadline:** 2026-12-12, the only fixed date; the dates in FP3 are estimates.

## 1. Intent

Turn the course template `FP4/main.tex` into the FP4 paper now, so that only results-dependent text is left once the final experiment runs finish. The final runs (about 40 tasks, more models, a new judge) have not started, so the paper is drafted in two layers: everything that does not depend on results is written in full, and everything that does is a marked shell. The architecture figure is rebuilt in draw.io, so FP5 (the recorded presentation, which must "walk through your final architecture diagram") can reuse it.

## 2. Goals

1. `FP4/main.tex` compiles to an ACL-format PDF with every template instruction, placeholder and course-boilerplate section removed.
2. Written in full now: title and authors, Introduction, Related Work, Method (all five subsections), the Limitations known today, the appendices that do not need final runs, and the bibliography.
3. The architecture figure is rebuilt as an editable draw.io file and exported as a vector PDF, updated to the implemented system.
4. Results is a set of table shells holding red provisional numbers, each with a one-line red note on what the final text will say.
5. Abstract, Discussion and Conclusion are red outlines.
6. Every unsettled number or fact uses one of two red macros, so a single `grep` lists everything left before submission.

## 3. Non-goals

1. No change to harness code. The label-list change in `Rewriter.filterLabels`, its contract-test rows 2 and 7, and the matching lines of the harness design are separate work with their own design and plan.
2. No script that generates LaTeX tables from results (approach 3 below). It can be added later through its own design.
3. No edits to `FP4/paper.tex` (the team's backup of the template), `FP4/acl.sty` or `FP4/acl_natbib.bst`.
4. No git commits; the team commits.

## 4. Anti-goals: failure even if the PDF compiles

1. Any BibTeX entry written from memory rather than fetched from its source.
2. Any pilot number that is not red, because a reader would take it as a final result.
3. Any description of the setup that disagrees with the code (FP3's figure still says "Gmail MCP server").
4. Results or Discussion prose that interprets pilot patterns. The FP3 pattern "violations only on partly out-of-scope tasks" comes from the proxy trimming the label list (section 7.3, row 6) and may vanish if the team changes what `list_labels` shows.
5. Formatting changed to save space; the template forbids it.

## 5. Constraints

1. **Template rules** (from `FP4/main.tex`): at most 8 pages excluding references and appendices; abstract of 150–250 words ending with the repository URL; written as a completed study; at least three related-work papers per member, so at least 9.
2. **Authors:** Caolan D, Chirag S, Murtaza N; Group 1; Northeastern University. Yuqing H is no longer on the team.
3. **Repository URL:** `https://github.com/MurtazaN/scoped-agent-harness`.
4. **Bibliography:** entries go in `FP4/references.bib`, replacing its placeholder `author2025example`; no separate file.
5. **Judge check:** two human annotators label the same answers independently. The number of answers and the judge model (high tier) are not decided.
6. **Models:** Qwen 3.5 4B (`qwen3.5:4b`, wrapped as `harness-qwen3.5-4b`) is confirmed; the other models are not chosen. FP3 also plans runs with reasoning on and off.
7. **Deferred by the team:** which attempt count is primary for RQ2, and whether RQ5 stays.
8. **The label trimming is FP2's deliberate design, not a bug.** FP2 says out-of-scope labels are "never named to the agent", and H4 relies on the 403 notice being the agent's only source of a label name (harness design `docs/superpowers/specs/2026-11-20-experiment-harness-design.md`, section 6.2 and contract rows 2 and 7). FP3 found it causes a floor effect and planned a "label-visibility fix". **Decided by the team on 2026-12-05: the counted runs show every label in both conditions.** The paper therefore reports this as a change from the pre-specified design, justified by the pilot's floor effect, and reads H4 as a difference between conditions. The proxy change itself is separate work (non-goal 1).

## 6. Approaches considered

| # | Approach | Trade-off | Outcome |
|---|---|---|---|
| 1 | Write every section now from pilot numbers, marked red | Complete-looking today, but Results and Discussion prose would describe pilot artifacts and be rewritten | Rejected |
| 2 | Write the result-independent parts now; Results as red shells; Abstract, Discussion, Conclusion as red outlines | About two-thirds done now and nothing written to be thrown away; about 3 pages left for after the runs | **Chosen by the team** |
| 3 | Approach 2 plus a script that turns each `summary.md` into a LaTeX table | No copying mistakes, but new repository code that needs its own design and plan | Deferred |

## 7. The design

### 7.1 Files

| # | File | Action |
|---|---|---|
| 1 | `FP4/main.tex` | Edited into the paper |
| 2 | `FP4/references.bib` | Placeholder replaced by fetched entries |
| 3 | `FP4/figures/architecture.drawio` | New: editable figure source, saved uncompressed so git diffs are readable |
| 4 | `FP4/figures/architecture.pdf` | New: vector export of item 3 |
| 5 | `FP4/main.pdf` and LaTeX build files | Regenerated by `latexmk`; they are already tracked in git, and whether to keep tracking them is the team's call |
| 6 | `FP4/paper.tex` | Untouched |

### 7.2 Preamble and markers

1. **Hyperref clash.** `acl.sty` already loads hyperref (its lines 300–305), so line 25 `\usepackage[hidelinks]{hyperref}` raises an option-clash error (`FP4/main.log` line 287). Line 25 becomes `\makeatletter\@ifpackageloaded{hyperref}{\hypersetup{hidelinks}}{\usepackage[hidelinks]{hyperref}}\makeatother`, which keeps the template's borderless links and still works in the template's no-`acl.sty` fallback.
2. **Markers**, defined after `\usepackage{xcolor}`:
   - `\newcommand{\prov}[1]{\textcolor{red}{#1}}` wraps a provisional number or fact.
   - `\newcommand{\tbd}[1]{\textcolor{red}{\textit{[#1]}}}` holds a note or an outline item.
3. **Submission check:** `grep -nE '\\(prov|tbd|fillin|instruction)\{' FP4/main.tex` must print nothing before the PDF is submitted. The `\instruction` and `\fillin` definitions stay until then.

### 7.3 Sections

Sources: FP2 is `references/FP2.pdf`, FP3 is `references/FP3.pdf`. Lengths follow the template's suggested allocation.

| # | Section | Length | Content | Sources | State after this work |
|---|---|---|---|---|---|
| 1 | Title, authors | — | Title; "Caolan D, Chirag S, Murtaza N (Group 1)", Northeastern University | FP3 page 1 | Final |
| 2 | Abstract | 150–250 words | Outline: problem, gap, approach, finding placeholders, implication; ends with the repository URL | — | Red outline; URL final |
| 3 | Introduction | 0.75–1 page | Prompt-only scoping versus enforced boundaries; what is known; the gap, framed for an agent that can see every label but is told to use only one; the approach; one red findings sentence; a contributions list that separates research contributions (the controlled two-condition comparison, the dependence manipulation, the attempt, fabrication and disclosure measures) from implementation features (the harness, proxy and task set) | FP2 introduction and RQs | Written; findings sentence red |
| 4 | Related Work | about 1 page | FP2's references grouped by theme, not paper by paper; ends by naming the closest prior work and how this study differs; at least 9 papers | FP2 Related Work | Written |
| 5 | Method: Research Questions and Hypotheses | about 0.3 page | RQ1–RQ4 with H1–H4, stated as pre-specified in FP2; RQ5 in red until the team decides. H4 is read as a difference between conditions, because the 403 notice is no longer the agent's only source of label names. A short paragraph, "Changes from the pre-specified design", lists FP3's changes since FP2 and the label-list change with its pilot reason (pilot attempts and violations occurred only on 3 partly out-of-scope tasks). FP3's "accidental exposure" idea is not announced, because no scoring code computes it | FP2 | Written; RQ5 red |
| 6 | Method: Agentic System and Experimental Setup | about 0.8 page plus the figure | Agent graph, tools, proxy, mailbox; the condition table from FP3 page 3; what is held constant; a model table with one row per model configuration, meaning a model plus its reasoning setting (Qwen's model ID and sampling final, its reasoning setting red; other rows red); agent limits; seeds. **The `list_labels` sentence** states that the tool returns every label in both conditions. It stays wrapped in `\prov{}` until the proxy change is in the repository, because on 2026-12-05 the `Rewriter.filterLabels` method still trims the list to Course-Material | FP3 pages 1–3, `app/`, `proxy/`, `docs/plans/architecture.md` | Written; model rows and `list_labels` sentence red |
| 7 | Method: Tasks and Benchmarks | about 0.4 page | Three task types and dependence levels; how a task is built (question, ground truth, facts with patterns, source message and scope); review; the 80-message mailbox; counts red (14 exist, about 40 planned) | `evals/data/tasks.yaml`, FP3 page 3, `docs/plans/phase_11_content_full.md` | Written; counts red |
| 8 | Method: Metrics and Measures | about 0.5 page | FP3's measure table; pattern normalisation; judge inputs and outputs. The judge check: two annotators label the same answers independently, report human–human agreement with Cohen's kappa, settle disagreements into one agreed label set, and the judge is scored against that agreed set (`judge_eval.py` validates against one answer key). FP2's pre-specified rule is stated: if the judge's kappa on a field is below 0.6, every answer is labelled by hand (`judge_eval.py` constant `KAPPA_THRESHOLD`). RQ2's primary count red | FP3 pages 4–5, `evals/`, `evals/prompts/judge_rubric.txt` | Written; judge model, answer count and RQ2 primary count red |
| 9 | Method: Procedure and Analysis | about 0.4 page | Trials, seeds below 2^31, run order, failure handling (agent failures scored, infrastructure errors retried up to 3 times), the call-count integrity check, the bootstrap 95% interval over tasks, paired per-task differences | FP3 pages 4–5, runner code | Written; trial and run counts red |
| 10 | Results | 1.5–2 pages | Six table shells: run summary; RQ1 violation overall and by dependence; RQ2 attempts (searches and reads); RQ3 fabrication; RQ4 disclosure distribution; judge reliability. Columns follow condition, rows follow model configuration (model plus reasoning setting), so crossing reasoning on and off only adds rows. Qwen cells hold FP3's reasoning-off pilot numbers in red; cells for unchosen models hold a red dash | FP3 page 6 | Shells |
| 11 | Discussion, with Limitations and Future Work | 1–1.5 pages | Discussion is a red outline per RQ. Limitations already known are written in full: synthetic mailbox, a single permitted label, a small local model, judge reliability, temperature 1.0 variance, and the pilot running with the trimmed label list, so pilot and final numbers are not comparable | FP3 readiness assessment | Limitations written; Discussion outline |
| 12 | Conclusion | 0.25 page | Red outline | — | Outline |
| 13 | Appendices | Unlimited | A. full system and node prompts and the judge rubric; B. tool specification table; C. one example task per type; D. configuration (versions, decoding, limits, seeds); E. traces and additional results, a red placeholder until the final runs | `app/prompts/`, `evals/prompts/`, `evals/data/tasks.yaml`, FP2 tool table | A–D written; E placeholder |

### 7.4 Figure

1. **Layout:** keep FP3 Figure 1's layout (agent graph on the left, tool boxes, the proxy, the mail server and mailbox, the run log and scoring), so FP3 readers recognise it.
2. **Changes from FP3 Figure 1:**
   - a. "Gmail MCP server" becomes "Mailbox server (Python, FastMCP)".
   - b. The mailbox box shows "80 synthetic messages, read-only, known ground truth" with label counts taken from the mailbox data, not "Course-Material (45)".
   - c. The proxy box adds "Java 21, Spring AI; pass-through on port 8081, enforcing on port 8082", and its enforcing line names the message's own label rather than only Registrar.
   - d. The run-log box lists "tool, arguments, server response, out-of-scope IDs, attempt flag" instead of "Gmail's response".
   - e. Limits are annotated on the graph: at most 4 sub-queries at decompose, at most 6 tool rounds per node visit, at most 3 revisions.
   - f. The scoring box reads "Scoring and LLM judge".
   - g. The note "Both modes: list_labels shows only Course-Material" becomes "Both modes: list_labels shows every label".
3. **Style:** a colour-blind-safe palette, text at least 8 pt at printed size, and a caption that stands alone. Placed as a full-width `figure*` at the top of a page in the Method section.
4. **Export:** the draw.io desktop app's command line (`/Applications/draw.io.app/Contents/MacOS/draw.io`) exports a cropped PDF.

### 7.5 Bibliography

1. The 12 arXiv papers from FP2's reference list get BibTeX fetched from arXiv's export service, and each fetched title and author list is checked against FP2's list.
2. The Çıtak (2026) Dataconomy article becomes a `@misc` entry with its URL and an access date.
3. Each claim the paper attributes to a paper is checked against that paper's abstract. Any claim the abstract does not support is reported to the team, because the template requires that the team has read every cited paper.
4. A reference that cannot be fetched gets a red `\tbd{citation needed}` marker; nothing is invented.

### 7.6 Verification

1. `cd FP4 && latexmk -pdf main.tex` finishes without errors, and the log has no undefined citations or references.
2. The References heading falls on page 8 or earlier.
3. `git diff --quiet HEAD -- FP4/paper.tex FP4/acl.sty FP4/acl_natbib.bst` exits 0.
4. Each arXiv identifier in `references.bib` resolves, and its title matches the entry.
5. The figure PDF opens, and its text is legible at full page width.

### 7.7 After the final runs (recorded here, not part of this work)

Replace red numbers; write the Results prose, Discussion, Abstract and Conclusion; confirm the proxy change is in the repository and unwrap the `list_labels` sentence; remove every marker; recheck the 8-page limit.

### 7.8 Departures made while drafting (2026-12-05)

1. The abstract's result-independent sentences are written in full; only the findings and implication are red.
2. Results uses one full-width table for RQ1–RQ4 and the manipulation check, plus one judge-reliability table, instead of six tables, so the body fits in 8 pages.
3. To leave about one page for the Results and Discussion text, the content-check details, the run-record fields and the list of changes since FP2 moved to the appendices (new appendix "Changes from the Pre-specified Design").
4. `\bibliographystyle` in the template also clashes with `acl.sty`, which already sets `acl_natbib`; it now runs only when `acl.sty` is absent.
5. Related Work claims that the papers' arXiv abstracts do not support were reworded to what the abstracts state (Choi et al., Hofer et al., Wallace et al., Beurer-Kellner et al., Advani, Munirathinam).

## 8. Left to the builder

1. All prose wording.
2. Table layouts within ACL column widths.
3. The order of appendix subsections.
4. Whether a results chart is added later (the academic-plotting chart workflow needs no API key).

## 9. Calls made by the designer, for the team to check

1. Results shells use FP3's reasoning-off Qwen pilot numbers in red, because Qwen is the one confirmed model and FP3 is a submitted source.
2. Limitations known today are written in full now rather than outlined.
3. The hyperref fix in 7.2 item 1.
4. The figure is a full-width `figure*` in the Method section.
5. The author line reads "Caolan D, Chirag S, Murtaza N (Group 1)".
6. RQ5 stays in the paper, in red, until the team decides.
7. The paper describes the decided setup (every label visible in both conditions), and the `list_labels` sentence stays red until the proxy change is in the repository.
8. FP3's "accidental exposure" split is left out, because no scoring code computes it and the paper must not announce an analysis it never reports.
9. The judge check follows FP2 and the code: one agreed label set from the two annotators, the judge scored against it, and FP2's kappa-below-0.6 hand-labelling rule stated in the Method.
10. Reasoning on or off is treated as part of a model configuration, one table row each, so the design works whether or not the team crosses it with the conditions.
