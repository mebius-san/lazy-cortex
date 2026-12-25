---
name: lazy-obsidian.install
description: "Run when the operator asks to set up Obsidian for this repo or wire up a fresh vault, after a plugin update, or when tag pages render empty, the tag-page template is missing from `.claude/templates/`, icons are unpainted, or diagrams render unstyled. The plugin family's root entry point; it chains `/lazy-obsidian.iconize-install` and `/lazy-obsidian.diagram-install`."
allowed-tools: Read, Write, Edit, Bash(git rev-parse*), Bash(ls *), Bash(date *), Bash(diff *), Bash(printenv *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), AskUserQuestion, Skill, Agent
---
# Install lazycortex-obsidian

Bootstrap the plugin in the right scope. What this skill does, in one pass:

- Syncs rule templates shipped by the plugin into the matching rules directory — install-managed mirrors: stale copies are overwritten from the shipped source, orphans left in place.
- Scaffolds the tag-page template consumed by the `lazy-obsidian.gen-tag-pages` agent — project scope only, seeded once and never touched again.
- Neither path ever prompts.
- At project scope this skill is the root entry point for the plugin family: after the rule/template work it installs Dataview (needed by tag pages), syncs and enables every CSS snippet the plugin ships (the plugin owns `appearance.json` through its `snippet-enable` verb, which `lazy-review.install` calls too), and runs `/lazy-obsidian.iconize-install` and `/lazy-obsidian.diagram-install` so a fresh vault reaches a usable state.

The plugin's rules are whatever `rules/` ships; Step 2 enumerates them. A no-longer-shipped rule such as `lazy-obsidian.vault-hygiene.md` from an earlier version stays in place as a kept-orphan (it is never auto-deleted).

## Execution discipline (MANDATORY — read before any action)

This skill has 10 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Detect install scope`
   - `Step 2 — Determine paths`
   - `Step 3 — Sync rule templates`
   - `Step 4 — Sync the tag-page template`
   - `Step 5 — Install Dataview`
   - `Step 6 — Run /lazy-obsidian.iconize-install`
   - `Step 6.5 — Sync + enable plugin snippets`
   - `Step 6.6 — Run /lazy-obsidian.diagram-install`
   - `Step 7 — Verify / Report`
   - `Step 8 — Seed lazy.settings.json`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a report line for it". No-ops count only if they produced an explicit outcome line (e.g. `installed`, `unchanged`, `merged`, `kept-orphan`, `chained`).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1: Detect install scope

- Scope = **where the plugin is actually enabled**, not where `/plugin install` last ran.
- The `scope` field in `installed_plugins.json` records the install command's origin, which drifts from the activation scope — a plugin enabled per-project in `.claude/settings.json` can carry an install record of `scope: "user"`.
- Enablement is the source of truth for where config belongs.

Resolve it via the core CLI, which reads `enabledPlugins` from the project settings first, then the global settings, and falls back to the install record's own `scope` only when neither settings file enables the plugin.

**Resolve the project root (`<repo-root>`) first**, by run kind — the `<core-cli>` resolver below and every later step use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `git rev-parse --show-toplevel`.
3. Not in a git repo: fall back to the current working directory — but warn the user.

**The Obsidian config directory (`<vault>`)** is `<repo-root>/.obsidian`. The `plugin-install` and `snippet-enable` verbs and every `<vault>/…` path below take it; both verbs refuse `<repo-root>` itself.

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file. Ask this plugin's own locator for the core plugin's root: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/obsidian_locator.py" root lazycortex-core --start <repo-root> --sibling-base "${CLAUDE_PLUGIN_ROOT}/..")` prints it — the `$LAZYCORTEX_PLUGIN_DIRS` entry, the dev-vault sibling, or last the install recorded for this repo or for the whole user (never another project's, never a walk of `~/.claude/plugins/cache/`) — and `<core-cli>` is `<printed root>/bin/lazycortex-core`. A non-zero exit means core is not installed: abort with the `error: …` line it printed, which names every stage searched. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-obsidian@lazycortex --cwd <repo-root>)
```

The command prints exactly one word:
- `project` — enabled in `<repo-root>/.claude/settings.json` (project wins even when the install record's scope is `user`, and when both scopes enable it); Steps 3–4 target `<repo-root>/.claude/`, and the project-scope-only Steps 5–6.5 run.
- `user` — enabled only in `~/.claude/settings.json` (or the fallback resolved there); Steps 3–4 target `~/.claude/`, and the project-scope-only steps skip.
- `not-installed` — `lazycortex-obsidian@lazycortex` is absent / has an empty array in `~/.claude/plugins/installed_plugins.json`; the plugin has never been installed on this machine.

The scope is derived — do NOT ask.

**Do NOT compare an entry's `projectPath` against the current working directory.** Step 2 targets `<repo-root>` (resolved above — the `repo=` dispatch arg when headless, else `git rev-parse --show-toplevel` in the current cwd) regardless of any entry's `projectPath`. A `projectPath` mismatch is **never** grounds for aborting.

Abort **only** on `not-installed` — the shared plugin cache is the sole proof of installation, and enablement cannot substitute for missing sources. In that case tell the user to install it first:
```json
"enabledPlugins": { "lazycortex-obsidian@lazycortex": true }
```
then run `/plugin install lazycortex/lazycortex-obsidian`.

## Step 2: Determine paths

Enumerate every rule file shipped by the plugin via `Bash(ls <installPath>/rules/*.md)` — never hardcode filenames. `<installPath>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-obsidian --cwd <repo-root>` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-obsidian/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records. Never read `installed_plugins.json` for it by hand — in a repo that authors the plugin that hands back the previous publish instead of the sources at hand, and every role, rule, template, or tier row added since is silently missed.

For each source file `<installPath>/rules/<name>.md`, the rule destination by scope is:

| Scope | Rule destination |
|---|---|
| `user` | `~/.claude/rules/<name>.md` |
| `project` | `<repo-root>/.claude/rules/<name>.md` |

`<repo-root>` is the project root Step 1 resolved.

If the glob returns zero files, abort and tell the user the plugin cache is empty — they likely need to run `/plugin update lazycortex-obsidian@lazycortex` first.

## Step 3: Sync rule templates (file-sync policy)

### Enumerate source and target

- Source rules: `Bash(ls <installPath>/rules/*.md)`.
- Owned namespaces: the plugin name minus the `lazycortex-` prefix (so `lazycortex-obsidian` → `lazy-obsidian`), plus every unique `<ns>.` prefix appearing in source rule filenames.
- Target directory `<targetRulesDir>`: the rule destination's directory from Step 2.

### Per-rule decision (quiet file-sync)

Rules are install-managed mirrors: the plugin owns every byte, and a consumer who wants different content authors their own rule file rather than editing the mirror. So a target that differs from the shipped source is a stale copy, and the sync never prompts.

Run one `file-sync` call over the whole rules directory, one `--owned-glob` per owned namespace. The write goes through the verb so a background install is not denied a write into `.claude/`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src <installPath>/rules --dst <targetRulesDir> --copy-diverged --owned-glob '<ns>.*.md')
```

The verb creates `<targetRulesDir>` when missing and prints a JSON receipt; take each rule's state from its `results` entry:

1. **Absent** — target missing, source present → copied. State **installed**.
2. **Byte-identical** — both present and equal → no action. State **unchanged**.
3. **Different** — both present and the bytes differ → overwritten from the shipped source and byte-verified. State **refreshed**, or **failed** when the target still differs afterwards (the verb lists it under `failed` and exits 3).
4. **Orphan** — target present inside an owned namespace, source missing → left in place. State **kept-orphan**. Orphans are never deleted: the rule may still be relied on, and we can't prove removal is safe.

The verdict is the verb's byte comparison, never an impression from reading the two files.

Orphans are silently kept. Users upgrading from an earlier version see `lazy-obsidian.vault-hygiene.md` reported as **kept-orphan** (the rule was retired when `lazy-obsidian.config` was removed; vault-plugin setup now lives in the `plugin-install` verb + `/lazy-obsidian.iconize-install`) — the report notes it is retired so the user can delete it by hand.

### Namespace-scoped orphan handling

Orphan detection only considers target files whose filename starts with one of this plugin's owned namespaces (just `lazy-obsidian.*` today). Rules from other plugins and user-authored rules in unrelated namespaces are never reported as orphans.

## Step 4: Sync the tag-page template (project scope only)

The `lazy-obsidian.gen-tag-pages` agent reads its template from the consumer repo at a fixed path. This step scaffolds (and quietly re-syncs) that file. **Skip this step entirely when scope is `user`** — tag pages only make sense per-vault, so there is no global install mode.

### Paths

- Source: `<installPath>/templates/obsidian/tag-page-template.md`
- Target: `<repo-root>/.claude/templates/lazy-obsidian.tag-page-template.md`

### Per-file decision (seed, not mirror)

This file is **not** an install-managed mirror, and Step 3's overwrite-on-drift policy does not apply to it. The vault is expected to tailor its tag pages, and there is no `_local` override path for this template — the file itself is the customisation surface. So the shipped copy is a seed.

Run `file-sync` in file mode, without `--copy-diverged`. The write goes through the verb so a background install is not denied a write into `.claude/`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src <installPath>/templates/obsidian/tag-page-template.md --dst <repo-root>/.claude/templates/lazy-obsidian.tag-page-template.md)
```

The verb creates `<repo-root>/.claude/templates/` when missing. Map its single `results` state:

1. **Absent** — `installed` → the seed was copied. State **installed**.
2. **Present** — `unchanged` or `diverged`, whatever the file contains → left byte-for-byte. State **kept-local**.
3. `failed` (exit 3) → the copy did not verify. State **failed**.

No comparison, no merge, no prompt, ever. Once the file exists it belongs to the vault, and a plugin update that changes the shipped default does not reach it. No orphan detection is needed — the plugin owns exactly one template file under this name.

This is a genuine seed and stays absent-only; the File-sync policy's refresh rule for install-managed values does not reach it. The test that separates the two is ownership after the write, not the shape of the check: this file has no `_local` override path, so the copy in the vault IS the operator's editing surface. A value with an override path elsewhere, or one the operator is never expected to touch, is the plugin's and gets refreshed.

A vault still carrying the pre-namespace name (`obsidian.tag-page-template.md`) is not this step's business: renaming a consumer file that drifted from the naming canon belongs to `lazy-core.doctor` / `lazy-core.autosetup`, which own that canonicalisation for every plugin at once. This step only ever seeds the canonical name.

### Agent availability

The agent itself (`lazy-obsidian.gen-tag-pages`) is shipped by the plugin at `<installPath>/agents/lazy-obsidian.gen-tag-pages.md` and becomes available automatically when the plugin is enabled — nothing to copy into the consumer repo. Only the template is project-local.

## Step 5: Install Dataview (project scope only)

Tag pages rely on the Dataview Obsidian plugin to render the `Index` section — it is a hard dependency for the vault setup, not an optional add-on. Skip this step entirely when scope is `user` — tag pages are a vault concern. No opt-in prompt: plugin enabled means full functionality, so the full vault setup installs Dataview unconditionally.

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-obsidian" plugin-install dataview --vault <vault>)` unconditionally — the verb is version-aware and idempotent (installs if missing, updates if the source is newer, no-ops when current) and re-enforces the opinionated override block from `plugin-settings.json` on every run. It prints one JSON line; record the state tuple `binary=<binary> overrides=<overrides> community=<community>` from the fields of those names, plus any `warnings`, for the final report. Outcome: state tuple.

If the verb exits 1 (`status: refused`), surface the failure and record `failed:<reason>` with the JSON `reason` — without Dataview the `Summary` section still renders but the `Index` DataviewJS block stays blank. Re-running this skill later picks Dataview up once the network is available.

## Step 6: Run `/lazy-obsidian.iconize-install` (project scope only)

Skip this step ONLY when scope is `user` — iconize-sync is a vault concern.

No opt-in prompt: the full vault setup installs iconize-sync unconditionally (plugin enabled means full functionality). The child skill is itself quiet and idempotent — it installs Iconize + Folder Notes + iconize-reloader via the `plugin-install` verb, scaffolds the icon-map + repaint routine, asserts Iconize frontmatter settings, manages its one `.gitignore` line, and version-checks its hard deps — silently re-running every state and prompting only on a genuine conflict. None of those states are observable from the icon-map file alone, so always run it; never short-circuit on a probe.

Invoke `/lazy-obsidian.iconize-install` as the next skill call, forwarding the target explicitly as `repo=<repo-root>` so the child mutates the target repo and not the coordinator's cwd. Record **chained** for the report.

## Step 6.5: Sync + enable plugin snippets (project scope only)

Skip this step ONLY when scope is `user` — CSS snippets are a vault concern.

Installs every CSS snippet the plugin ships and enables all of them with one `appearance.json` edit. The plugin owns `appearance.json` through its `snippet-enable` verb, which `lazy-review.install` calls too — `diagram-install` only declares its files, it no longer writes them.

### Sync (file-sync policy)

Run one `file-sync` call over the whole snippets directory, without `--copy-diverged`. The verb enumerates the shipped set itself, so never hardcode the snippet list and never copy a snippet with a command of your own: a shell command that names the plugin cache stops the run on a permission prompt.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/templates/obsidian/snippets" --dst "<vault>/snippets")
```

The verb creates `<vault>/snippets` when missing and prints a JSON receipt. Its `results` entries are the shipped set, one per `<name>.css`, with the source path in `src` and the target path in `dst`. Take each snippet's outcome from its `state`:

- **`installed`** — the target was missing and has been copied. State **installed**. No prompt.
- **`unchanged`** — the target is byte-identical and was not written. State **unchanged**. No prompt.
- **`failed`** (exit 3) — the copy did not land. State **failed**; go on with the other snippets.
- **`diverged`** — the target differs and was left as it is. Only these snippets need the merge below.

A `diverged` snippet is a quiet-sync artifact — no drift overwrite/keep prompt. The two cases:

- **Locally changed, shipped delta applies cleanly** — the local file differs from source but the difference is confined to regions the shipped version did not change (the local edits and the shipped edits touch disjoint regions). Apply the shipped delta on top of the local edits silently. State **merged**.
- **Genuine conflict** — the local file and the shipped version changed the *same* region incompatibly, and there is no way to tell which should survive. This is the ONLY case that prompts:

  ```
  Context (print before asking):
  - Where: /lazy-obsidian.install · Step 6.5 — Sync + enable plugin snippets; target <vault>/snippets/<name>.css
  - Found: local and shipped both changed the same region — the conflicting hunk(s), both sides, quoted as a unified diff
  - Why asking: you customized this snippet (e.g. tightened the selector, added per-theme tweaks) where the shipped version changed; nothing can tell which should survive
  - Answers: `merge-shipped` — shipped version written for that region, non-conflicting local edits kept (state **merged**); `keep-local` — your version stays for that region, any non-conflicting shipped delta still applied (state **kept-local**); not persisted, asked again on the next conflicting update
  AskUserQuestion: header "Snippet conflict", question "<name>.css in <vault>/snippets/ — conflicting edits in the same region. Which version wins for that region?", options `merge-shipped` — "take the shipped version for that region; your edits elsewhere are kept", `keep-local` — "keep yours and skip that part of the upstream change".
  ```

Use `Read` + `Write` so the merge stays visible. "Conflict" means same region changed incompatibly on both sides — not merely "bytes differ".

**Under a no-questions run** (`lazy-core.autosetup` and anything else driving this skill without an operator channel), keep the local region, apply the rest of the shipped delta, and state **kept-local-unattended**, naming the file. A question nobody can answer must still leave a determinate outcome; reporting `needs-interactive` on every unattended run is not one.

Outcome: per-snippet status word from `installed` / `unchanged` / `merged` / `kept-local` / `kept-local-unattended` / `failed`. Record for Step 7.

### Enable in appearance.json

One call enables every snippet the Sync subsection enumerated, one `--name` per snippet (the name without `.css`):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-obsidian" snippet-enable --vault <vault> --name <name> --name <name> ...)
```

It prints one JSON line. Read the per-snippet outcome from its `snippets` map:

- `enabled` — added to the array this run.
- `already-enabled` — entry was already present.
- `deferred` — snippet file absent on disk; the verb never registers an entry pointing at a missing file.

`status: no-vault` means `<vault>` does not exist; record **deferred** for every snippet. `status: refused` (exit 1) means `appearance.json` could not be edited safely and was left as it is; record **refused: `<reason>`** for every snippet, with the verb's `reason`, for Step 7.

Reload note: Obsidian does not watch `appearance.json` for changes mid-session. Step 7 tells the user to reload Obsidian (or click ↻ next to each snippet in Settings → Appearance → CSS snippets) when any snippet's outcome this step was **enabled**.

Outcome: per-snippet sync status + per-snippet enable status. Record for Step 7.

## Step 6.6: Run `/lazy-obsidian.diagram-install` (project scope only)

Skip this step ONLY when scope is `user` — diagram render glue is a vault concern.

No opt-in prompt: the full vault setup installs the diagram render glue unconditionally (plugin enabled means full functionality). The child skill is quiet and idempotent — it installs `mermaid-popup` via the `plugin-install` verb with the calibrated zoom-ratio override, and leaves the legacy `mermaid-no-bg.css` snippet in place as a kept-orphan — silently re-running every state and prompting only on a genuine conflict. None of those states are observable from a probe alone, so always run it; never short-circuit.

Invoke `/lazy-obsidian.diagram-install` as the next skill call. Record **chained** for the report.

## Step 7: Verify

- Read back each installed rule file and confirm its `---` frontmatter parses.
- If the tag-page template was installed or updated this run, read back the target and confirm it still contains both `{{TAG_PATH}}` and `{{SUMMARY}}` substitution tokens. Warn (do not fail) if either is missing — the consumer may have customized them away intentionally.
- Report to the user what was done:
  - Scope detected
  - Plugin version/commit synced from: `<version>` / `<gitCommitSha>` (from `installed_plugins.json`)
  - For each rule: state (**installed**, **unchanged**, **refreshed**, **kept-orphan**, or **failed**) and target `<path>`
  - Tag-page template: state (**installed**, **kept-local**, or **failed**) and target `<path>` — omit when scope is `user`
  - Dataview install: `plugin-install` state tuple (`binary=... overrides=... community=...`) or **failed:`<reason>`** — omit when scope is `user`
  - iconize-install chain: **chained** — omit when scope is `user`. This line is mandatory in project scope; emit it unconditionally so a missing line is a visible gap in the report.
  - Snippets (Step 6.5) — one bullet per snippet: sync state (**installed** / **unchanged** / **merged** / **kept-local** / **kept-local-unattended** / **failed**) and appearance.json state (**enabled** / **already-enabled** / **deferred** / **refused: `<reason>`**), with target `<path>` — omit when scope is `user`.
  - diagram-install chain: **chained** — omit when scope is `user`. This line is mandatory in project scope; emit it unconditionally so a missing line is a visible gap in the report.

## Step 8: Seed lazy.settings.json

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group with every `lazycortex-obsidian:` subagent the core tier table lists (`lazy-obsidian.gen-tag-pages`). The step is here so a dispatch of the tag-page agent resolves a model.

Run, passing the scope resolved in Step 1 (`project` | `user`):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-obsidian --scope <scope> --cwd <repo-root>)
```

`--cwd <repo-root>` is passed at both scopes: it fixes the repository the verb resolves the core tier table from, and `--scope user` still writes `~/.claude/lazy.settings.json`.

The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Fold the `entries` lines into the Step 7 report; on a refusal relay its `message` and write no seed lines. `no-entries` is reported plainly (a maintainer must extend `default-tiers.json`), not an abort.

Step outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Failure modes

- **`/lazy-obsidian.install` aborts: "plugin not installed"** — `lazycortex-obsidian@lazycortex` has no entry in `~/.claude/plugins/installed_plugins.json` → add `"lazycortex-obsidian@lazycortex": true` to `enabledPlugins` in your `settings.json` and restart Claude Code, then re-run.
- **`/lazy-obsidian.install` aborts: "plugin cache is empty"** — the plugin glob returned zero rule files → run `/plugin update lazycortex-obsidian@lazycortex` to refresh the cache, then re-run.

## Notes

- **Idempotent**: running this skill multiple times is safe. Files are only created/updated when there's a real change.
- **Re-run after `/plugin update`**: `/plugin update` refreshes the plugin cache but does **not** re-sync rule or template files into the consumer repo. Re-run this skill after every plugin update to pick up changes.
- **Scope independence**: running at project scope does not affect other projects or the global config.
- **User scope is rule-only**: the tag-page template and Dataview check are project-only concerns (they require a vault).
- **Next steps shown to user**: if any rule was **installed** or **refreshed**, remind the user to restart Claude Code (rules are loaded on session start). If the tag-page template was **installed**, mention that it is now the vault's to customize and that future installs leave it alone. If any artifact was **kept-orphan**, note it is retired and can be deleted by hand. If Dataview reported **failed:**, remind them they can re-run `/lazy-obsidian.update-plugin dataview` later. If any Step 6.5 snippet outcome was **enabled**, remind: "Reload Obsidian (or click ↻ next to the snippet in Settings → Appearance → CSS snippets) — snippets won't apply mid-session." If any Step 6.5 snippet outcome was **kept-local**, remind: "you kept a conflicting region in one of the plugin's snippets — re-run later to pick up the upstream change once you've reconciled it." The iconize-install and diagram-install chains run automatically as part of the full vault setup — their own reports surface inline.
