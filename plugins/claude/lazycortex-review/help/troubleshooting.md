---
chapter_type: troubleshooting
summary: "Common failure modes across lazycortex-review skills — symptoms, likely causes, and fixes."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Diagnostic flowchart"
  request: "Decision tree routing on observed symptom. Top-level branches: install/bootstrap failures (settings missing, permission error, malformed JSON), configure failures (audit FAIL after wizard, section-id loop), start/submit problems (file not opted in, no-op on re-run when unexpected), status reporting nothing useful, stop/resume confusion, finalize blocked or partial, audit FAIL findings. Each leaf names the troubleshooting entry that resolves it."
  kind_hint: decision-tree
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
# Troubleshooting

## `/lazy-review.install` fails with a permission error on `.claude/lazy.settings.json`

**Symptom**: Step 1 exits with an OS permission error, something like `PermissionError: [Errno 13] Permission denied: '.claude/lazy.settings.json'`.

**Likely cause**: The file or its parent `.claude/` directory is owned by a different system user — often from a previous install run under `sudo` or from a file copy that changed ownership.

**Fix**: From your terminal, fix ownership with `chown` on the `.claude/` directory so your current shell user has write access. Then re-run `/lazy-review.install`.

---

## `/lazy-review.install` Step 1 is refused over `.claude/lazy.settings.json`

**Symptom**: Step 1 prints `status: "refused"` naming `.claude/lazy.settings.json`, with a parse error in `reason`, and the file is left untouched.

**Likely cause**: The settings file was hand-edited and is now syntactically invalid JSON.

**Fix**: Open `.claude/lazy.settings.json` and repair the syntax error (a missing comma, an unclosed brace, or a trailing comma after the last key are the usual culprits). Then re-run `/lazy-review.install`.

---

## `/lazy-review.install` reports (or widens) `review.watch_root` to `.`

**Symptom**: Running (or re-running) `/lazy-review.install` shows `review.watch_root: "."` in the report — the coordinator's git-watch is scoped to the whole repo instead of a narrower doc subtree, even on a repo where it used to be narrower.

**Likely cause**: `review.watch_root` has to cover every review class, and install recomputes it on every run rather than only when migrating an old routine. A class `paths` glob that does not contain `**` is right-anchored and matches at any depth — `requests/*.md` also matches `specs/requests/x.md` — so a glob like that reduces to root `.` regardless of where the matching files actually sit. The recorded root is then the common directory across the current value and every class's own root, and it only ever widens: one such glob (or several class roots sharing no common literal directory) is enough to pull the whole watch out to `.`.

**Fix**: This isn't necessarily broken — a broad `path_filter` stays cheap because the coordinator watch also filters on frontmatter (`review_active`, or the owner key a part of a split document carries), so widening by itself costs little. If you want a narrower root, rewrite the offending class's `paths` glob to anchor with `**` at the subtree it should cover (for example `requests/**/*.md` instead of `requests/*.md`) via `/lazy-review.configure`, then set `review.watch_root` in `.claude/lazy.settings.json` by hand to that subtree — install and configure only ever widen the root, never narrow it. A hand-set narrower value holds only as long as every class still resolves inside it; install re-widens it the moment a class glob reaches outside again.

---

## Review callouts render as plain Obsidian callouts after install

**Symptom**: The Waiting banner, the `[!todo]` command callouts and the `#review/question` callouts all look identical — no distinct colour or icon.

**Likely cause**: The install report says which of four cases you are in. `no-vault` means this repo has no `.obsidian/` directory. `deferred-no-obsidian` means `lazycortex-obsidian` is not installed, so the snippet was copied but not enabled. `refused` means the vault's Obsidian config does not parse, so it was left untouched and the `reason` names the error. `enabled` means the snippet was switched on while Obsidian was running and the app has not picked up the change. Review works in all four cases, only without the distinct styling.

**Fix**: For `no-vault`, there is nothing to fix. For `deferred-no-obsidian`, install `lazycortex-obsidian` and re-run `/lazy-review.install`. For `refused`, repair the config file the `reason` points at and re-run. For `enabled`, reload the vault, or click the reload icon next to `review-callouts` in Settings → Appearance → CSS snippets.

---

## `/lazy-review.install` keeps my old review-callouts snippet after an unattended install run

**Symptom**: After running install through an unattended flow (for example a cross-repo rollout that drives install with no one at the keyboard), the `review-callouts.css` snippet in the vault still has your old customisation instead of the newer shipped version, and the report names the file as `kept-local-unattended`.

**Likely cause**: Your local copy of `review-callouts.css` and the shipped update touch the same region, which normally makes Step 5.6 ask you which version should win. An unattended run has nobody to ask, so it resolves the conflict deterministically by keeping your local region and applying the rest of the shipped delta, rather than stalling forever.

**Fix**: Run `/lazy-review.install` yourself, interactively, in this repo. It detects the same conflict and this time asks you to pick `merge-shipped` (shipped wins for the conflicting region) or `keep-local` (your edits win); either way the non-conflicting part of the shipped update still lands.

---

## `/lazy-review.configure` aborts with "run `/lazy-review.install` first"

**Symptom**: Phase 1 of the configure wizard immediately exits with the message *"run `/lazy-review.install` first"*.

**Likely cause**: `.claude/lazy.settings.json` does not exist — the per-repo bootstrap has not been run in this checkout.

**Fix**: Run `/lazy-review.install` to create the settings file and seed the default `review.classes` block. Then re-run `/lazy-review.configure`.

---

## `/lazy-review.configure` stops at the write with `status: "refused"`

**Symptom**: Phase 5 prints `status: "refused"` with a `reason`, and the wizard stops without writing the class.

**Likely cause**: Either `.claude/lazy.settings.json` does not parse, or the collected class document was malformed. The `reason` names which.

**Fix**: If the settings file does not parse, repair its JSON syntax. Otherwise re-enter the wizard. Then re-run `/lazy-review.configure`.

---

## `/lazy-review.configure` audit reports FAIL after the wizard completes

**Symptom**: Phase 5 invokes `/lazy-review.audit` and it returns FAIL — typically `expert_<name>_missing` — even though the wizard appeared to complete normally.

**Likely cause**: A class was written referencing an expert name that does not appear in the top-level `experts` dict in `lazy.settings.json`. This happens when the expert display name picked in the wizard does not match any registered expert key.

**Fix**: Run `/lazy-review.configure` again. The wizard is read-first and will only re-ask values that are missing or inconsistent. Adding the missing expert entry, or removing the stale class reference, brings the audit back to PASS.

---

## Section-id prompt in `/lazy-review.configure` keeps re-asking

**Symptom**: When adding a section, the wizard re-asks the section-id question in a loop without accepting any input.

**Likely cause**: Either the entered id does not match `^[a-z][a-z0-9_-]*$` (contains uppercase, spaces, or starts with a digit), or the id is already taken by another section in the same class.

**Fix**: Enter a lowercase alphabetic string with only lowercase letters, digits, hyphens, and underscores — for example `final_check` or `routing`. The id must start with a letter, and it must be unique across both the validation and the terminal sections of the class. The wizard shows the sections collected so far in this run, so pick an id that is not among them or among those the class already records.

---

## `/lazy-review.start` appears to do nothing (no commit, no banner)

**Symptom**: Running `/lazy-review.start <file>` reports the file as already opted in (`changed=False`) or makes no visible change.

**Likely cause**: The document already has `review_active: true` in its frontmatter. `start` is idempotent — it does nothing when the document is already in the review loop.

**Fix**: Run `/lazy-review.status <file>` to confirm the current state. If the document is already active, nothing needs to start. If you want to park it, run `/lazy-review.stop <file>`; a later `/lazy-review.start <file>` then resumes at the round and phase it was stopped in rather than at round 1 (see the stop-and-restart entry below). If the output says `split first` instead, see the next entry.

---

## `/lazy-review.start` or `/lazy-review.submit` answers `split first` and opens no review

**Symptom**: The command prints `split first: <file>`. No banner appears and nothing is opted in, with or without `--no-commit`.

**Likely cause**: The document belongs to a `lazycortex-specs` catalog and has outgrown its size limit. It is divided into parts before any review opens. A review that is already running or was stopped is never held back this way.

**Fix**: Do not repeat the command. The spec catalog queues the split, the document's author chooses the parts, and the catalog then opens the same review by itself.

---

## `/lazy-review.submit` doesn't skip straight to the operator — a main writer fires anyway

**Symptom**: After `/lazy-review.submit <file>`, instead of landing directly on the operator's Ready banner, a main-writer round fires on the next wake.

**Likely cause**: There are three usual reasons. First, the document, or one of its parts, carried a `[!todo]` command callout with a non-empty body when it was submitted, with or without a `#review/command` tag. `submit` does not skip past an open command: the command is the opening round's input, so the document enters in the writer state with an empty `review_main_done` and a `Waiting: writer` banner, and the coordinator's first wake carries the command out. Second, the document belongs to a report class (`report: true`). `submit` does not skip the writer round for it either: the document enters the same writer state, its banner reads "Waiting for the implementer's answer" with no decision box, any verdict recorded earlier (a stopped cycle's included) is cleared, and the first wake sends the implementer to read the report and record its verdict. The two decision boxes appear only once that verdict is recorded. The Ready banner is never shown while a writer round is owed. Third, `submit` pre-fills `review_main_done` with the class's `experts.main` list as it stood at submit time, then advances the document straight to the operator's turn. Every wake, though, re-evaluates who is still pending against the class's *current* `experts.main` order minus the names already recorded in `review_main_done`. If the class was reconfigured after this document was submitted — a main writer added, or the chain extended with a new name — that added writer isn't in the stale seed, so it counts as pending and its round fires.

**Fix**: Run `/lazy-review.status <file>` to see which owner is currently active. If an open command callout caused it, let that writer round finish; the document then lands on the Ready banner. If the document is of a report class, let the implementer's round finish and record its verdict; the decision boxes then appear and nothing is wrong. If a class change is what caused this, either let the newly-added writer's round complete — the document lands on the operator's Ready banner once its payload is in — or run `/lazy-review.configure` to remove that writer from the class if it shouldn't apply to documents already in flight.

---

## `/lazy-review.status` shows an inactive document with round 0

**Symptom**: `/lazy-review.status <file>` outputs `"review_active": false`, `"review_round": 0`, `"banner": null` and an empty `owners` list.

**Likely cause**: The document is not in the review loop and carries no `review_round`. It was never opted in, or its last cycle was finalized.

**Fix**: Run `/lazy-review.start <file>` (or `/lazy-review.submit <file>` if you want to skip the opening writer pass) to open a review. Re-run `/lazy-review.status <file>` afterwards to confirm. A `file not found` message instead means the path is wrong.

---

## `/lazy-review.stop` stops the document but a later `/lazy-review.start` shows round 1

**Symptom**: After stopping and restarting a document, `review_round` reads 1 instead of continuing from where it was.

**Likely cause**: Not a reset — `start` seeds `review_round` and `review_approved` **absent-only**, and `stop` flips `review_active` alone, leaving both keys standing. A stopped document therefore resumes at its preserved round. Reading 1 means the keys were genuinely gone when `start` ran: the document had been finalized (finalize unsets every `review_*` key but `review_result`), or the frontmatter was hand-edited between the two calls.

**Fix**: Nothing, when the document was only stopped — it already resumed. After a finalize, round 1 is correct: the previous cycle closed and this is a new one. If you deliberately want to re-enter at a later round, set `review_round` in the frontmatter before running `start`; the absent-only seeding will honour it.

---

## `/lazy-review.finalize` exits with `already finalized`

**Symptom**: Running `/lazy-review.finalize <file>` prints `already finalized: <file>` and makes no commit.

**Likely cause**: The document is already in finalized shape — its frontmatter carries no `review_*` key but `review_result` (finalize unsets them rather than writing them false), and all review-loop scaffolding (banner, approve checkbox, system callouts) has already been stripped in a previous finalize run.

**Fix**: No action is needed. If you believe the document was not fully finalized, run `/lazy-review.status <file>` to check the current frontmatter state. If `review_active` is still `true`, the file is still in the loop and `/lazy-review.finalize` should proceed normally — re-run it.

---

## `/lazy-review.finalize` refuses with `unfolded operator callouts remain`

**Symptom**: Running `/lazy-review.finalize <file>` exits without writing anything, printing something like `refused: unfolded operator callouts remain in <file> (line N: decision-candidate, …)`. For a document split into parts, the file named may be a part.

**Likely cause**: The body of the document or of a part still carries one of three things. The first is a `[!decision-candidate]` callout, ticked or not. The second is a `[!todo]` command callout with a non-empty body, with or without a leftover `#review/command` tag (`open command`). The third is a `[!question]` with a ticked option inside a terminal section (`unfolded answer`). Each means an answer or a command that nobody has worked into the text yet.

**Fix**: Do not delete the callout by hand to force finalize through — that loses the record of the decision. For an unticked candidate, tick the option you want inside the callout and commit, the same way you answer a `[!question]`. For an open command, let the review carry it out, or close it out yourself. For a ticked candidate or an unfolded answer, the writer still owes the fold. A manual refusal starts no round, so if nothing moves, write an instruction to fold it in a `[!todo]` callout and commit. Re-run `/lazy-review.finalize <file>` once the round has landed.

---

## `/lazy-review.finalize` refuses because an old journal is not sorted

**Symptom**: Finalize exits without changing anything and prints `refused: N line(s) of an old journal are not sorted in <file> (sort-journal)`.

**Likely cause**: The document is under review and carries a journal written by an earlier release. Such a journal mixes the record of every round with what was turned down or taken out. Somebody has to mark which lines stay before the review can close.

**Fix**: The review coordinator sorts the journal as the first thing on its next wake. Wake it by writing an instruction in a `[!todo]` callout and committing, or run `/lazy-review.start <file>` first if the review is stopped. After that round lands, re-run `/lazy-review.finalize <file>`.

---

## `/lazy-review.finalize` commits but edit-annotation markers remain in the text

**Symptom**: After finalize commits, the document still contains `~~old~~`, `{++ new ++}`, or similar edit-marker syntax in the body.

**Likely cause**: A document's edit-marker style is pinned into its `review_marker_style` frontmatter field when `/lazy-review.start` or `/lazy-review.submit` opens it. Finalize folds the markup by that pin, and falls back to the project's `review.edit_marker_style` setting when the pin is absent. Markers in another style stay in the text. The setting is one for the whole project, not one per class, and `/lazy-review.configure` keeps a value that is already recorded.

**Fix**: The finalize commit removes the pin together with the other review keys. Either delete the leftover markers from the text, or revert the finalize commit with git, set `review_marker_style` in the document's frontmatter to the style the markers really use, commit, and re-run `/lazy-review.finalize <file>`. Before closing other documents that are still in review, compare their pin with the markers in their body.

---

## `/lazy-review.audit` reports `settings_present FAIL`

**Symptom**: Running `/lazy-review.audit` returns a FAIL finding with check `settings_present` and a message like "settings file not found".

**Likely cause**: `/lazy-review.install` has not been run in this repo, so `.claude/lazy.settings.json` does not exist. The audit reads the merged settings (the tracked file with `.claude/lazy.settings.local.json` laid over it) and writes nothing, so every finding comes with its own repair route.

**Fix**: Run `/lazy-review.install` to create and seed the settings file. Then re-run `/lazy-review.audit`.

---

## `/lazy-review.audit` reports `expert_<name>_missing FAIL`

**Symptom**: Audit returns FAIL with check `expert_<name>_missing` — a class references an expert name that is not in the top-level `experts` dict.

**Likely cause**: A class was configured referencing an expert that was never registered in the experts registry, or the expert entry was deleted after the class was created.

**Fix**: Run `/lazy-review.configure` to re-enter the wizard and supply the missing expert, or to remove the class member that references a non-existent expert. Audit will pass once every class reference has a corresponding `experts` entry.

---

## `/lazy-review.audit` reports `validator-when-shape FAIL` or `when-not-allowed FAIL`

**Symptom**: Audit returns FAIL with check `validator-when-shape` or `when-not-allowed`, naming a section expert in a review class.

**Likely cause**: A validation slot can carry an optional `when` key — a condition in plain words under which the coordinator wakes that validator. The configure wizard never asks for it; it is the one value written into the settings by hand, so a mistake there is easy to make. `validator-when-shape` means the `when` value is empty or is not a string. `when-not-allowed` means `when` sits on a slot that cannot take it: a terminal slot or a main writer. Only validation slots accept it.

**Fix**: For `validator-when-shape`, set the validator's `when` to a non-empty string describing the condition, or remove the key so the validator wakes unconditionally. For `when-not-allowed`, remove the `when` key from the terminal slot or main writer it was placed on; if the condition was meant to gate a validator, move it to that validation slot. Then re-run `/lazy-review.audit` to confirm the FAIL clears.

---

## `/lazy-review.audit` reports `watch_root_coverage FAIL`

**Symptom**: Audit returns FAIL with check `watch_root_coverage`, naming a class whose `paths` glob can match documents outside `review.watch_root`.

**Likely cause**: A class was added, or its `paths` glob was widened by hand or through `/lazy-spec.product-config`, after `review.watch_root` was last computed — so the recorded root no longer covers everything the class matches. The coordinator's git-watch only scans commits under `review.watch_root`; a document the class reaches but the watch does not never wakes the coordinator, so review stalls on it silently, with no error at commit time.

**Fix**: Re-run `/lazy-review.install` — every run recomputes `review.watch_root` as the common directory across every class's own glob root, and only ever widens the recorded value, so it will pull the root back out to cover the class that escaped it. Then re-run `/lazy-review.audit` to confirm the FAIL clears.

---

## `/lazy-review.audit` reports `override_glob_depth WARN`

**Symptom**: Audit returns a WARN finding with check `override_glob_depth`, naming a product-scoped `<type>@<key>` class.

**Likely cause**: A product-scoped review class's `paths` glob was written without `**`, so it fixes the asset's depth below the product's `spec_path`. An asset sitting at the product root, or nested deeper than the glob expects, falls outside the class and loses that product's own expert chain.

**Fix**: Run `/lazy-review.configure` and fix the class entry's `paths` so it carries a `**` segment below the product root, which reaches an asset at any depth. Then re-run `/lazy-review.audit` to confirm the WARN is gone.

---

## Expert jobs are dispatched but never drain from the queue

**Symptom**: `/lazy-review.status <file>` shows the document is active and waiting, but no expert round fires — the banner stays "Waiting" indefinitely.

**Likely cause**: `/lazy-review.install` registers the `lazy-review.collect` / `lazy-review.coordinator-watch` / `lazy-review.sanitize` routine trio unconditionally now, regardless of the project's daemon posture — so a missing registration is no longer the explanation. What actually drains the queue is either the `lazycortex-core` runtime daemon ticking on its own, or `/lazy-runtime.tick` being run by hand on a checkout with no daemon.

**Fix**: Run `/lazy-review.status <file>` to confirm the document is genuinely stuck rather than mid-round. If this project runs the daemon, `/lazy-runtime.preflight` reports what is stopping it. If this project has no daemon, expert jobs and routine wakes only advance when something calls `/lazy-runtime.tick` — run it by hand, or set up a recurring trigger for it.

---

## A commit in a part of a split document wakes nobody

**Symptom**: You answer a question or write a command in a part of a split document and commit it, and no round starts.

**Likely cause**: A part never carries `review_active`, only the name of the document it belongs to. The `lazy-review.coordinator-watch` routine registered by an earlier release filters on `review_active` alone, and re-running `/lazy-review.install` does not rewrite the filter of an existing routine.

**Fix**: Run `/lazy-core.setup`. Its migration step adds the condition for parts to the watch and leaves your other conditions in place.

---

## Round lines stay in `# History` on a review that began before an update

**Symptom**: A document whose review was already open when you updated the plugin still keeps its round lines in `# History`, and has no `# Review log`.

**Likely cause**: The rounds are now recorded in `# Review log`, which the approval removes, while `# History` keeps only what was turned down or taken out. A review that began before the change needs its section renamed.

**Fix**: Run `/lazy-core.setup`. Its migration step renames the section in every spec-catalog document with an open review and leaves the lines as they are. A document outside the catalog gets its log from the review itself on the next wake.

---

## Diagnostic flowchart

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  whereDidItFail{Where did it fail?}

  installBootstrap[See the matching troubleshooting entry below.]
  configure[See the matching troubleshooting entry below.]
  startSubmit[See the matching troubleshooting entry below.]
  statusCheck[See the matching troubleshooting entry below.]
  stopResume[See the matching troubleshooting entry below.]
  finalizeAudit[See the matching troubleshooting entry below.]

  whereDidItFail -->|install / bootstrap| installBootstrap
  whereDidItFail -->|configure| configure
  whereDidItFail -->|start / submit| startSubmit
  whereDidItFail -->|status| statusCheck
  whereDidItFail -->|stop / resume| stopResume
  whereDidItFail -->|finalize / audit| finalizeAudit

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class whereDidItFail guard
  class installBootstrap success
  class configure success
  class startSubmit success
  class statusCheck success
  class stopResume success
  class finalizeAudit success
```
