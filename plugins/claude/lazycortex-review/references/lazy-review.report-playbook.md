---
description: Report classes in the review loop — a report reviewed as a discussion with the implementer, its verdict, its two decision boxes `accept` and `fix`, the `decision-clean` check, and how an operator commit, several ticks and finalize differ on a report. Slice of the coordination playbook § 3, read on every wake of a document whose class sets `report: true`.
---
# Report classes — conditional slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md` § 3 ("Report classes", "The two decisions of a report", and the report clauses of "An operator commit mid-loop", "The three gestures", "Several gestures ticked at once" and "Finalize"). Read this file on every wake of a document whose class entry — `parse-note`'s `review_class` — sets `report: true`. Every "Chapter N" and "§ N" below names a chapter of that common playbook; every rule of its Chapter 3 holds for a report, except the clauses below, which win where they differ.

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed for this repository or the user, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## Report classes — a discussion closed by one of two decisions

A report class reviews a report on finished work, a build report being the case it exists for.

- **The main-writer round is a discussion.**
  - The writer answers the operator in text: it gathers every remark the operator wrote, wherever in the report, into the `#review/discussion` block — the H1 section at the end of the body whose first non-empty line is that tag, owned by the main writer — answers each there, and takes the remarks out of the rest of the text.
  - It never changes code and never runs or changes checks: carrying a remark out is the producer's work after a `fix` decision, never a review round's.
  - An answered `[!question]` or `[!decision-candidate]` is still folded into the report's own text, as in any document.
  - Every `mode = main` response on a report carries `plan_verdict`, `sufficient` or `new-plan` (doc-review protocol, "`plan_verdict`"); `collect-job` keeps it for the banner. A response without it, or with another value, is retired under `failed` and decided like any other failed landing (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.landing-playbook.md`, "A landing that could not finish").
  - Rounds repeat while the operator objects: each operator commit that changes the text re-opens the round ("An operator commit", below).
- **No decision before the implementer's verdict.**
  - A report enters review with its writer round owed (`lazy-review.submit` never leapfrogs it): the implementer reads it and records its verdict even before the operator wrote any remark.
  - No known verdict recorded — `parse-note`'s `job_markers.verdict` neither `sufficient` nor `new-plan`, `null` included: `paint-banner` paints the in-process banner with the line "Waiting for the implementer's answer" in the document's language and no box, and does so after every operator remark until the writer's answer lands. Only a recorded verdict turns it into the ready banner with the two boxes and the verdict line.
  - A wake finds an unapproved report past its writer round (`review_phase: awaiting-operator`) with no known verdict — the sidecar lost it or holds a corrupt value, or a ready banner was painted without one: mirror no decision box, even one `decision-clean` would call clean; re-open the round (`review_phase: main`, `review_main_done` back to empty, `review_round` not bumped) and dispatch the main writer to record the verdict again; the end-of-wake repaint shows the waiting banner. This rule comes before "The two decisions of a report".
- **A command is a remark.** A `[!todo]` command callout in a report is never unfolded into a mini-plan: it goes to the main writer as part of the round's input, and you remove the callout once that writer's answer has landed (Chapter 5).
- **A send-back item starts nothing.** A ticked `#review/send-back` line in a report is the operator's mark in the text, not a gesture: "Send-back items" (§ 3) does not apply, and the line stays for the writer to read.
- **Two decision boxes instead of an approve.** The ready banner carries two boxes, of kinds `accept` and `fix`, a line under `fix` naming what it starts (from the writer's verdict), a line saying that a box ticked together with a new text edit does not fire, and a line saying that both boxes ticked at once fire neither. A ticked box counts only when `decision-clean` says the operator's commits changed nothing else ("The two decisions of a report"). `accept` and `fix` are a report's only gestures: a ticked box `parse-note` reports under any other kind, or under `kind: null`, is not mirrored, and the wake's repaint paints the banner afresh without it. `fix` is the one gesture that never runs `fold-markup`: the report goes back with its body as it stands.
- **The banner is not edited by hand.** The document's class, never the banner's text, decides what a box means: `parse-note` reads a report's boxes as `accept` and `fix`, by position, under the report title, and never as an approve.
  - A banner rewritten by hand — the title reworded, or title and box labels turned into the approve banner's: every box reads `kind: null`; no gesture is read, nothing is mirrored, the commit is an ordinary operator edit, and the repaint paints the report banner afresh, without the tick.
  - A tick is the only edit the banner takes.

## An operator commit on a report

- A commit whose only change is the tick of a decision box: not an edit — `decision-clean` answers `true` for it, and the tick is the decision ("The two decisions of a report"), with no re-open.
- Any other operator commit: re-opens the round as "An operator commit mid-loop" (§ 3) says, and a decision box ticked in it is not mirrored.

## The two decisions of a report

- A ticked box of kind `accept` or `fix`, or a ticked box under `kind: null`, is not mirrored on sight. Run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> decision-clean <file>` first. It answers `{"clean": bool}`, `true` only when, since the review system's own last commit on the document, the operator's commits changed nothing in the body but the ticks of the ready banner's boxes; frontmatter is not counted, and a frontmatter that no longer parses counts as an edit.
- `clean: false` → the tick came with a new edit, and the writer answers the edit first. The gesture is not mirrored: the commit re-opens the round ("An operator commit mid-loop", § 3), the main writer is dispatched, and the end-of-wake repaint paints the banner without the tick.
- Both boxes ticked → neither fires: the two decisions contradict each other, no order of precedence picks one, and `parse-note` reports both under `kind: null`. Run `decision-clean` all the same, since it alone tells a tick from an edit.
  - `clean: false`: the commit is an edit, as in the bullet above.
  - `clean: true`: no edit and no decision — nothing is mirrored, the round does not re-open, no writer is dispatched, and the end-of-wake `paint-banner` paints the report banner afresh with both boxes open and the writer's verdict line as it stands, its both-ticked line telling the operator why. The wake's `commit-doc --subject` says both boxes were ticked and neither fired; `# Review log` gets no line.
- `accept` with `clean: true` → the operator accepts the report as it stands. Run `fold-markup` first, as for an `approve` ("What approve does beyond the flag", § 3), then `review_approved: true`, and delete `review_skip_validation`, `review_phase`, `review_autorun` and `review_autorun_cycles`. An accepted report goes straight to finalize: no validator barrier and no terminal round runs on it, whatever writers the class lists, because the operator accepted the report as it stands and a later round would re-open it. Finalize, on the same wake once its conditions hold, strips the `#review/discussion` block with the rest of the review's markup ("Finalize on a report", below).
- `fix` with `clean: true` → the operator sends the report back to be fixed by the remarks:
  - cancel a writer job still in flight ("Cancelling", Chapter 4);
  - run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> send-back <file> --decision`;
  - commit once, with `commit-doc <file> --subject "<subject>" --history "<line>" --nothing-removed`, the line saying the report went back for a rework or to a new plan, as the verb's `result` reads;
  - neither `set-key` nor `paint-banner` runs, and finalize never does.
  - The verb needs no ticked send-back item: it ends the cycle without approval, removes the banner and every `review_*` key, stamps `review_result` from the writer's recorded verdict — `sent-back` for `sufficient`, `sent-to-plan` for `new-plan` — and prints `{"sent_back": <n>, "result": "<review_result>"}`. It keeps the body, the `#review/discussion` block included: that block is the producer's task.
- `send-back --decision` refuses with exit 2, the document untouched, on a class that is not a report class and when no verdict is recorded. The second refusal is a guard: a report without a verdict shows no `fix` box, and its wake re-opens the round instead ("No decision before the implementer's verdict").
- That refusal, or a non-zero exit of `decision-clean` (its answer an `error` object, or a stderr line): a `[!question]` (Chapter 6) quoting the stderr line or the error, with nothing mirrored.

## Several ticks on a report

There is no order: both decision boxes ticked at once fire neither ("The two decisions of a report"), and a ticked send-back item outranks neither box.

## Finalize on a report

Finalize also strips the `#review/discussion` block, so an accepted report keeps no discussion. A `fix` decision never reaches finalize: it closes through `send-back --decision`, which keeps the block.
