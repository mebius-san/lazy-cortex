---
chapter_type: faq
summary: "Answers to common questions about installing, configuring, and running the lazycortex-review document-review loop."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-review.install
  - lazy-review.configure
  - lazy-review.start
  - lazy-review.submit
  - lazy-review.status
  - lazy-review.stop
  - lazy-review.finalize
  - lazy-review.audit
source_sha: 3e31261a56aa1f45712991344ac83b0a90734838
surface_sha: 7bbecc2286f2485a7caeff169560584d8d894d3a340502cf68d8f130972b5fab
code_sha: 653d9ba088c3c057ade180e5ac161fde6a654fd8d695d81059ea724f17c31d7f
---
# Frequently asked questions

## What do I need before running `/lazy-review.install`?

`lazycortex-core` must be installed and configured first. The expert runtime, the daemon, and the `lazy.settings.json` schema all live there — `lazycortex-review` is a hard dependent. Run `/lazy-core.install` in the same repo, confirm the daemon is enabled (the review loop is entirely daemon-driven), then run `/lazy-review.install`.

---

## What routines does `/lazy-review.install` register, and does the daemon have to be running?

Three routines carry the review loop: `lazy-review.coordinator-watch` (the git-watch that turns a commit into a coordinator wake — one worker call per tick carrying every changed document, with a failing document reported back in a trailing `failed_paths` line so only it is retried), `lazy-review.collect` (the interval postman that takes in the result of a finished expert job and wakes the coordinator), and `lazy-review.sanitize` (a daily deterministic sweep that repairs lost writer and coordinator wakes, orphaned reviews, and markers on documents that have since vanished). All three are registered unconditionally, whatever the repo's daemon posture is — `/lazy-runtime.tick` fires the same interval, git-watch, and cron routines on a checkout with no daemon running, so withholding registration behind `daemon.enabled` would only leave the manual tick with less config to work from. If a routine is missing after install, re-run `/lazy-review.install` — Step 1 is idempotent and re-applies the seed.

---

## Does `/lazy-review.install` ask me to pick protocols for the coordinator routine?

No. `lazy-review.coordinator-watch` carries one mandatory protocol, attached automatically with no prompt: the coordination playbook the woken coordinator reasons from. Install also seeds `review.protocols` with `lazy-core.markdown-dispatcher-callouts` and `lazy-core.markdown-prose`, which apply to every writer job. The coordinator is a system expert, so its protocol set is fixed by design — install never offers optional protocols for its routine. If you want to attach an extra protocol to the routine yourself, run `/lazy-routine.offer-protocols` directly; that skill is the operator-facing channel for it, not an install sub-step. (`lazy-review.collect` and `lazy-review.sanitize` take no protocols; neither dispatches an agent.)

---

## Do I need to add anything to `.gitignore` after installing?

The runtime writes operator-private state into `.experts/` (job queue, trackers, subprocess locks) and tick logs under `.logs/lazy-review/`. Both trees are typically not for version control. `/lazy-review.install` prints the recommended lines but never touches `.gitignore` itself — add them by hand:

```
.experts/
.logs/lazy-review/
```

---

## I updated the plugin. Is there anything to do besides `/lazy-review.install`?

Run `/lazy-core.setup`. It runs every plugin's install and then the pending migration steps, which install alone does not do. Two steps matter for reviews that were set up earlier. One renames the round-by-round section of spec catalog documents with an open review from `# History` to `# Review log`. The other widens the filter of an existing `lazy-review.coordinator-watch` routine, so that a commit in a part of a split document wakes the review. Without it, an answer you write in a part wakes nobody.

---

## What happens if my vault's `review-callouts.css` conflicts with a shipped update?

`/lazy-review.install` syncs the `review-callouts.css` snippet into `<vault>/.obsidian/snippets/` non-destructively: a missing or byte-identical snippet is written silently, and a local edit that lands in a different region than the shipped change merges silently too. Only a genuine conflict — the same region edited both locally and in the shipped version — asks, offering `merge-shipped` (the shipped version wins for that region, your other edits are kept) or `keep-local` (your version wins for that region, the rest of the shipped delta still applies).

When install runs through a path with no operator to ask — an unattended rollout across several repos, for example — it cannot stall on that question. It keeps your local region, applies the rest of the shipped delta, and names the file so you know to resolve it. Re-run `/lazy-review.install` yourself afterwards (interactively) to answer the conflict directly.

---

## What does `/lazy-review.configure` actually ask me?

The wizard collects the things the plugin cannot derive on its own: which file globs belong to this review class and the short identity token that names it (e.g. `design`, `request`), which experts act as main writers, which additional sections (validation or terminal) to add and who owns them, and which edit-marker style to use (`simple`, `diff`, `criticmarkup`, or `html`). Every value already persisted in `lazy.settings.json` is reused silently — re-running the wizard on a fully-configured class re-validates without asking a single question. A class may also carry a `protocols` list attached automatically by the plugin that owns the document kind; the wizard never asks about it and always preserves whatever is on record. The same goes for a class's `report` key: a class marked `report: true` reviews reports on finished work as a discussion that closes on an `accept` or `fix` decision rather than an approve. The plugin that owns the document kind seeds it, and re-running the wizard on that class keeps it. The `source_verdicts` key works the same way: a class carrying `source_verdicts: true` lets a validator answer that the document under review is right and the validator's own document is wrong. The review then closes as `sent-to-source` instead of asking the document to change, and only the sections of the validators that said so stay, so whoever handles the document knows which documents must take its variant in first. The wizard never asks for it, the plugin that owns the document kind seeds it, and re-running the wizard keeps a recorded value. Without the key, or with any value other than `true`, every validator keeps to findings against the document itself.

---

## Can a review class be scoped to one product, and what happens if two classes overlap?

Yes. A token of the form `<type>@<product>` (e.g. `design@my-widget`) scopes a class to one product's documents of that type. When two such classes could both match the same document — a nested product and its ancestor each configuring their own class for the same type — the one whose globs anchor on the most leading literal path segments wins, because that is always the more specific, innermost product's class. The order the classes were added in `lazy.settings.json` only breaks a tie between two classes anchored at the same depth, and it is the whole matcher for a document that carries no type at all.

---

## What is the difference between `/lazy-review.start` and `/lazy-review.submit`?

`/lazy-review.start` opens the document and sends it through the full loop beginning with the main-writer round. Use it when you want the expert to draft the first pass.

`/lazy-review.submit` opens the document and skips the main-writer round, landing it directly on the operator's Ready banner (two exceptions below). Use it when the document already has your edits in place and you want the review to assess the current text rather than re-draft it. The optional `--expert` flag pins a per-document main-writer override for the submit path.

Submitting starts a new review cycle: `review_approved` is reset to `false` whatever a stopped cycle left behind, and the commit carries a `Doc-Review-Phase: initial` trailer. Two exceptions to "straight to Ready". First, if the document carries a `[!todo]` callout with a non-empty body when you submit it (with or without the `#review/command` tag), the command is treated as the opening round's input, so the document enters in the writer state (`Waiting: writer` banner) and the coordinator carries the command out first. Second, a document of a report class (a class marked `report: true`) also enters the writer state: its banner reads "Waiting for the implementer's answer" with no decision box, any verdict recorded earlier (a stopped cycle's included) is cleared, and the implementer is dispatched to read the report and record its verdict. The two decision boxes, `accept` and `fix`, appear only once that verdict is recorded. You never see the Ready banner while a writer round is still owed.

Both operations are idempotent — re-running on an already-opted-in document is a no-op.

---

## `/lazy-review.start` or `/lazy-review.submit` answered `split first: <file>`. Did the review open?

No, not yet. The document belongs to the spec catalog (`lazycortex-specs`) and has outgrown its size limit. The catalog first divides it into parts and then opens the same review itself, so do not repeat the command. Without the spec catalog there is no size limit, and if the catalog cannot answer, the review opens as usual.

---

## How does review work for a document split into parts?

It is one review. A question stands in the file of the part it is about, so answer it or edit the text right there and commit; the review continues from that commit. You approve the whole document with a single tick on its main note. Finalize removes the review markup from the main note and every part in one commit.

---

## I changed the edit-marker style in `/lazy-review.configure`, but a document already under review still uses the old one. Why?

Because the style is pinned to the document, not read live from settings. The first time a document enters the loop — via `/lazy-review.start` or `/lazy-review.submit` — the class's `edit_marker_style` is copied into that document's own `review_marker_style` frontmatter key, and every later step of that cycle (dispatch, strip-markup, finalize) reads the pin instead of going back to `lazy.settings.json`. A settings change made mid-cycle therefore never reaches a review that is already open; it only takes effect on the next document that opts in fresh. Stopping and restarting the review does not change the pin either: `/lazy-review.stop` keeps it, and `/lazy-review.start` only fills in a pin that is missing. Once the review is finalized the pin is removed, so a later review of the same document takes the current setting.

---

## Can I pause review on a document without losing my progress?

Yes. Run `/lazy-review.stop <file>`. It first cancels the coordinator job and the expert job in flight on the document, so nothing lands into it afterwards. It then sets `review_active` to false and commits. The round, phase, approval state, and document body stay as they were, including `# Review log` and `# History`; only the autorun and skip-validation choices of the cycle are dropped. If a job cannot be confirmed cancelled, the stop is refused and the document is left unchanged. To resume, run `/lazy-review.start <file>` again and the review picks up from the same round, with the same `review_marker_style` pin.

---

## How do I check where a document is in the review cycle?

Run `/lazy-review.status <file>`. It prints a JSON record with `review_active`, `review_round`, `review_approved`, the current banner state, and the list of owned sections with their assigned experts. The call is read-only and never modifies the document.

---

## Can I drop a free-text instruction into a document under review?

Yes. Write it into a `> [!todo]` callout with a non-empty body and commit — the `#review/command` tag is optional, any `[!todo]` callout with text in it counts as a command. This is the operator's channel for redoing a round, asking for something out of band, or nudging a document that looks stuck. The coordinator treats a pending command as first business on its very next wake, whatever trigger caused that wake, and it runs even on a document with a turn in flight or a barrier held. It unfolds the instruction into a small numbered plan inside the same callout so you can see progress before it lands; when the whole chain finishes (or fails partway), the callout is cleared and one line is added to `# Review log` describing what changed. On a document of a report class, a command is treated as a remark instead: the writer answers how it would be carried out and does not carry it out.

---

## Where did the round-by-round history go?

While a review runs, one line per round is written into the `# Review log` section at the end of the document. Approval removes that section. What survives is `# History`, which holds only what was turned down or taken out, so that later writers and validators do not bring it back by accident. A document split into parts keeps this in `history.md` beside its main file. Earlier rounds remain in the git history of the document.

---

## The daemon finalized my document automatically. Can I also finalize manually?

Yes. `/lazy-review.finalize <file>` is the operator's hand-crank. It folds all edit-annotation markers into final text, strips the review banner and approve checkbox, removes system callouts and `# Review log` (the lines recording something turned down or taken out move to `# History`), and removes every `review_*` frontmatter key. It leaves one, `review_result`, as the record that the document cleared review: `approved`, or `approved-with-concerns` when you chose to skip validation and a validator's concern still stands. The commit carries a `Doc-Review-Phase: finalize` trailer. If the document is already in finalized shape the call is a no-op.

---

## `/lazy-review.finalize` refuses with `unfolded operator callouts remain in <file>`. What do I do?

The document, or one of its parts, still carries a `[!decision-candidate]` callout — ticked or not — a `[!todo]` command callout with a non-empty body, with or without a leftover `#review/command` tag, or a ticked question inside a terminal section (named `unfolded answer` in the refusal). Each one is unfinished business, and finalize will not ship it inside an approved document: nothing is written, and the refusal names every offending line so you know where to look.

A `[!decision-candidate]` is a call an expert made while producing code, data, or a report, carried into the document for you to accept or reject; ticking it is not the end of the story — the writer still owes a pass that folds your choice into the surrounding prose and removes the callout. If the candidate is already ticked, the writer simply never got that pass — reopen the document for another main-writer round (the same way an operator edit does) so it can finish the fold. If the candidate is unticked, it is waiting on you: tick `accept` or `reject`, or write your own reasoning underneath, and commit. An unfinished command mini-plan means the coordinator's own instruction-unfolding is still mid-flight; give it another wake (a commit is enough) to complete before finalizing. An unfolded answer means the terminal writer has not yet worked your tick into its section, so let it take that turn first.

Never delete the callout by hand to get past the refusal — that discards the decision instead of recording it, and the document loses the trail of what was actually chosen.

---

## `/lazy-review.finalize` refuses with `line(s) of an old journal are not sorted`. What do I do?

The review of this document began before the log and the history were separated, so its old lines still mix every round with what was turned down. Nothing is changed by the refusal. The coordinator sorts these lines first thing on its next wake, so give the document a wake (a commit is enough) and finalize again.

---

## `/lazy-review.audit` is reporting `expert_<name>_missing FAIL`. How do I fix it?

A review class references an expert name that is not registered in the top-level `experts` dict in `lazy.settings.json`. Run `/lazy-review.configure` to add the missing expert, or remove the class member that references it. Never edit `lazy.settings.json` directly for this — the configure wizard writes the file with the correct shape and re-runs the audit at the end.

---

## `/lazy-review.audit` reports `settings_present FAIL`. What does that mean?

The audit script could not find `.claude/lazy.settings.json`. Run `/lazy-review.install` first to create and seed it, then re-run the audit. Note that the audit reads the merged settings — the tracked `.claude/lazy.settings.json` with the local overlay `.claude/lazy.settings.local.json` merged on top — so a class or expert defined only in the local overlay counts as configured.

---

## `/lazy-review.audit` reports `watch_root_coverage FAIL`. What does that mean?

A review class's `paths` glob can match documents that sit outside `review.watch_root`. The coordinator's git-watch routine only sees commits under that one root, so a commit to a document the class covers but the root doesn't reach never wakes the coordinator — the review stalls with no error, no banner change, nothing to point at. Re-run `/lazy-review.install`: every run widens `review.watch_root` to the common root covering the current `review.watch_root` value and every class's `paths` glob, then rewrites the watch routine's `path_filter` to match. Widening only ever grows the root, never narrows it, so re-running is safe even with classes already configured and in flight. `/lazy-review.configure` performs the same widening at the end of its own Phase 5, so adding a class through the wizard also keeps the watch current without a separate install run.

---

## `/lazy-review.audit` reports `override_glob_depth WARN`. What does that mean?

A product-scoped `<type>@<product>` class carries a glob that fixes the asset's depth in the path — so an asset that sits at the product root, or one nested deeper than the glob expects, falls outside the class and loses that product's own experts. This is a class configuration drift rather than a missing setting, and fix the class's `paths` through `/lazy-review.configure` (a `**` segment below the product root reaches every depth).

---

## `/lazy-review.audit` reports `validator-when-shape FAIL`. What does that mean?

A validation slot carries a `when` key — the plain-words condition under which the coordinator wakes that validator — and its value is empty or not a string. `/lazy-review.configure` never asks for `when`; it is the one optional slot key you write yourself, which is why a malformed value can slip in. As the audit's own guidance says, give the slot a non-empty string condition, or remove the key so the validator wakes as it did before, then re-run `/lazy-review.audit`.

---

## `/lazy-review.audit` reports `when-not-allowed FAIL`. What does that mean?

A `when` condition sits on a slot that cannot carry one: a terminal slot or a main writer. Only validation slots may have it, because it decides when a validator is woken and the other roles have no such choice to make. Remove the `when` key from the terminal slot or main writer — or, if you meant to gate a validator, move the condition onto that validation slot as a non-empty string — and re-run `/lazy-review.audit`.

---

## Can I change the edit-marker style after configuring a class?

`/lazy-review.configure`'s style question is read-first: it only asks when nothing is on record for `review.edit_marker_style`, so re-running the wizard on a class that already has a style just reuses it silently — there's no prompt to pick a different one. There is currently no configure flow for changing an already-set style; the wizard is still the correct entry point for everything else about the class (globs, writer groups, sections), just not for revisiting this one value. Note that even a settings-level style change only ever reaches documents that have not yet entered review — see the pinning question above for why an open review keeps its own copy.

---

## Where do run logs land?

None of the review skills writes a run log of its own. The background runtime still writes its tick logs under `.logs/lazy-review/`, and each skill that changes a document records the change in its commit.
