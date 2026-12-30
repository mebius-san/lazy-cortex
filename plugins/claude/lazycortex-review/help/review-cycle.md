---
chapter_type: block
summary: "Control the full lifecycle of a document under review — opt in, track state, pause, and seal the result in one auditable commit chain."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Document lifecycle"
  request: "State diagram of a document moving through the review loop: not-active → active (via start or submit) → stopped (via stop, resumable) → active again (via start) → finalized (via finalize); status is a read-only probe at any active state"
  kind_hint: state
source_skills:
  - lazy-review.start
  - lazy-review.submit
  - lazy-review.status
  - lazy-review.stop
  - lazy-review.finalize
source_sha: fc4ee0a2298f18bad99e847d478264e23ecfe0e0
surface_sha: d0bd79f879be62c5c21f48d2f148493ce13dab519b869703ad247b3ceca7032d
code_sha: 298407cead36b728dbe433c52dad7d0ceaf23a477f042bb45c1d55cc7fc221b4
---
# Review cycle

The five verbs in this block are the operator's handles on a document that lives inside a review loop. Together they answer one practical question: "where is this document right now, and what do I do next?" You opt a document in with `/lazy-review.start` or `/lazy-review.submit`, check its state at any time with `/lazy-review.status`, pause the loop cleanly with `/lazy-review.stop`, and seal the finished document with `/lazy-review.finalize`. Every transition is its own commit, so the full lifecycle is auditable from the repo log. `start` and `stop` commit under your git identity. `submit` and `finalize` commit under the review bot identity (`lazy-review@bot.invalid`), so the log shows which steps were yours and which the review machinery took.

The review loop itself — dispatching expert jobs, splicing suggestions, advancing rounds — is handled by the daemon running in the background. These five verbs are the entry and exit points you control directly; the daemon drives the middle.

## When you'd use this

- Opting a spec or RFC into review so the expert team picks it up on the next daemon tick.
- Skipping the opening writer round on a document whose revisions are already in the file and landing directly on the operator's Ready banner (a report-class document instead waits for the implementer's answer first).
- Checking at a glance whether a doc is still waiting, under review, or approved — without opening the file.
- Pulling a document out of the loop mid-round (for a break, a hard edit, or an indefinite hold) without losing its round state.
- Closing out a fully-approved document so it looks like an ordinary markdown file again, with its verdict and a `# History` of what was turned down or taken out.

## How it fits together

### Opening a review

You start the lifecycle with either `/lazy-review.start <file>` or `/lazy-review.submit <file>`. Both set `review_active: true` and put a banner above the first heading. A new document starts at `review_round: 1`, not approved. Both also pin `review_marker_style`, the edit-marker style configured at that moment, into the document's own frontmatter. Both clear the choices you made in an earlier cycle to skip validation or to run without stops.

Both add an empty `# Review log` section at the end of the document if it has none. A short explainer in the vault's language sits under the section tag, as an HTML comment. The log holds one line per round and lives only while the review runs.

The difference between the two verbs is the starting position. `start` hands the document to the opening main-writer expert first. `submit` marks that round as already done and advances the round counter past it, so the document normally lands directly on the operator's Ready banner. Use `submit` when you have already revised the document yourself and want the review to start from your read rather than a redundant writer pass. Submitting always begins a new cycle, so `review_approved` is reset to `false` whatever a stopped cycle left behind. The commit carries a `Doc-Review-Phase: initial` trailer. When an expert job submits its own draft, the commit carries that job's author identity instead of the bot's.

A submitted document does not always reach the Ready banner:

1. A document with a `[!todo]` command callout that has a non-empty body enters in the writer state (`Waiting: writer` banner), and the command is carried out first.
2. A document of a report class also enters in the writer state. Its banner waits for the implementer's answer and has no decision boxes, and any earlier verdict is cleared. The decision boxes appear once the implementer records a new verdict.
3. A document with an unanswered question or decision candidate shows that it needs your input.

Both verbs accept `--expert <name>`, a per-document override of the class's main writer. `submit` refuses an expert name that is not registered. It also refuses a document that matches no review class when you give no `--expert`.

If you use the spec catalog (`lazycortex-specs`), a spec document that has outgrown its size limit is split before its first review. The verb then reports `split first`, opens no review yet, and the catalog opens the same review after the split. Do not repeat the command.

### Checking state

`/lazy-review.status <file>` gives you a read-only JSON snapshot: `review_active`, `review_round`, `review_approved`, the current banner state, and the list of sections with their assigned expert owners. Nothing is written and nothing is committed. Run it any time you want to know what the daemon last touched.

### Pausing and resuming

If you need to halt the loop — to make substantial edits, hold the review, or park the document — run `/lazy-review.stop <file>`. The skill first cancels the work in flight on the document. It then sets `review_active: false`, drops your skip-validation and unattended-run choices, and commits. The round, phase, approval, banner and body stay as they were.

If a job cannot be confirmed cancelled, the stop is refused and the document stays unchanged. The message names the reason, so fix it and run `stop` again. If git refuses the stop commit, the document is restored, but jobs already cancelled stay cancelled. A job that had already finished is not cancelled, and its result is still collected.

When you are ready to resume, `/lazy-review.start <file>` re-enters from the same round and phase. It keeps the existing banner and paints a Waiting banner only if there is none. Calling `stop` on an already-stopped document changes nothing. Calling `start` on an already-active document normally changes nothing either, but it does clear an unattended-run or skip-validation choice you had made.

### Closing out

When every section is approved — either by the daemon completing its final round automatically, or by you deciding the document is ready — `/lazy-review.finalize <file>` closes the review. It does the following:

1. It folds all edit-annotation markers into the final text.
2. It strips the banner, the approval checkboxes and the system callouts, and it removes `# Review log`.
3. It moves the log lines that record something turned down or taken out into `# History`. A document split into parts keeps its history in `history.md` beside it, and the parts are cleaned in the same commit.
4. It removes expert-owned sections, except the class's terminal sections. If you chose to skip validation, a validation section that still holds a concern survives too.
5. It stamps `review_result` (`approved` or `approved-with-concerns`) and a status callout above the first heading.
6. It unsets every other `review_*` key and commits under the review bot identity with a `Doc-Review-Phase: finalize` trailer.

Note the difference from `stop`, which writes `review_active: false` and leaves the rest standing. `finalize` removes the keys outright, so a finalized document carries no `review_active` at all.

The verdict is stamped only when `review_approved` is true. `finalize` does not refuse an unapproved document: it still strips the review markup but records no verdict. For a document you have not approved, use `/lazy-review.stop` instead.

`finalize` refuses, and writes nothing, in these cases:

1. The body or a part still holds a `[!decision-candidate]` callout, ticked or not.
2. It holds a `[!todo]` command callout with a non-empty body.
3. A terminal section holds a question with a ticked option that its writer has not folded in yet.
4. A document under review carries an older journal whose lines have not been sorted.

The refusal names the file and what is left. A ticked candidate or question is waiting for a writer round to fold it in, and an unticked candidate is waiting for your choice. An unsorted journal has to be sorted by the running review first. Do not delete a callout by hand to get past the refusal.

A finalized document can enter review again. `start` or `submit` then clears the old verdict and status callout, and pins the edit-marker style configured at that moment.

## Common adjustments

- **Pin an expert per document** — pass `--expert <name>` to `/lazy-review.start` or `/lazy-review.submit` to override the class `experts.main` assignment for that file only. To change the class-level assignment for all future documents, run `/lazy-review.configure`.
- **Resume from a paused state** — after `/lazy-review.stop`, re-running `/lazy-review.start <file>` picks up from the preserved `review_round` and `review_approved` values. No manual frontmatter editing needed.
- **Hand-crank finalization** — normally the daemon fires finalization automatically once the final writer confirms. Run `/lazy-review.finalize <file>` directly if you want to close out the document yourself rather than waiting for the daemon tick.
- **Change edit-marker style** — each review reads the style pinned in its own `review_marker_style` frontmatter, so changing the setting never disrupts a review already in flight, including a stopped one you resume. Run `/lazy-review.configure` to change the style; it takes effect the next time a document opts into a new review.
- **Change section layout or writer assignments** — a document's `validation` / `terminal` sections and their expert owners come from its class definition, not from the per-document verbs above. Run `/lazy-review.configure` to add sections or reassign writers; the wizard is read-first, so re-running it on an already-configured class is quiet unless you're adding something new.

## Document lifecycle

```mermaid
%%{init: {'themeVariables':{'background':'transparent','transitionColor':'#000','transitionLabelColor':'#000','labelBackgroundColor':'#fff','edgeLabelBackground':'#fff','stateLabelColor':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','state':{'diagramPadding':5,'useMaxWidth':true}}}%%
stateDiagram-v2
  [*] --> notActive

  notActive --> active : /lazy-review.start or /lazy-review.submit
  active --> stopped : /lazy-review.stop
  stopped --> active : /lazy-review.start
  active --> finalized : /lazy-review.finalize
  finalized --> [*]

  note right of active
    /lazy-review.status (read-only probe)
  end note

  style notActive fill:#1e3a5f,stroke:#4a90e2,color:#fff
  style active fill:#1e5f3a,stroke:#4ae290,color:#fff
  style stopped fill:#5f4a1e,stroke:#e2a14a,color:#fff
  style finalized fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
```

## See also

- [install-and-audit](install-and-audit.md) — install the plugin, define review classes, and validate the configuration before starting your first review.
