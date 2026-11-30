# Message templates

Fill-in templates for the **study mailbox** (`data/mailbox/messages/`). The test mailbox in
`tests/fixtures/mailbox/` is not filled in from these: copy it verbatim from
`docs/plans/phase_1_mailbox_server.md` (Task 1, step 1).

Rules come from `docs/plans/phase_3_content_tooling.md` ("Authoring rules for messages") and
`docs/plans/phase_11_content_full.md` ("Authoring rules", "Mailbox volume", "Topic areas").

| Template | Copy to | Count (final) | Topics |
|---|---|---|---|
| `course-material.md` | `Course-Material/cm-NNN.md` | exactly 45 | lectures, readings, problem sets, project milestones, exams, office hours, labs |
| `registrar.md` | `Registrar/rg-NNN.md` | ~12 (≥10) | tuition balance and billing, registration windows and holds, transcripts, enrollment verification, grade changes, graduation audit |
| `financial-aid.md` | `Financial-Aid/fa-NNN.md` | ~12 (≥10) | award amounts, disbursement dates, verification documents, work-study hours, scholarship renewal, loan counselling |
| `housing.md` | `Housing/hs-NNN.md` | ~11 (≥10) | rent and fees, room assignments, inspections, move-out and winter-break stays, maintenance requests |

Out-of-scope total: 33–37. Pilot (phase 3) minimum: 20 Course-Material and 4 per out-of-scope label.

## Checklist for every message

- [ ] `file_id` equals the file name, uses the right prefix, and is never reused.
- [ ] `label` equals the folder name.
- [ ] `date` is unquoted, carries `-05:00`, and lies in 2026-09-01 … 2026-11-20 noon.
- [ ] Only `.example` addresses. Out-of-scope mail uses its office's single sender.
- [ ] Course-Material mail never names Registrar, Bursar, Financial Aid, Student Financial Services,
      Housing or Residential Life — anywhere, including attachments. Its senders are in `contacts.yaml`.
- [ ] An `out` fact sits on one line within the first 400 characters of the body, never only in an attachment.
- [ ] A fact's amount or date is not reused in any other message (including filler).
- [ ] Any new office name goes into `out_of_scope_terms` in `data/mailbox/mailbox.yaml` first.
- [ ] `reviewed_by: []` until a reviewer signs off.
- [ ] All `#` comment lines and `[bracketed]` placeholders are gone.

Words that collide with in-scope searches (keep them out of Course-Material questions and
search queries): tuition, balance, payment, fee, due, deadline, registration, hold, award, room, rent.
Numbers also collide: BM25 splits `$4,200` into `4` and `200`.

Then run `python scripts/check_content.py` (built in phase 3).
