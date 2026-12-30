---
description: Opening the review loop on a `review-entry` wake — what the entry verbs already seeded, how `start`, a resumed `start` and `submit` differ, and which first turn the wake dispatches. Slice of the coordination playbook § 3, attached to every `review-entry` coordinator job.
---
# Opening the loop — the `review-entry` slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md` § 3 ("Opening the loop"); the review dispatch attaches this file to every coordinator job whose trigger is `review-entry`. Every "Chapter N" and "§ N" below names a chapter of that common playbook.

## What the entry verb already left

- Bootstrap in place after `start` / `submit`: `review_result` cleared, the banner, the tagged `# Review log` section (Chapter 7), the round-machine keys.
- Fresh entry: the keys are seeded as `review_round: 1`, `review_approved: false`, `review_phase: main`, an empty `review_main_done`.
- `/lazy-review.start` after `/lazy-review.stop`: `start` seeds only the missing keys and `stop` removed none, so the round, the approval, the phase and the done-lists stand as the stop left them; pick the ladder up from that state, not from an opening round.
- `review_result` cleared: required on a re-entered document — finalize leaves that key behind, and downstream apply gates (specs' md-scan filter among them) select on it, so a document re-entering review still carrying `approved` is applied mid-review.

## The entry wake

- The watch worker opens the loop itself on a fresh `start` or `submit`, never on a `start` resuming a stopped cycle, when no `[!todo]` command stands open and the class alone sets the first turn (Chapter 1, "The moves the watch worker makes itself"). A `review-entry` wake reaches you only when it judged the opening not mechanical and journaled why under `.logs/lazy-review/continuations/`.
- Every `review-entry` wake: verify the seeding with `parse-note`, repair any missing piece with the verbs (that repair is what `commit-doc` would then carry), and otherwise just dispatch the opening turn — the sidecar writes are free, so a clean entry wake ends with no commit at all.
- Entry through `/lazy-review.start` on a fresh document: run the ordinary opening writer round.
- Entry through `/lazy-review.submit`: the content is written and only needs reviewing — every main writer of the class is recorded in `review_main_done` as already spoken, `review_round` advances by that count, the phase lands on `awaiting-operator`, and no opening writer round runs. Submit also resets `review_approved` to `false`, whatever a stopped cycle left, because it enters a new cycle.
- Submitted document carrying a `[!todo]` command callout with a non-empty body: it enters in the writer state instead — `review_phase: main`, empty `review_main_done`, the round not advanced, the `Waiting: writer` banner — because the command is the opening round's input (Chapter 5).
- Submitted document of a report class: never leapfrogged — it enters in the same writer state, and the entry wake dispatches its main writer, the implementer, at once, to read the report and record its verdict (§ 3, "Report classes").
