---
name: lazy-spec.expert-signals-protocol
version: 13
description: The wire this file owns — two `request.json` extra fields naming files the expert reads in place, the `outcome` values a spec job takes, one `response.json` extra field of its own (a report writer's `plan_verdict` is the review protocol's field, pointed to by name), the language obligation every writer resolves via the `resolve-language` primitive, the label shape of a document's numbered principles, and the closed list of things an expert dispatched against a spec asset is forbidden to do — among them restating or quoting another spec document. Every markup shape an expert writes to signal the coordinator (asset proposals, in-doc questions, decision-candidate markers) is drawn in `lazycortex-core:lazy-core.markdown-expert-signals`, pointed to below by name.
---
# Expert → coordinator signal protocol v10

This is the wire contract for the one-directional channel every expert dispatched against a spec asset (designer, architect, planner, developer, tester — any class, any product) uses to reach `spec.asset-coordinator` without ever acting on the spec system directly. What the coordinator DOES once a signal arrives is its own reasoning, outside this file; `lazy-core.markdown-expert-signals` draws the concrete markup shape of every signal named below. This file owns only the two `request.json` extra fields, the `outcome` values, the one `response.json` extra field, the language and principle-label obligations, and the hard prohibitions — on a disagreement about a markup FORMAT, that part wins over any other text.

An expert reaches the coordinator through exactly three markup shapes, all authored INSIDE the document the expert is already writing or reporting into — never on a folder-note, never in another asset's document, never via a side channel:

- **`[!asset-proposal]`** — the single mechanism for proposing a new asset (create / link / reopen, mandatory three-way choice for bugs). Any expert may drop one in any document it owns; no expert creates an asset (§ Hard prohibitions). The coordinator materializes a proposal only after the containing document is accepted — ordinary review approval for a living doc, the operator's acceptance for a report — and a proposal in a document that gets rejected is never materialized. Shape and fields: `lazy-core.markdown-expert-signals` § The `[!asset-proposal]` callout.
- **`[!question]` (expert-authored)** — an expert's own question, landed inside the document it is writing, distinct from the coordinator's own `[!question]` on a folder-note. After writing the question, the expert re-submits the SAME document into review — the ordinary review conveyor, not a side channel — so the operator receives the question through the normal review flow and answers it there. Shape: `lazy-core.markdown-expert-signals` § The `[!question]` callout (expert-authored).
- **`[!decision-candidate]`** — a product call an expert made or left open while producing code, data, or a report — never while writing a document under review — which the job wasn't told to make and which passes the weight test of `${CLAUDE_PLUGIN_ROOT}/rules/lazy-spec.decisions.md` § 2, awaiting the operator's explicit accept/reject verdict; a signal, never a decision, and while one stays in the body the review loop's finalize refuses the document it sits in, so that document reaches no verdict. Like every signal, it lands only inside the document the expert is itself writing or reporting into. Shape (mandatory accept/reject checkbox pair): `lazy-core.markdown-expert-signals` § The `[!decision-candidate]` callout.

A decision the job WAS told to make is not a signal, but it has one legal form in a living doc, and the coordinator reads that form on approve. A living doc is one whose `spec_role` is `vision`, `design`, `bug`, `tech` or `architecture`; `decide promote` refuses every other role with `spec_role '<x>' is not a living doc (…)`.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

- **`[!decision] … #spec/decision`** — a decision statement, written only for a real fork per the weight test in `${CLAUDE_PLUGIN_ROOT}/rules/lazy-spec.decisions.md` § 2 (a genuine alternative existed, reversal is expensive, the why is unrecoverable from the artifact). It stands immediately after the prose that states the decided principle. A decision written any other way — a bold bullet, a paragraph, a list item — is a description of the implementation, not a decision, and the approve-time transfer into the sibling `decisions.md` (`"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> decide promote`) does not see it. The justification lives ONLY in a decision record — the `[!decision]` callout or a `decisions.md` entry — and states why the decision holds, never a catalogue of alternatives: a "Rejected …" line, in the callout or inline in the prose, is a violation, and prose that narrates what was considered and turned down is deleted. The prose bullet carries the principle alone; the record beside it carries the reason. Shape (thesis line, then the justification as plain prose — no `Why` / `Rejected` labels): `lazy-core.markdown-expert-signals` § Decision statement shape.

## `request.json` extra fields

Two extra fields, both optional, both arrays of paths: a `decisions` path is repo-relative, a `guidelines` path is repo-relative or an absolute path into a plugin tree:

- `guidelines` — the guideline documents of this job that could not be cut into pieces; read each of them whole. Every other guideline the dispatcher resolved for the job's role arrives as pieces, through the guidelines list in the first message: look through it, and open the fitting pieces before each part of the work. Absent when every document was cut or the product declares none.
- `decisions` — the asset's own `decisions.md` first, the owning product's second, each omitted when its file does not exist. The two share a basename, so the order is the only thing that distinguishes them and is therefore fixed, never incidental. An absent registry is normal (they are created lazily) and is never a warning.

**The expert opens these paths directly, in place.** They ride in the payload, not in the `source` / `context` manifests: a decisions registry is a living document that other jobs keep writing to, and the expert reads the file as it stands when it runs. Nothing under `source/` or `context/` corresponds to them.

## Attachments of a request

A job on a request, and a job of the main writer or a validator on a document whose `spec_source_requests` names a request, may carry the context file `request-attachments.json`: `requests`, one entry per request that has attachments, each with the request note in `request` and its files in `attachments`, all as repo-relative paths. An empty list means no request brought any.

**The expert opens every listed file in the working tree before writing** — a picture, a PDF or a table is part of the request exactly as its text is. The files are the operator's: the expert never edits, renames, moves or deletes one, and never copies one into `result/`; the document links to it by its path.

## `outcome` values

The envelope (`outcome` / `result` / `error`) is owned by `lazy-core.expert-runtime-contract.md`; this protocol declares only the values `outcome` takes for a job dispatched against a spec asset:

- `edited` — the one success value of a job whose `request.json` names a `target_doc`. The FIRST entry of `result` is that document, under the target's own basename; every further entry is an attachment (§ Attachments policy) or a part the job added or changed in a document split into parts, under the part's own filename. A response that declares `result` entries under any named word other than `error` and `deferred` is landed as if it said `edited`, under the same first-entry rule, and the collector logs one line naming the off-protocol word; every landed document still goes to the operator's review before anything closes.
- `error` — the reserved failure value. A job whose `target_doc` is a report journal (`code-report.md`, `test-report.md`) still returns the journal in `result`, with the failed run's own entry written into it, and the collector lands it: a failed run is part of the record the journal keeps. For every other document the collector lands nothing on `error`.
- `deferred` — the reserved value of work deliberately not done; nothing is landed.

A job whose `request.json` names no `target_doc` — the coordinator's own job on a note — declares no `result` entry and takes one of three success values:

- `noop` — the wake found nothing to do: the note already matched the asset's state, and the job changed and committed nothing.
- `reconciled` — the job only brought the note back in line with the asset's state — the rows of `# Gates`, `# Status brief`, `spec_state`, the `# Attachments` registry, the note's structure — and moved nothing else.
- `done` — the job acted on what woke it: it enacted a tick, a command or an answer, dispatched a job, opened a review, or moved a document's stage or a gate.

## `response.json` extra fields

This protocol owns one extra field, riding alongside the ordinary envelope (this protocol never redefines or replaces `outcome`):

- `conflict: true` — set by either half of a change-cascade job pair when its delta could not be applied cleanly to the target document it was folding into. The coordinator halts the change asset (`HaltReason.MERGE_CONFLICT`) on seeing this field, regardless of which half of the pair reported it.

It owns no second: `plan_verdict`, which the main writer of a report returns in every round of its discussion, is the review protocol's field, named here only as a pointer. Its shape and values are the review protocol's (`lazycortex-review:lazy-review.doc-review-protocol`, `plan_verdict`), and this protocol never redefines it. What it adds for a build's `code-report.md`: the verdict is measured against the release's approved `code-plan.md`, and with the plan waived it is always `sufficient` (`lazy-spec.build-job.md`, "The report under review"). The coordinator never reads the field itself; it reads the `review_result` the operator's decision leaves on the report.

## Attachments policy

This channel permits attachments, and they travel exactly like the document does: the expert creates each one under `result/` and declares it in the response's `result` array after the document's own entry. The collector puts them in place and commits them. The expert never writes into the asset folder and never commits there.

- **Where.** The expert writes into `result/` and nowhere else, each entry under a plain filename: no directory, no parent hop, never empty. Where the file lands is the collector's decision: the document's own folder, and for a test report's file the folder of the build whose entry links it ([file-roles](./lazy-spec.file-roles-protocol.md) § Attachments). Links from the document to an attachment are written as `result/<file>`, or by the neighbour name; the collector rewrites both to the path the file takes.
- **Naming.** Unconstrained; pick a name that says what the file is.
- **Frontmatter of a markdown attachment.** Two keys, both written by the creating expert at creation time, neither derived later:
  - `spec_owner_doc: <owner>.md` — the document the attachment belongs to, by its filename. It decides which job may write to the file, and it keeps the file out of the asset's gates.
  - `spec_doc_type: <type>` — what kind of document the file is. It decides the file's review class. The file's stage mirrors its owner's, whatever the type says.

  These record two different facts and are not one fact under two names. A file may be missing either one independently, and each omission is escalated on its own.
- **A non-markdown attachment carries no frontmatter.** Its ownership is recorded instead by the coordinator, in the `# Attachments` section of the asset's status folder-note. The coordinator writes that registry entry on the wake the collector's own commit raises.

## A document too large for one file

One file of a document holds at most 70 KB of UTF-8 text, or less when its type declares a lower `max_kb` (`lazy-spec.config-protocol.md`). A page in a script other than Latin takes about two bytes per letter.

- **A new document that will not fit one file** is written in parts from the start. Never write it as one file for a later split.
- **What comes back.** The document itself is the first `result` entry, and every part is a further entry, `result/<part>.md`. The document keeps what every reader needs: the goal, the shape of the whole, how the parts relate, and the rules that hold for all of them. Its `# Parts` section names each part on one line, `- [<title>](<part>.md) — <what it holds>`.
- **A fact lives in one part.** The other parts link to it.
- **A part is never an asset or a product.** It carries no role, type or stage of its own.
- **What the parts are**, by the type of the document:
  - `system-architecture` — the subsystems of the code, never the features. The line of a subsystem names the features it carries, and a contract stands with the subsystem that owns it.
  - `ui-design` — the screens.
  - `code-plan` — the stages of the work, listed in the order they are done. The document names the tasks of each.
  - a product's `design` — its large topics. The description of one feature goes into that feature's own design.
  - `test-plan` — the areas that are checked.
  - `use-cases` — the goals of the user.
  - any other type — sections by meaning.
- **Not divided at all**: a `vision`, a `bug`, the `design` of a `change`, a request. Write these within their own limits.
- **A report** is divided by builds, and the script does it.

## Language

Before writing any prose into its target document, the expert resolves the document's effective language itself: run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> resolve-language <target relpath>` — the CLI resolved by walking `$LAZYCORTEX_PLUGIN_DIRS` for a directory whose path contains `lazycortex-specs`, and, when that finds nothing (the variable is empty or holds no such tree), `<installPath>/bin/lazycortex-specs` from the highest-version `lazycortex-specs@lazycortex` record in `~/.claude/plugins/installed_plugins.json` (the copy lives at `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/bin/lazycortex-specs`, but the registry names the version — never a walk of the cache) — and write every line of prose in the language the primitive returns. The language never arrives in the payload and is never inferred from the source documents' own language: settings are the source of truth, and the verb is how the writer reads them.

The obligation covers scaffolded content too. A template explainer, a seeded section stub, or any other shipped English boilerplate the writer keeps in the document is translated into the resolved language when it differs — a finished document half in the vault's language and half in the templates' English is the failure this clause exists to prevent. When editing existing prose, keep its language — never retranslate.

What is translated and what always stays English (frontmatter keys and values, canonical headings, identifiers, paths, wikilink targets) is owned by `lazy-spec.config-protocol.md` Part 3 — on a disagreement about the split, that file wins.

## Principle labels

A document that numbers its principles labels each one with a prefix of three English letters, a dot and the number: `Fnd.1` for the asset `foundation`, `Lnk.3` for `public-links`. The prefix is derived from the name of the asset the document belongs to (from the product's name for a product-level document), starts with a capital and goes on in lower case, and differs from every prefix another document of the same product already uses — the expert reads the product's documents for their prefixes before it picks one, and takes other letters of the name when the natural three are taken. The document's language never changes the prefix: it is English in a Russian document too. A reference to a principle of another document names that document's prefix and number whole (`Fnd.4`), never the bare number or a letter of the writer's own choosing.

The labels a document already carries stay as they stand, whatever their shape, because other documents cite them: the rule applies to the principles of a document written from now on, and a principle added to an older document continues that document's own numbering. A reference to an older document's principle cites its label as that document writes it.

## Hard prohibitions

An expert dispatched against a spec asset MUST NOT, under any circumstance:

- **Create an asset.** The `[!asset-proposal]` callout above is the only mechanism for proposing one; materialization is exclusively the coordinator's act, after the containing document is accepted.
- **Touch a markdown document of another asset, or any folder-note.** A proposal, a question, or a decision-candidate marker lands only in the document the expert is itself writing or reporting into. The prohibition covers the asset's markdown documents and its status folder-note; it does not reach the expert's own attachments, which the section above authorises.
- **Edit an attachment another document owns.** An attachment belongs to the document it was returned alongside — a markdown attachment records it as `spec_owner_doc` in its own frontmatter, a non-markdown one through the coordinator's registry on the folder-note. Only the job whose own result document is that owner writes to it; every other role reads it and leaves it alone.
- **Tick a launch checkbox.** Ticking a `- [ ]` / `- [x]` box in an asset's `# Gates` section is exclusively an operator gesture (or, in `lazy-spec.drive`'s no-daemon mode, the operator's own spoken word translated into a tick on their behalf) — never an expert's.
- **Restate or quote another spec document.** Every document kind owns its own content — the vision its goals and scope, the design its behaviour, the tech its technologies, the architecture the shape of the code — and a document says only what is its own. Material another document already holds is referenced by a wikilink to that document, never copied, paraphrased, or quoted into this one; a document that needs the other's content read side by side links to it. The same holds within one kind across levels, where `lazy-spec.doc-height-protocol.md` fixes the direction of the link.
- **Record a decision anywhere but a living doc.** A living doc, by `spec_role` as stated above, is the only legal home for a decision; a decision about goals and scope goes in a `vision` document. A plan is a decomposition of decisions already made elsewhere and a report is a journal — neither is ever a decision's source of truth, so an expert never treats writing to either as recording one.
- **Rewrite the work's record in answer to a review remark.** A report is the journal of work done, so a remark on it means the WORK needs redoing, never the journal's words. A `code-report.md` main-writer — the build's implementer, discussing its report — answers every remark in the report's discussion block and changes neither the work nor the build's entry (`lazy-spec.build-job.md`, "The report under review"). A `test-report.md` main-writer never edits the report's prose to answer a reviewer's comment. The work is redone only by the coordinator's continuation dispatch, which records it in the journal by that journal's own rule: a `code-report.md` continuation rewrites the current build's entry whole from the work it actually did and returns the report without the discussion block (`lazy-spec.build-job.md`), a `test-report.md` continuation appends a fresh entry; neither ever rewrites an earlier build's entry.
