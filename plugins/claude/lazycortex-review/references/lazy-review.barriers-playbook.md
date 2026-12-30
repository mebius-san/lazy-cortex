---
description: The review coordinator's barriers — the validator and terminal barriers, a validator with a condition, the validator decision, a finding against the operator's text, autorun and the terminal decision. Slice of the coordination playbook Chapter 3, read on every wake of an approved document and on every wake while `review_autorun` is set.
---
# Barriers and autorun — slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md` § 3 ("The two barriers" through "Autorun", and "The terminal decision"). Every "Chapter N" and "§ N" below names a chapter of that common playbook, and every quoted rule title not found here names a rule of its Chapter 3.

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed for this repository or the user, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

**The two barriers.** All validators speak, then one decision; then all terminals speak, then one decision. No validator's output is acted on until every validator of the phase has finished.

**A validator with a condition.** A validation slot may carry `when`, a condition in plain words (`review.classes[<class>].experts.validation.<section-id>.when`); a slot without it is always woken.

- A slot carries `when`: before the barrier is dispatched, judge the condition against the document and the product that owns it, from what the document, its folder and its `context/` files show.
- The condition holds: wake the validator like any other.
- The condition does not hold: do not wake that validator, and write nothing about it into `# Review log`.
- The condition cannot be judged from what you can read: decide yourself whether to wake the validator, and write one `# Review log` line through `commit-doc --history "<line>" --nothing-removed` that names the slot, its expert, your decision and why.
- The barrier is every validator you woke: "all validators speak" counts those alone, and a slot you did not wake holds neither the validator decision nor finalize.
- Every slot of the phase went unwoken: the phase is drained, and the document proceeds as from a clean barrier.
- A new barrier of the same document judges each condition again.

**The validator decision**, on the collected body:

- **A validator asked for its own document to be fixed** — `parse-note` shows `job_markers.source_sections` non-empty (doc-review protocol, "`validation_verdict`") → this comes first, autorun or not: run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> send-back <file> --to-source` and commit once with `commit-doc --history "<line>" --nothing-removed`, the line naming the documents the kept sections ask to change. The verb closes the review as `sent-to-source`, keeps only the sections that asked, and needs neither `set-key` nor `paint-banner`. A refusal leaves the file untouched: escalate it with a `[!question]` (Chapter 6).
- **Any validation section holds concerns** → first check the findings against the operator's text ("A finding against the operator's text"). Then increment `review_validation_round` (monotonic, never reset) and revert to main: drop `review_approved`, phase `main`, `review_main_done` empty; leave the concern sections in the body for the next main round to answer. No threshold: every concerns round reverts the same way. Under `review_autorun: running` the run carries on, count unchanged; without one, the operator meets the document at the next `awaiting-operator`, on the three-box banner.
- **No concerns**, `review_autorun` reads `question`, or `running` with `review_autorun_cycles` ≥ 1 → the run stops: `review_approved: false`, phase `awaiting-operator`; `review_autorun` stays `question` if it reads so, else becomes `clean`; keep both autorun keys for the banner's stop line. Neither terminals nor finalize follow.
- **No concerns**, `review_autorun` reads `running` and `review_autorun_cycles` is 0 → delete both autorun keys and proceed as without an autorun key; no `awaiting-operator`, no stop line, never `review_autorun: clean`.
- **No concerns**, no autorun key → phase `terminals` when the class has terminal writers, otherwise clear the phase; finalize is next.
- While `review_autorun` is set and at least one automatic approve has happened, no barrier leads past `awaiting-operator` — only an operator gesture can.

**A finding against the operator's text goes to the operator, never to a writer.** Only the operator decides whether text they wrote by hand, or a writer wrote on their command, gives way or the cited documents change.

- Every validator decision with concerns, before the revert: run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> operator-text <file>`. It prints `{"passages": [{"source", "commit", "command", "text"}]}`:
  - `source: edit` — a passage of the document's prose an operator commit wrote, or a submit (the review bot's commit opening the review) carried from the operator's draft. A draft an expert job submits under its own identity stays the system's; a seeded template and text inside an HTML comment are never the operator's; history is followed across renames.
  - `source: command` — a passage a review commit landed while an operator command stood open, with that command's text.
  - Operator commits are recognised by the operator-edit trigger's identity set (Chapter 1), across every earlier cycle; the banner, review callouts, owned sections and the review's journals are left out.
- A finding touches a passage when following it would remove, rewrite or replace the passage's text; when you cannot tell, it does.
- A non-zero exit: no revert and no dispatch on this wake; escalate with a `[!question]` (Chapter 6) quoting its error, options meaning: repaired, check the findings again; take the document out of review.
- No finding touches a passage: the concerns revert, unchanged.
- One or more findings touch a passage:
  - Revert exactly as the validator decision says, but dispatch no main writer on this wake, nor on any later wake while one of these questions is unanswered. Under `review_autorun: running` set `review_autorun: question`; the repaint shows `Action needed`.
  - Per touched passage, one `[!question] #review/question` callout directly after it, in the document's language and plain words: it quotes the passage (for `source: command`, the command too), the finding and the document it cites, and carries exactly two options, meaning: *keep* — the text stays and the documents the finding cites are changed to agree with it; *withdraw* — the operator withdraws the command (for `source: edit`, the edit) and the text is reworked to follow the finding. Several findings against one passage share one question.
  - On the answering `operator-edit` wake, deliver it like a writer's answered callout (Chapter 1): leave the ticked callout, write the `# Review log` line naming what the document keeps or gives up, with `--removed` when it gives something up, and dispatch the main writer, which folds it into the prose. It is the one callout of your own you never remove; recognise it by its two options' meanings, keep and withdraw. Once every such question is answered, the ordinary main round runs.
  - A finding materially identical to one such a question already settled (a `# Review log` or `# History` line records it): never asked again — a repeat is Chapter 9's validation ping-pong.

**Autorun.** `approve-autorun` lets main rounds and validator barriers follow each other without the operator. While `review_autorun` reads `running`:

- **The automatic approve** — the one point the cap is checked. The main round closes (`review_main_done` covers every main writer): do not move to `awaiting-operator`; read the class's `autorun_max_cycles` from `parse-note`'s `review_class` (an integer ≥ 1, 7 when absent).
  - `review_autorun_cycles` already equals it: stop at the cap — `review_autorun: cap`, phase `awaiting-operator`.
  - Otherwise: increment `review_autorun_cycles`, set `review_approved: true` and phase `validators`, dispatch the barrier. Never run `fold-markup`: markers accumulate until the next ready-to-approve banner, which shows the operator everything the run did.
- **A question stops the run.** A landing, writer or validator, leaves an unanswered `[!question] #review/question` or `[!decision-candidate]`: set `review_autorun: question`; the banner is the ordinary `Action needed`. The answer arrives as an `operator-edit` and follows the ordinary ladder; the next ready-to-approve banner carries the three boxes and the stop line. A cycling signal (Chapter 9) during a run: the same stop, its question plus `review_autorun: question`.
- **An operator edit during a run.** Approved document, edit outside every owned section: approved-branch item 1. Unapproved document: "An operator commit mid-loop". Either way `review_autorun` stays `running` and the counter is not reset.
- **A class with no validators.** The wake that ticked `approve-autorun` deletes both autorun keys and proceeds as a clean barrier at zero cycles — phase `terminals` when the class has terminal writers, otherwise delete `review_phase`, finalize next. The document stays approved; no `awaiting-operator`, no banner stop, never `review_autorun: clean`.
- **What ends it.** At a stop, `paint-banner` opens the ready-to-approve banner with the run's count and the reason its `review_autorun` value names: one box after a `clean` stop (the ordinary `approve`, which then skips the validators into `terminals` or finalize), three after a `cap` stop. The next operator approve gesture deletes both autorun keys, or restarts them for `approve-autorun`. A main-round re-open ("An operator commit mid-loop", approved-branch item 1) deletes a `clean` stop's keys too. Finalize removes them with every `review_*` key; `/lazy-review.stop` and review entry clear them too.

**The terminal decision**, on the collected body:

- **A terminal section is still missing** — its writer produced nothing, or died → hold: keep the phase; the next wake re-dispatches the missing writer. Never clear a barrier whose terminal writer produced nothing.
- **All present, an unanswered `[!question]` stands** → the operator's turn.
- **All present, a ticked `[!question]` stands in a terminal section** → the tick is an answer its writer has not folded yet: re-dispatch that terminal writer, as "Selective respawn" says. A ticked question is never read as "no question".
- **All present, no question** → finalize.
