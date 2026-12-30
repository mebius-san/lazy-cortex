---
name: lazy-obsidian.iconize-install
description: "Run when the operator asks to set up folder and file icons in this Obsidian vault, or when `/lazy-obsidian.iconize-sync` refuses because the icon-map is missing or the Iconize / folder-notes / iconize-reloader vault plugins aren't there. Chained from `/lazy-obsidian.install`; run from the vault's git root."
allowed-tools: Read, Write, Edit, Glob, Skill, Bash(git rev-parse*), Bash(git ls-files*), Bash(git -C *), Bash(chmod *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(ls *), Bash(date *), Bash(rm *), Bash(rmdir *), Bash(printenv *), AskUserQuestion, Agent
argument-hint: "[repo=<abs>] [--dry-run] — scaffolds into <repo-root>/.claude/ (repo= sets the target under headless dispatch)"
---
# Install iconize-sync (Obsidian)

Scaffolds the iconize-sync system into the **current git repo** so the plugin's `lazy-obsidian.iconize-sync` skill can start painting icons from frontmatter. The repo must contain an Obsidian vault (a `.obsidian/` directory somewhere — typically at repo root).

## Scope

Project-local only. There is no global scope — iconize-sync is inherently per-vault.

## Execution discipline (MANDATORY — read before any action)

This skill has 15 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Locate repo root and vault`
   - `Step 1.5a — Install/update folder-notes`
   - `Step 1.5b — Install/update obsidian-icon-folder`
   - `Step 1.5c — Install/update iconize-reloader (bundled)`
   - `Step 2 — Detect legacy protocol doc`
   - `Step 2.5 — Detect legacy PostToolUse entries`
   - `Step 2.55 — Remove the legacy pre-commit shim`
   - `Step 2.6 — Assert Iconize frontmatter-feature settings`
   - `Step 2.7 — Icon-map scaffold (schema-aware, file-sync policy)`
   - `Step 3.5 — Register the repaint routine`
   - `Step 4 — Create callbacks dir`
   - `Step 4.5 — Ensure iconize data.json is gitignored`
   - `Step 4.6 — Report visible plugin registries`
   - `Step 5 — Verify`
   - `Step 6 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a report line for it". No-ops count only if they produced an explicit outcome line (e.g. `asserted`, `already-ignored`, `absent`, `kept-orphan`).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Architecture note (why this skill is smaller than before)

The PostToolUse hook is now **plugin-shipped**: it lives in `${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` and is auto-loaded by Claude Code when the plugin is enabled. This skill no longer mutates the consumer's `.claude/settings.json`. The hook self-gates on presence of `.claude/iconize/obsidian-icon-map.json` — so enabling the plugin in a vault that hasn't opted in is a no-op.

There is no pre-commit shim any more: commit-time repaint belongs to the `lazy-obsidian.repaint` daemon routine (Step 3.5), and a batch that bypassed the PostToolUse hook is caught by an operator-run `reconcile-dirty`.

## Artifacts scaffolded

| Artifact | Target path | Source |
|---|---|---|
| Icon-map | `.claude/iconize/obsidian-icon-map.json` | `${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json` |
| Callback dir (empty) | `.claude/callbacks/` | Created empty; user drops executables here |

The plugin no longer scaffolds a vault-local protocol doc. The single canonical home is `${CLAUDE_PLUGIN_ROOT}/references/lazy-obsidian.iconize-protocol.md` (cited by the worker and by icon-map matchers). Step 2 below migrates legacy installs by deleting any pre-1.0.0 vault-local copy.

## Step 1 — Locate repo root and vault

- Repo root (`<repo-root>`):
  - **Headless dispatch** — if the invoking prompt carries `repo=<abs>` (a `repo=`-targeted run, e.g. from `lazy-core.autosetup` / `lazy-obsidian.install`), `<repo-root>` **is** that path. Do **not** run `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target, so cwd-derived roots mutate the wrong repo.
  - **Interactive** — no `repo=` in the prompt: `<repo-root>` = `git rev-parse --show-toplevel` (cwd is the vault the operator is standing in).
- Obsidian config directory (`<vault>`): `<vault>` is `<repo-root>/.obsidian`. The `plugin-install` verb and every `<vault>/…` path below take it; the verb refuses `<repo-root>` itself. If `<repo-root>/.obsidian/` does not exist, abort with a message telling the user to initialize Obsidian first.
- Vault root for the `iconize_sync.py` worker: the worker takes the vault root, not the config directory, so every worker call passes `--vault <repo-root>`.
- Core CLI (`<core-cli>`): the core plugin's `bin/lazycortex-core` file, resolved once, before the first call. Ask this plugin's own locator for the core plugin's root: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/obsidian_locator.py" root lazycortex-core --start <repo-root> --sibling-base "${CLAUDE_PLUGIN_ROOT}/..")` prints it — the `$LAZYCORTEX_PLUGIN_DIRS` entry, the dev-vault sibling, or last the install recorded for this repo or for the whole user (never another project's, never a walk of `~/.claude/plugins/cache/`) — and `<core-cli>` is `<printed root>/bin/lazycortex-core`. A non-zero exit means core is not installed: abort with the `error: …` line it printed, which names every stage searched. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)`: the file carries no exec bit and is not on `PATH`.

Every write this skill makes itself into `<repo-root>/.claude/` goes through a `<core-cli>` verb, never `mkdir` / `cp` / `mv` / `Write` / `Edit` on the target, so a background install is not denied a write into a protected path. Content the skill computes itself (a merge result) is written with `Write` to `<repo-root>/.runtime/install-stage/<basename>` and landed with `file-sync --copy-diverged`.

Every mutating command below MUST target `<repo-root>` / `<vault>` explicitly (`--vault` with the value Step 1 names for that program, `git -C <repo-root>`, absolute `<repo-root>/…` paths) — never a cwd-relative path or a cwd walk-up. Only the Claude-run hook entrypoint (PostToolUse) is allowed to resolve the vault from cwd, because there cwd is guaranteed to be the repo.

## Step 1.5 — Install/update hard-dependency plugins

Three MANDATORY hard deps. No prompt, no skip. The user opted into iconize-install — iconize-sync is non-functional without all three, so asking "install folder-notes?" here would be pointless ceremony and (worse) invites the agent to silently treat "skip" as a valid outcome.

The `plugin-install` verb is version-aware and idempotent — always run it; never short-circuit because a manifest probe looked green. "Manifest present" does NOT mean "already current" — that's the verb's job.

| id | flag |
|---|---|
| `folder-notes` | — |
| `obsidian-icon-folder` | — |
| `iconize-reloader` | `--bundled` |

For each row, in order (each is its own ledger entry — 1.5a / 1.5b / 1.5c):

1. Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-obsidian" plugin-install <id> [<flag>] --vault <vault>)`. It prints one JSON line.
2. Record the state tuple `binary=<binary> overrides=<overrides> community=<community>` from the JSON fields of those names, plus every `warnings` entry, for the Step 6 report.
3. If the verb exits 1 (`status: refused`) → **ABORT the entire skill** with a clear error: "Hard dependency `<id>` could not be installed/updated (`<reason>`). iconize-sync requires all three. Resolve and re-run.", where `<reason>` is the JSON `reason`. Do not continue to subsequent rows or steps. No silent `skipped`, no continue-anyway. A failed hard dep is a failed install.

## Step 2 — Detect legacy protocol doc

Pre-1.0.0 versions of this skill scaffolded `.claude/protocols/obsidian.iconize.md` as a vault-local copy of the protocol mechanics. v1.0.0 retires that copy — the canonical home is the plugin's `references/lazy-obsidian.iconize-protocol.md`, reachable at `${CLAUDE_PLUGIN_ROOT}/references/lazy-obsidian.iconize-protocol.md` for any agent or human reader. Two identical copies were redundant in source, and the install copy added a drift surface that paid for nothing (the body had no per-vault customization seams).

This is now an orphan: a file the plugin no longer ships. Orphans are never deleted and never prompted — the user may have customized it, and we can't prove it's safe to remove.

- **Target absent** (`.claude/protocols/obsidian.iconize.md` does not exist) → no prompt. Outcome: **not-present**.
- **Target present** → leave the file untouched, silently. Outcome: **kept-orphan**. The Step 6 report notes the file is a retired duplicate so the user can delete it manually if they wish.

## Step 2.5 — Detect legacy PostToolUse entries

Plugin versions ≤ 0.1.23 wrote a `PostToolUse` entry into the consumer's `.claude/settings.json` with a hardcoded absolute plugin path. That entry is now obsolete (the hook is plugin-shipped) and stale (path pinned to an old plugin version). It is an orphan of a previous version.

Orphans are left in place silently — never deleted, never prompted. The consumer's `settings.json` is their territory; auto-stripping a region of it (even a stale one) risks discarding adjacent edits or a hook the user re-pointed deliberately. The plugin-shipped hook self-gates and is harmless alongside a stale duplicate; the report tells the user the entry is dead so they can remove it by hand.

1. Read `.claude/settings.json`. If missing or not an object → Outcome: **not-present**.
2. Walk `settings.hooks.PostToolUse` (if present). Any group whose `hooks[].command` contains the string `iconize_sync.py` is a legacy entry.
3. If one or more legacy groups are found → leave them untouched. Outcome: **kept-orphan** (count). The report names the file + path so the user can strip them manually. If none found → Outcome: **not-present**.

Never mutate `settings.json` in this step.

## Step 2.55 — Remove the legacy pre-commit shim

Plugin versions ≤ 2.x installed a pre-commit shim at `.githooks/pre-commit` and pointed `core.hooksPath` at `.githooks`. v3.0.0 retires the shim — commit-time repaint belongs to the `lazy-obsidian.repaint` routine, and the shim's `sync-staged` subcommand no longer exists, so a leftover shim fails (silently, `exit 0`) on every commit.

Unlike the orphans in Steps 2 / 2.5, the shim is deleted, not kept: the `HOOK_VERSION:` marker proves the file is ours verbatim (the install always copied the template without customization seams), and after 3.0.0 it can only misfire.

1. Read `<repo-root>/.githooks/pre-commit`. Absent → Outcome: **not-present**.
2. Present without a `HOOK_VERSION:` marker → not ours; leave untouched. Outcome: **kept-foreign**.
3. Present with the marker → delete the file. If `.githooks/` is now empty AND `git -C <repo-root> config core.hooksPath` returns `.githooks`, unset it (`git -C <repo-root> config --unset core.hooksPath`) and remove the empty dir with `Bash(rmdir <repo-root>/.githooks)`. Outcome: **legacy-shim-removed** (append **hooksPath-unset** when the config was cleared).

## Step 2.6 — Assert Iconize frontmatter-feature settings

The worker writes icon/color into frontmatter under `iconize_icon` and `iconize_color`. Iconize must be configured to paint from those exact keys.

**Required settings** (in `<vault>/plugins/obsidian-icon-folder/data.json` under the `settings` object):

| Key | Required value |
|---|---|
| `iconInFrontmatterEnabled` | `true` |
| `iconInFrontmatterFieldName` | `"iconize_icon"` |
| `iconColorInFrontmatterFieldName` | `"iconize_color"` |

These three keys are the `obsidian-icon-folder` block of `${CLAUDE_PLUGIN_ROOT}/templates/obsidian/plugin-settings.json`, which Step 1.5b's `plugin-install` already merged into `data.json` (creating it when absent) or aborted the skill. This step verifies that result and writes nothing.

Procedure:

1. Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/plugin_json.py" merge-overrides "${CLAUDE_PLUGIN_ROOT}/templates/obsidian/plugin-settings.json" obsidian-icon-folder <vault>/plugins/obsidian-icon-folder/data.json --dry-run)`.
2. Output `overrides-current` → outcome **asserted**.
3. Any other output, or a non-zero exit → outcome **refused: `<output>`**, quoting the command's output: Iconize is not configured to paint from frontmatter. No write, no prompt; continue to Step 2.7.
4. Report state: **asserted** / **refused: `<output>`**.

## Step 2.7 — Icon-map scaffold (schema-aware, file-sync policy)

The icon-map uses a bilateral version handshake (`schema_version` + optional `min_hook_version`). The worker's preflight renders hooks inert (exit 0, stderr diagnostic) on mismatch — so a stale schema silently disables syncing.

This step is quiet by default: it writes, merges, and migrates the icon-map silently and prompts **only** on a genuine per-key value conflict (the same key carries different values in the authored file and the shipped template, and we can't tell which should survive). Adding shipped keys, keeping authored keys, and applying a schema transform are all non-contradicting operations done silently. "Conflict" ≠ "bytes differ".

Retrieve `SCHEMA_VERSION`, `SUPPORTED_SCHEMA`, and `HOOK_VERSION` from the worker: `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/iconize_sync.py" --vault <repo-root> check-versions`.

### Decision matrix

**Pre-flight (case 0): legacy-path migration.** Pre-1.0.0 versions of this skill placed the icon-map at `.claude/obsidian-iconize/icon-map.json`. The 1.0.0 layout is `.claude/iconize/obsidian-icon-map.json` — `iconize/` as the resolver subsystem dir, file name carries the platform tag. A path move is a clean move with no content change — apply it silently, no prompt, with one verb call:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> move-file --src <repo-root>/.claude/obsidian-iconize/icon-map.json --dst <repo-root>/.claude/iconize/obsidian-icon-map.json --prune-src-dir)
```

Map its JSON `state`:

- `moved` — the legacy file moved to the new path (and `.claude/obsidian-iconize/` was removed if left empty). Outcome contributes `path-migrated` to the Step 6 report; then continue with cases 1–5 below against the new path (the file is now at the new path → cases 2-or-later apply, never case 1).
- `kept-both` — both the legacy and the new path exist; the verb never overwrites. The legacy file stays as a **kept-orphan** and the step proceeds against the new path.
- `absent` — no legacy file; nothing to migrate, proceed against the new path.
- `failed` (exit 3) — the move did not land; report **failed** for the pre-flight and proceed against the new path.

Cases 1–5 below operate on `<repo-root>/.claude/iconize/obsidian-icon-map.json`:

1. **Target missing** → install the plugin's template with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --dst <repo-root>/.claude/iconize/obsidian-icon-map.json)`; the verb creates the directory. No prompt. State: **installed** (the verb's `installed`; `failed`, exit 3, is state **failed**). Then record the template as the snapshot the next merge compares against: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --dst <repo-root>/.claude/iconize/obsidian-icon-map.base.json --copy-diverged)`.
2. **Target present, `schema_version == SCHEMA_VERSION`** (handshake OK):
   - Byte-identical to template → no prompt; record the template as the snapshot with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --dst <repo-root>/.claude/iconize/obsidian-icon-map.base.json --copy-diverged)`. State: **unchanged**.
   - Byte-differs (authored customizations on the current schema) → **three-way merge silently**, no top-level drift prompt, through the plugin's merge verb:

     ```
     Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-obsidian" icon-map-merge <repo-root>/.claude/iconize/obsidian-icon-map.json --shipped "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --out <repo-root>/.runtime/install-stage/obsidian-icon-map.json --base <repo-root>/.claude/iconize/obsidian-icon-map.base.json)
     ```

     The verb merges every top-level key and nested entry (registries' inner maps, `matchers[]` keyed by `id`, `stage_colors`) against `obsidian-icon-map.base.json`, the snapshot of the template the map was last merged from: a value only the template changed takes the template's value, a value only the operator changed stays, a key the template removed and the operator left untouched is removed, a key only the template added is **added**, and only a key both sides changed is a genuine conflict — a template removal of a key the operator changed included, where `take-shipped` removes the key. The top-level `paint_roots` is the operator's: an authored value is kept as it is and never raises a conflict. Without a snapshot the merge is two-way: a key both sides carry with different values is a conflict. The verb only reads the snapshot; the skill records the current template as the snapshot, a tracked file beside the map, once the map itself is in place — on `unchanged`, and on `merged` after the copy below lands. It prints `{"state", "added", "conflicts", "kept_authored", "took_shipped"}`:
     - `unchanged` (exit 0) — nothing to add, nothing written; record the template as the snapshot with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --dst <repo-root>/.claude/iconize/obsidian-icon-map.base.json --copy-diverged)`. State: **unchanged**.
     - `conflicts` (exit 1) — nothing written; `conflicts` lists each `{path, authored, shipped}`. One `AskUserQuestion` per conflict — no bulk "resolve all" shortcut, each conflict is a separate decision — with its context filled per key:

       ```
       Context (print before asking):
       - Where: /lazy-obsidian.iconize-install · Step 2.7 — Icon-map scaffold, case 2 merge; target <repo-root>/.claude/iconize/obsidian-icon-map.json
       - Found: `<key path>`: authored `<authored value>` vs shipped `<shipped value>`
       - Why asking: the same key carries incompatible values on both sides; nothing can tell which should survive
       - Answers: `keep-authored` — your value stays for this key; `take-shipped` — the template value replaces it; applied in the single atomic write that ends the merge; the merge then records the current template as the snapshot, so this key is asked about again only when a later template changes it
       AskUserQuestion: header "Icon-map conflict", question "obsidian-icon-map.json key `<key path>` — keep your value `<authored value>` or take the shipped `<shipped value>`?", options `keep-authored` — "your value stays", `take-shipped` — "the template value replaces yours".
       ```

       This is the ONLY prompt this case can raise; when there are no value conflicts the merge is fully silent. Then run the same command again with one `--resolve <path>=<keep-authored|take-shipped>` per answer. A run with no user channel (`lazy-core.autosetup`) asks nothing: the step is `needs-interactive` and nothing is written.
     - `merged` (exit 0) — the merged icon-map is in the stage file. Land it with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src <repo-root>/.runtime/install-stage/obsidian-icon-map.json --dst <repo-root>/.claude/iconize/obsidian-icon-map.json --copy-diverged)`; the verb byte-verifies the target (`failed`, exit 3, is state **failed**). Then remove the stage file, whether the copy landed or failed: `Bash(rm <repo-root>/.runtime/install-stage/obsidian-icon-map.json)`. Only when the copy landed, record the template as the snapshot with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --dst <repo-root>/.claude/iconize/obsidian-icon-map.base.json --copy-diverged)`; after a failed copy the snapshot is left as it was, so the next run still sees the template's changes. State: **merged** (annotate the count of `added`, `kept_authored`, `took_shipped`).
     - exit 2 — an input is not a JSON object or the stage file cannot be written; the reason is on stderr. State: **failed**.
3. **Target present, `schema_version` (call it `N`) `< SCHEMA_VERSION` and a migration chain `N → N+1 → … → SCHEMA_VERSION` is fully covered by the transforms table below.** A missing `schema_version` is treated as `N=1` (pre-handshake back-compat). The schema transform is a non-contradicting in-place upgrade — **apply it silently**, no prompt. Apply each chain step in order; each step mutates `schema_version` to its target and applies its transform. A step's implementation verb rewrites the file itself; any content the skill computes on top lands through the stage file and `file-sync --copy-diverged`, a stage file left by an earlier run removed with `Bash(rm <repo-root>/.runtime/install-stage/obsidian-icon-map.json)` before the `Write`, and the stage file removed the same way after the copy, whether it landed or failed. Preserve all keys not touched by any step (registries, stage_colors, matchers' unrelated fields, key order). State: **migrated-v`N`-to-v`SCHEMA_VERSION`** (e.g. `migrated-v1-to-v2`, future `migrated-v2-to-v3`, `migrated-v1-to-v3` for a two-step walk). After migrating, if the file now byte-differs from the current-schema template, run the case-2 three-way merge on top (silent except per-key value conflicts).

   #### Transforms table (one row per `N → N+1` step)

   When a worker version is released that bumps `SCHEMA_VERSION`, the author adds a row here describing the in-place transform from the previous schema. The walker concatenates rows whose source ≥ the consumer's `N` and whose target ≤ `SCHEMA_VERSION`. If any step in `N → … → SCHEMA_VERSION` is missing from this table, fall through to case 3a below.

   | Step | Transform | Implementation |
   |---|---|---|
   | 1 → 2 | Drop every `emit` key from every matcher; drop the legacy top-level `version` string (worker reads `schema_version` only); set `schema_version: 2`. | `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/iconize_sync.py" migrate-1-to-2 <icon-map path>` (rewrites the file in place atomically) |

   #### 3a. Older schema with no migration path

   `schema_version < SCHEMA_VERSION` but the chain is incomplete (some intermediate step has no transforms-table row). Treat as a configuration error in the plugin itself, not a consumer fault — the plugin can't safely transform the file, so this IS a genuine conflict (we can't reconcile the authored content with the current schema without losing data). Ask once; do not offer a partial migration — half-applying the chain is worse than not applying it.

   ```
   Context (print before asking):
   - Where: /lazy-obsidian.iconize-install · Step 2.7 — Icon-map scaffold, case 3a; target <repo-root>/.claude/iconize/obsidian-icon-map.json
   - Found: file at `schema_version: <N>`, worker `SCHEMA_VERSION: <M>`; no transforms-table row for step `<K → K+1>`
   - Why asking: the plugin cannot transform the file without losing data — a plugin defect, not a consumer fault
   - Answers: `merge-shipped` — file replaced with the plugin's empty current-schema template; EVERY authored registry, matcher, and stage-colour is wiped; `keep-local` — file untouched, state **migration-path-missing**, surfaced as FAIL; syncing stays disabled until a plugin release adds the missing transform
   AskUserQuestion: header "Icon-map schema", question "obsidian-icon-map.json is at schema v<N>, the worker needs v<M>, and no migration path covers step <K → K+1>. Replace it with the empty current-schema template, or keep it as is?", options `merge-shipped` — "replace with the empty template — all authored registries, matchers, and stage-colours are lost", `keep-local` — "keep the file; report migration-path-missing as FAIL".
   ```

   On `merge-shipped`, land the template through the core verb: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/iconize/obsidian-icon-map.json" --dst <repo-root>/.claude/iconize/obsidian-icon-map.json --copy-diverged)`. The verb's `refreshed` (or `unchanged`) is state **replaced-with-template**; `failed` (exit 3) is state **failed**. Then run the `paint_roots` seeding below, as for case 1.
4. **Target present, `schema_version` outside `SUPPORTED_SCHEMA` on the high side** (future version the installed worker doesn't know) → **plugin too old** blocker. Report and do not edit. State: **blocker-plugin-too-old**.
5. **Target present, `schema_version == SCHEMA_VERSION` but `min_hook_version` exceeds the installed `HOOK_VERSION`** → same **plugin too old** blocker.

### Seeding `paint_roots`

`paint_roots` is the top-level list of repo-relative directory prefixes the worker may paint inside; outside them the worker neither reads nor writes the note; existing icon keys there stay as they are. The shipped template carries `[ "specs" ]`, but the consumer's spec content root is theirs to name, so the seeded value is read from config rather than copied from the template.

Run this after the case above has landed its write, and only when the key is being **introduced** — case 1 (fresh install) or case 3a `merge-shipped` (the template replaced the file; seeded exactly as case 1), or case 2 / case 3 where the merge added `paint_roots` because the authored file did not carry it. An authored `paint_roots` already on disk is the operator's; never rewrite it here, and never widen or narrow it to match the template.

1. Get `spec.vault_root` with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec --key vault_root --cwd <repo-root>)` (`null` when absent). Absent key, absent `spec` section, or absent settings file → `specs`.
2. Write `paint_roots` as that single value: `[ "<vault_root>" ]`. In case 2 / case 3 the value goes into the merged content before it is staged, so it lands in the same `file-sync` write. In case 1, when the installed template's `paint_roots` is not already `[ "<vault_root>" ]`, remove a leftover stage file first (`Bash(rm <repo-root>/.runtime/install-stage/obsidian-icon-map.json)` when one is there), `Write` the template content with that value to `<repo-root>/.runtime/install-stage/obsidian-icon-map.json`, land it with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src <repo-root>/.runtime/install-stage/obsidian-icon-map.json --dst <repo-root>/.claude/iconize/obsidian-icon-map.json --copy-diverged)`, then remove the stage file with `Bash(rm <repo-root>/.runtime/install-stage/obsidian-icon-map.json)`, whether the copy landed or failed.

No prompt: this seeds a key the consumer did not have, which is a non-contradicting addition exactly like every other shipped-key addition in case 2. Outcome contributes `paint-roots-seeded=<vault_root>` to the Step 2.7 report line; omit the annotation when the key was already authored.

A consumer whose icon-map predates this key and who has not re-run the install keeps the key absent, and the worker reads that as the whole vault being open to painting — the behaviour every icon-map had before the key existed.

### Conflict-prompt discipline

The only prompts this step raises are the per-key value-conflict prompts in case 2 (and the single can't-reconcile prompt in case 3a). A clean install (case 1), a no-op (case 2 byte-identical), a non-contradicting merge (case 2 with no value conflicts), a path move (case 0), and a schema transform (case 3) are all silent. Never raise a generic overwrite/keep-local drift prompt — bytes differing is not a conflict; only the same key carrying incompatible values on both sides is.

## Step 3.5 — Register the repaint routine

Commit-time repaint reacts to the commit instead of riding inside it: a pre-commit rewrite
would leave frontmatter dirty behind the commit it fired on, which under the daemon halts
the whole runtime.

Skip the whole step when this repo runs no daemon: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get daemon --verbatim --cwd <repo-root>)` prints `null`.
Outcome: **no-daemon**.

Register through the core `reconcile-routine` verb — never by hand-editing the registry, and
never the plain `routine-register` verb, which aborts on a name it already knows and would leave
a vault registered by an older version of this step on that shape forever:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine lazy-obsidian.repaint --cfg-json '<cfg-json>' --managed type,watch,command,git_author --cwd <repo-root>)
```

`<cfg-json>` is the shipped `cfg` below with `<default-branch>` filled. The verb prints
`{"status": "registered|refreshed|unchanged"}` and exits 0 — that status is the step's outcome —
or `{"status": "error", "reason": …}` and exits 1, which is the outcome `failed: <reason>`.

The shipped `cfg`:

```json
{
  "type": "git",
  "watch": "new_commits",
  "branch": "<default-branch>",
  "interval_sec": 60,
  "ignore_halt": true,
  "command": ["lazycortex-obsidian", "reconcile-commit"],
  "git_author": {
    "name": "lazy-obsidian.repaint",
    "email": "lazy-obsidian.repaint@bot.invalid"
  }
}
```

`<default-branch>` is the repo's own default branch. There is deliberately no `path_filter` and no
`filter` — a matcher callback can key on a non-markdown file, so narrowing the trigger would
silently drop repaints. `ignore_halt: true` because the routine must run precisely when a dirty
tree has stopped everything else, since that dirt is what it clears. `git_author` is the identity
the worker stamps on its own commits, and the one every consumer of system-vs-operator authorship
reads, so a repaint never wakes a sibling coordinator as an operator edit.

`--managed type,watch,command,git_author` names the keys only this plugin can know: the watch mode,
the worker the daemon resolves, the bot identity every authorship check keys on. Those are corrected
to the shipped value on every run, which is what brings a vault registered by an older version of
this step current. `interval_sec`, `branch` and `ignore_halt` stay outside the list — the operator
could reasonably have tuned any of them, and the verb fills each in only when the recorded
entry never carried it. Outcome: **registered** / **refreshed** / **unchanged** (the verb's own
word) / **no-daemon**.

Then prune the legacy duplicate of that identity. Earlier releases of this step also wrote the
same `git_author` block into `experts["lazy-obsidian.repaint"]` in `lazy.settings.json`, because
sibling coordinators read the experts table alone; they read the routine registry too now, so the
duplicate is dead config — and an experts entry carrying no `agent` is a FAIL in core's expert
preflight (`missing 'agent' reference`), which the entry can never satisfy: no agent serves it,
it names an identity rather than a role. When `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key lazy-obsidian.repaint --cwd <repo-root>)` shows
the key, delete it through the core verb (so a background install is not denied the write), leaving
the routine's own `git_author` as the single record:
`Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key 'lazy-obsidian.repaint' --delete --cwd <repo-root>)`. Outcome:
**identity-pruned** / **identity-absent**.

Then paint what predates the routine. A git-watch routine records the current HEAD on its first
tick and dispatches nothing for history, so every note committed before this moment would keep
whatever icon it has forever:

```
"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/iconize_sync.py" --vault <repo-root> reconcile
```

Commit the paths it reports. Outcome: **backfilled-<count>** / **backfill-clean**.

## Step 4 — Create callbacks dir

Create the directory with a `.gitkeep` so it is tracked, through the core verb so a background install is not denied the write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> ensure-dirs --gitkeep <repo-root>/.claude/callbacks)
```

Leave it otherwise empty. (Users drop executable scripts here to implement exotic `callback:` matchers.) Map the verb's JSON `results` entry: `state: created` → **created**, `state: already-exists` → **already-present**, and append **.gitkeep-added** when `gitkeep` is `installed`. A `not-a-directory` or `failed` state (exit 3 for `failed`) is reported with that word. An entry whose `gitkeep` is `failed` (exit 3, the path listed under `failed`, while `state` is still `created` or `already-exists`) is a failure too: report **failed** with the path — the directory exists, but without its keep-file git does not track it.

## Step 4.5 — Ensure iconize `data.json` is gitignored

Iconize (`obsidian-icon-folder`) stores the vault's full icon-mapping database (path → icon, plus `settings` / `rules` / `recentlyUsedIcons`) in `.obsidian/plugins/obsidian-icon-folder/data.json`. The file is rewritten on every icon click and by the bundled `iconize-reloader` plugin (which bridges folder-note frontmatter into folder-keyed entries) — so it's runtime state, not source. Tracking it produces merge conflicts on every branch switch and noisy diffs on every commit.

Because this step runs only inside `iconize-install`, the opt-in is implicit: the user is scaffolding iconize-sync, so they clearly intend to use it.

1. `entry = ".obsidian/plugins/obsidian-icon-folder/data.json"` (repo-root relative — the path iconize writes regardless of vault subdir, because the vault is `.obsidian/` under the repo root per Step 1).
2. With `<core-cli>` from Step 1, write the line through the core verb, silently — no create/skip prompt; this is the one `.gitignore` line the skill manages, and the verb never touches other lines:
   `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> gitignore-ensure .obsidian/plugins/obsidian-icon-folder/data.json --cwd <repo-root>)`
   It prints one JSON line. Map its `state`: `created` → **gitignore-created**, `updated` → **added**, `already-present` → **already-ignored**.
3. When the JSON `tracked` list names `entry`, emit a one-line WARN in the report reminding the user to run `git rm --cached <entry>` to stop tracking it. Never auto-`git rm` — that's a history-touching action, user's call.

Idempotent: re-running reports **already-ignored** every time after the first write. This is the only `.gitignore` line the skill manages — it never touches other entries.

## Step 4.6 — Report visible plugin registries

Plugin-shipped iconize registries (`plugins/claude/<plugin>/references/<ns>.iconize-registry.json`, see `${CLAUDE_PLUGIN_ROOT}/references/lazy-obsidian.iconize-registry-contract.md`) are **never merged into the icon-map** — the worker discovers and composes them live on every run. This step only shows the operator which registries the worker will see from here.

Enumerate them the way the worker does: walk each root in `$LAZYCORTEX_PLUGIN_DIRS` (when set — dev trees only), else `<repo-root>/plugins/claude/*` (dev-vault fallback), plus — for every plugin those roots do not already name — the `installPath` of its highest-version record in `~/.claude/plugins/installed_plugins.json` among the records made for this repo or for the whole user (consumer install; another project's record never counts, and the plugin cache is never walked across versions) for `references/*.iconize-registry.json`, and list `<plugin>: <registry filename> (<N> matchers)` per hit. An empty result is normal on a vault with no registry-shipping plugins installed.

Outcome: **registries-visible-<count>** / **no-registries**.

## Step 5 — Verify

Run the worker's `--vault <repo-root> check-versions`. Expect exit 0. Report shape includes:

- `icon_map_schema.status` — `ok` / `incompatible` / `missing`.
- `icon_map_schema.declared`, `icon_map_schema.min_hook_version` — echo.

An `incompatible` status surfaces as a drift finding; re-run Step 2.7 to resolve.

Then run `--vault <repo-root> --dry-run reconcile` and print the plan so the user can see what a full sweep would do. Do not apply.

## Step 6 — Report

One bullet per step, in order — missing bullet = skipped step, back up and run it.

- **Step 1** — repo-root + vault paths (or abort reason).
- **Step 1.5a** `folder-notes`: state tuple (`binary=created|updated-<x>-to-<y>|unchanged overrides=... community=...`). Never `skipped` — hard deps abort the skill instead.
- **Step 1.5b** `obsidian-icon-folder`: state tuple. Never `skipped`.
- **Step 1.5c** `iconize-reloader`: state tuple. Never `skipped`.
- **Step 2** legacy protocol doc: **kept-orphan** / **not-present**.
- **Step 2.5** legacy PostToolUse: **kept-orphan** (count) / **not-present**.
- **Step 2.55** legacy pre-commit shim: **legacy-shim-removed** (+ **hooksPath-unset**) / **kept-foreign** / **not-present**.
- **Step 2.6** Iconize frontmatter settings: **asserted** / **refused: `<output>`**.
- **Step 2.7** icon-map: **installed** / **unchanged** / **merged** (with `additions=N conflicts-kept-authored=N conflicts-took-shipped=N`; append `paint-roots-seeded=<vault_root>` when the key was introduced this run) / **migrated-v`N`-to-v`SCHEMA_VERSION`** / **replaced-with-template** / **migration-path-missing** / **blocker-plugin-too-old** / **failed**. Prepend **path-migrated** when the v1.0.0 legacy-path pre-flight moved the file; **kept-orphan** for the legacy path when both old and new paths exist.
- **Step 3.5** repaint routine: **registered** / **refreshed** / **unchanged** / **no-daemon**, plus the legacy-identity prune (**identity-pruned** / **identity-absent**) and backfill outcomes.
- **Step 4** callbacks dir: **created** / **already-present** / **.gitkeep-added** / **not-a-directory** / **failed**.
- **Step 4.5** `.gitignore` (iconize data.json): **added** / **already-ignored** / **gitignore-created**; WARN when the verb's `tracked` list names the entry (user runs `git rm --cached`, never auto).
- **Step 4.6** plugin registries: **registries-visible-<count>** (one line per registry) / **no-registries**.
- **Step 5** verify: `check-versions` status + `reconcile --dry-run` summary.

Next steps: "run `lazy-obsidian.iconize-config` to seed registries, then `lazy-obsidian.iconize-sync reconcile`." Add consequence lines for any **kept-local** outcome (2.7, 3), for a **refused** Step 2.6 (icons will not paint from frontmatter until Iconize settings carry the shipped values; re-run after fixing them) and for any **kept-orphan** (2, 2.5 — note the file is a retired duplicate the user can delete by hand). Hard-dep failures abort before Step 6.

## Failure modes

- **`/lazy-obsidian.iconize-install` aborts: no `.obsidian/` found** — the repo root has no Obsidian vault directory → initialize Obsidian in this repo first, then re-run.
- **`/lazy-obsidian.iconize-install` aborts: "Hard dependency `<id>` could not be installed/updated"** — the `plugin-install` verb refused `folder-notes`, `obsidian-icon-folder`, or `iconize-reloader`; the quoted reason is its `reason` (registry unreachable, id not in the registry, release fetch failed with nothing cached, or the vault's `community-plugins.json` not an array) → fix what the reason names, then re-run.
- **`/lazy-obsidian.iconize-install` reports `unknown subcommand: ensure-dirs` or `unknown subcommand: move-file`** — the installed lazycortex-core is older than this plugin and lacks the verb → update it with `/plugin update lazycortex-core@lazycortex`, then re-run.
- **`/lazy-obsidian.iconize-install` aborts: core not installed** — no stage of the `<core-cli>` resolver found `bin/lazycortex-core` → install `lazycortex-core@lazycortex`, then re-run.

## Idempotency

Safe to re-run. Quiet file-sync prompts only on a genuine same-region/same-key conflict — never merely because bytes differ. Step 2 (legacy protocol doc) and Step 2.5 (legacy PostToolUse) never mutate: they report **kept-orphan** every run while the orphan is on disk, **not-present** once the user removes it by hand. The icon-map (Step 2.7) is silent on install / no-op / clean merge / schema transform and asks only per conflicting key value.

## Conflict-prompt discipline

The skill is quiet by default. The only `AskUserQuestion` prompts it raises are genuine conflicts, each as its own one-question prompt: per-conflicting-key icon-map merges (Step 2.7 case 2 / can't-reconcile case 3a). Orphans and clean applies are silent. "Conflict" means the same key/region carries incompatible values on both sides — bytes differing is not a conflict.
