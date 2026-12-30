---
description: A document split into parts under review — what `parse-note` reports under `parts`, answers and commands that stand in a part, an edit of the operator in a part, and the parts a landing left alone. Slice of the coordination playbook, read on demand when `parse-note` reports a non-empty `parts` list.
---
# A document in parts — conditional slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md`. Read this file when `parse-note` reports a non-empty `parts` list. A document without parts has an empty one.

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file, as the common playbook defines it. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`.

## What is reviewed

- The document is the note of its folder; its parts are the markdown files its `# Parts` section lists. One review covers them all: the banner, the round, the job markers and `# Review log` stand on the note alone.
- Every verb takes the note's path, never a part's. `paint-banner` lists the changed parts and the parts that wait for an answer; `commit-doc` commits the parts together with the note.
- Never open a review on a part and never write a `review_*` key into one.

## What `parse-note` reports

`parts` holds one entry per part the review has something to do with:

- `place` — the part's path, relative to the note's folder.
- `changed` — this review changed the part.
- `waiting` — a question or a decision candidate in it waits for the operator.
- `open_command` — a `> [!todo]` with a non-empty body stands in it.
- `operator_edited` — the operator changed it since the review last answered; `null` when the settings or git could not be read, and then every part is listed.
- The entry also carries the same question and candidate fields as the note's own report.

## Decisions

- **A question answered in a part** is an answer like one in the note: dispatch the main writer on the note. The job carries that part's text.
- **A question ticked more than once in a part**: `clear-multi-ticks <note>` clears it there too.
- **A command in a part** is the document's command: its mini-plan and its completion follow Chapter 5, its callout is edited where it stands, and `strip-command <note>` removes it.
- **An operator's edit of a part** is an edit of the document. The approval gate opens only when the main writer has answered it.
- **A part that waits for an answer** keeps the banner at action-needed, whatever the note itself holds.
- **A validator's finding in a part** counts as a finding of its barrier; the main writer gets it with the name of the part.
- **`stale_parts` in a landing**: the operator changed or deleted those files while the writer worked, and the writer's version of them was not applied. The note may be among them. Dispatch the main writer again before any approval is offered.
