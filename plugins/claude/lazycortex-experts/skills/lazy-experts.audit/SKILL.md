---
name: lazy-experts.audit
description: "Run when the operator asks whether this project's expert composition is still sound, or when an expert dispatch fails in a way that smells like config — an agent ref that does not resolve, an aspect a role should not carry. Delegated from `lazy-core.doctor` Phase 3. Read-only; the fix is `/lazy-experts.install`."
allowed-tools: Read, Glob, Grep, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(date *), Bash(git rev-parse*), Agent
---
# lazy-experts.audit

Verify that what `/lazy-experts.install` promised is still true: the role table's roles all resolve to shipped agent files, the aspects the table assigns all exist, and every seeded `experts` entry still points at an agent this plugin ships and carries only the aspects its role composes, per the rule `lazy-experts.expert-writing`. Read-only — it collects findings and names the fix per finding; it never edits `lazy.settings.json`, never seeds an entry, and never asks a question.

This skill follows the shared audit form in `plugins/claude/lazycortex-core/references/lazy-core.audit-contract.md` — `references/lazy-core.audit-contract.md` inside the installed `lazycortex-core`: read-only, the four severity words `PASS` / `INFO` / `WARN` / `FAIL` and no others, the repair route standing in the finding line itself, and no estimate of what a repair would save. It writes nothing at all — its report is its return value.

## Execution discipline (MANDATORY — read before any action)

This skill has 5 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 1 — Resolve plugin root and settings`
   - `Phase 2 — Shipped surface`
   - `Phase 3 — Seeded expert entries`
   - `Phase 4 — Render report`
   - `Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". Each check inside a phase ends with one of `PASS` / `WARN` / `FAIL` / `INFO`.
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above with its outcome word.

## Phase 1 — Resolve plugin root and settings

Two paths to resolve before anything is checked.

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file. Ask this plugin's own locator for the core plugin's root: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/experts_locator.py" root lazycortex-core --start <repo-root> --sibling-base "${CLAUDE_PLUGIN_ROOT}/..")` prints it — the `$LAZYCORTEX_PLUGIN_DIRS` entry, the dev-vault sibling, or last the install recorded for this repo or for the whole user (never another project's, never a walk of `~/.claude/plugins/cache/`) — and `<core-cli>` is `<printed root>/bin/lazycortex-core`. `<repo-root>` is what `git rev-parse --show-toplevel` prints, or the cwd when not in a git repo. A non-zero exit → `FAIL core-cli-unresolved — fix: /plugin install lazycortex/lazycortex-core` with the `error: …` line it printed, which names every stage searched; stop, no further phase runs. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

- **Plugin root** — what `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd <repo-root>)` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling beside core's own tree, and last the install `~/.claude/plugins/installed_plugins.json` records for this repo or for the user — never the registry read by hand, so when an export or the sibling stage names a source tree, the audit judges the sources being edited rather than a stale cached copy. Exit 1 with an `error:` line → `FAIL plugin-root-unresolved — fix: /plugin install lazycortex/lazycortex-experts`; stop, no further phase runs.
- **Settings** — `<repo-root>/.claude/lazy.settings.json` (root from `git rev-parse --show-toplevel`, cwd when not in a git repo), falling back to `~/.claude/lazy.settings.json` when the plugin is enabled only at user scope. Resolve the scope with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-experts@lazycortex --cwd <repo-root>)`. File absent, or its `experts` section absent or holding nothing besides `_version` → report `INFO no-experts-configured — fix: /lazy-experts.install seeds the class set when this project should have experts` and run Phase 2 alone; Phase 3 states `skipped (no entries)`.

Read the `experts` section with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --cwd <repo-root>)`, which reads the tracked file only, so a local overlay is never mistaken for tracked config.

Outcome: `resolved (root=<path>, settings=<path>)` / `FAIL core-cli-unresolved` / `FAIL plugin-root-unresolved` / `INFO no-experts-configured`.

## Phase 2 — Shipped surface

The role table is this phase's reference — the same one `/lazy-experts.install` seeds from, so the audit cannot drift from the seeder it verifies. Read it and the shipped files, one call each:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-experts" list-roles --root <root>)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-experts" list-classes --root <root>)
```

The first answer's `roles` maps every role to its `kind`, its `agent` ref, whether it takes the class's product aspect (`product_aspect`), and its own `aspects`; `domains` maps every class to the domain of its expert keys; `common_domain` is the domain of the roles registered once per project. An answer `{"outcome": "table-unreadable", "message"}` → `FAIL table-unreadable: <message> — fix: /plugin update lazycortex-experts@lazycortex`; stop, no further phase runs. The second answer's `roles` lists the shipped agent files and its `classes` the shipped product aspects.

**S1 — every role of the table resolves to an agent file.** For each role, the name after `lazycortex-experts:lazy-experts.` in its `agent` ref must be in the second answer's `roles`.

- Missing file → `FAIL agent-missing: <role> → <agent ref> — fix: /plugin update lazycortex-experts@lazycortex`. Every expert the table would seed for that role dispatches to nothing, and the shipped tree, not the settings, is what is incomplete.
- All present → `PASS <N> roles resolve`.

**S2 — every aspect the table assigns resolves to a reference file.** Confirm `<root>/references/lazy-experts.<class>-aspect.md` exists for each class of `domains`, and `<root>/references/<name>.md` for each `lazycortex-experts:<name>` ref any role carries. A `lazycortex-core:<name>` ref belongs to `lazycortex-core` — confirm it under that plugin's own `references/`, and state `INFO persona-aspect-unresolved` rather than `FAIL` when `lazycortex-core` is not installed at this scope.

- Missing file → `FAIL aspect-missing: <name>.md — fix: /plugin update lazycortex-experts@lazycortex`.
- All present → `PASS <N> aspects resolve`.

Outcome: `scanned (<N> checks)`.

## Phase 3 — Seeded expert entries

Partition the `experts` section exactly as `/lazy-experts.install` Step 3 does: a **domain entry** has a key `<domain>.<role>` with `<role>` a role of the table (the key's part after its first dot), `<domain>` a value of `domains` or the `common_domain`, and an `agent` that is a `lazycortex-experts:` ref; everything else is a **system entry** owned by a sibling plugin. This phase judges domain entries only — a system entry is another plugin's business and is listed as `INFO system-entry: <expert-key>` without being checked.

For each domain entry, take its role from its key, then:

**C1 — the `agent` ref resolves.** A ref of the form `lazycortex-experts:lazy-experts.<name>` must have `<root>/agents/lazy-experts.<name>.md` on disk. Missing → `FAIL agent-ref-unresolved: <expert-key> → <ref> — fix: correct the ref in lazy.settings.json, or delete the entry and re-run /lazy-experts.install to reseed it from the role table`.

**C2 — every `lazycortex-experts:` aspect ref resolves.** Each such ref must have its file under `<root>/references/`. Missing → `FAIL aspect-ref-unresolved: <expert-key> → <ref> — fix: /lazy-core.setup, whose migration step drops an aspect this plugin no longer ships`. Refs naming another plugin are that plugin's to verify; skip them silently.

**C3 — the entry carries no shipped aspect its role does not compose.** The aspects the assignment governs are the `lazycortex-experts:lazy-experts.<name>-aspect` refs and `lazycortex-core:lazy-memory.persona-aspect`. The role composes its own `aspects` from the table, and the product aspect of any class of `domains` when its `product_aspect` is true. An aspect of the project or of another plugin is the operator's and is never a finding.

- A governed aspect the role does not compose — the memory persona aspect on a role the table leaves without it and a product aspect on a role whose `product_aspect` is false included → `WARN aspect-not-for-role: <expert-key> (<refs>) — fix: /lazy-core.setup, whose migration step removes the aspects a role no longer composes, or drop the named aspects from the entry`.
- None → `PASS`.

An aspect the role composes and the entry lacks is the operator's choice and is never a finding.

**C4 — the install-managed keys are present on the roles that need them.** An entry of a writing role or of the `tester` with no `can_commit_in_repo` key at all, or one of the four isolated roles with no `workspace` key at all, is an entry from before those keys shipped — the role lists are in `/lazy-experts.install` Step 5. `can_commit_in_repo: true` on the `tester` is the seeded value, never a deviation. An explicit `false` or an explicit `"main"` is the operator's choice and is never a finding; only total absence is.

- Absent → `WARN key-absent: <expert-key> (<key>) — fix: /lazy-experts.install, which backfills the absent install-managed key`.
- Present in either direction → `PASS`.

**C5 — a role registered once per project has one entry.** A role of kind `common` belongs under `common_domain` alone.

- A domain entry of such a role under a product domain → `WARN common-role-per-class: <expert-key> — fix: /lazy-core.setup, whose migration step merges it into <common_domain>.<role>`.
- None → `PASS`.

Outcome: `audited (<N> domain entries)` / `skipped (no entries)`.

## Phase 4 — Render report

Print one bullet per finding grouped by severity, `FAIL` first, then `WARN`, then `INFO`; drop the `PASS` bullets and carry them as counts. Each bullet reproduces the finding as its check phrased it — severity, key, and the `fix:` route in the same line, never a route lifted into a section of its own or left implied by the phase it came from. Close with the summary line `audit: <LEVEL> (<N> findings)`, where `<LEVEL>` is the worst severity seen. No line states what a repair would save.

Nothing is written to `lazy.settings.json` in this phase or any other.

Outcome: `rendered`.

## Report

One line per task in the canonical list above, with its outcome word, followed by the summary line from Phase 4.

## Failure modes

- **`/lazy-experts.audit` aborts: "plugin-root-unresolved"** — no stage of `plugin-root` resolves `lazycortex-experts`: no `$LAZYCORTEX_PLUGIN_DIRS` entry, no dev-vault sibling, and no install `~/.claude/plugins/installed_plugins.json` records for this repo or for the user → run `/plugin install lazycortex/lazycortex-experts`, then re-run.
- **The audit reports `INFO no-experts-configured`** — the project has no `experts` entries yet, so only the shipped surface was checked → run `/lazy-experts.install` to seed the class set.
- **The audit reports `FAIL table-unreadable`, `FAIL agent-missing` or `FAIL aspect-missing`** — the plugin cache is incomplete, not the settings → run `/plugin update lazycortex-experts@lazycortex`, then re-run.
- **The audit reports `FAIL agent-ref-unresolved`** — an entry points at an agent basename this plugin no longer ships, usually a hand-edited `agent` field → correct the ref in `lazy.settings.json`, or delete the entry and re-run `/lazy-experts.install` to reseed it from the role table.
- **The audit reports `WARN aspect-not-for-role` or `WARN common-role-per-class`** — the entries predate the assignment of aspects by role → run `/lazy-core.setup`; its migration step trims the entries and merges the per-class entries of a common role.
