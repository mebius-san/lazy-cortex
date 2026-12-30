---
description: Meta-spec for protocol files — what every `<plugin>/references/<name>-protocol.md` instance must declare so consumers and experts share a stable runtime contract.
---
# Expert protocol contract

A protocol file is the formal contract between a **consumer** (skill, agent, or CLI that dispatches jobs) and one or more **expert agents** that execute them. This document is the meta-contract: what every protocol file must declare, and what both sides can rely on at runtime.

---

## 1. What a protocol file is

A protocol file is a plain markdown file at:

```
<plugin>/references/<name>.md
```

It is referenced from a **routine entry** in `lazy.settings.json` (the routine declares which protocol(s) its dispatched jobs follow) as `<plugin>:<name>` — single via `protocol: <ref>` or list via `protocols: [<ref>, ...]`. The runtime resolver (`reference_resolver.resolve(ref, category="protocols", ...)`) maps the `protocols` category to the plugin's `references/` dir, matching the repo-wide convention used by every plugin's protocol/contract docs. Expert entries in `lazy.settings.json[experts]` do NOT carry a `protocol` field — protocols are routine-side, not expert-side; the dispatcher reads them from routine cfg and the runtime writes them to each job's `request.json` as `_inputs` entries. Aspects are a sibling category (see `lazy-core.expert-aspects-contract.md`): a protocol defines the request/response contract for jobs (routine-side); an aspect shapes how the expert acts (expert-side). The two layers compose — the pump delivers both in the user-message prompt: a protocol by its path unless its `_inputs` entry is marked `embed`, an aspect always as embedded text.

**Scope**: a protocol file defines only the protocol-specific contract — the `kind` enum, `mode` enum (when applicable), field shapes, and side-effect rules for one protocol. Standard job-dir and JSON shapes (§§ 2–3) apply universally and are not repeated per protocol.

**Out of scope — protocol files MUST NOT include**:

- The consumer's `lazy.settings.json` shape — `routines:`, `experts:`, `review.classes:`, or any other settings-tree fragment. How a consumer wires routines, registers experts, or groups class-level expert lists is consumer configuration; it belongs in the functional spec for the consumer plugin and in the configure-wizard skill, not in the wire protocol.
- Tutorial JSON snippets that show "how to declare this expert" or "where to put this in settings". A protocol describes what the dispatcher sends to the expert and what the expert sends back — nothing about how a project is configured to dispatch in the first place.
- Lifecycle prose tied to a specific consumer's state machine that goes beyond what the expert observes per request. Cross-job state transitions are the consumer's concern.
- **Per-`role` behaviour rules** — `role` is a free-form agent-self-label the dispatcher transports verbatim; it MUST NOT appear in protocol prose as a switch (`when role == "X" do Y`). Structural ownership / IO contract is keyed on `mode` (§ 3.1).
- **Agent-side behaviour, persona, and markup conventions** — what callout shapes the agent emits, how it lifts findings into questions, how it phrases prose, where it places markers. These belong in the agent's own `.md` body. The protocol may declare a callout *transports* on the wire (e.g. "the `concerns` array carries section bodies") but never *prescribes* how the agent should author or react to such content.

The protocol contract is the wire between dispatcher and expert. Anything that lives on either end of that wire (consumer config, state machine internals, agent persona, agent markup conventions) is out of scope. When in doubt: if the dispatcher does not parse / enforce / write the rule, it does not belong in the protocol.

**One exception — the style protocol.** A reference that carries no `kind` / `mode` enum and no request/response shape at all, but states how the output of *any* job should be written, is a legitimate protocol class despite consisting entirely of markup conventions. The core markdown protocol is the one such set today, split into parts by reader: `lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with its per-style files (`lazy-core.markdown-registry` is read by audits and attached to no job). A part is attached the same way — routine-side or by the dispatch, in `protocols` — because the answer to "which conventions apply here" is a property of the routine's output, not of the agent. The out-of-scope clause above still binds every protocol that does define a `kind`: a wire protocol may not smuggle markup rules in alongside its field shapes.

**Versioning** (§ 6). The `version:` field rises with every change to the exchange; incompatible changes also ship as a new file with a new name, and the old file stays until all consumers migrate.

---

## 2. Standard job-dir layout

Every job under `.experts/.jobs/<expert-name>/<job-id>/` follows this structure:

```
.experts/.jobs/<expert-name>/<job-id>/
├── request.json     # consumer-written (dispatcher) — job parameters + file-list arrays + the runtime's `_inputs` links
├── config.json      # consumer-written (dispatcher) — agent ref + aspects + git_author
├── READY            # consumer-written marker — pump picks up only after this exists
├── source/...       # dispatcher-written inline content (`source_inline`) and the pump-written output of computed `source` links only; may be absent
├── context/...      # dispatcher-written inline content (`context_inline`), the pump's `base-merge.json` and the pump-written output of computed `context` links only; may be absent
├── guidelines/...   # dispatcher-written pieces of the payload's `guidelines` files and their list `index.md`; absent when the job has none
├── result/...       # expert-written output files; layout is protocol's choice; may be absent
├── PID              # pump-written while expert subprocess is running
├── response.json    # expert-written
├── DONE             # pump-written marker after expert exits — consumer collects only after this exists
├── DEAD             # pump-written marker if pump killed the process as stuck (alternative terminal state)
├── dead.json        # pump-written audit log of the kill — paired with DEAD
└── CANCELLED        # cancel-job-written marker — the job was cancelled; wins over DONE and DEAD
```

File-role summary:

| File | Written by | Purpose |
|------|-----------|---------|
| `request.json` | dispatcher | job parameters + file-list arrays, plus the reserved `_inputs` list of links the runtime writes at dispatch (REQUIRED — the pump closes a job without the list with a `logical` error) |
| `config.json` | dispatcher | agent path-ref, aspects list, git_author (consumed by pump at spawn time — REQUIRED, pump aborts with `logical` error if absent) |
| `READY` | dispatcher | signals job is ready for pickup |
| `source/` | dispatcher, pump | inline input content only (`source_inline`), written at dispatch, plus the output of a computed `source` link, written at claim; declared files are never copied here — the expert reads them in place by the paths of the `source` links |
| `context/` | dispatcher, pump | inline reference content only (`context_inline`), written at dispatch, plus the pump's own `base-merge.json` and the output of a computed `context` link, written at claim; declared files are never copied here — the expert reads them in place by the paths of the `context` links |
| `guidelines/` | dispatcher | the pieces `dispatch-job` cuts the payload's `guidelines` files into, one directory per file, and `index.md`, the list that names the case and the path of each piece (`lazy-core.guidelines-contract.md` § 4) |
| `result/` | expert | output files the expert writes |
| `PID` | pump | process-id while expert is running; cleared on exit |
| `response.json` | expert | outcome + optional result file-list |
| `DONE` | pump | terminal marker — expert exited cleanly (success or `outcome=error`) |
| `DEAD` | pump | terminal marker — pump killed the expert as stuck |
| `dead.json` | pump | audit log of the kill (timestamps, signals) — paired with DEAD |
| `CANCELLED` | `cancel-job` | terminal marker — the job was cancelled; `READY` is withdrawn and a running expert is stopped; outranks `DONE` and `DEAD` |

**Inputs are read in place.** A `source` / `context` manifest entry is a repo-relative path the expert reads in place from its working directory; the pump checks it exists at claim and copies nothing. `source/` and `context/` hold inline content and the output of computed links only. The dispatcher declares repo-relative paths; nothing is copied while the job is being queued or when it is claimed. The pump checks every declared entry that carries no `command` when it **claims** the job, after any linked worktree for that job exists: an entry that is not a string, that resolves outside the work tree, or that does not exist and is not marked `optional` fails the job with an `outcome: error` of category `logical` — none of these can resolve itself on a retry. A missing path that a commit reachable from `HEAD` removed is no fault: a `source` path cancels the job, because the document it was dispatched over is gone, and a `context` path is left out and the job runs. The claim head the pump records is the commit the inputs were checked against; the expert reads each input delivered by name at that commit or after it, as it stands when the expert reads it. The prompt lists each entry delivered by name as `- source input:       <rel>` / `- context input:      <rel>`, relative to the expert's working directory. The `source_inline` / `context_inline` pair is dispatcher-written at dispatch time, for content that exists in no file.

**Links.** The runtime records the job's protocols and its `source` / `context` manifests in `request.json` under the reserved key `_inputs`, one entry per link, in this order: protocols, source, context, guidelines.

| Entry | Keys |
|---|---|
| protocol | `kind: "protocol"`, `ref` — the protocol reference; `dispatch-job` writes no mark on it |
| source / context file | `kind: "source"` or `"context"`, `path` — repo-relative; `embed: true` and `optional: true` only when the dispatcher marked the entry |
| computed source / context | `kind`, `path` — `source/<filename>` or `context/<filename>` inside the job dir, `command` — a `[<plugin>, *args]` vector |
| guidelines list | `kind: "guidelines"`, `path: "guidelines/index.md"` inside the job dir, `embed: true`, `inline: true` — written by `dispatch-job` when it cut at least one file of the payload's `guidelines` |

- Entry without `embed` and without `command`: the pump names its path in the prompt, and the expert reads the file when its work needs it.
- Entry with `embed: true`: the pump reads the file at claim and puts its text into the prompt as a block — a header line with the path, then the text inside a backtick fence longer than any fence in the file — and lists no path line for it.
- Entry with `embed: true` that is a directory, is not UTF-8 text or cannot be read: the pump names its path and adds to that line that the file was not embedded and why.
- Entry with `optional: true` whose path does not exist at claim: the pump leaves it out of the prompt and runs the job.
- Entry with `command`: the pump runs the command at claim, after the input check and before the spawn, writes its standard output to the entry's path inside the job dir and embeds that file. A command that cannot be resolved or started, runs past the job's time limit, exits non-zero, or prints nothing but whitespace fails the job with an `outcome: error` of category `logical` carrying the command's standard error.
- Aspects are not `_inputs` entries: the pump adds them at claim from `config.json`, for an agent that takes aspects, and always embeds them.
- A payload that carries `_inputs` itself: `dispatch-job` refuses the bundle.
- A bundle whose `request.json` carries no `_inputs` list (it was queued before links moved into the request): it fails at claim with an `outcome: error` of category `logical`, before any spawn; its caller dispatches the work again.

`_inputs` and the `source` / `context` file-list arrays of § 3 name the same repository files for different readers. `_inputs` is the runtime's record: it decides what the pump checks, embeds and names, and no protocol declares it. The arrays are the protocol's description of the files for the expert, and the pump never reads them.

Any of the `source` / `context` / `result` subdirs may be absent when no files of that kind exist for the job. The corresponding arrays in JSON may be omitted or empty. When a subdir IS present but the matching `request.json` array is empty/absent, the expert receives the directory path in its prompt but no per-file descriptions — protocols should populate the array whenever the dir contains files.

**Three terminal states**: a collected job exposes `DONE` (whether `outcome=error` or any protocol-defined success outcome), `DEAD` (pump killed it), or `CANCELLED` (`cancel-job` stopped it). `lazy-expert.list-jobs` and `lazy-expert.collect-job` distinguish them: `CANCELLED` wins over every other marker, so `collect-job` reports a job carrying it as `cancelled`, with no response, even when `DONE` or `DEAD` is also present; a `DEAD` job without `CANCELLED` is `dead`. A caller never waits on either as `pending`, and `missing` means only that the job folder does not exist.

---

## 3. Standard request and response fields

### request.json

```json
{
  "kind": "<protocol-defined-string>",
  "mode": "<protocol-defined-enum — structural classification>",
  "role": "<free-form string — agent self-label, transport only>",
  "request": "<free-form prose — what the consumer is asking the expert to do>",

  // source / context entries describe inline content in the job dir; manifest
  // inputs are listed by the prompt's `source input` / `context input` lines,
  // or arrive embedded as text when their `_inputs` link is marked `embed`
  "source": [
    {
      "path": ".experts/.jobs/<expert>/<job-id>/source/<...>",
      "description": "Short prose telling expert what this file is"
    }
  ],

  "context": [
    {
      "path": ".experts/.jobs/<expert>/<job-id>/context/<...>",
      "description": "Short prose"
    }
  ],

  "result": [
    {
      "path": ".experts/.jobs/<expert>/<job-id>/result/<...>",
      "description": "Where expert should write this output file"
    }
  ]

  // protocol-specific extra fields here (e.g. round, section-pointer)
}
```

Standard field semantics:

- **`kind`** — selects the operation type; must match a value from the protocol's `kind` enum.
- **`mode`** — closed enum the protocol defines; structural classification the dispatcher derives from the expert's wiring (typically the bucket the expert sits in). The protocol's per-mode rules describe what the dispatcher will accept back from each mode — wire-side ownership / IO contract, never agent behaviour. Optional: protocols whose dispatches are uniform across all consumers may omit `mode` entirely.
- **`role`** — free-form string transported from the expert's config to the agent verbatim. Pure self-label; the dispatcher does NOT enforce semantics. Two experts sharing a `mode` (same bucket) may carry different `role` values. Protocols MUST NOT enumerate `role` values or define per-role rules — that's agent-side behaviour, not wire contract.
- **`request`** — free-form prose: the actual instruction or question. Not metadata. Protocol may suggest a template.
- **`source` / `context` / `result`** — optional file-list arrays. Each entry: `{path, description}`. Expert reads / writes via these paths directly with `Read` / `Write`. An entry under the job dir (`source/<file>`, `context/<file>`) describes inline content the dispatcher wrote there. A protocol may also let an entry describe a manifest input, read in place, as long as it marks such entries so the two kinds stay apart — the doc-review protocol gives them `"root": "repo"`. A manifest input's `path` is repo-relative and resolves from the expert's working directory: the checkout the daemon spawned it in, or the job's linked worktree for a `workspace: branch` job. The prompt lists the same inputs on its `source input` / `context input` lines, or carries their text as embedded blocks. When the corresponding directory exists on disk but its array is absent in `request.json`, the expert sees only the directory path in its prompt (no per-file descriptions) — protocols should populate the array whenever the dir contains files.

### response.json

```json
// Success with output files written
{
  "outcome": "<protocol-defined-enum>",
  "result": [
    {
      "path": ".experts/.jobs/<expert>/<job-id>/result/<...>",
      "description": "Short prose telling consumer what's in the file"
    }
  ]

  // protocol-specific extra fields here
}

// Success with no output (e.g. confirmed / empty / nothing-to-change)
{
  "outcome": "<enum>"
}

// Error
{
  "outcome": "error",
  "error": {
    "category": "logical" | "transient" | "technical",
    "message": "Human-readable description"
  }
}
```

`outcome=error` and `outcome=deferred` are reserved values across all protocols; protocols may not define a `kind` or `outcome` value named either. `error` marks a failure. `deferred` marks work the expert deliberately postponed with every input left untouched — a consumer that drains an input on success must not drain it on a deferral, and must not count it as a failure either. The inbox routine parks a deferred bundle and returns its input to the queue once the bundle outlives the routine's `deferred_retry_sec` window.

**Ownership:** the envelope above — `outcome`, `result`, `error` — belongs to this contract, not to any protocol. A protocol **extends** it: it declares which values `outcome` takes and adds fields of its own (§ 4.7). A protocol **never** renames an envelope field. Prescribing a private status key (`"status": "done"`) in place of `outcome` is the one failure that cannot be caught by reading the response: the runtime sees no discriminator, and every failure the expert reports through the private key reads as a success. Protocol files should not restate the envelope at all — it already reaches every expert through the runtime contract in its system prompt.

**Validation:** the pump requires `outcome`. A `response.json` that is missing, malformed, or carries no `outcome` fails the job's success gate: the attempt is rejected, the unusable payload discarded, and the bundle re-spawned once with the reason fed back into the prompt. A second violation of the same bundle is treated as deterministic — the job is closed with `outcome: error, category: logical` and a `job_error` incident. Success is never inferred from silence, so a consumer that keeps its source artifact outside the bundle (the inbox routine) destroys an input only against an explicit non-error outcome. Protocol-defined `result` array enforcement (e.g. "outcome=edited requires result[]") remains the consumer's responsibility, not the pump's.

---

## 4. Protocol-specific definition

Each protocol file **must** declare all of the following sections:

### 4.1 `kind` enum

List every operation type the protocol supports. One-line description per value.

Example shape:
```
- `review` — initial review pass; expert edits source files in-place
- `final_review_doc` — final pass; expert writes a review document only
- `repair` — targeted repair of issues identified in a prior review
```

### 4.2 `mode` enum

When the protocol classifies dispatches into structural modes (typically bucket-derived), enumerate the closed `mode` values it defines and, **for each value, the wire-side contract the dispatcher enforces** — what bytes the dispatcher reads back from the agent, where they land, what is silently dropped. Mode rules are wire rules, not behaviour rules.

Forbidden in this section: per-role behaviour switches (`when role == X do Y`), agent-markup conventions (callout shapes, marker formats), persona prose, lifting rules. Those are agent-side, never protocol-side. If the protocol's dispatches are uniform (one mode), omit § 4.2 entirely.

Example shape:
```
- `main` — dispatcher reads full document body from `result/<file>`, grafts it
  back excluding owned H1 sections + protocol metadata. Frontmatter overlay
  applied except for reserved keys.
- `section` — dispatcher reads the body of one owned H1 section from
  `result/<file>` (no H1 heading, no leading tag — dispatcher emits both).
  Any leading H1 / tag line in the result file is stripped on reapply.
- `history` — dispatcher reads `history_entry` from the response; no result
  file is written.
- `repair` — dispatcher reads the full file body from `result/<file>` and
  writes it back byte-for-byte; no reapply, no graft.
```

### 4.3 `request` conventions

Describe what the prose `request` field should look like for each `kind`. Protocol may provide a template string. If the format is unconstrained, say so explicitly.

Example:
```
For kind=review: a 1–2 sentence directive naming the document being reviewed
and what to focus on. E.g. "Review walkthroughs/foo.md for accuracy and tone."
```

### 4.4 Per-kind subdir contents

For each `kind`, specify:
- what goes in `source/` (required files, naming conventions), **and the manifest that names it** — which repo-relative paths the dispatcher declares as `source` links, each a file or a directory the expert reads in place, and which of them it marks `embed` or `optional`; `source/` itself holds inline content and the output of computed links only
- what goes in `context/` (optional supporting files), and the same manifest declaration for the `context` links
- what the expert writes to `result/` (output files, naming conventions)

The manifest half is dispatcher-facing; the expert sees its entries as `source input` / `context input` prompt lines, or as embedded blocks for the entries marked `embed`, and reads a by-name entry at that repo-relative path from its working directory, never from `source/`. Inline content, when the dispatcher wrote any, is at `source/<file>` / `context/<file>`.

### 4.5 Extra `request.json` fields

List any fields beyond the standard four (`kind`, `role`, `request`, and the three file-list arrays). For each: name, type, required/optional, semantics.

The `source` / `context` links are not protocol fields and are not listed here — the runtime writes them into `request.json` under its reserved `_inputs` key (§ 2), and a protocol declares them per `kind` in § 4.4.

If none: state "No extra fields."

### 4.6 `outcome` enum

List every `outcome` value the protocol defines (excluding the reserved `error`). One-line description per value.

Example:
```
- `edited` — expert modified one or more source files
- `confirmed` — expert reviewed and found nothing to change
- `empty` — nothing to review (source was empty or absent)
- `finalized` — final-review document written
```

### 4.7 Extra `response.json` fields

List any fields beyond `outcome` and `result` array. For each: name, which `outcome` values it appears with, semantics.

If none: state "No extra fields."

### 4.8 Side-effects rules

State explicitly:
- what the expert **may** write outside `result/` (e.g. editing a declared `source` input in place for `kind=review`; an input is never edited unless the protocol says so)
- what the expert **must not** write (e.g. must not modify files outside `.experts/.jobs/<job-id>/`)

### 4.9 Error categories used

Declare which of the three standard categories this protocol uses:

| Category | Meaning |
|----------|---------|
| `logical` | unknown expert; unresolvable protocol/agent reference |
| `transient` | process exit; I/O failure; temporary unavailability |
| `technical` | schema violation; missing required file |

Protocols may subset to fewer categories. They may not introduce new category names.

### 4.10 Attachments policy

Attachments travel through `result/` by default: an expert declares each one as an entry of
its response's `result` array after the document's own, and the channel's collector puts it
beside the landed document. A protocol whose channel works any other way says so explicitly
and in full; silence means the default. Every protocol declares whether the channel permits
attachments at all and, when it does:

- **Where they live**, relative to the target document.
- **Naming**, when the channel constrains it.
- **The ownership key**, when the channel records which document an attachment belongs to:
  the frontmatter key's name and what its value means. A channel whose attachments carry no
  frontmatter says so and names where ownership is recorded instead.

A protocol that permits no attachments says so in one line. Silence is not a policy: an
expert reading a protocol with no § 4.10 has no place to put a file and must not invent one.

---

## 5. Commit responsibility

Whoever changes a file is responsible for committing that file. No actor — agent, daemon, dispatcher, pump, hook, anything — ever commits the whole tree, stages with a wildcard, or makes a commit that carries no pathspec. Each commit covers exactly the paths its author intentionally changed and nothing else, named one by one on the command line.

Concrete consequences:

- **Agents** commit what they changed inside the **source project tree** (the document they were dispatched to revise, files they explicitly wrote per the protocol's side-effect rules). Agents NEVER commit anything under their own job dir (`.experts/.jobs/<expert>/<job-id>/` — request.json, response.json, result/, source/, context/, …). Job-dir is private scratch; it must be gitignored AND must never be `git add`-ed.
- **Dispatcher / daemon** commits only what dispatcher/daemon itself wrote (mechanical banner-tick edits, scaffolding inserts, finalize strips, history-entry appends). Never any path that an upstream actor edited.
- **Operator** commits operator's own work, on the operator's schedule.

If after all actors finish the working tree is still dirty, somebody violated this contract. The dirty paths plus `git blame` / `git log --diff-filter=M --follow` identify who. The contract makes that identification deterministic — there is exactly one author per change, with the author named.

The system MUST be correct regardless of whether an individual actor honoured this rule on any given run. The contract defines responsibility; behaviour-under-violation defines diagnostics, not correctness. A dispatcher that loses an agent's response because the agent also committed it is a dispatcher bug — the contract is not a runtime invariant the dispatcher may assume.

---

## 6. Versioning

Every protocol file carries an integer `version:` field in its frontmatter: the protocol's own version, independent of the plugin's `plugin.json` version. The reference string carries no version.

- **Any change to what the exchange carries** (a field, a `kind`, a `mode`, an `outcome` value, a side-effect rule), compatible or not: raise `version:` by 1.
- **A prose clarification that changes nothing on the wire**: `version:` stays.
- **Backward-compatible changes** (add optional field, add new `kind`): edit the existing file.
- **Incompatible changes** (rename a `kind`, remove a field, change `outcome` semantics): create a new file with a new name (e.g. `lazy-review.doc-review-v2-protocol.md`). The old file stays. Consumers migrate by updating routine cfg entries in `lazy.settings.json` to reference the new name.

No version number is embedded in the reference string. Consumers that need the old contract keep referencing the old filename.

---

## 7. Validation expectations

`lazy-core.audit` (expert-runtime phase) checks:

- Protocol file is valid markdown and parses without error.
- All required sections (§§ 4.1, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9) are present. § 4.2 (`mode` enum) is optional — present iff the protocol classifies dispatches by mode.
- Every `kind` value listed in § 4.1 has a corresponding entry in § 4.4.
- Every routine in `lazy.settings.json` that references this protocol resolves it to an existing file via `reference_resolver`.
- Protocol filename matches the reference key used by routines.
- **Scope-fence patterns** (per § 1 Out of scope): protocol bodies do not contain the strings `## Role rules`, `## Role vocabulary`, `## Per-role`, `## Markup the agent writes`, `role == "`, or `when role ==` — those are agent-side concerns. Match → `WARN` ("protocol carries agent-side content; see § 1 Out of scope").

Failures surface as `FAIL` findings; scope-fence matches and missing-but-optional content (e.g. § 4.5 "No extra fields" omitted) surface as `WARN`.

---

## 8. Worked example

See `lazycortex-review/references/lazy-review.doc-review-protocol.md` (forward reference — created by the dev-stage review redesign, not this document). That file is the canonical implementation of a full protocol against this contract.
