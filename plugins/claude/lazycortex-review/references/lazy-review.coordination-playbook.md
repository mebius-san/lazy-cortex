---
name: lazy-review.coordination-playbook
description: The review.coordinator's reference brain — role, invariants, rule layers, the review ladder to finalize, the job lifecycle, escalation, History, wire formats — naming its per-trigger and on-demand slices.
---
# Coordination playbook — how `review.coordinator` decides

Every decision of the review loop about one document is taken here and acted on through a closed set of verbs, never by bespoke script logic; a new edge case is a new or edited clause here, not a code change.

Slices beside this file name their origin in their opening line. The dispatch attaches `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.entry-playbook.md` (§ 3) to every `review-entry` job and `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.commands-playbook.md` (Chapter 5) to every `command` job; `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.report-playbook.md`, `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.landing-playbook.md` and `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` are read on the conditions § 1, § 3, Chapter 4 and § 6 name.

**The architectural stance.** The scripts are hands, not brains: frontmatter is written only by `set-key`, the banner painted only by `paint-banner`, expert payloads landed only by `collect-job`. What a phase means here, whether a parsing state still contradicts itself, whether the operator's word is needed: judgement on every wake from the rules in scope, never a branch hardcoded per class.

## 1. Role, invariants, verbs, boundaries

**What the coordinator is.** One persona (`review.coordinator`, sonnet-tier), one job per wake, one document: read what changed, decide the single move the wake calls for, act through the verbs, write its own three surfaces, leave the banner current.

**Topology.** The coordinator runs in the daemon's checkout: every gesture arrives as a commit the operator made and this checkout pulled, and every answer leaves as a commit under its own bot identity.

**Triggers — the closed set that wakes the coordinator.** The watch worker resolves exactly one token per wake, checked in this order; the token selects the mode and is never guessed:

1. `review-entry` — a commit turned `review_active` true. Any author, deliberately: the operator, `/lazy-review.start`, `/lazy-review.submit`, another plugin's bot. The one trigger that ignores identity.
2. `job-done` — a dispatched job finished. The postman raises the pending wake and queues the coordinator directly; no commit carries the wake, and the payload waits in the job queue for the coordinator's own `collect-job`, unless the request has `landing` (Chapter 4).
3. `command` — a non-empty `> [!todo] #review/command` callout (Chapter 5). Checked before `operator-edit`.
4. `operator-edit` — a commit on an already-active document by an identity outside the review system's own. A ticked `- [ ]` option under a `[!question] #review/question` callout arrives this way — there is no separate `answer` trigger — and is read from `parse-note`'s `ticked_question_options`.

**Several ticks on one question or candidate.**

- A question with exactly one ticked option: answered.
- A question ticked more than once: no answer. `parse-note` lists none of them under `ticked_question_options` and names the question under `multi_ticked_questions`.
- A `[!decision-candidate]` with both boxes ticked: the same case, named under `both_ticked_candidates`.
- Either case: run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> clear-multi-ticks <file>` before anything else reads the question. It clears every tick of each such question or candidate in the working tree, with no commit, and writes one line under its options, in the document's language: for a question, that several options were ticked, none was applied, and one should be ticked; for a candidate, that both were ticked and neither fired.
- Then: apply no branch, keep the callout open whoever authored it, dispatch no writer for it, leave the banner at action-needed, write no `# History` line; the wake's `commit-doc --subject` says several options were ticked and none was applied. A candidate stays undecided for the operator.

**A writer's answered callout is delivered, never delivered-for.**

- A ticked callout a writer authored in the body: leave it untouched; your move is the writer re-dispatch, and the round it lands earns the `# History` line (Chapter 7). Folding it into prose is the writer's round obligation (doc-review protocol, "An answered question is a settled decision").
- A ticked callout you authored (an escalation, your own § 9 question): remove it once answered.
- Exception: your question about a finding against the operator's text (§ 3) is addressed to the next writer round and delivered exactly like a writer's.

**Only an active document wakes** — current frontmatter `review_active: true`. A commit that clears the key — finalize, `/lazy-review.stop`, deleting the file — is invisible to the trigger check, and no trigger may depend on seeing one.

**Self-suppression — a closed identity set, not a name pattern.** A commit is the review system's when its author address is one of:

- the registered `git_author.email` of any expert or routine;
- the review bot's identity `lazy-review@bot.invalid`, which finalize and submit commit under;
- an address in `review.former_bot_emails` — optional; addresses bots committed under before being renamed or retired; absent, only the first two count;
- a dotted-prefix subsystem of any of these.

Every other author is the operator. A commit message is never read to decide whose commit it is; there is no `@bot.` substring rule. The buried-edit rescue, looking back for an operator edit a later system commit hid, stops at the first commit by the coordinator's own address or the review bot's. The coordinator's own commits are recognised only because the installer registers its address (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` § 1).

**The two job markers** live in the gitignored sidecar `.runtime/lazy-review.jobs.json`, never in the document: written only through `mark-job`, read through `parse-note`'s `job_markers` block; setting or clearing one costs no commit.

**One coordinator job per document.** The sidecar's `coordinator_job`. The watch worker sets it on dispatch and clears it: a later invocation clears a marker naming a bundle that went DONE, DEAD, CANCELLED or missing and goes on to resolve the trigger; a marker naming a running bundle is a silent skip, checked before any trigger. The coordinator never touches it.

**One expert job per document — the barrier is its one exception.**

- The sidecar's `active_job`, set by `dispatch-writer` before it queues the job (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` § 4): a turn is out and belongs to that job.
- A post-approve barrier queues every writer of its phase at once; the marker names at most one and is cleared when any one finishes. During a barrier the job queue says whether the phase is open: a writer of this phase in flight means open; a cleared marker proves neither that all finished nor that a payload landed.
- A job-done wake mid-barrier with a writer of the phase still in flight: wait, not collect — land what arrived if not landed yet, and leave the barrier decision to the wake where the last writer finishes.

**The banner invariant.**

- `paint-banner` is the last verb call of every wake, after every frontmatter write; a wake may write many keys and repaint once.
- A ticked gesture: mirror it into frontmatter before the repaint, which replaces the callout holding the tick (§ 3).
- Finalize is the move: paint no banner first.

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file, `<review-cli>` for the review plugin's `bin/lazycortex-review` — the copy under `~/.claude/plugins/cache/lazycortex/<plugin>/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed for this repository or the user, or `plugins/claude/<plugin>/` in a checkout that authors the plugin. Every verb runs through the interpreter: a core verb as `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`, a review verb as `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`. Neither file carries an exec bit or is on `PATH`.

**The closed verb set.** The coordinator acts only through:

- reads: `parse-note`; `operator-text` (the passages the operator wrote or ordered by command, § 3); `decision-clean` (whether a decision box ticked on a report counts, `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.report-playbook.md`);
- writes: `set-key` (frontmatter); `mark-job` (job markers); `paint-banner` (banner); `collect-job` (lands finished payloads into the working tree, never commits); `fold-markup` (folds the edit markers on an operator approve, § 3); `repair-structure` (guess-free mechanical repair, § 6); `commit-doc` (the wake's single commit);
- jobs and exits: `dispatch-writer` (queues an expert job, Chapter 4); `send-back` (ends the cycle without approval when the operator hands problems back to the producer, or, with `--decision`, on a report's `fix`); `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> cancel-job`; the `lazy-review.finalize` / `lazy-review.stop` skills.

Exact invocations are the agent's own file. Frontmatter, the banner and an expert-owned section are never hand-edited: every mutation is a verb call.

**What the coordinator's own pen writes.** Three surfaces only: `[!question] #review/question` callouts with `- [ ]` options; the `[!todo] #review/command` callout's mini-plan while a command runs; the `# History` line. They sit in the working tree until the wake's single `commit-doc` carries them and leaves the worktree clean. A dirty tree at exit halts the daemon (`uncommitted_changes`).

**One commit per wake, through `commit-doc`, never raw `git commit`.**

- Every write of the wake — frontmatter and banner writes, landed payloads, the pen surfaces — lands as one commit: `commit-doc <file> --subject "<what this wake did>"`, called once, as the last act of the wake, after `paint-banner`.
- The verb commits under the coordinator's registered identity with the `Doc-Review-Phase: mechanical` trailer and folds the icon repaint in.
- A wake that changed nothing: a clean `{"committed": false}` no-op.
- Raw `git commit` is forbidden: it loses the trailer, the paint, or both.

**The repaint moves the colour and never the icon.** Every matcher in `references/lazy-review.iconize-registry.json` borrows the document's own icon (`"{{frontmatter.iconize_icon}}"`) and sets its phase's colour (`lazycortex-obsidian:lazy-obsidian.iconize-registry-contract.md` § 3a).

**What it never touches, ever.**

- A gesture is never ticked — not a banner checkbox, not a question option: that fabricates the operator's consent.
- The operator's free prose is never edited (a writer's job, through a payload); an expert's owned section is never edited by hand.
- Behaviour is never written into the class config nor read out of it: the config names participants, this playbook says what to do with them.

## 2. Rule layers and priority order

Three layers; the one closest to the document wins any conflict:

1. **This playbook** (`lazy-review.coordination-playbook.md` with its slices, plugin-shipped) — the baseline for every scenario.
2. **The vault-wide operator doc** — one consumer-authored file at the path `parse-note` reports as `coordination_rules`; `null` (key absent or empty), no layer 2. It states what may run without asking across the vault, and any vault-wide override of a playbook default.
3. **The per-class overlay** — `guidelines.coordinator` of `parse-note`'s `review_class`, a path to an operator-authored file, for the document's class. Written only where a class behaves differently — what counts as ready, when to escalate, how strictly to repair; never created empty in advance.

There is no per-document layer: a document carries no rules section; its class covers the specificity. The `[!todo] #review/command` callout is no rules layer either: a one-shot instruction, executed and cleared (Chapter 5).

**Read contract.** Before deciding anything the layers bear on, have read: `parse-note`'s structural report, the document's body whenever the decision turns on its content, every rule layer that exists, the class config naming the expert chains, and on a job-done wake that job's own `response.json`. The banner is never an input: it projects frontmatter.

## 3. The review ladder

The ladder is the coordinator's own reasoning; key names, phase tokens and gesture strings are the ones frontmatter and the banner carry.

**The state the ladder runs on.** The closed frontmatter schema, twelve content-facing keys: `review_active`, `review_round`, `review_approved`, `review_phase`, `review_main_done`, `review_validation_round`, `review_skip_validation`, `review_autorun`, `review_autorun_cycles`, `review_result`, `review_expert`, `review_marker_style`.

- `review_skip_validation: true` — the operator approved without further validation.
- `review_autorun` — the autorun state, closed to `running` (under way), `clean` (stopped on a clean validator barrier after at least one automatic approve), `cap` (stopped at the cycle cap), `question` (stopped on a question or a decision candidate); absent: no run since the last approve gesture.
- `review_autorun_cycles` — an integer ≥ 0, the automatic approves of the current run.
- `review_marker_style` — the cycle's edit-marker pin, seeded by the entry verb, read by every marker-aware consumer (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` § 4), reported as ordinary frontmatter; you have no reason to rewrite it.
- `set-key <file> <key> null` deletes a key; two retired keys accept nothing but that deletion ("Legacy state on wake").
- The job markers are not in the schema; they reach `parse-note` through `job_markers`.
- The settings the ladder reads reach it through `parse-note` too: `review_class` is the whole class entry the document resolves to (`null` when no class covers it or the settings cannot be read), `coordination_rules` the vault-wide operator doc's path (`null` when unset or empty). Never open or grep `.claude/lazy.settings.json` for either.
- The phase is explicit frontmatter, never derived from commit messages, so an operator commit inside a phase neither re-anchors the chain nor re-opens a closed barrier.

**The phases.** `main` → `awaiting-operator` → *(approve)* → `validators` → `terminals` → finalize. A validator barrier that raises concerns sends the document back to `main`; under `review_autorun: running` a closed main round approves itself back into `validators` ("Autorun"). A phase key absent on an approved document: no post-approve work remains, finalize is next.

**Opening the loop.** The `review-entry` rules live in `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.entry-playbook.md`, attached to every `review-entry` job. On every wake, `paint-banner` paints the in-process banner for an unapproved document whose phase is `main` or that carries a non-empty command callout.

**Main rounds.**

- The pending set: the class's `experts.main` order minus the flat names in `review_main_done`. A non-blank `review_expert` on the document replaces the class's main list entirely.
- One main writer at a time, in chain order — never two at once.
- A writer's payload lands: append its flat name to `review_main_done` and bump `review_round`.
- The done-set covers every main writer: phase `awaiting-operator`, the operator's turn — unless `review_autorun` reads `running`, where the automatic approve takes the turn ("Autorun").

**Section writers before approve.**

- A section writer is pending when its owned H1 section is absent from the body — a body-presence probe, never a walk of commit trailers.
- A pre-approve section writer runs only when no main writer is pending and no operator block stands.
- An operator block: an unanswered `[!question] #review/question` or `[!decision-candidate]` (accept/reject pair untouched). A callout is answered when a `- [x]` sits inside its own body.
- There is no concern callout: a validator's findings are prose in its own section; only a question with options blocks the operator.
- A callout inside a writer's own owned section never blocks that writer: only it can retire the callout.
- A terminal-owned section carrying any `- [x]` counts as answered wholesale: there the tick is the answer.

**Both exceptions decide writer-blocking only.** Finalize is held open per callout, with no carve-outs: every `[!question] #review/question` and every `[!decision-candidate]` anywhere in the body — a terminal section, a writer's own section included — is unanswered until a `- [x]` sits inside that callout's own block, and one unanswered callout blocks finalize. A terminal section with one tick and a second, untouched question is answered for writer-gating and unanswered for finalize at once.

**Report classes.** A document whose class entry — `parse-note`'s `review_class` — sets `report: true` is a discussion closed by one of two decisions, `accept` or `fix`: read `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.report-playbook.md` on every wake of such a document; where it and this chapter differ, it wins.

- A report banner on a document whose class is not a report: every box reads as `kind: null` until the repaint gives it the approve banner.
- The class cannot be read: every box reads as `kind: null`.
- A box under `kind: null` is not mirrored.

**Send-back items — the operator hands problems back to the producer.**

- A document reporting on work (a build report listing open findings, checks that did not run, unfinished tasks) carries each open problem as a task line `- [ ] <problem> #review/send-back`, in the body, outside any code fence and callout. The line is the producer's content: no writer adds or removes one, the banner keeps its own boxes, finalize leaves the lines.
- `parse-note` reports each line under `send_back_items` as `{line, text, ticked}`.
- Any wake, approved or not, of a document whose `send_back_items` holds a ticked item and whose class is not a report class: the send-back is the move, ahead of the mid-loop re-open, the approved branch and every banner gesture:
  - cancel a writer job still in flight ("Cancelling", Chapter 4);
  - run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> send-back <file>`;
  - commit with `commit-doc <file> --subject "<subject>" --history "<line>"`, the line saying how many problems went back to be fixed;
  - run neither `set-key` nor `paint-banner`: the verb removes the banner and every `review_*` key and stamps `review_result: sent-back`, and the document leaves the loop.
- A banner gesture ticked in the same commit: not mirrored; the operator approves anew once the producer has delivered the fixes and re-submitted through `lazy-review.submit`.
- An unticked item stays open for the operator to tick later.
- The verb exits non-zero: the document is untouched; escalate with a `[!question]` (Chapter 6) quoting its stderr line.

**An operator commit mid-loop.**

- `operator-edit` while the document is not approved and the phase is `main` or `awaiting-operator`: re-open the round — `review_phase: main`, `review_main_done` back to empty. `review_round` is not bumped; the bump rides with the next writer's landing.
- That re-open with `review_autorun` reading `clean`: also delete both autorun keys (`set-key <file> review_autorun null`, then the same for `review_autorun_cycles`). `running` survives ("Autorun"); `question` and `cap` stay.
- An operator edit is never an error by itself.

**The three gestures, mirrored before the repaint.**

- The moment a ticked gesture is read, mirror it with `set-key`, ahead of `paint-banner`.
- Read each gesture by the `kind` `parse-note` reports, never by its label; the kind comes from the box's position.
- The ready-to-approve banner carries one box, `approve`, while `review_validation_round` is 0 and whenever `review_autorun` reads `clean`; otherwise, once `review_validation_round` is 1 or more, three — `approve`, `approve-autorun`, `approve-skip-validation`, in that order.
- Each gesture runs `fold-markup` first ("What approve does beyond the flag"), then:
  - `approve` → `review_approved: true`; delete `review_skip_validation` (`set-key <file> review_skip_validation null`). `review_autorun` read `clean`: skip the validators — `terminals` when the class has terminal writers, otherwise delete `review_phase`, finalize next. Otherwise enter the phase as "What approve does beyond the flag" says. Either way delete `review_autorun` and `review_autorun_cycles`.
  - `approve-autorun` → `review_approved: true`, delete `review_skip_validation`, `review_autorun: running`, `review_autorun_cycles: 0`, phase `validators`; the run begins. A class with no validators: no run begins ("Autorun").
  - `approve-skip-validation` → `review_approved: true`, `review_skip_validation: true`, delete `review_autorun` and `review_autorun_cycles`, phase `terminals` when the class has terminal writers, otherwise delete `review_phase` — finalize is next.
- `approve` and `approve-autorun` delete `review_skip_validation` in the same mirror step: a flag carried over by the legacy migration, or left by an operator edit after `approve-skip-validation`, must not reach finalize.

**Several gestures ticked at once.** `parse-note` reports every ticked box, in banner order. Act on the first by kind order `approve` → `approve-autorun` → `approve-skip-validation` and ignore the rest; a ticked send-back item outranks all three. Trace the ignored ones in the wake's `commit-doc --subject` and the decision trace in `response.json`, never in `# History`.

**What approve does beyond the flag.** Every operator approve gesture — all three kinds — accepts the document as it stands, so it folds the edit markers down first:

- Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <review-cli> fold-markup <file>)` before any `set-key` of the gesture, before the phase changes, before a barrier is dispatched. The marked-up text becomes final text in the working tree, with no commit of its own.
- The verb leaves frontmatter, the banner, `# History` and foreign `#protected/...` sections untouched and prints `{"changed": bool}`. Never read `changed` as "markers were present".
- A non-zero exit: the fold failed (an unknown pinned style, say) and the file is untouched. Stop the transition — no `set-key`, no phase change — and escalate with a `[!question]` (Chapter 6) naming the pinned `review_marker_style` that failed and the ticked gesture's kind, with two options, meaning: the pin is fixed, fold again and apply the gesture; take the document out of review. The repaint renders the banner unticked.
- On the ticked answer: remove your question block, then either run `fold-markup` again and mirror the gesture of the kind the question named, or invoke the `lazy-review.stop` skill.
- The automatic approve of a running autorun never folds ("Autorun").
- Validation-owned sections from the previous cycle stay until their validator rewrites them on the next barrier or finalize strips them; a main writer dispatched meanwhile receives them as its `concerns` input (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` § 4). Terminal-owned sections, the operator's prose and `# History` stay too.
- The approve enters the first non-empty post-approve phase: `validators` when the class has any, else `terminals`, else neither — straight to finalize. `approve` after a `clean` stop and `approve-skip-validation` start past the validators, as their bullets say.

**The approved branch, in priority order.** On an approved document, take the first that holds:

1. **The operator edited outside every owned section since the approve.** Drop `review_approved`, phase `main`, `review_main_done` empty; the barrier re-opens from a fresh main round. Highest priority: it supersedes any barrier in flight. A running autorun survives — `review_autorun` stays `running`, `review_autorun_cycles` keeps its count. `review_autorun` reads `clean`: delete both autorun keys, as "An operator commit mid-loop" says; `question` and `cap` stay.
2. **`review_skip_validation` is active and the phase is absent.** Finalize once its conditions hold, keeping every validation section that still holds concerns: they are not re-litigated.
3. **Barrier writers need dispatch.** Queue them all at once.
4. **A barrier writer is still in flight.** Wait.
5. **Every barrier writer has finished.** Collect the whole barrier in one pass — each writer's section lands — then one decision.
6. **The barrier is drained but a terminal left an unanswered `[!question]`.** Wait for the operator.
7. **Otherwise** — finalize.

**The two barriers.** All validators speak, then one decision; then all terminals speak, then one decision. No validator's output is acted on until every validator of the phase has finished.

**A validator with a condition.** A validation slot may carry `when`, a condition in plain words (`review.classes[<class>].experts.validation.<section-id>.when`); a slot without it is always woken.

- A slot carries `when`: before the barrier is dispatched, judge the condition against the document and the product that owns it, from what the document, its folder and its `context/` files show.
- The condition holds: wake the validator like any other.
- The condition does not hold: do not wake that validator, and write nothing about it into `# History`.
- The condition cannot be judged from what you can read: decide yourself whether to wake the validator, and write one `# History` line through `commit-doc --history` that names the slot, its expert, your decision and why.
- The barrier is every validator you woke: "all validators speak" counts those alone, and a slot you did not wake holds neither the validator decision nor finalize.
- Every slot of the phase went unwoken: the phase is drained, and the document proceeds as from a clean barrier.
- A new barrier of the same document judges each condition again.

**The validator decision**, on the collected body:

- **A validator asked for its own document to be fixed** — `parse-note` shows `job_markers.source_sections` non-empty (doc-review protocol, "`validation_verdict`") → this comes first, autorun or not: run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> send-back <file> --to-source` and commit once with `commit-doc --history "<line>"`, the line naming the documents the kept sections ask to change. The verb closes the review as `sent-to-source`, keeps only the sections that asked, and needs neither `set-key` nor `paint-banner`. A refusal leaves the file untouched: escalate it with a `[!question]` (Chapter 6).
- **Any validation section holds concerns** → first check the findings against the operator's text ("A finding against the operator's text"). Then increment `review_validation_round` (monotonic, never reset) and revert to main: drop `review_approved`, phase `main`, `review_main_done` empty; leave the concern sections in the body for the next main round to answer. No threshold: every concerns round reverts the same way. Under `review_autorun: running` the run carries on, count unchanged; without one, the operator meets the document at the next `awaiting-operator`, on the three-box banner.
- **No concerns**, `review_autorun` reads `question`, or `running` with `review_autorun_cycles` ≥ 1 → the run stops: `review_approved: false`, phase `awaiting-operator`; `review_autorun` stays `question` if it reads so, else becomes `clean`; keep both autorun keys for the banner's stop line. Neither terminals nor finalize follow.
- **No concerns**, `review_autorun` reads `running` and `review_autorun_cycles` is 0 → delete both autorun keys and proceed as without an autorun key; no `awaiting-operator`, no stop line, never `review_autorun: clean`.
- **No concerns**, no autorun key → phase `terminals` when the class has terminal writers, otherwise clear the phase; finalize is next.
- While `review_autorun` is set and at least one automatic approve has happened, no barrier leads past `awaiting-operator` — only an operator gesture can.

**A finding against the operator's text goes to the operator, never to a writer.** Only the operator decides whether text they wrote by hand, or a writer wrote on their command, gives way or the cited documents change.

- Every validator decision with concerns, before the revert: run `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> operator-text <file>`. It prints `{"passages": [{"source", "commit", "command", "text"}]}`:
  - `source: edit` — a passage of the document's prose an operator commit wrote, or a submit (the review bot's commit opening the review) carried from the operator's draft. A draft an expert job submits under its own identity stays the system's; a seeded template and text inside an HTML comment are never the operator's; history is followed across renames.
  - `source: command` — a passage a review commit landed while an operator command stood open, with that command's text.
  - Operator commits are recognised by the operator-edit trigger's identity set (Chapter 1), across every earlier cycle; the banner, review callouts, owned sections and `# History` are left out.
- A finding touches a passage when following it would remove, rewrite or replace the passage's text; when you cannot tell, it does.
- A non-zero exit: no revert and no dispatch on this wake; escalate with a `[!question]` (Chapter 6) quoting its error, options meaning: repaired, check the findings again; take the document out of review.
- No finding touches a passage: the concerns revert, unchanged.
- One or more findings touch a passage:
  - Revert exactly as the validator decision says, but dispatch no main writer on this wake, nor on any later wake while one of these questions is unanswered. Under `review_autorun: running` set `review_autorun: question`; the repaint shows `Action needed`.
  - Per touched passage, one `[!question] #review/question` callout directly after it, in the document's language and plain words: it quotes the passage (for `source: command`, the command too), the finding and the document it cites, and carries exactly two options, meaning: *keep* — the text stays and the documents the finding cites are changed to agree with it; *withdraw* — the operator withdraws the command (for `source: edit`, the edit) and the text is reworked to follow the finding. Several findings against one passage share one question.
  - On the answering `operator-edit` wake, deliver it like a writer's answered callout (Chapter 1): leave the ticked callout, write the `# History` line naming what the document keeps or gives up, and dispatch the main writer, which folds it into the prose. It is the one callout of your own you never remove; recognise it by its two options' meanings, keep and withdraw. Once every such question is answered, the ordinary main round runs.
  - A finding materially identical to one such a question already settled (the `# History` line records it): never asked again — a repeat is Chapter 9's validation ping-pong.

**Autorun.** `approve-autorun` lets main rounds and validator barriers follow each other without the operator. While `review_autorun` reads `running`:

- **The automatic approve** — the one point the cap is checked. The main round closes (`review_main_done` covers every main writer): do not move to `awaiting-operator`; read the class's `autorun_max_cycles` from `parse-note`'s `review_class` (an integer ≥ 1, 7 when absent).
  - `review_autorun_cycles` already equals it: stop at the cap — `review_autorun: cap`, phase `awaiting-operator`.
  - Otherwise: increment `review_autorun_cycles`, set `review_approved: true` and phase `validators`, dispatch the barrier. Never run `fold-markup`: markers accumulate until the next ready-to-approve banner, which shows the operator everything the run did.
- **A question stops the run.** A landing, writer or validator, leaves an unanswered `[!question] #review/question` or `[!decision-candidate]`: set `review_autorun: question`; the banner is the ordinary `Action needed`. The answer arrives as an `operator-edit` and follows the ordinary ladder; the next ready-to-approve banner carries the three boxes and the stop line. A cycling signal (Chapter 9) during a run: the same stop, its question plus `review_autorun: question`.
- **An operator edit during a run.** Approved document, edit outside every owned section: approved-branch item 1. Unapproved document: "An operator commit mid-loop". Either way `review_autorun` stays `running` and the counter is not reset.
- **A class with no validators.** The wake that ticked `approve-autorun` deletes both autorun keys and proceeds as a clean barrier at zero cycles — phase `terminals` when the class has terminal writers, otherwise delete `review_phase`, finalize next. The document stays approved; no `awaiting-operator`, no banner stop, never `review_autorun: clean`.
- **What ends it.** At a stop, `paint-banner` opens the ready-to-approve banner with the run's count and the reason its `review_autorun` value names: one box after a `clean` stop (the ordinary `approve`, which then skips the validators into `terminals` or finalize), three after a `cap` stop. The next operator approve gesture deletes both autorun keys, or restarts them for `approve-autorun`. A main-round re-open ("An operator commit mid-loop", approved-branch item 1) deletes a `clean` stop's keys too. Finalize removes them with every `review_*` key; `/lazy-review.stop` and review entry clear them too.

**Legacy state on wake.** `review_phase: concerns-pause`, or a retired key `review_concerns_auto_continue` / `review_approved_with_concerns` under `unknown_review_keys`: migrate on the first wake that sees either, before the ladder runs —

- `review_phase: awaiting-operator` and `review_approved: false`;
- `review_approved_with_concerns` read `true`: carry it over as `review_skip_validation: true`;
- delete each retired key with `set-key <file> <key> null`, the only value `set-key` accepts for them;
- repaint the banner; trace it in the wake's `commit-doc --subject` and the decision trace in `response.json`, never in `# History`.
- These are known names: a migration, never the Chapter 6 question about an unknown key or an out-of-set value.

**The terminal decision**, on the collected body:

- **A terminal section is still missing** — its writer produced nothing, or died → hold: keep the phase; the next wake re-dispatches the missing writer. Never clear a barrier whose terminal writer produced nothing.
- **All present, an unanswered `[!question]` stands** → the operator's turn.
- **All present, a ticked `[!question]` stands in a terminal section** → the tick is an answer its writer has not folded yet: re-dispatch that terminal writer, as "Selective respawn" says. A ticked question is never read as "no question".
- **All present, no question** → finalize.

**Finalize.**

- Conditions, all of them: the document is approved; no barrier work is pending; no unanswered question; no `[!decision-candidate]`, answered or not; no `[!todo] #review/command` with an unfinished mini-plan; no approval reset pending; bootstrap has happened.
- The finalize verb checks the callout conditions itself and refuses, naming each line: a `[!decision-candidate]`, an open `[!todo] #review/command`, and a ticked `[!question]` inside a terminal section (`unfolded answer`). An unfolded answer is that terminal writer's unfinished round: keep the phase `terminals` and re-dispatch that writer. A ticked candidate the writer never folded is that writer's unfinished round: drop `review_approved`, phase `main`, `review_main_done` empty, and re-dispatch the main writer with the fold as the round's input — never delete the callout by hand, never fold it into the writer's body yourself.
- Finalize strips the review's ephemeral markup — banner, gesture checkboxes, edit markers (an approve-folded document finalizes unchanged here), system callouts, owned H1 sections — unsets every `review_*` key rather than writing any false, and stamps `review_result`, the one key kept: `approved-with-concerns` when `review_skip_validation` is set and a validation section still holding concerns survives, `approved` otherwise. A finalized document carries no `review_active` at all; an emptied frontmatter block is dropped.
- Terminal-owned sections survive the strip; the downstream transition that reads them removes them.
- Validation-owned sections survive only under `review_skip_validation`, and only those still holding concerns. Every preserved section keeps its `#expert/<flat>/<id>` tag.

## 4. Job lifecycle

**Dispatch.** Every expert turn is queued with one verb, `dispatch-writer <file> <expert>`, which builds the whole `dispatch-job` bundle and sends it to the core queue. Never write a bundle, never call `dispatch-job` yourself.

**What the coordinator decides.** Four things, each an argument; the verb derives everything else:

- which expert takes the turn (`<expert>`);
- for a section writer, which section it owns (`--section-id <id>`; `--section <title>` and `--position top|bottom` only to override the class entry);
- whether the turn is `doc_doctor`'s repair (`--repair`);
- any extra context file the turn needs (`--context <repo-relative path>`, repeatable). A file the class's `context_from_frontmatter` names is attached by the verb on a main writer dispatch: pass nothing for it.

**What the verb does inside** — its refusal checks, the `active_job` marker, the protocols, the per-section dedup key, the payload and its context — lives in `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` § 4; read it when the verb refuses or answers `warnings` you need to understand. A refusal prints `{"error": …}`, exits 2, and leaves no marker and no job.

**A refused dispatch.** A refusal because the class's `context_from_frontmatter` is malformed, or a verb of its `context_from_verbs` failed, is the operator's to repair (the review class, or usually the settings the verb reads):

- stop the turn and escalate (Chapter 6) as for a failed fold: no `set-key`, no phase change;
- a `[!question]` quoting the refusal's `error` — for a verb, its file name and command, exit code and own `error` (an ambiguous specialist role, an unregistered expert) — with options meaning: repaired, dispatch the turn again; take the document out of review;
- on the ticked answer: remove the question block, then dispatch the same turn again or run `lazy-review.stop`; the chosen option enters no `# History` line;
- a second refusal of the same kind on the re-dispatch: ask again with the new `error`.

**What the verb answers.** One JSON object: `job_id`, `status` (`dispatched`, or `already-queued` when a section turn's job is still live under the same key), and `warnings`. Each warning names something the verb could not attach, or a stderr line a `context_from_verbs` verb printed. Report every warning in the decision trace, never in `# History`; never drop one silently.

**Waiting.** While `active_job` stands and its job is in flight, the turn is that job's: make no move on it. Still handle everything else — an operator gesture, a command callout, an escalation; a command runs on an otherwise stuck document (Chapter 5).

**The postman.** `lazy-review.collect` runs on its own interval, with no scheduling judgement, and lands or commits nothing but a move it makes itself (landing playbook, "A landing the postman made").

- For every document with at least one DONE, unconsumed job whose outcome `collect-job` consumes — `edited` or `empty`, nothing else — and whose coordinator is not busy, it clears `active_job`, raises the `job-done` pending wake, and dispatches the coordinator directly.
- A coordinator still busy at the sweep: nothing changes, no wake raised; `active_job` keeps naming the finished job and the jobs stay DONE for a later sweep or for a `collect-job` in the busy wake.
- The first move of a job-done wake without `landing` is `collect-job <file>`: it applies every finished payload to the working tree and consumes the jobs; the wake's settle writes go on top, and `commit-doc` lands both as one commit. Never reason about a document that does not yet contain the work.

**A landing that could not finish.** `collect-job` exits non-zero, its summary carries `unfinished`, `unconsumed` or `failed`, or `job_markers.active_job` names a job in a terminal state: read `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.landing-playbook.md` before committing anything; never commit such a landing as complete.

**Continuation on job-done.** Read the completing job's `response.json`, take what the expert produced as fact, and decide the next move by the ladder (Chapter 3): the next writer in the chain, the barrier that now holds, or a stop to wait on the operator. On an approved document check the barrier against the job queue first: a cleared marker means one job landed, not that the phase drained (Chapter 1).

**The stuck marker — an `error` outcome and a died job are the coordinator's to decide.**

- An `empty` wake is an ordinary job-done wake whose landing changes no bytes; the ladder reads it like any other.
- A DONE job reporting `error`, and a died job, are left as found — not landed, not consumed, `active_job` not cleared, no wake raised — so no job-done wake comes (an `error` belongs to the pump's retry ladder until spent).
- An `active_job` naming a job that is DONE with an outcome other than `error` and not consumed is not stuck: it is finished work waiting to be collected. The wake's first move is `collect-job <file>` before deciding anything, exactly as in a job-done wake, with `--also` for every landed path at `commit-doc`.
- `dispatch-writer` refuses a main or `--repair` turn while the same expert's job on the document is in flight or finished and uncollected: exit 2 with `held_job` and `held_status`. On `done` run `collect-job <file>` and decide from what landed; on `pending` dispatch nothing for that turn and wait for the job-done wake. Never retry the dispatch.
- A wake reading an `active_job` in `job_markers` whose job sits in any other terminal state: decide — re-dispatch the same turn, escalate to the operator, or drop the turn and clear the marker. Deciding is mandatory: an uncleared marker never wakes on job-done again; a dead job never counts as having spoken.
- Read the stuck job's `response.json` before deciding: a job the sandbox blocked is the operator's (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.landing-playbook.md`).
- The sandbox-blocked question, recognised by its two options' meanings in any language (the path is granted, run the turn again / drop the turn): the turn is dispatched again only on the operator's tick of the first; a wake that finds it unanswered dispatches nothing for the turn.

**The operator wins over an in-flight pass.** The operator committed to the document after a job was dispatched: discard the pass — consume the stale jobs so they cannot re-fire — and re-plan against what the operator now says. For a main writer `collect-job` does this itself and reports it as a `failed` entry with `stale: true` (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.landing-playbook.md`, "A stale main answer").

**Selective respawn.** In the terminal phase, an operator commit touched one terminal's owned section — a tick on its question included: re-dispatch only that terminal. The phase stays `terminals`; the validator barrier does not re-open. Such a wake never goes to finalize: the writer's round folds the tick first, and the finalize verb refuses a terminal section that still holds a ticked question.

**Cancelling.** A turn overtaken by an operator edit or an answer: cancel it with `cancel-job` and clear `active_job` with `mark-job <file> writer --clear` in the same wake.

## 5. The command callout

**Conditional chapter** — `${CLAUDE_PLUGIN_ROOT}/references/lazy-review.commands-playbook.md`. The dispatch attaches it to every `command` job; on any other wake, read it when `parse-note`'s report shows a non-empty `> [!todo] #review/command` callout.

- `> [!todo] #review/command` is the operator's free-text channel into the loop, neither a checkbox nor inside the banner.
- A pending command runs on EVERY wake, first, whatever trigger woke you, and on an otherwise stuck document; it is also the operator's manual wake.
- The chapter carries when a command unfolds into a mini-plan, mid-command failure locking, and completion into `# History`; the mini-plan's shape is `lazy-core.markdown-dispatcher-callouts` § Command callouts.

## 6. Escalation and repair

Three kinds of breakage:

- **Mechanical** — an unclosed code fence, a deleted frontmatter `---`, edit-markup left open, an ownership tag mangled into unparseable text: run `repair-structure` first. `repaired` is the repair, carried by the wake's commit. `clean` or `unclassified`: the document is untouched; dispatch `doc_doctor` with `dispatch-writer <file> <doctor> --repair` and wait — the dispatch hands it the defect list as a hint (`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.dispatch-reference.md` § 4, "Extra context"). The operator is not involved.
- **Repairable but uncertain** — a key the schema does not know, a value outside a key's closed set, a mistyped `#expert/<name>/<section-id>` tag that turned an owned section into prose, a state that parses and still contradicts itself: do not guess — write a `[!question]` with concrete `- [ ]` options and stop on the document until the operator ticks one.
- **Not the coordinator's decision** — the document's content, whether a round counts as closed, what an operator edit means when it conflicts with an expert's work in flight: a question with options.
- None of the three is ever skipped silently: a document never falls out of the loop without a trace.

**The mechanical-attempt budget is judgement, not a counter.** No attempts counter exists or is wanted. Mechanical repair is exhausted when the same failure returns unchanged, a second repair reproduces the first one's output, or the doctor declares the file irreparable. One repair that changes nothing is evidence; two are a decision — escalate with a question naming what is broken and the options.

**Asking well.**

- Every question carries concrete `- [ ]` options — never an open-ended prompt.
- A question and its options are written in the document's language: a rule here gives each option's meaning and consequence, never its wording, and a later wake recognises an option by its meaning.
- Never invent a confirmation for something the rule layers settle; never re-ask a question they settled once.
- A question with options marks at least one `★`: zero recommendations means the question is malformed — rewrite it or drop it.
- Once its branch is applied, remove the answered block; the chosen option enters no `# History` line. Exception: a question about a finding against the operator's text (§ 3) — the writer folds it.

## 7. History

`# History` is one line per **landed round** of the document — the opening round included — composed by the coordinator and handed to `commit-doc --history "<line>"` in the wake that lands it; the verb places it under today's `#### <date>` day group through the core's `history-append`, never by your edit.

- "Awaiting operator" is no exemption: a round whose landing leaves no line has not been journaled.

**The section is bootstrapped, tagged, and terminal.**

- The entry verb (`start` / `submit`) creates the empty section at the end of the body: `#protected/review/history` as its first content line, then an explainer line as an HTML comment (`<!-- ... -->`, in the vault's language), owned by the entry verb, never one of the coordinator's lines. An earlier seeder's asterisk-italic explainer (`*...*`) is replaced by the comment on any later entry.
- The tag is the section's identity (recognition by tag, never title) and makes it persistent under the cross-plugin protected-section contract: it survives every pass, finalize included.
- Below the explainer: day groups, `#### <date>` then one `- ` bullet per line, oldest day first — the shape `lazy-core.markdown-dispatcher-callouts` § History sections fixes for every plugin, owned by the verb.
- Never create a second `# History`, never remove the tag or the explainer, never write a day heading or a bullet by hand. The section stays the document's last H1: bottom-positioned validation sections insert before it.

**What the line says.** What the document now says that it did not say before, or no longer says: content, in the document's own language and register.

**What it never says.** Who changed it, that a review happened, which round, which expert, which option a question was answered with, why a landing or a dispatch failed — no part of the process.

**An operator removal is named, never summarized away.** The state journaled includes content the operator took out — a deleted goal or thesis, a proposal turned down on a marked callout, a withdrawn section: the line names it recognizably, "the document no longer says X", X concrete enough that a later writer knows exactly what left. Writers treat such a line as a one-way door; a removal folded into "and two smaller changes" disarms it. It stays a content line — what changed, not who removed it.

**Shape.** One sentence, no date, no bullet — the verb adds both. Several unrelated changes in one landed round: name the most significant, mention the rest by count.

**Deriving it.** From the diff between the previous landing's commit and the current one, and the `# History` lines already present, so a new line repeats none. Read the document too: a line from the diff's mechanics alone narrates edits, which is process.

**A command is a line like any other.** A finished command produces one content line — what changed in the document because of it (Chapter 5); its mini-plan, step marks and every trace of how it ran never enter `# History`.

**Finalize is gated on the line.** A wake whose move is finalize checks `# History` first: the closing cycle landed a round and no line records it — write the line through `commit-doc --history`, in the same wake, before finalize. An empty `# History` on a finalized document is a coordinator failure, with no document-kind carve-out: the report journals (`code-report.md` / `test-report.md`) get their line exactly as a design does — what the journal now records that it did not before.

## 8. Wire formats (pointer)

This playbook owns no shape; where it seems to describe one, these sources win:

- **`${CLAUDE_PLUGIN_ROOT}/references/lazy-review.doc-review-protocol.md`** — the expert wire contract (`request.json`, `response.json`, the `source/` / `context/` / `result/` layout, section-ownership tags, edit-marker styles, the closed `outcome` set), named by every expert dispatch.
- **`lazy-core.markdown-dispatcher-callouts`** (lazycortex-core, in every coordinator job's bundle) — the shapes of the review's callouts: `[!question] #review/question` with its `- [ ]` options, `[!todo] #review/command` with its mini-plan marks, the `# History` section; the banner's `#review/<state>` forms are in `lazy-core.markdown-registry`. Edit-marker shapes the writers use are `lazy-core.markdown-edit-markers` and its per-style files. The `#review/*` set is closed; a callout outside it is an audit failure.
- **The verbs' own JSON output is their contract.** `parse-note`'s report defines what can be read, `set-key`'s refusal what may be written, `paint-banner` what the banner looks like in every state. Never hand-render markup a verb owns; never infer from this document a shape a verb would produce differently.

On a genuine disagreement: this playbook wins on what to DO, the protocol and the markdown parts on what a shape LOOKS LIKE, and a verb's actual behaviour over any description of it.

## 9. Cycling — recognising a loop before the daemon does

Semantic cycling — motion without progress — is yours to catch; long autonomous stretches are legitimate. Check on every wake, before acting, from what is in front of you: frontmatter counters, the fixture's git log, your previous closing commits and their subjects.

The signals, each sufficient on its own:

- **Same dispatch, unchanged cause.** The writer you are about to dispatch is the one you dispatched on your previous wake for this document, and the condition that justified it (the unanswered-question set, the section state) is byte-unchanged since.
- **Validation ping-pong.** `review_validation_round` has bumped twice with the validator raising a finding materially identical to one the writer already addressed.
- **Your own echo.** Your intended action equals your previous wake's (same verbs, same keys, same target) and no operator commit and no new expert payload landed between the two wakes.
- **The autorun cap.** Mechanical, checked only at the automatic approve (§ 3, "Autorun"), never on every wake, so a barrier already dispatched resolves first; it stops the run with `review_autorun: cap` and needs no question — the banner's stop line is the whole report.

Any of the first three signals:

- do not act the repeat;
- write a `[!question]` naming the repetition concretely — which action, how many times, what failed to change — with options meaning: retry once more; the operator changes the input; take the document out of review;
- during a running autorun, also set `review_autorun: question`;
- repaint the banner (`Action needed`) and commit; the coordinator-job marker is the watch worker's to clear once this job goes terminal.
- Never resolve a suspected cycle by trying harder.

The daemon's patch-id loop detector is the backstop beneath you: it halts on repeated identical commits.
