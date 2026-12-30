---
name: lazy-review.doc-review-protocol
version: 22
routine_protocol_candidate: true
description: Markdown-document review protocol for lazycortex-review — minimal request/response contract for jobs dispatched to experts via lazycortex-core's expert runtime queue.
---
# doc-review protocol v22

Canonical contract for jobs dispatched to experts by the ``lazycortex-review`` dispatcher (or any other consumer producing doc-review-shaped jobs). The dispatcher enforces ownership-isolation in code (``reapply.py`` + ``body.py``); the agent does NOT need to self-police section boundaries — those are restored by reapply byte-for-byte. The dispatcher classifies each dispatch into a structural ``mode`` (see § Mode rules) that determines what bytes the dispatcher will accept back. Consumer-side state machine, banner vocabulary, finalize behavior, and approve-gesture flow are out of scope for this wire contract — they belong to the consumer that drives the dispatcher.

## Request shape (``request.json``)

```json
{
  "mode":                  "main | validation | terminal | history | repair",
  "role":                  "<free-form string from expert config>",
  "round":                 1,
  "source":                [{"path": "source/<file>"} | {"path": "<repo-relative path>", "root": "repo"}],
  "context":               [{"path": "<repo-relative path>", "root": "repo"}, ..., {"path": "context/<file>"}, ...],
  "result":                [{"path": "result/<file>"}],
  "edit_marker_style":     "simple | diff | criticmarkup | html",
  "decisions":             ["<repo-relative path>", ...],
  "history":               "<repo-relative path>",
  "parts":                 [{"path": "<repo-relative path>", "source": "source/<file>"}, ...],
  "guidelines":            ["<path>", ...],
  "report":                true,
  "may_fix_source":        true,
  "_target_file":          "<absolute path>",
  "expert":                "<expert name>",
  "section_id":            "<section id>",
  "section":               "<H1 title>",
  "position":              "top | bottom",
  "concerns": [
    {
      "group":            "<section-id>",
      "writer":           "<expert-name>",
      "section_h1_title": "<H1 title>",
      "content":          "<markdown body, ownership tag stripped>",
      "file":             "<part, relative to the document's folder>"
    }
  ]
}
```

Field notes:

- ``mode`` — closed enum, derived structurally by the dispatcher from the expert's bucket in config. The protocol's per-mode rules (§ Mode rules) describe what bytes the dispatcher will accept back from each mode. Independent of ``role``: two experts in the same bucket share a mode but may carry different roles.
- ``role`` — free-form string transported from the expert's config to the agent verbatim; the consumer plugin's class-configuration skill (``lazy-review.configure``) is the authoritative source of this value. The protocol does NOT enumerate values or assign semantics; the agent treats it as its own self-label and may branch on it (or ignore it). Ownership / IO contract is keyed on ``mode``, not ``role``.
- ``source[*]`` / ``context[*]`` — each entry's ``root`` says where its ``path`` starts. ``root: repo`` → the path is repo-relative: read the file from your working directory, as it stands when you run; nothing is copied into the job dir for it. No ``root`` → the path is relative to the job directory: the file was written into the job's ``source/`` or ``context/`` because its content exists in no repository file. A repository folder may itself be named ``source`` or ``context``; only ``root`` tells the two apart.
- ``source[0].path`` — points at the document the expert reads. For ``mode=main`` it is the **document body exactly as committed** — banner, ``# History``, ``# Review log``, foreign tagged H1 sections, gesture checkboxes, and unresolved edit markup all included. For ``mode=validation`` / ``mode=terminal`` the dispatching consumer supplies the **markup-resolved body** (every edit annotation folded to the text it proposes) — those experts judge the document's final state. In every writer mode the source carries **no frontmatter**: the frontmatter is machine state whose keys each have their own owner, and no writer's reply can change it (§ Frontmatter reserved keys). Only ``mode=repair`` reads the whole file, frontmatter included, because the structure it repairs spans it: its source is the reviewed document itself, ``root: repo``, read in place and never edited there — the repair is written to ``result/``. What comes back is still bounded by § Mode rules, and everything outside the mode's footprint is restored from the operator's prior state on reapply.
- ``context[0..N].path`` — auxiliary files (e.g. a prior revision, or a related document the class declares as context): repository files as ``root: repo`` entries, computed content as job-relative entries. Two repository files may share a basename; each is named by its own path. A consumer MAY stage additional materials here beyond what this protocol enumerates; the expert reads a file listed here when the decision at hand touches it, whether or not this protocol names it.
- ``result[0].path`` — relative to the job dir, points at the empty file the expert writes to when ``outcome=edited``. Writer modes (``main`` / ``validation`` / ``terminal`` / ``repair``) return body content this way. A ``mode=main`` writer may declare further ``result`` entries of its own in the response — see § Attachments; the request only ever names the one.
- ``edit_marker_style`` — names which annotation style is attached to the job. A ``mode=main`` job carries ``lazy-core.markdown-edit-markers`` (the rules common to every style) and exactly one style file, ``lazy-core.markdown-edit-markers-<style>``, in its ``config.json``; the agent follows the shape of that file (one source of truth for marker shape — no per-style template duplicated in the payload). Other modes carry no marker file. The dispatching consumer fills it from the document's pinned ``review_marker_style`` frontmatter (see § Frontmatter reserved keys), falling back to its settings only when the pin is absent.
- ``decisions`` — optional array of repo-relative paths pointing into the working tree: the decisions registry of the asset the document belongs to first, the owning product's second, each omitted when its file does not exist. The field is absent when neither exists and on ``mode=repair``. The two files share a basename, so the order is the only thing that distinguishes them and is fixed. The expert opens these paths in the working tree directly, as they stand when it runs; they are not copied into the job dir, and nothing under ``source/`` or ``context/`` corresponds to them.
- ``history`` — optional repo-relative path of the file that keeps the document's ``# History`` (§ What was turned down before). Present when the document is split into parts and the file exists; a document of one file carries the section in its own text instead, and the field is absent. Never present on ``mode=repair``. The expert opens it in the working tree directly.
- ``oversize`` — present on ``mode=main`` only, when a file of the document is above its size limit: ``[{"path", "size", "limit", "split"}]``, sizes in bytes (§ A file above its limit).
- ``parts`` — present only when the document is split into parts, and never on ``mode=repair``: one entry per part, with its repo-relative ``path``, and with ``source`` when the job carries the part's text (§ A document in parts).
- ``guidelines`` — optional array of paths, absolute or repo-relative: the guideline files of the writer's role that core could not cut into pieces. The expert reads each of them whole, in place. Every other guideline — the canon of the enabled plugins and the files of the product — reaches the expert as pieces, through the guidelines list its first message carries: the expert looks through the list and opens the fitting pieces before each part of the work (the runtime contract, "Your guidelines"). The field is absent when every file was cut and on ``mode=repair``.
- ``concerns`` — present only on ``mode=main`` dispatches AND only when at least one ``mode=validation`` section currently holds non-empty content. Each entry names one validation H1 section and carries its body (heading + ownership tag stripped). The main writer cannot edit the validation section content directly (the dispatcher restores it byte-for-byte on reapply); the field exists so the main writer's agent body has access to what the validator said. ``file`` names the part the section stands in; it is absent for a section of the document itself.
- ``report`` — present, with the value ``true``, only on a ``mode=main`` dispatch for a report (§ A report's main round); absent on every other dispatch. The field alone tells the writer the document is a report, whatever banner the source carries.
- ``_target_file`` — the absolute path of the reviewed document in the repository. Present on every dispatch.
- ``expert``, ``section_id``, ``section``, ``position`` — present on ``mode=validation`` and ``mode=terminal`` dispatches only; the payload is the only place the owned section is named.
- ``may_fix_source`` — present, as ``true``, only on a ``mode=validation`` dispatch whose document belongs to a class that lets its validators send their own document to be fixed; absent everywhere else (§ ``validation_verdict``).
  - ``expert`` — the dispatch name of the section-owning writer. Always present.
  - ``section_id`` — the id of the owned section. Always present.
  - ``section`` — the H1 title of the owned section. Absent when neither the dispatch nor the class names one; the section's title is then derived from ``section_id`` at landing.
  - ``position`` — ``top`` or ``bottom``. Absent when neither the dispatch nor the class names one; the section then lands at the bottom.

## Response shape (``response.json``)

The response envelope — ``outcome`` / ``result`` / ``error`` — is owned by ``lazy-core.expert-runtime-contract``; read it alongside this protocol. This protocol adds ``history_entry`` (see § ``history_entry`` shape), ``history_removed`` (see § ``history_removed``), ``plan_verdict`` (see § ``plan_verdict``) and ``validation_verdict`` (see § ``validation_verdict``) on top of it and declares its own values:

- ``outcome`` — ``edited | empty | error`` for a review-kind dispatch (``mode`` one of ``main`` / ``validation`` / ``terminal``); ``edited | error`` for a repair-kind dispatch (``mode == "repair"`` — a repair produces a parseable file or fails, there is no partial-progress ``empty``); ``summarized | noop | error`` for a history-kind dispatch (``mode == "history"`` — see `mode == "history"`).
- ``error.category`` — one of the three standard categories the runtime contract defines: ``logical`` (the input was invalid), ``transient`` (a queue or Claude-process crash), ``technical`` (a schema violation). This protocol introduces no categories of its own.

For ``outcome: "edited"`` the ``result`` array's FIRST entry is the job's own body content; on ``mode=main`` every further entry is an attachment (§ Attachments). Every writer mode (``main`` / ``validation`` / ``terminal`` / ``repair``) returns body content via ``result/<file>`` per its own footprint (see § Mode rules); ``mode=validation`` and ``mode=terminal`` write only the markdown body of the owned section — **no H1 heading, no leading tag line** — the dispatcher emits those itself. A result file is body-only. Should it open with a YAML frontmatter fence (``---\\n<keys>\\n---``), the dispatcher discards the fence and treats the remainder as the body; no key in it reaches the document (§ Frontmatter reserved keys).

## Mode rules

The dispatcher enforces ownership in code (`reapply.py` + `body.py`) keyed on the structural `mode` field. Each mode defines what bytes the dispatcher will read back from `result/<file>`, where they land, AND what content shape is expected inside those bytes — agent output outside the mode's footprint is silently dropped on reapply.

Agent-side persona / lens / phrasing live in the agent's own `.md` definition where one owns the mode; for the config-filled validation and terminal modes, the role-level lens in their own sections below is the shared baseline. Consumers wiring an expert into a mode are responsible for picking an agent whose behaviour matches the mode's contract.

### mode == "main"

Dispatcher reads the full document body from `result/<file>` and grafts it back excluding tagged H1 sections, `# History`, `# Review log`, banner, status callout, and approve checkbox (those are restored byte-for-byte from the operator's prior state). The document's first-level heading (the `# <title>` line — the document identity) is likewise restored from the operator's prior state when the writer omits it — a defensive guard, not a licence to drop it (Bug 105). The document's frontmatter is restored from the operator's prior state; nothing in the reply changes it (see § Frontmatter reserved keys). Receives `concerns` when at least one `mode=validation` section is non-empty. On a report one tagged H1 section is the writer's own and is not restored: the `#review/discussion` block, which the writer writes and returns (§ A report's main round).

The main writer owns the body's free prose. It rewrites paragraphs to address validator concerns and folds answered questions into the surrounding prose once resolved. Free prose, operator questions with answer options, and non-system commentary are the allowed shapes — the dispatcher-owned state blocks (the banner and its variants) are not authored by the main writer. The document's first-level heading (`# <title>`) is identity, not editable prose: the main writer MUST return it verbatim as the body's first line and never drop or rename it (dropping it strands downstream banner placement — Bug 105).

**Operator-question invariant (MANDATORY for every operator question the writer emits, this mode and any other).** A question to the operator MUST carry answer options, or the dispatcher never sees the answer — ticking an option is the only answer signal a consumer can detect. When the writer wants free-form clarification instead, it writes the prompt as plain body prose, not as a question block. Whether a question also carries the escape row `- [ ] other — my answer in prose below` is the writer's judgement per question: add it when the listed options may not exhaust what the operator would say, leave it out when the answer set is closed by its nature. The question's shape is `lazy-core.markdown-dispatcher-callouts` § Question callouts with discrete answers.

**Every callout the writer writes is signed (MANDATORY, this mode and any other).** A `[!question]`, `[!decision-candidate]`, `[!asset-proposal]`, `[!note]`, `[!info]` or `[!attention]` the writer writes ends with a blank quoted line `>` and then `> — <expert name>`, the name the runtime gives on the prompt's `- expert name:` line (shape: `lazy-core.markdown-dispatcher-callouts`). The signature says whose callout an operator's tick or text answers: an answer inside a callout signed by a writer of the class goes back to that writer without the coordinator, while an agent callout without a signature leaves every move on the document to the coordinator. A callout carried over from an earlier round keeps its signature as it stands. The operator's `[!todo]` command carries no signature.

**An answered question is a settled decision (MANDATORY).** A callout carrying a ticked option is the operator's decision: the writer folds it into the surrounding prose in the SAME round and removes the callout. This covers a ticked `[!decision-candidate]` exactly as it covers a ticked `[!question]`: on `accept` the candidate's thesis becomes prose (or a `[!decision]` statement when it passes the weight test), on `reject` the operator's prose written under the callout becomes the text, and the callout is gone either way. A ticked `other` row on a question is folded the same way as a rejected candidate: the operator's prose under the callout is the decision, the writer works it into the text, and the callout is gone. A candidate left in the body — ticked or not — is a questionnaire the finalize step refuses to ship. A `[!question]` with more than one ticked option is no decision: its options exclude one another, so none of them is applied. The writer folds nothing from it and leaves the callout exactly where it stands; the coordinator clears its ticks and writes the line asking the operator to tick one. The same holds for a `[!decision-candidate]` with both `accept` and `reject` ticked: it decides nothing, the writer leaves it in place, and the coordinator clears both boxes with a line saying that neither fired.

**An open operator command is round input (MANDATORY).** A `[!todo]` command callout in the source document whose mini-plan marks a writer step in progress is the operator's assignment for this round: the main writer carries the instruction out across its footprint. The callout itself is the dispatcher's pen — the writer returns it verbatim, never marks progress in it and never removes it. On a report this paragraph does not apply: a command there is a remark, answered as § A report's main round says.

### mode == "validation"

Dispatcher reads the section body from `result/<file>` and grafts it into the H1 section the writer owns. Dispatcher emits the H1 heading and ownership tag itself; the agent never authors them, and any leading H1 / tag line inside the result file is stripped on reapply. No frontmatter overlay accepted from this mode.

The validator does not talk to the operator. Its job is to deliver a **verdict** on the document — name the problems, the contradictions, and the information missing for further work to proceed. Output is the verdict itself: a list of concrete findings, each one short, declarative, and self-contained.

**Findings only (MANDATORY).** A finding names one problem: what is wrong, missing, or contradictory, and where in the document. The section carries nothing else: no statement that the document is sound or that a plan, design, or review can proceed, no confirmation that a part matches the approved documents or the repository, no retelling of what the document says, no summary or overall assessment. A sentence that names no problem is noise, and any non-empty section sends the document back to the `mode=main` writer as `concerns`.

**No findings is an empty section (MANDATORY).** When the validator finds no problem, it returns `outcome=edited` with an empty `result` file. The dispatcher then empties the owned section, so a finding from an earlier round does not survive, and no `concerns` are sent. `outcome=empty` is not this case: it leaves the section's previous content in place.

The next consumer of this section is the `mode=main` writer (another expert, not a human) — it reads the validator's verdict via the `concerns` payload field, decides what to surface to the operator, and turns what it surfaces into questions with options.

Plain text is the medium: no operator-facing block belongs inside a validator's section body. Callouts are operator-facing markdown; here there is no operator to render for. Findings go as bullet points or short paragraphs.

### mode == "terminal"

Dispatcher reads the section body from `result/<file>` and grafts it into the H1 section the writer owns. Dispatcher emits the H1 heading and ownership tag itself; the agent never authors them, and any leading H1 / tag line inside the result file is stripped on reapply. No frontmatter overlay accepted from this mode.

A terminal writer produces operator-facing content that **survives finalize**: the section is part of the finished document because a downstream consumer (typically an apply-gate routine that fires after the review closes) needs to read what the operator decided. Typical terminal outputs are routing choices, classification verdicts, domain decisions the consumer plugin will act on.

The writer addresses the operator directly. Each open decision should be expressed as an operator question with answer options, alongside prose that explains context. Free prose and non-system commentary are also fine; the dispatcher-owned state blocks are not authored here. The operator-question invariant from `mode == "main"` applies here too. A question in the section that the operator ticked is an answer: the round folds the ticked option into the section's settled content and removes the question. Finalize refuses a terminal section that still holds a ticked question, so the answer is never stripped unread.

Ready text is the medium: terminal writers emit the section content as the **settled final form** of the decision, with **no edit-marker fences** (`diff`, `criticmarkup`, `html`) wrapping in-section mutations. Each round either replaces the section's authoritative content with a new settled version, leaves it unchanged, or empties it — the terminal writer is stating a decision, not iterating on prior prose. The dispatch's `edit_marker_style` field governs `mode=main` body-prose refinement and does not apply to this mode (see § Edit-marker persistence across rounds). Downstream consumers parse the section's ready text directly; diff fences here would force every consumer (apply gates, audits) to disambiguate proposed-vs-settled lines — exactly what the ready-text rule eliminates.

### mode == "history"

Dispatcher reads ``history_entry`` from the response; no ``result/`` file is written. A history-kind dispatch composes the round's ``# Review log`` entry rather than document prose, so its outcome vocabulary is its own: ``summarized`` (the response carries a ``history_entry`` — required on this outcome), ``noop`` (the round changed no document content, only dispatcher metadata), and ``error``.

### mode == "repair"

Dispatcher reads the full file body from `result/<file>` and writes it back byte-for-byte (no reapply, no graft; this is a structural-fix mode).

## A document in parts

A large document is split into parts. The document itself is the note of its folder, and its ``# Parts`` section names every part on one line: a link and what the part holds. The review covers the whole; the text of the note always comes with the job.

- **What comes as text.** A main writer also gets the parts the operator wrote in and the parts a validator found something in. A validation or terminal writer also gets the parts this review changed. Every other part is named by its path: decide by the ``# Parts`` lines which of them the turn touches, and open only those, in the working tree.
- **What is returned.** The note is the first ``result`` entry, and every part you changed is a further entry under the part's own file name. A part you did not change is not returned, and it stays as it is. The rules of your mode hold for each file: edit markers, answered questions, sections that are not yours.
- **A main writer looks for the change in the whole document.** An edit may touch parts the operator did not name. Find them by their lines in ``# Parts``, and return every one that has to change.
- **A document that is not split yet** is returned in the same way when it grows too large for one file: the text that every reader needs stays in the first entry, with a ``# Parts`` section naming each part, and each part is a further entry.
- **A new part** is a new line in ``# Parts`` and a file returned under the name that line links to. A line without a returned file gets an empty part with the line's title. A part that is no longer needed loses its line; its file is moved to the archive after the approval. Keep each line true to what its part holds.
- **A validation or terminal writer** returns the findings about the note as the first entry, and the findings about a part as a further entry under that part's file name. An entry holds findings only, never the text of the part. The first entry is always returned, empty when the note has no findings.
- **A part the operator edited while you worked** keeps the operator's text; your version of that part is not applied.

## Edit-marker persistence across rounds

The dispatch's ``edit_marker_style`` field names a marker shape (``simple`` / ``diff`` / ``criticmarkup`` / ``html``), drawn in ``lazy-core.markdown-edit-markers-<style>``. That shape governs how the ``mode=main`` writer renders body-prose mutations THIS round. ``mode=validation`` and ``mode=terminal`` are plain-text / ready-text modes per their respective sections above and do NOT emit edit markers regardless of ``edit_marker_style``.

Across rounds the invariant is: **every marker emitted by the main writer in any prior round MUST be returned to ``result/<file>`` verbatim**. A main writer NEVER resolves (collapses, folds, applies) a marker on its own initiative — not its own from this round, not its own from a prior round. Markers accumulate in the document body across the entire pre-approve review cycle; only the consumer's finalize step (run after the operator approves) folds every marker of the configured style into final prose.

The invariant holds regardless of:

- **Round age.** A prior-round marker is document state — the current main writer treats the body it receives as the source of truth and preserves every marker it finds.
- **Apparent staleness.** A marker sitting unchanged across several operator commits is NOT an implicit acceptance. The operator's silence is the operator's choice; the marker persists until the operator either modifies it (see below) or the document reaches finalize.

The operator REJECTS or REVISES a prior-round marker by editing the document directly, and a later writer round may replace prior-round prose the same way (see ``lazy-core.markdown-edit-markers`` § Revising or retiring a marker across rounds, and the style's own file — ``lazy-core.markdown-edit-markers-diff`` § Cross-fence ``+`` / ``-`` cancellation among them — for the concrete per-style shape). A writer that "tidies" old markers by silently collapsing them is a protocol violation regardless of how clean the resulting prose reads.

## When ``concerns`` is populated

``concerns`` appears on ``mode=main`` dispatches only, and only when at least one ``mode=validation`` H1 section currently holds non-empty content. Each entry names one such section and carries its body (heading + ownership tag stripped). The field exists so the main-mode agent has read access to validator-authored content despite ownership-isolation preventing cross-section edits; how the agent uses the data is agent-side. How the consumer state machine decides when validation sections fire, when to auto-revert, and when to pause for an operator decision is out of scope for this wire contract.

## ``history_entry`` shape

For ``kind=review`` with ``outcome=edited``, and for ``kind=history`` with ``outcome=summarized``, the response MUST carry ``history_entry``: one declarative past-tense sentence, 80–200 characters, **naming WHAT is now in the document** (sections added/removed, prose rewritten, callouts appeared/disappeared) — strictly substantive content describing the document as an artefact, never the process that changed it. **Name the change, not the conclusion** — "A rollback paragraph appeared under Failure-path", NOT "Made the failure-path handling clearer".

Exhaustive forbidden-vocabulary list (shared by every expert that emits a ``history_entry``):

- **No ``#`` tag syntax** — no ``#``-prefixed marker of any kind.
- **No actor names** — ``operator``, ``writer``, ``main writer``, ``section writer``, ``final writer``, ``test-designer``, ``specialist``, ``expert``, ``historian``, or any expert-group name (``main`` / ``<section>`` / ``final`` / ``history``).
- **No process verbs that imply an actor** — ``answered``, ``folded``, ``lifted``, ``approved``, ``ticked``, ``reviewed``, ``raised a concern``.
- **No review-machinery vocabulary** — ``status callout``, ``banner``, ``above the title``, ``# History`` / ``# Review log`` / ``History section`` / ``history entry``, ``review round`` / ``round N`` / ``first/next round``, frontmatter fields (``review_active`` / ``review_round`` / ``review_approved`` / ``approved``), lifecycle verbs about the review itself (``open review``, ``close review``, ``review cycle``, ``approve checkbox``).
- **Writer-authored blocks ARE content** — the appearance or disappearance of an operator question or an open concern is a content change; narrate it in content terms ("Four open questions about export scope appeared"), never as actor action.

**Noise vs content.** The only noise is whitespace-only changes and the dispatcher-owned state block at the top of body, whichever of its states is showing — the dispatcher pre-strips it from both revisions before the expert sees them. An expert whose edit leaves nothing but noise returns ``outcome=empty`` rather than inventing a sentence about it.

The sentence is the expert's account of its own edit. Whether and how the consumer lands it under ``# Review log`` — the heading shape, the ordering, who writes the section — is consumer policy, out of scope for this wire contract.

## ``history_removed``

For ``mode=main`` with ``outcome=edited``, the response also carries ``history_removed``: a list of strings, one for each thing this edit turned down or took out of the document, each on one line — what it was, concrete enough to be recognised later, and the reason when the document or the operator gave one.

- **Counts**: a goal, thesis, section, variant or proposal that the document no longer states, or that an answered question declined.
- **Does not count**: text moved, reworded or shortened with its claim intact.
- **Nothing was removed**: the list is empty, never left out. A response without the list, or with anything but one-line strings in it, is not settled mechanically; the consumer reads the document itself.
- **Wording**: the rules of § ``history_entry`` shape apply. No reason is known: name the thing alone.

These lines outlive the review in the document's ``# History``.

## A file above its limit

``oversize`` names files too large for one read. MANDATORY for ``mode=main``: shorten each named file in the same edit, by these rules.

- **What goes.** Repetitions, words that carry nothing, and what belongs at another height: details of a ``vision`` move into the ``design``. No decision is lost.
- **A document that is not split into parts** (``split`` reads ``none``): when shortening is not enough, propose in a question to move a part of a change into a separate change.
- **The operator's own text** is shortened only as a proposal: a question names the passage and the shorter wording, and the passage stays as it is until the answer.
- **It cannot be shorter** (``split`` reads ``none``): return ``size_waiver``, one line for the operator saying why, next to ``outcome: edited``. The reason stands above the approval boxes, and the size is accepted together with the document.

## What was turned down before

The document's ``# History`` records what earlier reviews turned down or took out, and why; ``# Review log`` records the same for the review in progress on its lines marked ``⊘``. Both stand in the source, and for a document split into parts the history is the file the request's ``history`` field names. MANDATORY for every ``mode=main``, ``mode=validation`` and ``mode=terminal`` expert:

- **Before proposing to bring back something the document does not have, or to change a decision it states**: read both first.
- **A record there turned it down**: do not propose it again and do not write it back.
- **The operator asks for it now, or an approved document has changed since and requires it**: it may return, and the text or the finding names the record it overrules.

## A report's main round

A report is the document of a ``mode=main`` request that carries ``"report": true`` (§ Request shape) — and only that: the field decides, never the source. A report's review closes with one of two decisions — accept it as it is, or fix by the operator's remarks — instead of an approve; while the operator decides, the source's banner shows those two boxes, but while a round runs it shows the in-process banner instead, so the banner is never the test. On a report the ``mode=main`` round is a discussion, and the writer's duties in it are these (MANDATORY):

- **The round runs before any remark.** A report enters review with its main round owed, so the writer is dispatched on it before the operator has written anything. It reads the report and gives its verdict all the same; with no remark to answer it writes nothing else and returns ``outcome: empty`` with ``plan_verdict: sufficient``, since no remark falls outside the accepted plan.
- **Remarks go into the discussion block.** The writer gathers every remark the operator wrote, wherever in the report, into one H1 section at the end of the body whose first non-empty line is the tag `#review/discussion`, and answers each remark there. The writer owns that block, creates it when it is absent, and keeps it as the body's last section before the review's journals.
- **Remarks leave the rest of the text.** Once a remark stands in the discussion block, the writer takes it out of the place where the operator wrote it.
- **The round changes the report only.** The writer never changes code, never changes or runs checks, and writes nothing in the working tree outside the report itself; carrying a remark out is later work, never this round's. The job is dispatched without the right to commit in the repository, whatever the expert's own default, and so is every other job on the report: its validators, its terminal writers and a structure repair.
- **A command is a remark.** A `[!todo]` command callout in a report carries no mini-plan: the writer answers it in the discussion block, writing how it would be carried out, and does not carry it out. The callout itself stays the dispatcher's pen: the writer returns it verbatim and never removes it.
- **Answered questions are still folded.** A ticked `[!question]` or `[!decision-candidate]` is folded into the report's own text and removed, as § mode == "main" says; when the answer needs work outside the report, the writer also records that in the discussion block as a remark.

Every such response also carries ``plan_verdict`` (below).

## ``plan_verdict``

A report is defined in § A report's main round: the document of a ``mode=main`` request carrying ``"report": true``. On a report, the ``mode=main`` writer gives one verdict on the whole report in every response whose ``outcome`` is ``edited`` or ``empty``:

- ``plan_verdict`` — ``sufficient`` when every operator remark can be carried out under the accepted plan; ``new-plan`` when at least one remark does not fit it.

The field is **required** there: a response that omits it, or carries any other value, is malformed — nothing of it lands, and the job is retired as failed. On a document that is not a report, and in every other mode, the field is ignored. The dispatcher keeps the verdict of the last landed response and shows it in the report's banner, beside the fix box, until a later response replaces it.

## ``validation_verdict``

A ``mode=validation`` response may say whose document its findings ask to change:

- ``validation_verdict`` — ``fix-document`` when the document under review must change to answer the findings; ``fix-source`` when the document under review is right and the validator's own document — the one its role writes, which its findings measure the document against — must change to take the document's variant in. Absent, it reads as ``fix-document``.
- ``fix-source`` is accepted only when the request carries ``may_fix_source: true``, the ``outcome`` is ``edited`` and the section holds at least one finding. Any other value, and ``fix-source`` without those, is malformed: nothing of the response lands, and the job is retired as failed. On every other mode the field is ignored.
- Under ``fix-source`` every finding in the section is a place where the document under review is better than the validator's document: it names that document by its repo-relative path, quotes the variant of the document under review, and says what in the validator's document it replaces or adds to. A finding that asks the document under review to change waits: the section holds only the ``fix-source`` findings, and the document is checked again once the validator's document has changed.
- A variant the validator's document, its ``# History`` (in the document, or in `history.md` beside it) or a decisions registry the request names already records as turned down is never sent again: the verdict is ``fix-document``, and the finding names the record.
- A ``fix-source`` response ends the review without approval: the document goes to its producer as ``sent-to-source``, and the owner of the validator's document takes the variant in (§ Frontmatter reserved keys, ``review_result``).

## Language

Review is the one chain with no language of its own. Write every line of prose — the report body, edit-marker rationales, question and concern callouts, the history entry — in **the language of the document under review**, judged from the document's own existing prose, and do not consult any settings key or language-resolving verb for it. A document written in one language whose review annotations arrive in another is the failure this clause prevents.

Where the document itself is empty or gives no signal, follow the language of the brief or source material the job carries. Never retranslate existing prose, and never translate the parts kept as identifiers (`lazy-core.markdown-prose`): frontmatter keys and values, callout type tokens, `#review/…` tags, canonical section headings, paths, and wikilink targets.

The banner callouts and the explainer lines of the review's journals are not yours — the entry verb and the banner primitive render those from the plugin's lockit, keyed by the repository's `language`. A banner's title is excluded from that lookup: it names the state in English in every vault, exactly like the `#review/…` tag beside it, and the language reaches only the body prose under it.

## Attachments

``mode == "main"`` accepts attachments; ``validation``, ``terminal`` and ``repair`` accept none. A markdown file returned with a document in parts is a part, not an attachment (§ A document in parts).

A main writer returns its document as the first ``result`` entry and each attachment as a further entry, every entry shaped ``{"path": "result/<file>"}``. The dispatcher puts each attachment beside the landed document under that entry's own basename (a spec catalog document first becomes the note of a folder of its own, so its attachments lie in that folder; a test report's non-markdown attachment lies there in its build's subfolder ``build-<k>/``), which must be a plain filename — no directory, no parent hop, never empty. An entry that is not lands nothing: the response is malformed and the job stays uncollected.

Links from the document to an attachment are written by the neighbour name — ``[app-shell.html](app-shell.html)`` — as if both files already sat side by side. A link spelled ``result/<file>`` is rewritten on landing to the place the attachment takes; a link naming a file the response did not return, and an attachment nothing links to, each raise a line in the daemon log and neither fails the job.

Overwriting an existing attachment is legitimate: its body belongs to the job whose document owns it, so a later round returns the regenerated file the same way.

An extra ``result`` entry that names no part, on any other mode, is dropped with a line in the daemon log — those modes own a section, not a folder.

## Side-effect rules

- Expert MUST NOT touch any file outside its job dir.
- Expert writes ONLY into ``result/`` (paths declared in the response's ``result`` array) — the document first, attachments after it, and nothing anywhere else in the working tree.
- A task line tagged ``#review/send-back`` is the document producer's record of an open problem, not review content: a writer keeps every such line, its tick state included, exactly as it stands. A writer never adds a ``#review/send-back`` line.

## Frontmatter reserved keys

No writer mode changes the document's frontmatter: a writer never receives it, and reassembly restores it from the operator's prior state whatever the reply carries. The review keys below are managed by the dispatcher; every other key — a wiki summary, a spec stage, a request status — belongs to the plugin that writes it, and is never a writer's concern to judge or to fix:

- ``review_active`` — `true` while the document is in the review cycle.
- ``review_round`` — current round number, monotonic per main-writer commit.
- ``review_approved`` — `true` once the operator approved.
- ``review_validation_round`` — count of validation rounds since opening.
- ``review_skip_validation`` — `true` once the operator chose `approve without further validation`: finalize runs without another validation round. The outcome finalize stamps is `approved-with-concerns` only when a validation section still carries a concern at that moment, and plain `approved` otherwise.
- ``review_autorun`` — the operator autorun state, set by `approve and run to the end without stops`: `running` while the review advances on its own, then `clean` (a validator barrier raised no concerns after at least one automatic approve), `cap` (the cycle cap was reached) or `question` (a writer raised a question for the operator) once it stops.
- ``review_autorun_cycles`` — count of autorun cycles run in this review.
- ``review_marker_style`` — the edit-marker style pinned to this review cycle at open time. Every consumer of the style (dispatch payload, strip-markup views, finalize's marker fold) reads this key first and falls back to ``review.edit_marker_style`` in settings only when it is absent, so changing the settings value mid-cycle never touches an open review.
- ``review_result`` — terminal discriminator stamped by finalize as the LAST step (``approved`` | ``approved-with-concerns``), or ``sent-back`` when the cycle ended without approval because the operator ticked task lines tagged ``#review/send-back`` to hand those problems back to the document's producer, ``sent-to-plan`` when a report's fix decision went to a new plan, or ``sent-to-source`` when a validator found the document right and its own document wrong. All other ``review_*`` keys are stripped at finalize; ``review_result`` is the single key that survives and signals downstream md-scan routines (e.g. consumer apply-gates) that the review has closed. Cleared by the open transition when a doc re-enters the review loop.

A stale or contradictory value in any of these keys is not a finding for a writer: no writer round can close it, and the plugin that owns the key refreshes it on its own schedule — the wiki curator, for one, skips documents under review and refreshes their summaries after finalize.
