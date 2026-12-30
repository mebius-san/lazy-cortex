---
name: lazy-review.configure
description: "Run when the operator wants a new kind of document to go through review, wants to change which paths a review class matches, or wants to reassign who writes / validates / closes out / narrates it. Requires `/lazy-review.install` to have run first."
allowed-tools: Read, Edit, Write, AskUserQuestion, Bash(ls *), Bash(mktemp), Bash(rm -f *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date *), Bash(git rev-parse*), Agent
---
# lazy-review.configure

Interactive wizard. Writes the consumer's first or next document class into `review.classes` in `.claude/lazy.settings.json` — globs, writer groups, sections, marker style — all of which are genuine project config that cannot be derived. The wizard is **read-first**: every value already persisted in the settings file is honoured silently and the matching question is skipped; only values with nothing on record are asked. Calls the configure pipeline one question at a time via `AskUserQuestion`.

Prerequisite: `/lazy-review.install` has run (the settings file exists).

## Execution discipline (MANDATORY — read before any action)

This skill has 6 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step.

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical titles:
   - `Phase 1 — Verify install + load settings`
   - `Phase 2 — Collect class paths`
   - `Phase 3 — Collect writer groups`
   - `Phase 4 — Pick edit_marker_style`
   - `Phase 5 — Write back + run /lazy-review.audit`
   - `Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** Outcomes: `verified` / `collected` / `read-from-record` / `picked` / `written` / `audited` / `report-emitted`.
3. **Do not reach the Report step until every prior task is `completed`.**

## Read-first principle (applies to every question below)

Every collecting phase first inspects the in-memory settings loaded in Phase 1. If the value the phase would ask for is **already persisted**, skip the `AskUserQuestion` and reuse the recorded value silently — state `read-from-record`. Ask **only** when nothing is on record. This makes the wizard idempotent and quiet on re-run: a fully-configured class is re-validated and re-audited without a single prompt. The questions below collect genuine project config (which globs enter the review loop, which experts play which role, where sections sit, which marker style) — none of it is derivable, so the wizard keeps every question, but each is gated on the absence of a persisted answer.

## Phase 1 — Verify install + load settings

Resolve the directory whose settings the wizard edits — the nearest `.claude/lazy.settings.json` from the working directory upward within its checkout, the checkout's root when none is nearer — with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/review_locator.py" settings-root)`, and hold the printed path as `<settings-root>`. Probe the settings file with `Bash(ls -d <settings-root>/.claude/lazy.settings.json)`: it is present when the command lists it, absent when it fails with "No such file or directory". If it is absent, abort with the message *"run `/lazy-review.install` first"* and stop.

Otherwise resolve `<core-cli>` — the core plugin's `bin/lazycortex-core` file — with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-review" core-cli)`, which prints its absolute path (exit 1 means core is not installed: abort and say so). Read the two sections the wizard works on through the core CLI and hold them in memory:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get review --verbatim)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --verbatim)
```

Each prints the section as the file carries it, or `null` when it carries none.

Outcome: `verified`.

## Phase 2 — Collect class paths

Every class entry carries a `class` identity token — a short unique slug (`design`, `request`, `meeting-notes`), or `<type>@<product>` for a product-scoped class, that tooling addresses the entry by; globs stay routing-only. Read-first: an entry the operator means to extend is found by its token. For a new class, derive the token from the document kind and confirm it in the same question as the globs; refuse a token another entry already carries.

A token of the form `<type>@<product>` scopes the class to one product. When several such classes cover the same typed document, the one whose globs anchor on the most **leading literal segments** — the innermost product's — takes it, so a nested product's own class outranks the ancestor's whatever the list order is; list order only breaks an equal-depth tie, and it is the whole matcher for a document carrying no type.

If `review.classes` already holds the class (matched by token), reuse its `paths` silently (read-first). Otherwise:

```
Context (print before asking):
- Where: /lazy-review.configure · Phase 2 — Collect class paths; target `.claude/lazy.settings.json[review.classes]` in <repo-root>
- Found: no class entry for `<token>`; tokens already on record: <list, or none>
- Why asking: which globs enter the review loop, and the slug tooling addresses the class by, are project config nothing can derive
- Answers: free text `<globs>, <token>` — globs split on commas and trimmed into `paths`, slug into `class`; persisted in Phase 5; never re-asked while the entry exists; a token already on record re-asks
AskUserQuestion: header "Class paths", question "Which glob(s) does the new review class in <repo-root> match (comma-separated, e.g. `requests/*.md, docs/specs/*.md`), and what identity token names it (e.g. `design`)?", free text via an "Other" answer.
```

Outcome: `collected` (asked) or `read-from-record` (reused a persisted class's paths).

## Phase 3 — Collect writer groups

Main writers and section writers are collected separately. Each question block is its own `AskUserQuestion` call, and each is skipped when the value is already present in the in-memory settings (read-first). This phase is the authoritative source of each writer's `role` value — the free-form string `lazy-review.doc-review-protocol` transports verbatim into `request.json.role` without assigning it semantics of its own.

### 3a — Main writers

If `experts.main` is already populated — reuse it silently (read-first). Otherwise:

```
Context (print before asking):
- Where: Phase 3a — Main writers; target `review.classes[<token>].experts.main`
- Found: `experts.main` absent for `<token>`; registry experts in the root `experts:` catalog: <names>
- Why asking: which experts author this document kind is project config
- Answers: each selected expert — appended in selection order as `{"name", "repo": ".", "role": "main"}`; persisted in Phase 5; never re-asked while populated
AskUserQuestion: header "Main writers", question "Which registered experts are the main writers of `<token>` documents (several allowed; they run as a chain, in the order picked)?", multi-select over the registry, each option's description from the catalog entry.
```

Add to the in-memory settings: `experts.main = [{"name": ..., "repo": ".", "role": "main"}]` (one object per selected expert profile; `role` is a free-form string the agent receives in `request.json.role`).

### 3b — Sections (loop)

If section writers (`experts.validation` / `experts.terminal`) are already recorded for this class — reuse them silently and skip the loop (read-first). Otherwise loop over sections — every iteration strictly through separate `AskUserQuestion` calls:

1. Ask whether to add a section:

   ```
   Context (print before asking):
   - Where: Phase 3b — Sections; target `review.classes[<token>].experts.validation` / `.terminal`
   - Found: sections collected so far this run: <section-ids, or none>
   - Why asking: how many post-approve sections the class carries is project config
   - Answers: `Add` — collect one more section (steps a–f), nothing written yet; `Done` — exit the loop; all sections are persisted in Phase 5; re-asked after every added section
   AskUserQuestion: header "Sections", question "Add another post-approve section to the `<token>` class?", options `Add` — "define one more validation or terminal section", `Done` — "no more sections".
   ```
2. On "Done" — exit the loop.
3. On "Add":
   a. Section type:

      ```
      Context (print before asking):
      - Where: Phase 3b — section type; target `experts.<umbrella>` of `<token>`
      - Found: section <n> of this class; umbrellas already in use: <validation / terminal / none>
      - Why asking: whether the section blocks finalization is a class-design decision
      - Answers: `validation` — stored under `experts.validation`; `terminal` — stored under `experts.terminal`; persisted in Phase 5; never re-asked for this section
      AskUserQuestion: header "Section type", question "Is the new section on the `<token>` class a `validation` or a `terminal` section?", options:
      - `validation` — post-approve check; a section with content blocks finalize (revert-to-main); erased at finalization.
      - `terminal` — post-approve operator choice; does not block finalize; survives finalization.
      ```
   b. Section-id. Validate in place against `^[a-z][a-z0-9_-]*$`; re-ask on a mismatch. Check section-id uniqueness within the class (across both umbrellas — `validation` and `terminal`); re-ask on a duplicate.

      ```
      Context (print before asking):
      - Where: Phase 3b — section-id; target `experts.<umbrella>.<section-id>`
      - Found: ids already taken on `<token>` (both umbrellas): <list, or none>
      - Why asking: the stable identifier tooling addresses the section by cannot be derived
      - Answers: free text — becomes the key under `experts.<umbrella>`; a mismatch or duplicate re-asks; persisted in Phase 5
      AskUserQuestion: header "Section id", question "Section-id for the new `<umbrella>` section on `<token>` (stable identifier, format `^[a-z][a-z0-9_-]*$`, e.g. `final_check` or `routing`)?", free text via an "Other" answer.
      ```
   c. H1 heading:

      ```
      Context (print before asking):
      - Where: Phase 3b — heading; target `experts.<umbrella>.<section-id>.section`
      - Found: section-id `<section-id>` accepted; no heading on record
      - Why asking: the heading is the rendered title of the section in every `<token>` document
      - Answers: free text, any string — stored verbatim as `section`; persisted in Phase 5
      AskUserQuestion: header "Section heading", question "H1 heading for section `<section-id>` of the `<token>` class (any string, e.g. `Final check` or `Routing`)?", free text via an "Other" answer.
      ```
   d. Position:

      ```
      Context (print before asking):
      - Where: Phase 3b — position; target `experts.<umbrella>.<section-id>.position`
      - Found: heading `<heading>` recorded; no position on record
      - Why asking: where the section renders relative to the operator's free body is layout the class owns
      - Answers: `top` — `position: top`; `bottom` — `position: bottom`; persisted in Phase 5
      AskUserQuestion: header "Section position", question "Where does section `<section-id>` (`<heading>`) sit relative to the operator's free body in `<token>` documents?", options:
      - `top` — the section renders ABOVE the free body (after the banner/status).
      - `bottom` — the section renders BELOW the free body (before the review's journals).
      ```
   e. Writer:

      ```
      Context (print before asking):
      - Where: Phase 3b — section writer; target `experts.<umbrella>.<section-id>.name`
      - Found: registry experts: <names>; main writers of `<token>`: <names>
      - Why asking: which expert owns this section is project config
      - Answers: the selected expert — stored as `name` with `repo: "."` and `role: <umbrella>`; persisted in Phase 5; never re-asked for this section
      AskUserQuestion: header "Section writer", question "Which registered expert writes into section `<section-id>` (`<heading>`) of the `<token>` class?", single-select over the registry, each option's description from the catalog entry.
      ```
   f. Add to the in-memory settings: `experts.<umbrella>.<section-id> = {"name": ..., "repo": ".", "role": <umbrella>, "section": <heading from step c>, "position": <top|bottom>}` (`role` defaults to the umbrella name — `validation` or `terminal`; operators running specialized persona routing may replace it with any other string — the agent receives it in `request.json.role`). A validation slot may also carry `when`, a condition in plain words under which the coordinator wakes that validator; this wizard never asks for it, and the operator writes it into the settings by hand.
4. Goto 1.

Outcome: `collected` (asked) or `read-from-record` (every writer group reused from a persisted class).

### Class-level `protocols` (not asked, preserved)

A class entry may carry an optional `protocols` list — plugin-namespaced reference ids (e.g. `lazycortex-specs:lazy-spec.expert-signals-protocol`) the review coordinator folds into every writer dispatch for documents of that class, on top of the doc-review protocol and the `review.protocols` section-level defaults. The wizard never asks for it: the list is seeded by the plugin that owns the document kind (its install skill), and read-first preserves whatever is on record.

### Class-level `report` (not asked, preserved)

A class entry may carry `report: true`: its documents are reports on finished work, and their review is a discussion that closes on one of two decision boxes, `accept` or `fix`, instead of an approve. The main writer answers the operator's remarks in a `#review/discussion` block and returns a `plan_verdict` with every main round (`lazy-review.report-playbook.md`, "Report classes"). Any other value, and an absent key, read as a plain class. The wizard never asks for it: the key is seeded by the plugin that owns the document kind (its install skill). Read-first preserves whatever is on record: `configure-apply` keeps a recorded `report` key on a replace, as it keeps `protocols`.

A class entry may carry `source_verdicts: true`: its validators may answer that the document under review is right and their own document must change, and the review then closes as `sent-to-source` (`lazy-review.doc-review-protocol.md`, "`validation_verdict`"). Any other value, and an absent key, keep every validator to findings against the document itself. The wizard never asks for it either: the plugin that owns the document kind seeds it, and `configure-apply` keeps a recorded value on a replace.

## Phase 4 — Pick edit_marker_style

If `review.edit_marker_style` is already recorded — reuse it silently (read-first). Otherwise:

```
Context (print before asking):
- Where: /lazy-review.configure · Phase 4 — Pick edit_marker_style; target `.claude/lazy.settings.json[review.edit_marker_style]` in <repo-root>
- Found: `review.edit_marker_style` absent
- Why asking: how main writers mark prose edits inside reviewed documents is a vault-wide operator preference
- Answers: the chosen name is written to `review.edit_marker_style` in Phase 5, applies to every class, and is pinned per document at review entry; never re-asked while set
AskUserQuestion: header "Edit markers", question "Which edit-marker style should expert edits use in reviewed documents of <repo-root>?", options:
- `simple` — inline `~~del~~`, `==add==`, `%%note%%`.
- `diff` — every mutation inside a fenced diff block with `-` / `+` line prefixes.
- `criticmarkup` — inline `{++add++}`, `{--del--}`, `{~~old~>new~~}`, `{>>note<<}`.
- `html` — inline `<ins>`, `<del>`, `<mark>`, `<!-- note -->`.
```

Hold the chosen value for Phase 5, which writes it to `review.edit_marker_style`.

Outcome: `picked` (asked) or `read-from-record` (reused the persisted style).

## Phase 5 — Write back + run /lazy-review.audit

Hand the collected class to the `configure-apply` verb as one JSON document — `class` is the full class entry from Phases 2–3a (its `class` token, `paths`, and `experts.main`), `section_experts` maps each Phase 3b section as `"<umbrella>/<section-id>": {name, repo, role, section, position}` (`{}` when the loop added none or reused the record), and `edit_marker_style` is the Phase 4 pick (`null` when it was read from record). The document travels in a scratch file outside the repository, never inline on the command line — an operator-typed value such as a section heading may hold a quote that breaks shell quoting. Create the file with `Bash(mktemp)` and hold the printed path as `<payload-file>`, write the JSON document to it with `Write`, then:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-review" configure-apply --payload-file <payload-file>)
```

Delete the scratch file with `Bash(rm -f <payload-file>)` once the verb has answered, whatever it answered.

The verb writes the class into `review.classes` (a recorded entry with the same token is replaced and keeps its `protocols` and its `report` key), never overwrites a recorded `edit_marker_style`, and then runs the install bootstrap, which widens `review.watch_root` until this class's documents reach the coordinator's watch — it never narrows it — and re-derives the watch's `path_filter`. It prints one JSON line: `status` (`written` / `unchanged`), `class_token`, `watch_root`, `path_filter`, `written_sections`. `status: "refused"` (exit 1) carries a `reason` — relay it and stop.

Then invoke `/lazy-review.audit` and surface its findings.

Outcome: `written` (the verb answered `written`) or `unchanged`.

## Report

One line per task with its outcome word, followed by `configured: <paths>; experts={main: <count>, validation: <count>, terminal: <count>}; style=<style>; watch_root=<root>; audit=<level>`, where `<root>` is the `watch_root` the `configure-apply` verb answered.

## Failure modes

- **Phase 1 aborts on missing settings** — operator hasn't installed → run `/lazy-review.install` first, then re-run.
- **section-id fails validation loop** — operator keeps entering a string that doesn't match `^[a-z][a-z0-9_-]*$` or collides with an existing id → wizard re-asks until a valid unique id is provided.
- **Phase 5 prints `status: "refused"`** — the settings file does not parse, or the collected document was malformed; the `reason` names which → fix `.claude/lazy.settings.json` by hand (or re-enter the wizard), re-run.
- **Phase 5 audit reports FAIL** — wizard wrote inconsistent state (e.g. section-id in `validation` or `terminal` not matching the allowed alphabet, or expert name missing from top-level experts dict) → re-enter the wizard and complete the missing pieces.
