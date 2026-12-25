---
name: lazy-spec.install
description: "Run when the operator asks to set up the spec system in a repo, after enabling or updating lazycortex-specs, or when spec skills misbehave because the `spec` settings section, the `lazy-spec.gate-tick` routine, or the vault spec (`vision.md`) is missing. Products are registered separately by /lazy-spec.product-config."
allowed-tools: Read, Write, Edit, Skill, Bash(mkdir -p *), Bash(git rev-parse*), Bash(ls *), Bash(date *), Bash(rm *), Bash(PYTHONPATH=* python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), AskUserQuestion, Agent
---
# Install lazycortex-specs

Bootstrap the plugin in the right scope: ensure the consumer dir exists where per-product authored-doc template overrides live, read-or-seed the repo default language, register the `lazy-spec.gate-tick` routine so the daemon clears finished job markers and structurally checks each asset's status folder-note, register the `lazy-spec.asset-coordinator-watch` routine so the daemon hands operator activity to `spec.asset-coordinator` (the one that actually decides gates and flips them), wire the request-handler runtime, and report whether a product is registered (it never registers one — that is `/lazy-spec.product-config`).

## Install philosophy (read before any action)

- **Plugin enabled = full functionality.** An enabled plugin is installed whole. There is no per-part "wire this?" opt-in — wanting the plugin means wanting its surface. The only questions this skill asks collect GENUINE project config that cannot be derived (the repo authoring language) and are read-first (Read-first / never re-ask).
- **No daemon gate.** Every routine this skill registers is registered unconditionally — the manual tick drives them just as the daemon does (see § Routines are registered unconditionally). The daemon's own question belongs to `lazy-core.install`, which does not ask it either.
- **Scope is derived, never asked.** Install scope comes from where the plugin is *enabled* (see Step 1); a project-scope enablement wins even when the install record's `scope` is `user`. Python floor is owned by `lazy-core.install`'s first phase — this skill never re-probes it.

## File-sync policy (applies to every file this skill writes)

Every file this skill creates or updates — settings sections, routine entries, review classes, the `lazy.settings.json` blocks — follows three cases; there is no per-file "install?" prompt and no routine/entry drift wizard:

1. **Absent or unchanged** — target missing, or byte-identical to the shipped / last-known version → write silently. State `installed` / `unchanged`.
2. **Locally changed but cleanly mergeable** — target diverged, but the shipped delta applies without contradicting local edits (new keys / entries / globs added, every local-only chunk left untouched) → merge silently. State `merged`.
3. **Genuine conflict** — the same region (a key, a line, a block) was changed both locally and in the shipped version in ways that cannot be reconciled automatically → the ONLY case that asks. The site that raises it prints the context first, filled from the run (`lazy-core.skill-writing` § 11): **Where** — `/lazy-spec.install · Step <N>`, the file and the key / entry in conflict; **Found** — the conflicting region quoted, local and shipped, as a unified diff; **Why asking** — the two edits contradict and neither can be picked mechanically; **Answers** — `merge-shipped` (the shipped region replaces the local one now; every other local chunk stays untouched) / `keep-local` (the local region stays; the shipped delta for that region is dropped, and the conflict is raised again on the next run while it persists). Then `AskUserQuestion`: `header` names the file, `question` names the entry and asks which version survives, options `merge-shipped` / `keep-local` with those descriptions.

"Conflict" means you cannot determine what should survive — not merely "the bytes differ". No contradiction → no question. A no-longer-shipped entry (orphan) is left in place silently (`kept-orphan`); this skill never deletes consumer config.

## Routines are registered unconditionally — there is no daemon gate

Steps 5, 5b (with its sub-steps 5b-c and 5b-d), 5c, 5d, 6, and 6.7 register routines (`lazy-spec.gate-tick`, `lazy-spec.asset-coordinator-watch`, `lazy-spec.asset-coordinator-deletes`, `lazy-spec.release-plan-watch`, `lazy-spec.collect`, `lazy-spec.runtime-gc`, `lazy-spec.request-open`, `lazy-spec.request-incoming`, `lazy-spec.request-apply`, `lazy-spec.upstream-tick`). None of them is gated on `daemon.enabled`: `/lazy-runtime.tick` runs the registered set in the daemon's own priority order on a checkout that never starts one, so an unregistered routine is not a saved dead entry, it is a routine the operator cannot tick. The flag governs only what a live daemon process must own — the supervisor unit and the metrics endpoint — and both belong to `lazy-core.install`. Never read it here, and never ask about it.

## Routine registrations are reconciled, never skipped

Every step that registers a routine (5, 5b, 5b-c, 5b-d, 5c, 5d, 6a, 6b, 6.7) calls the core `reconcile-routine` verb, passing the shipped `cfg` as one JSON object and the list of keys this plugin owns:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '<cfg-json>' --managed <key>,<key> --cwd <repo-root>)
```

`<cfg-json>` is the step's `cfg` object (the `cfg` member where the step shows a `{"name", "cfg"}` pair, the routine's body where it shows YAML) with its placeholders filled. The verb prints `{"status": "registered|refreshed|unchanged"}` and exits 0, or `{"status": "error", "reason": …}` and exits 1 when the cfg is not JSON or the merged entry fails the routine schema. `--cwd <repo-root>` names the repository whose `routines` section is written; without it the verb resolves the process cwd, which under a `repo=`-targeted run is the coordinator's repo.

The plain register call is never used here: it aborts on a name it already knows, so a consumer registered under an older shape keeps that shape forever, and nothing this skill writes afterwards ever revisits the entry.

**What `--managed` names is the plugin's own knowledge** — the routine type, the path mask, the filter predicates, the watch mode, the `command:` worker, the request template. Those keys are corrected to the shipped value on every run. Every other key the recorded entry carries is the operator's answer and is left exactly as it stands: `interval_sec`, `timeout_sec`, `priority`, `cron`, `branch`, `hooks_enabled`, `ignore_halt`, and a hand-set `group` (the daemon's whole-list default applies when absent). A shipped key the entry never carried is filled in. Each step names its own `--managed` list beside its `cfg`; the verb returns `registered`, `refreshed`, or `unchanged`, and the step reports whichever came back.

A stale install-managed value is therefore never a drift question and never an unregister/re-register dance — it is simply rewritten on the next run.

**The one case reconcile cannot merge is a shape change.** The verb validates the merged entry against the routine type's closed vocabulary, so an entry whose recorded `type` differs from the shipped one, or which still carries the older `expert:` + `request:` pair where the shipped shape has `command:`, is answered with `{"status": "error", "reason": …}` instead of being written. That is the genuine conflict the File-sync policy means — surface it through the policy's conflict question: **Where** — this step and the settings file `<settings-dir>/lazy.settings.json`, key `routines.<name>`; **Found** — the recorded entry against the shipped `cfg`; **Why asking** — the two shapes cannot be merged mechanically and the operator keys of the old entry would be discarded with it; **Answers** — `merge-shipped` (`/lazy-routine.unregister <name>`, then re-register the shipped `cfg`, carrying over the operator keys read back from the removed entry) / `keep-local` (the entry stays and the routine keeps running its old shape, raised again on the next run). Outcome: `shape-migrated` or `shape-kept-local`.

**No routine of another plugin is reconciled from here.** Step 7b touches only the wiki scope and the terms scope that cover the catalog, through the wiki CLI's absent-key-only `ensure-scope-config` and `terms-scope-config` seeds, and never a sibling plugin's routine: reasserting a sibling's `filter` block from this side would delete whatever that plugin, or the operator, put there.

## Execution discipline (MANDATORY — read before any action)

This skill has 22 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical list (titles verbatim):
   - `Step 1 — Detect install scope`
   - `Step 2 — Determine paths`
   - `Step 3 — Ensure consumer dirs`
   - `Step 3b — Mirror plugin rules into .claude/rules/`
   - `Step 3c — Move context templates out of the linear base`
   - `Step 3d — Sync scaffold templates via scaffold sync-plugin`
   - `Step 4 — Seed default language`
   - `Step 5 — Register the gate-tick routine`
   - `Step 5b — Register the coordinator-watch routine`
   - `Step 5c — Register the collect routine`
   - `Step 5d — Register the runtime-gc routine`
   - `Step 6 — Wire the request-handler runtime`
   - `Step 6.5 — Seed agent-model tiers`
   - `Step 6.7 — Register the upstream-tick routine`
   - `Step 6.9 — Seed the vault spec and the catalog root's level note`
   - `Step 7 — Report product registration`
   - `Step 7b — Ensure product/category wiki axes (wiki-conditional)`
   - `Step 7c — Backfill spec_doc_type across the catalog`
   - `Step 7d — Backfill spec_asset_type and rename the renamed document types`
   - `Step 7e — Migrate the readiness flag`
   - `Step 8 — Register the plugin-CLI Bash allow-pattern`
   - `Step 9 — Verify`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a report line for it". No-ops count only if they produced an explicit outcome line (e.g. `created`, `already-exists`, `skipped-per-user-choice`).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1: Detect install scope

Scope = **where the plugin is actually enabled**, not where `/plugin install` last ran. The `scope` field in `installed_plugins.json` records the install command's origin, which drifts from the activation scope — a plugin enabled per-project in `.claude/settings.json` can carry an install record of `scope: "user"`. Enablement is the source of truth for where config belongs.

Resolve it via the core CLI, which reads `enabledPlugins` from the project settings first, then the global settings, and falls back to the install record's own `scope` only when neither settings file enables the plugin:

**Resolve the project root (`<repo-root>`) first**, by run kind — `detect-scope` below and every later step use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/spec_locator.py" settings-root)` — the nearest directory at or above the current one, within its checkout, that holds `.claude/lazy.settings.json`, else the checkout's root, so a nested project with its own settings keeps them.
3. Not in a git repo: that command prints the current working directory itself — warn the user.

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" core-cli --repo <repo-root>)` prints its absolute path — this plugin's own resolver tries the daemon's `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling `plugins/claude/lazycortex-core/`, then `<repo-root>/plugins/claude/lazycortex-core/`, then the install `~/.claude/plugins/installed_plugins.json` records. The `--repo <repo-root>` flag is required: without it the resolver searches the current directory, and a headless run whose current directory is another checkout would run that checkout's core sources against this repository; exit 1 with an `error:` line means core is not installed — abort and say so. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-specs@lazycortex --cwd <repo-root>)
```

The command prints exactly one word:
- `project` — enabled in `<repo-root>/.claude/settings.json` (project wins even when the install record's scope is `user`, and when both scopes enable it); Step 2 targets `<repo-root>/.claude/`.
- `user` — enabled only in `~/.claude/settings.json` (or the fallback resolved there); Step 2 targets `~/.claude/` (and the project-scope-only request wiring in Step 6 is skipped).
- `not-installed` — `lazycortex-specs@lazycortex` is absent / has an empty array in `~/.claude/plugins/installed_plugins.json`; the plugin has never been installed on this machine.

The scope is derived — do NOT ask.

**Do NOT compare an entry's `projectPath` against the current working directory.** Step 2 targets `<repo-root>` (resolved in Step 1) regardless of any entry's `projectPath`. A `projectPath` mismatch is **never** grounds for aborting.

Abort **only** on `not-installed` — the shared plugin cache is the sole proof of installation, and enablement cannot substitute for missing sources. In that case tell the user to install it first:
```json
"enabledPlugins": { "lazycortex-specs@lazycortex": true }
```
then run `/plugin install lazycortex/lazycortex-specs`.

## Step 2: Determine paths

Project root is the `<repo-root>` Step 1 resolved.

| Scope | Consumer root (`<consumer-root>`) |
|---|---|
| `user` | `~/.claude/` |
| `project` | `<repo-root>/.claude/` |

`<settings-flag>` is the settings-layer flag every `settings-get` / `settings-set` call of this skill carries: `--home` at `user` scope, `--cwd <repo-root>` at `project` scope. Without it the verb resolves `$LAZY_REPO_ROOT` or the process cwd, which under a `repo=`-targeted run is the coordinator's repo.

The plugin install path (`<installPath>`) is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd <repo-root>` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-specs/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records — never `installed_plugins.json` read by hand. The plugin ships:

- Protocol-contract docs at `${CLAUDE_PLUGIN_ROOT}/references/*.md`
- Default authored-doc templates at `${CLAUDE_PLUGIN_ROOT}/templates/spec.<context>/` (one folder per template context: the shipped types `spec.feature/`, `spec.change/`, `spec.bug/`, `spec.content/`, `spec.research/`, `spec.release/`, the levels `spec.product/` and `spec.vault/`, the linear base `spec.docs/`, the shared status and group notes `spec.asset/`, and the request inbox `spec.request/`; operator-defined types add their own under `spec.<name>/` via `/lazy-spec.add-asset-type`)

These are read directly from the plugin cache at runtime — this skill does NOT copy them into the consumer tree. The one group it copies is `templates/specs/`, the templates of files a person or a session writes by hand (Step 3d).

## Step 3: Ensure consumer dirs

Every write this skill makes into the protected `.claude/` tree — consumer dirs, mirrored rules, moved templates, `lazy.settings.json` — goes through a `<core-cli>` verb (`ensure-dirs`, `file-sync`, `move-file`, `settings-set`), never `mkdir` / `mv` / `Write` / `Edit` on the target, so a background install (`lazy-core.autosetup`) is not denied the write. Every settings call carries `<settings-flag>` (Step 2); the project-scope-only Step 6 writes it as `--cwd <repo-root>`.

Create the consumer directories that hold per-project artifacts:

| Path (relative to consumer root) | Purpose |
|---|---|
| `templates/spec.feature/`, `templates/spec.change/`, `templates/spec.bug/`, `templates/spec.content/`, `templates/spec.research/`, `templates/spec.release/`, `templates/spec.product/`, `templates/spec.vault/`, `templates/spec.docs/`, `templates/spec.request/` | One per template context: the shipped asset types, the two levels, the linear base, the request inbox; each asset-type and product folder holds optional `<compound-key>/` per-product override sub-folders. The shared `spec.asset/` notes take no consumer folder — the template chain reads them from the plugin only |

Create all ten in one call:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> ensure-dirs <consumer-root>/templates/spec.feature <consumer-root>/templates/spec.change <consumer-root>/templates/spec.bug <consumer-root>/templates/spec.content <consumer-root>/templates/spec.research <consumer-root>/templates/spec.release <consumer-root>/templates/spec.product <consumer-root>/templates/spec.vault <consumer-root>/templates/spec.docs <consumer-root>/templates/spec.request)
```

The verb prints `{"results": [{"path", "state"}], "failed": [...]}`. Report `created` when any entry's `state` is `created`, otherwise `already-exists`. An entry in `not-a-directory` (something else occupies the path; the verb leaves it untouched) or `failed` (the verb exits 3) is a failure: name each such path in the report and continue with the next step.

This skill does NOT create a `templates/spec.workflows/` dir — workflow machinery has been removed from the plugin. Products live in the `products` settings section, not in rule files — `.claude/rules/` carries only the plugin's own authoring rules, mirrored in Step 3b below.

Project scope only: if a spec output directory is needed (e.g. a `Specs/` vault root), defer that decision to `lazy-spec.product-config` — the only vault content this skill creates is the vault-spec draft (Step 6.9); everything else is `lazy-spec.product-config`'s.

## Step 3b: Mirror plugin rules into `.claude/rules/`

Mirror every rule file shipped under `${CLAUDE_PLUGIN_ROOT}/rules/` into `<consumer-root>/rules/`. References, skills, commands, and templates stay in the plugin and are read by absolute path from `${CLAUDE_PLUGIN_ROOT}/...`; only rules ship into the consumer's session-loaded set (same split `lazy-python.install` Step 1 already applies to its own three rules).

Install-managed mirror per the **File-sync policy** above: absent → copy (`installed`); byte-identical → nothing (`unchanged`); different → overwrite from the shipped source (`refreshed`). No diff preview, no merge, no question — the plugin owns these bytes end to end; a consumer wanting different content authors their own rule file. A no-longer-shipped rule (orphan) is left in place silently.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src "${CLAUDE_PLUGIN_ROOT}/rules" --dst <consumer-root>/rules --copy-diverged)
```

The receipt's `counts` map carries one entry per state (`installed`, `unchanged`, `refreshed`). Outcome: `rules-mirrored:<N>` where N is `installed` + `refreshed` (0 means every rule was already current).

## Step 3c: Move context templates out of the linear base

Before 9.0 a product-level or catalog-root document and a research design were overridden through composite filenames in the consumer's linear base. They now live in their context folders. For each file below that exists, move it; a target already present is a conflict — report both paths, move nothing for that pair, and continue with the next:

| From (`.claude/templates/spec.docs/`) | To (`.claude/templates/`) |
|---|---|
| `system-vision.md` | `spec.product/vision.md` |
| `system-design.md` | `spec.product/design.md` |
| `system-tech.md` | `spec.product/tech.md` |
| `vault-vision.md` | `spec.vault/vision.md` |
| `vault-design.md` | `spec.vault/design.md` |
| `vault-tech.md` | `spec.vault/tech.md` |
| `research-design.md` | `spec.research/design.md` |

Move each row through the core verb — a worktree move, never `git mv`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> move-file --src <consumer-root>/templates/spec.docs/<from> --dst <consumer-root>/templates/<to>)
```

The verb prints `{"src", "dst", "state", "pruned"}` and never overwrites. `moved` counts toward `moved:<n>`; `kept-both` (the target is already present, both files left untouched) is a conflict — report both paths and count it toward `conflicts:<n>`; `absent` (no such source) counts toward nothing; `failed` (exit 3) is a failure — name the pair in the report and continue with the next row.

Then confirm that every consumer template under `<consumer-root>/templates/spec.*/` carrying `spec_doc_type` names a declared type. One call does the listing and the resolving, so no file search precedes it:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" doc-type templates --cwd <consumer-parent>)
```

`<consumer-parent>` is the directory holding `<consumer-root>`: `<repo-root>` at `project` scope, `$HOME` at `user` scope. The verb resolves each type the way `doc-type resolve` does: a file directly in `spec.<context>/` is checked against the shipped types and every registered product's, a file under `spec.<context>/<key>/` against product `<key>`'s scope. It prints `{"outcome", "checked", "unknown"}` and exits 0. `nothing-to-check` (no template carries the key) is reported as `nothing-to-check`; `ok` adds nothing; `unknown-type` is a WARN naming the `file` and `doc_type` of every `unknown` entry, and the entry count is `<n>` in `unknown-type:<n>`. Exit 2 (settings unreadable, the reason on stderr) is a failure — report the reason and continue. Outcome: `moved:<n>` / `conflicts:<n>` / `unknown-type:<n>` / `nothing-to-move` / `nothing-to-check`.

## Step 3d: Sync scaffold templates via scaffold sync-plugin

The release plan `<spec_path>/releases/plan.md` is written by hand, so its template has to be found by `scaffold lookup`. The core verb copies the plugin's `templates/specs/` group into `<consumer-root>/templates/specs/` and registers its globs:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold sync-plugin --plugin lazycortex-specs --install-path <installPath> --scope <scope> --cwd <repo-root>)
```

The verb prints one JSON line: `templates` carries one copy state per template (`installed` / `unchanged` / `refreshed` / `protected` / `failed`), and `status` is the registry outcome (`registered` / `unchanged` / `created-and-registered` / `none` / `collision` / `error`). Exit 3 means a template write did not verify. `collision`, `error` or a `failed` template is a failure: report `message` and continue with the next step.

Outcome: one line per `templates` entry (`<group>/<file>: <state>`), then the `status` value.

## Step 4: Seed default language

Two settings sections back the spec system: `products` (cross-plugin) and `spec` (plugin-owned, holds `language`). Both are registered in lazy-core's `CURRENT_VERSIONS` and **auto-initialize on first `settings-get`**. Install does NOT hand-write either — `products` records are authored by `lazy-spec.product-config`; this step only optionally seeds `spec.language`.

The repo authoring language is GENUINE project config — it cannot be derived — so this step keeps its question, but read-first: a language already on record is never re-asked.

**Read first.** Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec <settings-flag>)` and inspect `language`. If the section already carries a non-`en` `language` (a prior install or hand-edit set it), state outcome `language-on-record:<code>` and skip the question entirely. Only when nothing is on record (section absent, or `language` still the `en` default) do you ask.

**Vault-root check (every run, before the language question).** The same read carries `vault_root`. Every later step joins paths under it, and the spec catalog must live in a sub-directory of the repository. When the recorded value is `.` (or `./`), an absolute path, or a path containing a `..` segment, stop the install here with outcome `aborted:vault-root-not-subdir` and print: `spec.vault_root '<value>' is not a sub-directory of the repository; move the spec catalog into a sub-directory (the default is specs) and set spec.vault_root in .claude/lazy.settings.json to that directory, then re-run /lazy-spec.install`. Nothing is written, nothing is asked, and no other value is substituted. An absent or empty `vault_root` is the default `specs` and passes. When the operator names a vault root in answer to any question of this skill, the same values are refused with the same message and never written.

The plugin's effective default language is `en` until overridden.

```
Context (print before asking):
- Where: /lazy-spec.install · Step 4 — Seed default language; target `spec.language` in <settings-dir>/lazy.settings.json
- Found: `settings-get spec` → `language` <absent | "en" (the default)>
- Why asking: the repo authoring language is genuine project config that cannot be derived
- Answers: `keep-en` — nothing written, outcome `language-default-en`; `set-other` — the follow-up below asks the code, then `language` is written into the `spec` section (one keyed write), outcome `language-set:<code>`; a non-`en` value on record is never re-asked (`language-on-record:<code>`)
AskUserQuestion: header "Spec language", question "Set a non-default authoring language for spec docs in <repo>? The plugin defaults to en. Pick another only if this repo's specs are authored in a different language.", options `keep-en` — accept the `en` default; write nothing / `set-other` — seed a different language code into the `spec` section.
```

If `keep-en`: outcome `language-default-en`. Skip the write.

If `set-other`: ask the operator for the language code, then write it at its own key:

```
Context (print before asking):
- Where: Step 4 — language code; target `spec.language`
- Found: nothing on record (the operator just chose `set-other`)
- Why asking: the code itself is the config
- Answers: any ISO 639-1 code via "other" — written as `spec.language` below; never re-asked once on record
AskUserQuestion: header "Language code", question "ISO 639-1 code for spec docs in <repo> (e.g. `ru`, `de`)?", free text via "other".
```

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set spec --key language --value '"<code>"' <settings-flag>)
```

Outcome: `language-set:<code>`.

## Step 5: Register the gate-tick routine

The daemon clears finished job markers and structurally checks every asset's status folder-note (`spec_role: status`) — `spec.asset-coordinator` (Step 5b) is what decides and flips gates. This step registers the `lazy-spec.gate-tick` md-scan routine through the core `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) — it does NOT hand-write the routine JSON into settings. The exact routine:

```json
{
  "name": "lazy-spec.gate-tick",
  "cfg": {
    "type": "md-scan",
    "interval_sec": 60,
    "timeout_sec": 60,
    "paths": ["<vault_root>/**/*.md"],
    "filter": {
      "frontmatter": {
        "spec_role": {"in": ["status"], "not_in": []},
        "spec_cancelled": {"in": [null, false], "not_in": []},
        "spec_released": {"in": [null, false], "not_in": []}
      }
    },
    "command": ["lazycortex-specs", "gate-tick"],
    "change_gate": false
  }
}
```

`<vault_root>` is the `spec.vault_root` setting (default `specs`), the sub-directory Step 4 checked.

The mask spans the whole vault because the filter, not the glob, is what selects: every non-product subtree under the content root (`requests/`, the project-level system documents, an operator's own folders) carries a `spec_role` other than `status`, or no frontmatter at all, so the frontmatter predicate rejects all of it. The one tree that made width expensive rather than wrong was the mirrored `upstream/` content, which no longer lives under the vault at all — it sits at `<repo>/upstream/`, outside every glob this routine writes.

**Managed keys — `type,paths,filter,command,change_gate`.** Pass them as `--managed type,paths,filter,command,change_gate` per § Routine registrations are reconciled, never skipped: the mask, the frontmatter predicate, the worker and the change gate are this plugin's own knowledge, while `interval_sec` / `timeout_sec` are the operator's cadence and stay outside the list. Absent that reconciliation a repo registered under an older shape keeps it forever — either an over-wide `["**/*.md"]` that re-parses every markdown file in the repository each tick, or a narrowed products-subtree glob that matches nothing under a layout with no literal `products/` segment.

The composite `{in: [...], not_in: []}` predicate is the shape the md-scan filter expects (same form as the `review_active` / `review_result` clauses on Step 6a's own routine): `null` in `in` matches a missing key or explicit null, so an asset whose status note has not yet stamped `spec_cancelled` / `spec_released` still matches. The filter selects every live (un-cancelled, un-released) asset status folder-note across the vault content root. That narrowing does not limit where coherence results land: a finished coherence check on any note — an asset's status note, a product's level note, the catalog root — lands through the `lazy-spec.collect` routine (Step 5c below), which sweeps every row of the job-marker sidecar whatever the note's `spec_role`, and runs the same per-note `gate-tick` on it.

The daemon resolves `command[0]` (`lazycortex-specs`) to the plugin's bin script and runs it as `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" gate-tick <matched-file-path>` — it **appends the matched file's absolute path as the last argv** (the md-scan convention every command-based routine of this type relies on). `gate-tick <asset_note>` reads the appended status folder-note path, clears the runtime sidecar's `active_job` marker when its bundle has landed a terminal marker (raising a `job-done` wake, on which the coordinator opens report review), and runs `note_check` — it dispatches no jobs of its own and carries no protocol (pure script, nothing here ever produces LLM markdown output).

**`change_gate: false` is required, not a tuning knob.** With the md-scan change gate on (core's default), the daemon skips a status note whose directory has not changed since its last clean run (`lazy-core.routine-types-schema.md`, `change_gate`). Everything this worker polls — the runtime sidecar's job markers, a job bundle's `DONE` / `DEAD` / `CANCELLED` file under `.experts/.jobs/` — lives outside the asset folder, so a gated routine would never re-run on a finished job and its result would never land. With the key off the worker is spawned for every matching status note on every tick. Because the key is managed, a repo whose routine predates it gains it on the next install run.

**A core that predates `change_gate` rejects it — register without it.** The routine schema is closed-set strict, so a lazycortex-core too old to know the key answers with `{"status": "error", "reason": …}` whose reason names `change_gate` as an `unknown field`. The verb's own validation is the support check; never compare version strings. On exactly that error, run the `reconcile-routine` call once more with `change_gate` removed from both the `cfg` and the `--managed` list (`type,paths,filter,command`). Nothing is lost: a core that does not know the key has no change gate to skip notes with, so every status note is still scanned on every tick. Report the outcome `registered-without-change-gate` and tell the operator to update lazycortex-core and re-run install, so the key lands once the gate exists. Any other verb error aborts this step with its `reason` verbatim, as before.

Outcome: `registered`, `refreshed`, `unchanged`, or `registered-without-change-gate`, whichever the verb returned.

## Step 5b: Register the coordinator-watch routine

The coordinators wake on the triggers `CoordinatorTrigger` in `${CLAUDE_PLUGIN_ROOT}/bin/spec_keys.py` lists; `coordinator_dispatch.py` resolves them. This routine carries the ones a commit raises: an operator's commit to a status or level note or to a typed document beside it, a command, an answer, and a document's `review_result` changing. The hops between notes and the sidecar flags (`job-done`, `tick-pending`) are dispatched directly by the worker that saw the change, never through this routine's filter. This step registers the `lazy-spec.asset-coordinator-watch` **git-watch** routine through the core `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) — it does NOT hand-write the routine JSON into settings. Unlike `lazy-spec.gate-tick` (Step 5, an `md-scan` routine that re-scans every candidate file each tick), this routine watches the spec content root's own git history: the daemon computes each changed markdown file's last-changing commit and author once per tick (`lazy-core.routine-types-schema.md` § `git` / `watch: changed_files`) and hands that to the worker directly — there is no dirty-tree signal to read in the daemon's own checkout, and no separate "have I seen this commit" marker for the worker to maintain (the git-watch routine keeps its own cursor in `state.json`).

Pass the `cfg` below to the verb. The routine's `filter.any_of` matches two shapes, scoped to the spec content root via `path_filter` rather than `paths`: every coordination note, cancelled or not — an asset status folder-note, a product's level note, or the catalog root's level note (one composite member) — OR any typed document of the content root (the other member); `coordinator_dispatch` resolves each matched document to its owning note before deciding anything, and routes that note to `spec.asset-coordinator` or `spec.catalog-coordinator` by its role:

```json
{
  "name": "lazy-spec.asset-coordinator-watch",
  "cfg": {
    "type": "git",
    "branch": "<base_branch>",
    "watch": "changed_files",
    "path_filter": ":(glob)<vault_root>/**/*.md",
    "interval_sec": 60,
    "timeout_sec": 60,
    "filter": {
      "any_of": [
        {
          "frontmatter": {
            "spec_role": {"in": ["status", "product", "catalog"], "not_in": []}
          }
        },
        {
          "frontmatter": {
            "spec_doc_type": {"in": [], "not_in": [null]}
          }
        }
      ]
    },
    "command": ["lazycortex-specs", "coordinator-dispatch"]
  }
}
```

The routine declares no `group` key, so the daemon's default `group: "all"` applies: every changed path the tick found reaches the worker as ONE `{"dir": ".", "paths": [...], "sha", "author_name", "author_email"}` item (`lazy-core.routine-types-schema.md` § git `group`) — one worker call per tick, whatever the number of changed files or registered products. The `dir` is the repo root, never an asset boundary: `coordinator-dispatch` splits the members by the nearest status folder-note above each one and dispatches once per owner, so a nested asset's own documents wake the nested asset, not the enclosing one, and a member no status note owns — a product's or the catalog root's own level document, a group folder-note — is re-routed through the single-file path, resolving to the folder-note that owns it. Nothing per product is registered on the routine: a spawned or configured product joins the watch the moment its files lie under `path_filter`. When some owners' dispatches raise, the worker still runs the rest, then prints `{"failed_paths": [...]}` — the failed owners' member paths — as its LAST stdout line and exits 1, so the daemon's retry cursor carries only those paths into the next tick (same schema, § Partial failure of a multi-path unit); the members that dispatched clean are never replayed.

The first member excludes neither a cancelled note nor a released one. The commit that flips `spec_cancelled` has to reach the worker: on that crossing `coordinator-dispatch` wakes the release owner's level note and the cancelled note's own coordinator, so the note's state and the product's rows follow the cancellation. A cancelled note is otherwise quiet, like a released one. A released asset is still a status note the operator may edit, and its own `spec_released` flip wakes nothing upward — the upward wakes publication raises are `release-publish`'s own `release-published` hops onto the release owner's level note and onto the level notes of products whose features need a released one (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.catalog-playbook.md` § 5). A released asset is otherwise quiet — no gate moves, no checkbox hangs — so the widened member costs a resolved-and-discarded tick, never a spurious job. `product` and `catalog` never carry `spec_released` at all.

The second member selects on the presence of `spec_doc_type` rather than on a closed list of filenames: an empty `in` declares no allow-list, and `not_in: [null]` rejects a file where the key is absent or null. That leaves exactly the typed documents of the content root — the canonical authored docs and an expert's markdown attachments alike, without the routine having to know either set by name. An untyped stray markdown file under the vault matches nothing and wakes no coordinator.

`architecture.md` exists only at a product root, typed `system-architecture` — its review class (main writer `architect`, one `planner_review` validation slot) is wired in § 6e below; an asset carries no `architecture.md` of its own.

`<base_branch>` is the consumer's `daemon.git.base_branch` (the field is vestigial for a git-watch routine — the watch target is always local `HEAD` — but still required by the schema; see `lazy-routine.register/SKILL.md`'s git-type row). `<vault_root>` is the `spec.vault_root` setting (default `specs`), resolved the same way Step 5's `paths` glob resolves it.

The daemon resolves `command[0]` (`lazycortex-specs`) to the plugin's bin script and runs it once per tick as `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" coordinator-dispatch '<item-json>'` — a single JSON argv carrying the whole-list `{"dir": ".", "paths", "sha", "author_name", "author_email"}` item (`routine_types.dispatch_git`'s `command:` sub-shape), **not** a bare file path the way `lazy-spec.gate-tick` / `lazy-review.scan` pass one. A consumer that set `group: "file"` on the routine by hand gets the per-file `{"path", "status", "sha", "author_name", "author_email"}` item instead, and `group: "dir"` or a glob list a `{"dir", "paths", ...}` item per matched directory — every shape resolves against the worker's `cwd` (the repo root, set by the daemon). For each member of a grouped item — and for a single `path` item — `coordinator-dispatch` finds the owning note: a status folder-note named directly is checked for a wake trigger, and a sibling doc (the `any_of` filter's other member) resolves to the OWNING asset's status folder-note and is checked for a `review_result` transition against that note's own marker. Every member of one owner is scanned in one pass, so an asset dispatches at most one `spec.asset-coordinator` job per tick regardless of how many of its members changed; a no-op tick touches nothing.

**Managed keys — `type,watch,path_filter,filter,command`.** Pass them as `--managed type,watch,path_filter,filter,command` per § Routine registrations are reconciled, never skipped. The whole `filter` block is this plugin's — an install that predates the level coordinator recorded a filter matching `spec_role: status` only, so no level note ever reached `coordinator-dispatch` and every product's and the catalog root's system documents sat unstaged with nobody to promote them; reconcile rewrites the block whole, which is what keeps the next key added to the shipped filter from going missing in every repo that already has the routine. `branch`, `interval_sec`, `timeout_sec`, and a hand-set `group` are the operator's. A pre-existing `md-scan`-shaped entry from an install that predates the move to the git-watch shape cannot be merged into the git shape at all: the verb answers with a schema error, handled as the shape conflict that section describes. Outcome: `registered`, `refreshed`, or `unchanged`, whichever the verb returned.

### 5b-a. Seed the mandatory protocols

The coordinator reasons from `lazy-spec.coordination-playbook.md` on every dispatched job, and its jobs (a release's `code-plan.md` writer and its build journals `code-report.md` / `test-report.md`, an opt-in `test-plan.md` writer, the coordinator's own `# Status brief` prose) all produce markdown in the vault — this routine, not `lazy-spec.gate-tick`, is the one that actually dispatches those jobs, so the playbook attaches here. The shapes the coordinator writes (`lazycortex-core:lazy-core.markdown-dispatcher-callouts`) are not seeded on the routine: the dispatch code puts that part into every coordinator job's bundle, whichever routine or verb raised the wake. Attach them regardless of whether this step registered the routine or found it already present — the union is idempotent and never removes what the operator added:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-spec.asset-coordinator-watch --ids lazycortex-specs:lazy-spec.coordination-playbook --cwd <repo-root>)
```

No question is asked here: a mandatory protocol is not an operator choice, and the step must also land under `lazy-core.autosetup`, where every question-gated step is skipped.

This sub-step carries no outcome of its own — it rolls into Step 5b's, which reads `<registrar-outcome>+protocol-seeded` (`registered` / `refreshed` / `unchanged`).

### 5b-b. Verify the coordinator's output can actually leave this checkout

The coordinator's every write — `# Status brief`, `[!question]` callouts, gate flips, `# Coordinator commands` locking — is a local commit in the daemon's own checkout. It reaches the operator only through the daemon's post-iteration `_git_post` push, which itself only runs when `daemon.git.remote_sync == "pull_push"` (`runtime_daemon.py`'s `_git_post`). A checkout with `remote_sync` unset or set to anything else piles up every coordinator commit locally, forever invisible to the operator.

Read the tracked `daemon.git` block. `<core-bin>` is `<core-root>/bin`, where `<core-root>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-core --cwd <repo-root>` prints — the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-core/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records. In a consumer install that is the `installPath` of `lazycortex-core@lazycortex` from `installed_plugins.json`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get daemon --key git/remote_sync --cwd <repo-root>)
```

When the printed value is anything other than `pull_push`, REPORT it plainly in this step's outcome — do not write `remote_sync` yourself, that is operator territory and a checkout without an `origin` remote legitimately has none configured. State the finding as `remote-sync-not-pull-push:<value>` alongside whatever Step 5b's own outcome was, so the operator sees it before relying on the coordinator unattended. When the value already reads `pull_push`, no separate outcome line is needed — fold a plain `remote-sync-ok` into Step 5b's report.

### 5b-c. Register the coordinator-deletes routine

`watch: changed_files` keeps only added and modified rows, and a deleted file has no frontmatter for the filter above to match, so a commit that deletes a spec document never reaches `lazy-spec.asset-coordinator-watch`. The owning folder-note then keeps launch rows and a `# Status brief` that still describe the deleted document. A second git-watch routine sees deletions and hands them to the same worker:

```json
{
  "name": "lazy-spec.asset-coordinator-deletes",
  "cfg": {
    "type": "git",
    "branch": "<base_branch>",
    "watch": "deleted_files",
    "path_filter": ":(glob)<vault_root>/**/*.md",
    "interval_sec": 60,
    "timeout_sec": 60,
    "command": ["lazycortex-specs", "coordinator-dispatch"]
  }
}
```

`<base_branch>`, `<vault_root>`, `interval_sec` and `timeout_sec` are the values Step 5b used for `lazy-spec.asset-coordinator-watch`. There is no `filter` block, because a deleted file has no frontmatter to match (the same shape as `lazy-wiki.scan-deletes`). Under the default `group: "all"` the worker receives every deleted path of the tick as one `{"dir": ".", "paths", "sha", "author_name", "author_email"}` item. A deletion by a non-`@bot.` author is an operator edit on the note that still owns the deleted file's place: the asset's status folder-note while the asset folder stands, or the owning product's level note when the whole asset folder went with it. A level document deleted from a product root or the content root wakes that level's own note. A bot-authored deletion, or a deleted path that no product owns, wakes nothing.

Run the `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) with this `cfg` and `--managed type,watch,path_filter,command`. Then attach the same playbook, because the coordinator jobs this routine dispatches are the same jobs:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-spec.asset-coordinator-deletes --ids lazycortex-specs:lazy-spec.coordination-playbook --cwd <repo-root>)
```

This sub-step adds its own outcome to Step 5b's report: `deletes:<registrar-outcome>+protocol-seeded`.

### 5b-d. Register the release-plan-watch routine

The operator writes a product's release plan as plain text in `<spec_path>/releases/plan.md`, whose frontmatter holds its icon only, so the filter of `lazy-spec.asset-coordinator-watch` never matches it. A third git-watch routine selects that one file by its path and hands it to the same worker, which wakes the product's level note:

```json
{
  "name": "lazy-spec.release-plan-watch",
  "cfg": {
    "type": "git",
    "branch": "<base_branch>",
    "watch": "changed_files",
    "path_filter": ":(glob)<vault_root>/**/releases/plan.md",
    "interval_sec": 60,
    "timeout_sec": 60,
    "command": ["lazycortex-specs", "coordinator-dispatch"]
  }
}
```

The placeholders and the schedule are the values Step 5b used for `lazy-spec.asset-coordinator-watch`. The plugin's own edit of the plan, made when a release is published, is bot-authored and wakes nothing. A deleted plan reaches the worker through `lazy-spec.asset-coordinator-deletes`.

Run the `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) with this `cfg` and `--managed type,watch,path_filter,command`. Then attach the same playbook:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-spec.release-plan-watch --ids lazycortex-specs:lazy-spec.coordination-playbook --cwd <repo-root>)
```

This sub-step adds its own outcome to Step 5b's report: `plan:<registrar-outcome>+protocol-seeded`.

## Step 5c: Register the collect routine

A finished expert job leaves its terminal marker (`DONE` / `DEAD` / `CANCELLED`) inside `.experts/.jobs/<expert>/<job_id>/` — a path no md-scan signature covers, and the note's folder is untouched when a job finishes. `lazy-spec.gate-tick` (Step 5) reaches it only because it runs with `change_gate: false`, on its own md-scan cadence over every live status note. This routine is the prompt delivery channel — the specs-side analog of `lazy-review.collect`. Every tick it reads the job-marker sidecar (`.runtime/lazy-specs.jobs.json`), and for each note with a recorded marker runs the same per-note `gate-tick` in-process, then dispatches the coordinator directly on every note whose poll left a `job-done` wake raised — a finished job commits nothing to its note, so no commit could carry that wake.

Run the `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) with:

```json
{
  "name": "lazy-spec.collect",
  "cfg": {
    "command": ["lazycortex-specs", "collect-tick"],
    "interval_sec": 60,
    "timeout_sec": 120,
    "priority": 15
  }
}
```

The shape mirrors `lazy-review.collect` (same interval, timeout, priority — the two postmen are peers on the schedule). The worker takes no per-file argv: `collect-tick` sweeps the whole sidecar itself and exits immediately when it records nothing.

**Managed keys — `type,command`.** Pass them as `--managed type,command` per § Routine registrations are reconciled, never skipped; `interval_sec`, `timeout_sec` and `priority` are the operator's schedule. Outcome: `registered`, `refreshed`, or `unchanged`, whichever the verb returned.

## Step 5d: Register the runtime-gc routine

Two of the plugin's runtime sidecars keep one row per note and are never pruned by the workers that write them: the dispatch cursors (`.runtime/lazy-specs.dispatch-cursors.json`) and the stage-lag record (`.runtime/lazy-specs.stage-lag.json`). A note that is deleted or moved leaves its row behind for good. The `runtime-gc` verb drops every row whose note no longer exists and journals each drop to `.logs/lazy-spec/runtime-gc.jsonl`; it never touches the job-marker sidecar, which `gate-tick` owns. The same run closes the plugin's own error-ledger incidents whose matter is over: the document is gone, the asset is released or cancelled, the review has ended, the upstream unit is no longer configured. This step registers the daily schedule that runs it.

Run the `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) with:

```json
{
  "name": "lazy-spec.runtime-gc",
  "cfg": {
    "type": "schedule",
    "cron": "30 4 * * *",
    "command": ["lazycortex-specs", "runtime-gc"]
  }
}
```

The daemon runs `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" runtime-gc` once a day. A checkout without a daemon runs the same verb by hand; `runtime-gc --dry-run` prints what would be dropped and which incidents would be closed, and writes nothing. The verb exits 1 when a sidecar could not be cleaned, so the daemon records the failure.

**Managed keys — `type,command`.** Pass them as `--managed type,command` per § Routine registrations are reconciled, never skipped; `cron` is the operator's cadence and stays outside the list. Outcome: `registered`, `refreshed`, or `unchanged`, whichever the verb returned.

## Step 6: Wire the request-handler runtime

A request at `<vault-root>/requests/` is a file `<name>.md`, or a folder `<name>/` holding the note `<name>.md` with attachments beside it (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.request-protocol.md` § Location). Both forms are processed by three runtime channels, and a fourth brings in requests from other repositories:

- **md-scan open (mechanical, command-based)** — fires on naked request files (no `review_active`, no `review_result`). Pure state flip: writes the opt-in frontmatter keys + Waiting banner and commits under the `lazy-spec.request-open` bot identity. No LLM spawn, ~1s latency. Routine `routines.lazy-spec.request-open` with `command:` shape pointing at `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" open-request`.
- **inbox intake (mechanical, command-based)** — takes a complete folder another repository left in the incoming folder, makes it a request with its review opened, or adds it to the request it supplements, and commits under the `lazy-spec.request-incoming` bot identity. Routine `routines.lazy-spec.request-incoming` with `command:` shape pointing at `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" accept-request`. The contract is `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.request-protocol.md` § The incoming folder.
- **md-scan apply (mechanical, command-based)** — fires on post-finalize request files (`request_status: draft` + `review_result` in {`approved`, `approved-with-concerns`}). Reads the `<!-- routing-decision -->` block of `# Routing` (a ticked routing question still standing there is folded into it first), calls `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" scaffold-asset` for spawn targets — asset folder + status folder-note only, the note carrying the `spec_source_requests` union and its `## Source requests` projection; no document is seeded and no review is opened at apply (documents come later, one launch-checkbox tick at a time, via `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" seed-doc`) — records attribution on each attach target's primary doc (no callout) and re-opens its review, stamps terminal markers (`request_class`, `request_status`, mirror tag, status callout) and strips `# Routing`, moves the request to `requests/archive/` under the name the routing block gives it, atomic commit under `lazy-spec.request-apply` bot identity. No LLM dispatch — the worker is the Python primitive at `${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`, which also implements the attach and spawn enactment directly (no separate `spec.request-attach` / `spec.request-spawn` skills exist). Routine `routines.lazy-spec.request-apply` with `command:` shape pointing at `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" apply-request`.
- **lazy-review specialist** — `spec.catalog-coordinator`, running in its routing mode (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.routing-playbook.md`, "Catalog-root lines"), runs all content work (classify, find candidates, surface the routing decision, fold the operator's ticks into the `<!-- routing-decision -->` block) during the review loop. Requires the agent registered as an expert AND a review class entry mapping `requests/*.md` and `requests/*/*.md` to `spec.catalog-coordinator` under `terminal.routing` (the post-approve terminal-action section writer group that owns the `# Routing` heading — surfaces only after the operator approves the body, persists through finalize so the apply worker can read its `<!-- routing-decision -->` block, and never triggers revert-to-main since operator choices are not concerns). The class declares a separate `main` chain — the consumer-supplied interpreter expert.

Without all three wired, the request inbox is dead from the daemon's perspective. The request runtime is part of the plugin's own surface — enabling the plugin means wanting it — so this step writes the blocks unconditionally; there is no `wire-now` / `skip` opt-in (per § Install philosophy).

**Project-scope only.** Request files live in `<vault-root>/requests/` per-vault; wiring at user scope would point the daemon at the wrong path. If Step 1 detected user scope, skip this step silently — outcome `skipped-user-scope`.

Merge the `experts` and `review.classes` blocks per the File-sync policy, reading and writing them only through the core `settings-get` / `settings-set` verbs (the verb creates the file when it is missing): absent → write silently; present and cleanly mergeable → merge silently; genuine conflict (an existing entry whose shape contradicts the shipped one) → the only case that asks. The three routine blocks (6a, 6a-in, 6b) are not hand-merged at all — they go through the core `reconcile-routine` verb, per § Routine registrations are reconciled, never skipped. Report `wiring-applied:<count-added>` (count of blocks newly added/merged; 0 means everything was already in place).

### 6a. md-scan open routine (mechanical, command-based)

Register `lazy-spec.request-open` through the core `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) — never by hand-editing the `routines` section. The shipped `cfg`:

```yaml
lazy-spec.request-open:
  type: md-scan
  interval_sec: 60
  timeout_sec: 30
  priority: 30
  paths: ["<vault_root>/requests/*.md", "<vault_root>/requests/*/*.md"]
  filter:
    frontmatter:
      review_active: {in: [null], not_in: []}
      review_result: {in: [null], not_in: []}
  command: ["lazycortex-specs", "open-request"]
```

`<vault_root>` is the `spec.vault_root` setting (default `specs`), resolved exactly as Step 5's `paths` glob resolves it. A routine `paths` glob is repo-relative, unlike the `review.classes[]` globs of 6d, which are right-anchored and match at any depth. The daemon matches a `**`-free glob right-anchored, so a bare `requests/*.md` still finds `<vault_root>/requests/`, but it also fires on every other `requests/` folder in the repository — an inbox the open-request worker would stamp and commit as a spec request. The prefix keeps the sieve on the one inbox this plugin owns.

The joint filter `review_active: [null] + review_result: [null]` catches files that have not yet entered the review loop — naked files (no frontmatter at all) AND partial-bootstrap files (`request_status: draft` set but `review_active` missing). The `review_result: [null]` clause excludes post-finalize files: finalize strips `review_active` AND stamps `review_result` (`approved` / `approved-with-concerns`), so those files match `review_active: [null]` alone but must be routed to the apply gate, not re-bootstrapped. **The masks are wider than the set of requests, and the worker decides.** The second mask reaches the note of a folder request, and with it every other `.md` file attached there and every applied request that is a single file in `requests/archive/`; the first also reaches the inbox note `requests/requests.md`. No `folder_note` clause stands in the filter, because it would reject the note of a folder request too. `open-request` judges the path itself, answers `not-a-request` with exit 0 on anything that is no request, and writes nothing; the daemon does not run a successful command again on the same file until its folder changes. On a request the command brings the file to canonical opt-in shape, atomic commit under `lazy-spec.request-open` bot identity.

Once the script commits with `review_active: true`, the file falls out of this routine's filter and into the review loop — `lazycortex-review`'s own `lazy-review.coordinator-watch` routine picks the commit up. After finalize stamps `review_result`, the apply routine (6b) takes over.

**Managed keys — `type,paths,filter,command`.** Pass them as `--managed type,paths,filter,command` per § Routine registrations are reconciled, never skipped, so the joint `review_active` / `review_result` predicate and the mask of folder requests reach an entry registered before either existed. `interval_sec`, `timeout_sec` and `priority` are the operator's — an entry still carrying the legacy `interval_sec: 5` keeps it, since nothing can tell that value apart from a cadence the operator chose. A deliberately narrowed `request_status: [null]` filter or an operator-set `folder_note` clause is inside the managed block and is rewritten with it; an operator who needs a different predicate here owns the whole routine and re-registers it.

### 6a-in. inbox intake routine (mechanical, command-based)

Prepare the incoming folder first: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" request-incoming --ensure --cwd <repo-root>)`. The verb creates the folder, adds it to `.gitignore` when it lies inside the repository and git does not ignore it yet, and prints one JSON object: `dir`, `inbox_dir`, `exists`, `ignored`. A changed `.gitignore` joins the install's own commit. Exit 2 names the reason on stderr, most often a refused `spec.request_incoming_dir`: report it as `incoming-refused:<reason>`, register nothing here, and go on with 6b.

Then register `lazy-spec.request-incoming` through the core `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) — never by hand-editing the `routines` section. The shipped `cfg`:

```yaml
lazy-spec.request-incoming:
  type: inbox
  interval_sec: 60
  timeout_sec: 60
  priority: 30
  inbox_dir: "<request_incoming_dir>"
  folder_glob: ["*"]
  command: ["lazycortex-specs", "accept-request"]
```

`<request_incoming_dir>` is the `inbox_dir` the verb printed. The daemon hands over only a folder that matches its `.folder-manifest.json`; a folder the command refuses goes to `_quarantine/errors/` inside the incoming folder with an incident, and the other folders are taken in the same tick.

**Managed keys — `type,inbox_dir,folder_glob,command`.** Pass them as `--managed type,inbox_dir,folder_glob,command` per § Routine registrations are reconciled, never skipped, so a changed `spec.request_incoming_dir` reaches the registered routine. `interval_sec`, `timeout_sec` and `priority` are the operator's.

### 6b. md-scan apply routine (mechanical, command-based)

Register `lazy-spec.request-apply` through the core `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) — never by hand-editing the `routines` section. The shipped `cfg`:

```yaml
lazy-spec.request-apply:
  type: md-scan
  interval_sec: 60
  timeout_sec: 60
  priority: 20
  paths: ["<vault_root>/requests/*.md", "<vault_root>/requests/*/*.md"]
  filter:
    frontmatter:
      request_status: {in: ["draft"], not_in: []}
      review_result: {in: ["approved", "approved-with-concerns"], not_in: []}
  command: ["lazycortex-specs", "apply-request"]
```

`<vault_root>` resolves exactly as in 6a, and `apply-request` tells a request from an attachment or the inbox note the same way `open-request` does.

**Resolve `<review-cli>` once, before the first call.** It is the review plugin's `bin/lazycortex-review` file: `<root>/bin/lazycortex-review`, where `<root>` is what `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-review --cwd <repo-root>)` prints — the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-review/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records; exit 1 with an `error:` line means the review plugin is not installed — abort and say so. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

The daemon resolves `command[0]` (`lazycortex-specs`) to the plugin's bin script and runs it as `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" apply-request <matched-file-path>` — same convention as `lazy-spec.request-open`. The worker is a deterministic Python primitive (`${CLAUDE_PLUGIN_ROOT}/bin/apply_request.py`); no LLM dispatch happens at this gate. It parses the `# Routing` section, runs `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" scaffold-asset` for any spawn target — asset folder + status folder-note only, the note carrying the `spec_source_requests` union and its `## Source requests` projection; no document is seeded and no review is opened at apply (the request body is never copied anywhere — a checkbox-seeded doc's main writer reads the source request in place, as a `context` input of its review job, per `lazy-spec.request-protocol.md` § Body distribution rules) — maintains `spec_source_requests` frontmatter + the `## Requests` projection inside `# Sources` on each attach target's primary doc (attribution only, no callout) and opens a review cycle on that populated doc via `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> start`, then stamps the request file's terminal markers and atomic-commits under `lazy-spec.request-apply` bot identity.

The joint filter `request_status: ["draft"] + review_result: ["approved", "approved-with-concerns"]` matches only the post-finalize state: finalize stamped `review_result` (clean approve OR approve-with-concerns) as its last step, and the terminal `request_status` has not been written yet (still `draft`). Stop-aborted reviews (no `review_result` ever written) and mid-review files (transient `review_*` keys present but `review_result` not yet stamped) do not match — apply only fires on a clean finalize. The worker reads the `<!-- routing-decision -->` block that `spec.catalog-coordinator` wrote into `# Routing` during review (its routing mode, per `lazy-spec.routing-playbook.md`) and enacts it.

**Managed keys — `type,paths,filter,command`.** Pass them as `--managed type,paths,filter,command` per § Routine registrations are reconciled, never skipped: the glob, the post-finalize predicate and the worker are this plugin's, while `interval_sec`, `timeout_sec` and `priority` are the operator's — an entry still carrying the legacy `interval_sec: 5` keeps it, since nothing can tell that value apart from a cadence the operator chose. The older `expert: lazy-spec.request-apply` form (LLM-dispatched apply) is a shape change, not a merge: the shipped `command:` alongside the recorded `expert:` + `request:` pair violates the routine schema's EITHER/OR rule and the verb answers with a schema error, handled as the shape conflict that section describes.

### 6c. Expert entry

Each entry below is read and written by its own key, never as the whole `experts` section: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key <name> --cwd <repo-root>)` prints the entry on record, or `null` when there is none; on `null`, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key <name> --value '<entry-json>' --cwd <repo-root>)` writes the shipped entry and touches no other expert. A non-zero exit of `settings-get` means `lazy.settings.json` does not parse: write nothing, stop the step with outcome `settings-unparseable`, and name the file in the report. An entry on record is compared against the shipped shape per the File-sync policy, and only a genuine conflict asks.

Under `experts` add the key `spec.asset-coordinator` if missing. An entry under its earlier name `spec.coordinator`, like the routines `lazy-spec.coordinator-watch` and `lazy-spec.coordinator-deletes`, stays as it is here: the plugin's migration step joins it with the new one, and it is never reported as an orphan or a conflict.

```yaml
spec.asset-coordinator:
  agent: lazycortex-specs:lazy-spec.asset-coordinator
  can_commit_in_repo: true
  git_author:
    name: spec.asset-coordinator
    email: spec.asset-coordinator@bot.invalid
```

The coordinator's own writes always carry this identity, and its `@bot.` substring is exactly what its own self-suppression check (`lazy-spec.coordination-playbook.md` § 1) relies on to never re-wake itself on its own commits. The dispatch worker that fires it, `coordinator_dispatch.py`, is wired as the `lazy-spec.asset-coordinator-watch` routine (Step 5b) — that routine's registration is what actually resolves this expert; this step only needs the entry to exist.

`can_commit_in_repo: true` is required, not optional — the same convention the `design` class's writer uses below. Absent, `expert_pump` extends the coordinator's spawn prompt with a no-commit clause forbidding it from committing its own pen writes (`# Status brief`, `[!question]` callouts, `# Coordinator commands` locking) — but the coordinator has no dispatcher-side apply path the way a reviewed document does, so those writes would either never land (the clause obeyed) or leave the tree dirty forever (the clause ignored), and a dirty tree after `lazy-expert.pump` halts the daemon before its next `_git_post` push, stranding the whole tick.

Under `experts` also add the key `spec.catalog-coordinator` if missing — the level coordinator that owns the catalog root's and each product's system documents (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.catalog-playbook.md`):

```yaml
spec.catalog-coordinator:
  agent: lazycortex-specs:lazy-spec.catalog-coordinator
  can_commit_in_repo: true
  git_author:
    name: spec.catalog-coordinator
    email: spec.catalog-coordinator@bot.invalid
```

Both coordinators are fired by the SAME routine (Step 5b): `coordinator_dispatch.py` resolves the owning note of every changed document and routes it by `spec_role` — `status` to `spec.asset-coordinator`, `product` / `catalog` to this one. There is no second routine to register, and the `can_commit_in_repo` / `@bot.` reasoning above applies to this entry identically.

Under `experts` also add the key `spec.coherence-checker` if missing — the agent that compares a freshly approved document with its approved neighbours and returns the contradictions it finds (`lazy-spec.coordination-playbook.md`, "Coherence"), and that names the features of other products an approved feature cannot work without, in a product that keeps a release plan (`lazy-spec.requires-protocol.md`):

```yaml
spec.coherence-checker:
  agent: lazycortex-specs:lazy-spec.coherence-checker
  plugins: [ lazycortex-specs ]
```

Both coordinators dispatch it through `coherence-dispatch` on every approval, and `lazy-spec.gate-tick` applies its result. It writes nothing but its own `result/conflicts.json` and never commits, so the entry carries no `can_commit_in_repo` and no `git_author`: the callouts it produces are committed by `coherence-apply` under the `lazy-spec.coherence` bot identity.

`plugins: [ lazycortex-specs ]` keeps the checker's job to its own plugin and the core plugin: it calls no skill and no agent of any other plugin and writes no markdown into the vault, so every other plugin's skills, agents, rules and start-up hooks would only cost tokens on each turn. An existing entry without the key gets it: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key 'spec.coherence-checker/plugins' --cwd <repo-root>)`, and on `null`, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key 'spec.coherence-checker/plugins' --value '["lazycortex-specs"]' --cwd <repo-root>)`. A list already on record is the operator's and is never rewritten.

The apply transition does NOT register an expert — its routine is `command:`-shape (the Python primitive). The bot identity for the apply commit is hardcoded as `lazy-spec.request-apply` / `lazy-spec.request-apply@bot.invalid` in the worker's CLI defaults. Override with `--author-name` / `--author-email` if a consumer needs a different identity.

If an older `spec.request-router` or `lazy-spec.request-apply` expert entry remains (from a previous install predating the coordinator model, where routing decisions were a dedicated LLM-dispatched router rather than `spec.asset-coordinator`'s own call), it is now an orphan. Per the File-sync policy, orphans are left in place silently (`kept-orphan`); this skill never deletes consumer config.

### 6d. Review class

`review.classes` is a list, and a keyed write cannot address one element of a list, so every change this step and 6e–6f make to it is a read-merge-write of the whole list at its key. Read it first with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get review --key classes --cwd <repo-root>)` (`null` when the list is absent); a non-zero exit means `lazy.settings.json` does not parse — write nothing, stop the step with outcome `settings-unparseable`, and name the file in the report. Apply the change to that list in memory, keeping every entry and key the operator added in its place. Issue the write only when the merged list differs from the one read; an unchanged list writes nothing. The merged list is never typed into a `--value` argument — it travels through a stage file:

1. `Write` the merged list as JSON to `<repo-root>/.runtime/install-stage/review-classes.json`. A file already at that path is a leftover of an earlier run: `Read` it first (or remove it with `Bash(rm <repo-root>/.runtime/install-stage/review-classes.json)`), so `Write` is not refused.
2. Land it:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set review --key classes --value-file <repo-root>/.runtime/install-stage/review-classes.json --cwd <repo-root>)
   ```

   Exit 1 with `{"error": "--value-file read|parse: …"}` means the stage file is unreadable or not valid JSON: the step fails with outcome `classes-write-failed`.
3. Remove the stage file, whether the write landed or failed: `Bash(rm <repo-root>/.runtime/install-stage/review-classes.json)`.
4. Read back with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get review --key classes --cwd <repo-root>)` and compare with the intended list. A mismatch is a failure: outcome `classes-write-mismatch`, naming the class tokens that differ.

Under `review.classes` find the entry carrying `class: request` (fall back to matching the `requests/*.md` glob for a pre-identity entry — and stamp `class: request` onto it while you are there). Absent → append the entry below. Present → compare its install-managed slots against the shape below and complete or correct them, per the File-sync policy's install-managed-value rule; an entry on record is never a reason to skip.

```yaml
- class: request
  paths: ["requests/*.md", "requests/*/*.md"]
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  context_from_verbs:
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: common.interpreter
    terminal:
      routing:
        name: spec.catalog-coordinator
        section: Routing
        position: top
```

`context_from_verbs` hands every writer of a request the list of its attachments, `request-attachments.json`; the files themselves are read in place (§ 6e, below the class table). An entry of this class already on record gains the second mask and the context entry through the plugin's migration step, never here.

Writer shapes per the new schema (audit-enforced): `main` is a LIST of `{name}` writer objects; each `validation` / `terminal` section is a SINGLE writer object `{name, section, position}` (no list, no `repo` — the deprecated `repo` field is omitted). `main` is the project's one interpreter expert, `common.interpreter`, which `/lazy-experts.install` registers once for all products. When `experts` holds no `common.interpreter` but holds a `<domain>.interpreter` an older install seeded, `main` names that one: the experts plugin's migration step merges it into `common.interpreter` and repoints this slot. `terminal.routing` is `spec.catalog-coordinator`, the post-approve routing-decision writer that owns the `# Routing` heading — routing is decided at the catalog level, the one place every product and both level ladders are visible at once (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.routing-playbook.md`, "Catalog-root lines"), not by a dedicated router persona. An install that predates this move carries the asset coordinator in this slot, as `spec.coordinator` or `spec.asset-coordinator`, with `position: bottom`. That is **not** a genuine conflict and must never be surfaced as one: the File-sync policy reserves that class for a value where the skill cannot tell what should survive, and here it can — the asset coordinator has no routing mode left to serve the slot with, so the stale name is a shipped default that rotted, never an operator's choice. Rewrite `name` and `position` silently, the way every other install-managed value is refreshed. Ask only when the slot holds a name that is neither the shipped one nor any key under `experts` in this repo: that is a role the operator wired themselves, and it is theirs to keep or replace. Surfacing the stale default instead makes the step unfixable under `lazy-core.autosetup`, which skips every question and leaves the slot broken — the failure that kept nine consumer repos pointed at a writer whose agent declares routing is not its job, so `# Routing` was never written and `lazy-spec.request-apply` had no decision to enact. It fires only AFTER the operator approves the body, follows `lazy-review.doc-review-protocol` § `mode == terminal` (surfaces the routing decision as a `[!question]`, folds the operator's ticked answer into the `<!-- routing-decision -->` block through `routing-fold`), the `# Routing` section persists through finalize so `lazy-spec.request-apply` can read its `<!-- routing-decision -->` block, and the section never triggers revert-to-main (operator choices are not concerns). The coordinator declares no `frontmatter` block in this role — per the doc-review protocol, terminal-mode writers do not write frontmatter at all; everything it decides lives in its section body. `request_class` is stamped by `lazy-spec.request-apply` post-finalize (it reads the class verdict from the routing prose and writes the field alongside `request_status` and the mirror tag — see the `lazy-spec.request-apply` agent body for the full apply contract). `main` writers and validators likewise own the document BODY only; daemon state keys (`review_*`) are written mechanically, never through an expert overlay.

If the consumer has not yet registered an interpreter expert, omit `main` — the class still dispatches `spec.catalog-coordinator` on `# Routing` changes.

**`main` is backfilled on a later run.** The omission above is a gap waiting on a prerequisite, not a decision: an interpreter expert registered afterwards must reach the slot, and only this step can put it there. So on every run, when the class entry exists with no `main` (or an empty one) and an interpreter expert is now on record under `experts`, write it in and state **refreshed**. Without the backfill the permitted omission is permanent — the class exists, so an append-only step skips it forever, and the request opens for review with no writer for its body. An interpreter on record is `common.interpreter`, else a `<domain>.interpreter` of an older install.

`main` naming a role absent from `experts` is the one case that asks, per the File-sync policy: the operator wired a writer this skill does not know, and replacing it silently would be overriding their choice.

If the `review` section or its `classes` list is absent, the read above prints `null`: write the one-entry list `[<entry>]` through the same `settings-set review --key classes` call, which creates the section with its version stamp. If `classes` is present but no entry covers `requests/*.md` and `requests/*/*.md`, append the entry to the list read and write the list back.

### 6e. Review classes for spec docs

The `lazy-spec.request-apply` worker scaffolds entity folders (`<slug>/` for a feature at the product root, `changes/<slug>/`, `bugs/<slug>/`) under each registered product's `<spec_path>` — folder + status folder-note only. Every authored doc, `design.md` included, is created later by a ticked launch checkbox: the coordinator runs `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" seed-doc`, then opens the doc's review via `lazy-review.start` when the folder-note carries source requests, or waits for the operator's own commit into the skeleton otherwise. Those docs (`design.md`, `bug.md`, the opt-in `test-plan.md`, a release's `code-plan.md`, and the `code-report.md` / `test-report.md` journals a release build later opens for review on job completion) need their own review classes so the daemon dispatches the right writer for each one — without these classes, checkbox-seeded or later-authored docs sit at `[!hint] Waiting #review/in-process` forever because no class matches their paths. The same applies to the **system-level** classes: the product-root `design.md` / `tech.md` pair and the identical pair at the spec content-root (the project-wide spec — no config key declares it; the files' existence is the declaration) are typed `system-design` / `system-tech` and reviewed under their own classes, never under the asset-level `design` class; the product-root `ui-design.md` — the product's shared look, which the assets' own `ui-design.md` refine — is typed `system-ui-design` and reviewed under its own class the same way, and so is the product-root `use-cases.md` — the product's use cases, which the assets' own `use-cases.md` refine — typed `system-use-cases`.

Under `review.classes` append each entry below whose `class:` token no existing entry carries — coverage is judged on the token, never on `paths`, since a typed document routes by type and two classes may legitimately share a glob (`design` and `research-design` both match `*/*/design.md`). One retirement runs first: an existing entry labeled `class: research` — the one-document form an earlier release seeded, whose `research.md` type no longer exists — is removed from `review.classes` before the append, and the step states `retired-research-class`; an operator-declared class with any other label is never touched. **Each entry carries a `class:` key with the exact bare doc-kind token** (`vision`, `system-vision`, `use-cases`, `system-use-cases`, `design`, `system-design`, `system-tech`, `system-architecture`, `system-test-plan`, `ui-design`, `system-ui-design`, `code-plan`, `test-plan`, `bug`, `code-report`, `test-report`, `content-design`, `research-design`, `research-report`). A review class is declared by this config, not by a code-side enum: only the subset the settings-migration ladder keys off carries a token in `ReviewClassName` (`lazycortex-core`'s `bin/constants.py`) — `design`, `bug`, `code-plan`, `test-plan`, `code-report`, `test-report` — and the rest (`use-cases`, `system-use-cases`, `system-design`, `system-tech`, `ui-design`, `system-ui-design`) are review classes the older ladder steps never touch, so a matching constant is neither present nor needed; the `vision` / `system-vision` classes are seeded into existing vaults by the v10 → v11 migration step, which keys off the literal class tokens. Omitting the `class:` key, as an earlier revision of this seed did for the path-only siblings, makes a fresh install diverge from a migrated-in-place vault: `migrate_all`'s `_add_planner_review_to_design` step searches for `entry.get("class") == "design"` and, finding no match on a `class`-less entry, silently skips `design`'s `planner_review` slot. The `paths` globs are right-anchored (`PurePath.match`, same as `lazycortex-review`'s `doc_class`): `*/*/design.md` matches a `design.md` two levels below any folder, so one table serves every product regardless of the organizational folders above its `spec_path` — no literal `products/` segment and no `spec_path` prefix belongs in a `paths` value. The retirement, the appends, and the editor joins below all land in the one read-merge-write of `review.classes` that 6d describes — read the list once, apply every change of 6d–6f to it, write it back once through `settings-set review --key classes`. `lazy-spec.product-config` writes no review class; a product-specific reviewer is added afterwards as a `<kind>@<key>` class through `/lazy-review.configure`.

**The work journal playbook.** The classes whose document is a record of work — `system-test-plan`, `test-plan`, `code-report`, `test-report`, `bug` — name `lazycortex-experts:lazy-experts.work-journal-job` last in `protocols`: the roles that write those documents carry no writing aspect, and the playbook states what an entry of such a record holds and how it is worded. Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd <repo-root>)` once; on exit 1 the experts plugin is not installed here, so leave that one protocol out of the five entries and state `journal-playbook: skipped-no-experts`. A class already on record gains the playbook through the plugin's migration step, never here.

```yaml
# vision.md class (asset-level) — designer writes goals/value for one feature or change; NO
# validators — the writer and the operator close the loop (a designer validator would be
# self-validation; an architect has nothing to check in a goals-and-value document)
- class: vision
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/*/vision.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <designer-expert>
      - name: <editor-expert>
# use-cases.md class (all levels) — use-case-writer writes; one designer_review validation slot
# (asset-level: opt-in sibling created by a ticked launch checkbox; seed-doc copies the status
# folder-note's spec_source_requests onto the seeded doc, so context_from_frontmatter folds the
# originating request(s) into the writer's bundle, same as design/bug. The content-root
# use-cases.md is operator-authored and rides the same class; the product-root one is typed
# system-use-cases and has its own class below)
- class: use-cases
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  paths:
    - "*/use-cases.md"
    - "use-cases.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <use-case-writer-expert>
      - name: <editor-expert>
    validation:
      designer_review:
        name: <designer-expert>
        section: Designer review
        position: bottom
# system-use-cases class — the product-root use-cases.md (the product's actors and the scenarios
# that cross its assets), above which the assets' own use-cases docs refine. Product roots only —
# the content root's use-cases.md stays on the class above. The same use-case-writer and editor
# write it and the designer validates, as on the asset class; the doc-height protocol keeps it at
# the product's altitude. The glob is the asset class's — a typed document routes by type, so the
# two never collide.
- class: system-use-cases
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/use-cases.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <use-case-writer-expert>
      - name: <editor-expert>
    validation:
      designer_review:
        name: <designer-expert>
        section: Designer review
        position: bottom
# design.md class (asset-level) — designer writes; one architect_review validation slot
# (structural feasibility judged while the behavior is still on paper; operator still approves)
- class: design
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/*/design.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <designer-expert>
      - name: <editor-expert>
    validation:
      architect_review:
        name: <architect-expert>
        section: Architect review
        position: bottom
# system-design class — the product-root design.md AND the content-root (project-wide) design.md;
# the system-designer writes, the architect validates. One expert set serves both scales.
# system-vision class — the product-root vision.md AND the content-root (project-wide) vision.md
# (the vault spec); the system-designer writes at both scales; NO validators — same reasoning as
# the asset vision class
- class: system-vision
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/vision.md"
    - "vision.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <system-designer-expert>
      - name: <editor-expert>
- class: system-design
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/design.md"
    - "design.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <system-designer-expert>
      - name: <editor-expert>
    validation:
      architect_review:
        name: <architect-expert>
        section: Architect review
        position: bottom
# system-tech class — the product-root tech.md AND the content-root (project-wide) tech.md;
# the architect writes the technologies the level is built with — stack and platforms, never
# code structure — and the height protocol keeps the product document from repeating the
# content-root one; no validators
- class: system-tech
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/tech.md"
    - "tech.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <architect-expert>
# system-architecture class — the product-root architecture.md: how the product's code is arranged,
# the standing document every release's plan is written against, kept current with the approved
# designs from the product note before a release starts. Product roots only — no asset carries an architecture.md of its own. The
# architect writes, the planner validates.
- class: system-architecture
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  paths:
    - "*/architecture.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <architect-expert>
    validation:
      planner_review:
        name: <planner-expert>
        section: Planner review
        position: bottom
# system-test-plan class — the product-root test-plan.md: the standing testing instructions
# (mechanisms, environment, smoke, regression, exit criteria) every release's tester reads first.
# Product roots only. The tester writes; the designer validates that every decision of the
# product's design has a check, as on the asset class; the glob is the asset class's — a typed
# document routes by type; source_verdicts lets a validator send its own document to be fixed.
- class: system-test-plan
  source_verdicts: true
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-experts:lazy-experts.work-journal-job"]
  paths:
    - "*/test-plan.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <tester-expert>
    validation:
      designer_review:
        name: <designer-expert>
        section: Designer review
        position: bottom
# ui-design.md class — ui-designer writes; one architect_review validation slot (screen/navigation
# shape checked against the architecture before implementation). Opt-in sibling, created by a
# ticked launch checkbox; deliberately no context_from_frontmatter — its
# writer's inputs are the approved design.md / use-cases.md beside it (per the playbooks), not the
# originating request
- class: ui-design
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  paths:
    - "*/ui-design.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <ui-designer-expert>
    validation:
      architect_review:
        name: <architect-expert>
        section: Architect review
        position: bottom
# system-ui-design class — the product-root ui-design.md (the product's shared look: design
# system, recurring screen patterns, navigation skeleton), above which the assets' own ui-design
# docs refine. Product roots only — the content root never hangs one. The same ui-designer writes
# it and the architect validates, as on the asset class; the doc-height protocol keeps it at the
# product's altitude. The glob is the asset class's — a typed document routes by type, so the
# two never collide.
- class: system-ui-design
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/ui-design.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <ui-designer-expert>
    validation:
      architect_review:
        name: <architect-expert>
        section: Architect review
        position: bottom
# code-plan.md class — planner writes; the designer validates that the plan's tasks cover and
# name the decisions of the designs, and the ui-designer does the same for the ui-design
# material, woken only for a product that has such material (`when`); the architect validates
# that every decision of the plan about the shape of the code stands in the architecture;
# source_verdicts lets a validator send its own document to be fixed when the plan's variant is
# better; context_from_verbs hands
# the writer and the validators the product's specialist list as context/specialists.json, the
# project's check and test commands as context/runners.json and the chain of products that own
# the document, with the release's design material, as context/product-chain.json
- class: code-plan
  source_verdicts: true
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  paths:
    - "*/code-plan.md"
  context_from_verbs:
    - name: specialists.json
      command: [lazycortex-specs, resolve-product, specialists-by-path, "{doc}"]
    - name: runners.json
      command: ["lazycortex-specs", "resolve-product", "runners-by-path", "{doc}"]
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <planner-expert>
    validation:
      designer_review:
        name: <designer-expert>
        section: Designer review
        position: bottom
      ui-designer_review:
        name: <ui-designer-expert>
        section: UI designer review
        position: bottom
        when: the product has ui-design material
      architect_review:
        name: <architect-expert>
        section: Architect review
        position: bottom
# test-plan.md class — tester writes; the designer validates that every decision of the
# designs has a check in the plan; source_verdicts lets a validator send its own document to be fixed
- class: test-plan
  source_verdicts: true
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-experts:lazy-experts.work-journal-job"]
  paths:
    - "*/test-plan.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <tester-expert>
    validation:
      designer_review:
        name: <designer-expert>
        section: Designer review
        position: bottom
# code-report.md class — developer writes; no validators; a report review; context_from_verbs hands the
# writer the build's registry record as context/build-branch.json (a failing verb refuses the dispatch;
# `--backfill` creates the registry of a release built before registries existed, then reads it) and
# the chain of products that own the document as context/product-chain.json
- class: code-report
  report: true
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.build-job", "lazycortex-experts:lazy-experts.work-journal-job"]
  paths:
    - "*/code-report.md"
  context_from_verbs:
    - name: build-branch.json
      command: ["lazycortex-specs", "build-registry", "get", "{doc}", "--backfill"]
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <developer-expert>
# test-report.md class — tester writes; no validators
- class: test-report
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-experts:lazy-experts.work-journal-job"]
  paths:
    - "*/test-report.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <tester-expert>
# design.md class of a content asset (content-design) — designer writes the entity's design
# (decisions its data must express, never the values); one data-writer_review validation slot
# (can each decision be expressed in the project's data schema, and does the design carry no
# value copied out of the data). The architect has nothing to judge here: a content asset has
# no code structure. context_from_frontmatter folds the originating request(s) into the
# writer's bundle, same as design/bug.
- class: content-design
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-specs:lazy-spec.doc-height-protocol"]
  paths:
    - "*/*/design.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <designer-expert>
      - name: <editor-expert>
    validation:
      data-writer_review:
        name: <data-writer-expert>
        section: Data writer review
        position: bottom
# design.md class of a research asset (research-design) — designer writes the research design
# (sections per the research-design template) from the originating request; one
# researcher_review validation slot (can each question be answered as posed, are the boundaries
# set, is the known part sourced). context_from_frontmatter folds the originating request(s) into the writer's
# bundle, same as design/bug.
- class: research-design
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  paths:
    - "*/*/design.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <designer-expert>
      - name: <editor-expert>
    validation:
      researcher_review:
        name: <researcher-expert>
        section: Researcher review
        position: bottom
# research.md class (research-report) — the research asset's report, researcher writes from the
# approved research design; NO validators — the report is accepted by the operator, and a second
# expert would double the cost of every round. Not a journal: stage-bearing, edited in place.
- class: research-report
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  paths:
    - "*/research.md"
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
  experts:
    main:
      - name: <researcher-expert>
      - name: <editor-expert>
# bug.md class — tester writes the report; developer validates; context_from_frontmatter folds
# the originating request(s) in
- class: bug
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals", "lazycortex-experts:lazy-experts.work-journal-job"]
  paths:
    - "bugs/*/bug.md"
  context_from_frontmatter: [spec_source_requests]
  context_from_verbs:
    - name: product-chain.json
      command: ["lazycortex-specs", "resolve-product", "chain-by-path", "{doc}"]
    - name: request-attachments.json
      command: ["lazycortex-specs", "request-attachments", "{doc}"]
  experts:
    main:
      - name: <tester-expert>
    validation:
      developer_review:
        name: <developer-expert>
        section: Developer review
        position: bottom
```

`<use-case-writer-expert>` / `<designer-expert>` / `<system-designer-expert>` / `<architect-expert>` / `<ui-designer-expert>` / `<planner-expert>` / `<developer-expert>` / `<tester-expert>` / `<data-writer-expert>` / `<researcher-expert>` / `<editor-expert>` are placeholders for the consumer-supplied COMPOSED expert key (typically `<domain>.<role>` from `lazycortex-experts`, e.g. `claude-plugin.designer` — never a bare role word like `designer`; a project-local override expert key works the same way). The bare `vision.md` / `design.md` / `tech.md` entries of the system classes catch the project-wide set that lives loose at the spec content-root (`spec.vault_root`, default `specs`), beside `requests/`. When the consumer has not registered one of them yet, omit that class until the expert exists — without a registered `main`, the dispatcher logs a no-writer warning per-tick. `<editor-expert>` is the one exception: it is never the reason to omit a class. It stands second in `main` on the nine prose classes — `vision`, `system-vision`, `use-cases`, `system-use-cases`, `design`, `system-design`, `content-design`, `research-design`, `research-report` — so the editing pass runs after the author in every main round, before the document reaches the operator; when no `<domain>.editor` is registered, drop that one entry and seed the class with its author alone. **The editor joins on re-run.** A class of those nine that already exists with its author as the only main writer gains the editor entry the moment a `<domain>.editor` of the same domain as `main[0]` appears in the experts registry — an append at position two, never a rewrite of the author's entry, stated as `editor-joined: <class>…`; a class the operator narrowed to a `review_expert` override or wired to a different chain is left alone. Journals, plans, `request`, `bug`, `system-tech`, `system-architecture`, and the two ui-design classes carry no editor: journals are only appended to, the rest are lists and structure where the prose canon buys little per dispatch. The `bug` class above is that layout's own class (bug-kind layout substitutes `bug.md` for `design.md`); it carries the same `context_from_frontmatter: [spec_source_requests]` key as `design`.

The `design` and `test-plan` classes' `main` experts carry one dispatch beyond ordinary review-writing: `spec.asset-coordinator`'s change-cascade dispatch (`lazy-spec.coordination-playbook.md` Chapter 4, wire shape in `lazy-spec.change-cascade-protocol.md`) sends them to fold a change's design delta into a *different* asset's own `design.md` / `test-plan.md`. That folded document is a catalog document like every other: the writer returns it through its job's `result/`, and the coordinator — which owns cascade sequencing and therefore knows which asset the delta was folded into — lands it on the job-done wake with the `land-result` verb the specs CLI carries, naming the job dir and the target document, committed under the collector's bot identity with explicit paths. The writer never edits the other asset's document where it sits and never commits it.

`can_commit_in_repo` is therefore not what makes a cascade edit land — a cascade whose document never arrives in `result/` is an undelivered job, which the coordinator flags as such, not a missing flag. Set `can_commit_in_repo: true` on whichever expert each product wired into the `design` class's `main[0].name`, and not on the `test-plan` class's writer: the tester delivers every document and report through `result/`, commits only its scenarios folder `trials/<product key>/`, and gets the flag for that folder from `/lazy-experts.install`, so this step writes nothing for it. The flag is read by the dispatch primitive from the expert's own registration and never from the wire bundle (a state-mutating op never takes caller-side a field its owner can read itself). Write it with one keyed write per registered expert whose entry does not already carry it: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key '<expert-key>/can_commit_in_repo' --value true --cwd <repo-root>)`. What the flag governs is work that lands OUTSIDE the spec catalog.

`context_from_frontmatter` is a generic class-config key (not tied to any one document origin): at main-job dispatch, the dispatcher reads each named frontmatter key off the document under review, resolves wikilink (`[[path]]`) or bare repo-relative values to repo files, and names every resolved file as a `context` input of the job, read in place. `spec_source_requests` reaches a doc two ways — `lazy-spec.request-apply`'s `ensure_source_request` writer stamps it onto an attach target's primary doc, and `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" seed-doc` copies the status folder-note's union (stamped there at apply) onto every checkbox-seeded doc — so carrying the key here means the design writer's job bundle includes the originating request file(s), the same distribution pattern plan 2 uses for guideline context. An unresolvable value is never silent — it surfaces as a warning on the tick summary, never a dispatch failure.

Every class that carries this key with `spec_source_requests` also carries the `request-attachments.json` entry in `context_from_verbs`: a request may be a folder with attachments, and the frontmatter key names only the request note. The verb prints, for each request the document names, the repo-relative paths of its attachments, and an empty list when there are none.

`context_from_verbs` is the computed sibling of that key: at main-job dispatch the review dispatcher runs each listed CLI verb, `{doc}` replaced by the document's repo-relative path, and hands its answer to the writer as `context/<name>` — on `code-plan` that is `specialists.json`, the specialist list of the product that owns the release, a failing verb refuses the dispatch and the review coordinator escalates the refusal to the operator, and a successful verb's stderr lines travel as dispatch warnings (`lazy-review.dispatch-reference.md` § 4, Verb context).

Validator composition follows one rule: the architect is the standing validator of everything design-shaped (`design`, `system-design`, `ui-design`, `system-ui-design`), the designer validates the actors/flows that precede design (`use-cases`, `system-use-cases`), the developer validates the bug report (`bug`), the researcher validates the research design (`research-design`), the data writer validates a content asset's design (`content-design`) because an entity's design has no code structure for the architect to judge, only data to be expressed, and no class is validated by its own main writer. `system-architecture` keeps its `planner_review` slot (the planner checking whether the product's architecture holds enough decisions to write a release's plan against). The plan classes are validated by the authors of the documents a plan is written from: the designer validates `code-plan`, `test-plan` and `system-test-plan`, the ui-designer validates `code-plan` under the condition `when: the product has ui-design material`, which the review coordinator reads before it wakes that validator, and the architect validates `code-plan` against the product's architecture. Each of these validators is the expert of the same domain as the class's `main[0]` writer. The three plan classes carry `source_verdicts: true`: a validator of a plan may answer that its own document, not the plan, must change, and the review then closes the plan as `sent-to-source` (`lazy-spec.release-type.md`, "A plan sent to its source"). Seed the `ui-designer_review` slot only when a `ui-design` class is on record or is seeded in this run, and leave out any of these slots whose expert is not registered under `experts`, stating `plan-validator: skipped <class> <expert>`. A plan class already on record gains its validators through the plugin's migration step, never here. The vision classes (`vision`, `system-vision`), the report classes (`code-report`, `test-report`), `system-tech`, and `research-report` wire no validators — their doc is approved by the operator directly through the standard review UI. No class carries a `terminal` block — these classes have no post-approve routing (the apply transition completes the request lifecycle; downstream is the per-asset gate machine, not another review round). The settings-migration ladder's older steps (`_add_planner_review_to_design` in `lazycortex-core`'s `bin/lazy_settings_migrations/review.py`) predate this composition — they migrate old vaults to the pre-`system-design` shape; the current composition reaches an existing vault by manual migration, not by ladder.

**`tech.md` is reviewed.** The product-root and content-root `tech.md` (type `system-tech`) are reviewed under the `system-tech` class seeded above, with the architect as main writer and no validator.

**These same classes are also the launch-checkbox expert source.** `spec.asset-coordinator` (dispatched by the `lazy-spec.asset-coordinator-watch` routine, per `lazy-spec.coordination-playbook.md` Chapter 5) resolves a ticked checkbox's expert from the review class whose name matches the checkbox's own RESULT document: the checkbox that produces a `code-plan` resolves the `code-plan` class, a `test-plan` the `test-plan` class, a release's `Test` the `test-report` class, and a research asset's `Start research` the `research-report` class. A release's `Build` resolves no class: it goes to the product's release implementer (`resolve-product release-implementer`). Which checkboxes exist at all is declared by the asset's type playbook, not by a table here. Each class's `experts.main[0].name` is the dispatched expert — whichever expert a product registered there (the placeholders above, or whatever the operator assigned through `/lazy-review.configure` instead, a product-scoped `<kind>@<key>` class included). Review on a finished job's report is opened by the coordinator itself on its `job-done` wake, through the class matching that report's own document type; `lazy-spec.gate-tick` no longer does it.

**Suggest `workspace: branch` on whichever expert is wired into the `code-report` class's `main[0].name`, and on no other.** The acceptance cycle of a build report (`lazy-spec.acceptance-playbook.md`) runs the build job and every continuation on a job-scoped branch, enforced by the runtime, not by prose — see `lazy-core.expert-runtime-schema.md` § Workspace for the mechanics and `experts[<name>].merge` for the companion merge setting. This is a seed proposal only, same discipline as `can_commit_in_repo` above: `/lazy-experts.install` already seeds `workspace: branch` on its own developer entry when the consumer uses `lazycortex-experts`; when the consumer supplies a project-local expert instead, point them at that same setting by hand — never overwrite an existing `workspace` value on an entry this skill does not own. The expert wired into the `test-report` class gets no `workspace: branch`: the tester commits nothing and its `Test` dispatch names no `branch`.

### 6f. Class protocols + retired-sieve cleanup (MANDATORY when 6d/6e classes are added)

The writers of the 6d/6e classes are dispatched by `lazycortex-review`'s coordinator, and its dispatch rule reads each class entry's optional `protocols` list (see `lazy-review.dispatch-reference.md` § 4, Protocols) — that list is where this plugin's wire contract rides. Ensure every 6d/6e class entry carries `lazycortex-specs:lazy-spec.expert-signals-protocol` in its `protocols`, with `lazycortex-core:lazy-core.markdown-expert-signals` — the shapes of the signals that wire names — right after it: absent-only union: append the signal wire when the key or the entry predates it, insert the signals part right after the wire when it is missing, never add either twice, never remove anything an operator added. The union is applied to the same in-memory list 6d reads and lands in its single `settings-set review --key classes` write. The other parts are not listed per class: `lazycortex-core:lazy-core.markdown-dispatcher-callouts` and `lazycortex-core:lazy-core.markdown-prose` ride the section-level `review.protocols` default `lazy-review.install` seeds, and a per-class copy would only drift.

**Legacy cleanup.** Two leftovers from the retired md-scan sieve model may survive on an older repo:

- `routines["lazy-review.scan"]` — retired by `/lazy-review.install` (its `process-file` consumer no longer exists). Do not touch it here; report `legacy-scan-routine-present` so the operator re-runs that install.
- `.experts/.spec-imports/` — the retired `/spec.import` clone cache; nothing will ever populate it again. `Bash(ls -d .experts/.spec-imports)` — present when the command lists it, absent when it fails with "No such file or directory": **absent** → outcome `spec-imports-cache-absent`. **Present** → ask (this deletes data — propose, never silently delete). **No answer** → outcome `refused-no-answer`, cache untouched.

  ```
  Context (print before asking):
  - Where: /lazy-spec.install · Step 6f — Retired-sieve cleanup; target `<repo-root>/.experts/.spec-imports/` and its `.gitignore` line
  - Found: the directory exists (<N> entries); nothing will ever populate it again
  - Why asking: deleting data — the only case a cleanup proposes instead of acting
  - Answers: `Delete the cache and its .gitignore line` — both removed now, outcome `spec-imports-cache-removed`; `Leave it for now` — untouched, outcome `skipped-operator-kept-cache`, offered again on the next run while the directory exists
  AskUserQuestion: header "Retired cache", question "Delete the retired `/spec.import` clone cache at `.experts/.spec-imports/` in <repo> together with its `.gitignore` line?", options `Delete the cache and its .gitignore line` / `Leave it for now` with the descriptions above.
  ```

Outcome: `wiring-applied:<N>` where N is 0..27 (the five 6a–6d blocks, 6a-in included, plus the twenty-one 6e classes plus the 6f class-protocols sync), plus the 6f sub-outcomes (`class-protocols-seeded:<M>` / `class-protocols-already-present`, and the legacy-cleanup outcomes above when they fire).

## Step 6.5: Seed agent-model tiers

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group with every `lazycortex-specs:` subagent the core tier table lists. The step is here so the `spec.asset-coordinator`, `spec.catalog-coordinator` and `spec.coherence-checker` experts Step 6c wires resolve a model when the runtime dispatches them.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-specs --scope <scope> --cwd <repo-root>)
```

`<scope>` is the value resolved in Step 1 (`project` or `user`); `--cwd <repo-root>` is passed at both scopes — it fixes the repository the verb resolves the core tier table from, and `--scope user` still writes `~/.claude/lazy.settings.json`. The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `entries` carries one `{dispatch, tier, state}` line per key. Fold the `entries` lines into the Step 9 report. Act on the `outcome`:

- `sot-missing` → relay its `message` (`lazycortex-core not installed; install it before seeding lazycortex-specs tiers`), write no seed lines, and continue with the next step.
- any other refusal → stop the step and relay its `message`; write no seed lines.
- `no-entries` → surface plainly (`default-tiers.json` is missing this plugin's agents); not an abort.
- `seeded-N` / `unchanged` → the normal path.

Step outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Step 6.7: Register the upstream-tick routine

The `upstream/` fetch/detect pass (mirror external design sources, diff against the last-processed snapshot, hang an operator checkbox on drift) can run unattended on a schedule instead of the operator remembering to invoke `/lazy-spec.upstream-run`. This step registers that schedule routine through the core `reconcile-routine` verb — it does NOT hand-write the routine JSON into settings, and it does NOT configure `spec.upstream` itself (that is a hand-edit of the `spec` settings section per `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.config-protocol.md` Part 4; no wizard exists for it yet).

**Read first — register only when a source is configured.** Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec <settings-flag>)` and inspect `upstream`. An absent section, or one carrying only the reserved limit keys (`max_units_per_tick`, `max_text_file_bytes`, `fetch_failure_threshold`) with no `<repo-key>` entry, means no upstream source is configured — a schedule routine with nothing to do is dead weight, so skip silently with outcome `skipped-no-upstream-configured` and continue to Step 7. Only when at least one non-reserved key is present does this step proceed. No question — the presence of a configured source is genuine project state, not a choice this step re-asks. Re-run this check on every re-invocation of `/lazy-spec.install` (not just the first) so a source added later still gets the routine wired without a separate manual step.

Run the `reconcile-routine` verb (§ Routine registrations are reconciled, never skipped) with the exact routine:

```json
{
  "name": "lazy-spec.upstream-tick",
  "cfg": {
    "type": "schedule",
    "cron": "*/30 * * * *",
    "command": ["lazycortex-specs", "upstream-tick"]
  }
}
```

The daemon resolves `command[0]` (`lazycortex-specs`) to the plugin's bin script and runs `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" upstream-tick` on the configured cadence — the same primitive `/lazy-spec.upstream-run` invokes manually; both share one implementation, so a scheduled pass and a manual run behave identically. No `hooks_enabled` entry is set — the routine schema's empty default already silences every lazycortex hook inside its own subprocesses, which is what this routine's atomic per-unit commits need.

**Managed keys — `type,command`.** Pass them as `--managed type,command` per § Routine registrations are reconciled, never skipped; `cron` is the operator's cadence and stays outside the list. Outcome: `registered`, `refreshed`, `unchanged`, or `skipped-no-upstream-configured`.

## Step 6.9: Seed the vault spec and the catalog root's level note

The project-wide `vision.md` at the spec content-root — the **vault spec** — is the starting point of the whole catalog: it states what the project is, for whom, and what counts as success; the split into products is a consequence of it (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.layout-protocol.md` Part 1). `lazy-spec.product-config` refuses to register the first product while it is absent (accepting a pre-existing `design.md` without one as a legal pre-vision state), so this step seeds a draft before any later registration.

**Project scope only.** Vault content lives per-repo; at user scope skip silently with outcome `skipped-user-scope`.

1. Resolve the content-root: `<settings-dir>/<spec.vault_root>` (`spec.vault_root` from `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec --cwd <repo-root>)`, default `specs`).
2. If `<content-root>/vision.md` already exists — in any state, draft or approved — leave it untouched. Outcome: `already-present`. A content-root `design.md` without a vision is also left untouched — the pre-vision state is legal and migrated by the operator by hand, never by this step.
3. `Bash(mkdir -p <content-root>)`, then seed (or repair) the catalog root's **level note** — whether or not the vision exists — the folder-note `spec.catalog-coordinator` owns, at `<content-root>/<basename of content-root>.md`, carrying `spec_role: catalog`, the five level gates, and the coordinator's own body sections:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" catalog-note backfill --root --cwd <repo-root>)
   ```

   The verb creates the note from the shipped level-note template when it is absent and, when it is present, adds only what it lacks — no key is rewritten, no section is moved, and the operator's `# Coordinator rules` and rendered `# Summary` survive byte-for-byte. Re-running it on a conforming note writes nothing. Fold its returned `note` path into the install's own commit.

4. When item 2 found neither file, seed the vault spec beside that note — never by copying a template yourself:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" seed-doc --root <content-root>/<basename of content-root>.md --doc vision.md:system-vision)
   ```

   The primitive instantiates the `system-vision` type's template with every token filled (the content-root's own name stands in for the product at the catalog root), injects the type's `iconize_icon` / `iconize_color`, sets `spec_stage: empty`; seeding journals nothing. Fold the returned `doc` path into the install's own commit. Outcome: `seeded`.

No question — the seed is fully derivable. No review dispatch either: the shared `system-vision` review class already covers the content-root `vision.md` glob, so the review loop picks the document up through the normal channels once the operator starts filling it in. The gate `lazy-spec.product-config` enforces is the file's presence; any stricter condition (written / approved) is deliberately not part of this contract yet.

5. Backfill **every registered product's** level note the same way — one call per key in `products`, each landing at `<spec_path>/<leaf of spec_path>.md` (the folder-note convention, never the product's own key), so an existing catalog gains the level role, gates, and sections it predates:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" catalog-note backfill <product-key> --cwd <repo-root>)
   ```

   Zero products registered yet (the from-scratch path — `lazy-spec.product-config` Step 11 calls this same verb when it registers the first one) makes this a silent no-op.

Step outcome folds all three: `<vision seeded|already-present>` + `root-note-<created|updated|unchanged>` + `products-backfilled:<n>`.

## Step 7: Report product registration

Read-only status step. A product is optional: an empty `products` is a valid steady state, and install never asks about it and never registers one. Registration happens only through the explicit `/lazy-spec.product-config` command.

Get `products` with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get products <settings-flag>)`. Any product key besides `_version` on record → outcome `already-registered`. Empty or absent `products` → outcome `no-products` (silent, non-actionable). Continue to Step 7b either way.

## Step 7b: Ensure product/category wiki axes (wiki-conditional)

`product` and `category` are the two classification axes a spec catalog needs. `lazycortex-wiki` owns `tag_axes`, which is repository-wide — one vocabulary for the whole vault, narrowed per scope — and this plugin never writes it directly: it goes through the blessed CLI-subprocess contract (the `$LAZYCORTEX_PLUGIN_DIRS` binary lookup). `lazycortex-wiki` is NOT a dependency of `lazycortex-specs`, so this whole step is conditional and silent on absence: no question, no abort, no partial-install warning.

**Locate the wiki CLI.** One call:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-wiki --cwd <repo-root>)
```

Exit 0 with one printed path → `$WIKI_CLI` is `<printed path>/bin/lazycortex-wiki`. Exit 1 with an `error:` line → `$WIKI_CLI` stays unresolved — the graceful miss. This is the same resolver Step 2 and Step 5b-b already use: it checks `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-wiki/` in a checkout that carries the wiki's own sources, and last the `installPath` of the highest-version `lazycortex-wiki@lazycortex` record in `installed_plugins.json` among the records made for the whole user or for this repo's main checkout (never another project's), and never enumerates plugin-cache versions.

- `$WIKI_CLI` unresolved → `lazycortex-wiki` is not installed on this machine. State `skipped-no-wiki` and move on to Step 8 — this is the normal, expected outcome for a repo without the wiki plugin.
- `$WIKI_CLI` resolved → continue below.

**Ensure the axes.** The axis vocabulary belongs to the repository, not to any one scope, so this is a single call regardless of how many products are registered. `plugin-root` always prints an absolute path, so `$WIKI_CLI` is absolute whichever stage resolved it. First confirm the file is there with `Bash(ls -d "$WIKI_CLI")`: it is present when the command lists it; when it fails with "No such file or directory", state `skipped-no-wiki` and move on to Step 8 without running any call below. When present, run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "$WIKI_CLI" ensure-axes product category --repo <repo-root>)
```

Idempotent union into `wiki.tag_axes` — a repository that already declares both axes reports `{"status": "unchanged"}` and is left untouched; an operator's other axes are never dropped, and no scope is read or written. A scope narrows the vocabulary to the axes it uses, so declaring these two here makes them available to the spec scope without touching any scope's own list.

A non-zero exit is non-fatal: surface its stderr first line in the report and continue below; do NOT abort the install.

**Seed the spec-catalog scope defaults.** A spec catalog's wiki scope curates a document from its first draft: a stage-bearing doc is curated while its `spec_stage` is `draft`, `approved` or `deferred`, so an `empty` scaffold and a rejected or cancelled document stay out (a doc with no `spec_stage` at all — a terms dictionary, a decisions registry — passes; markdown attachments mirror their owner's stage per `lazy-spec.file-roles-protocol.md` § Attachments, so they follow the owner), a doc whose own review rejected it stays out via `review_result`, a doc under review is already skipped by the `review_active` predicate the configure wizard seeds, and the request inbox (`<vault_root>/requests/**`, raw requests and their archive) plus plan/report working papers are excluded by name — the scope's own `topics_index` is skipped structurally and needs no entry. Because drafts now share the index with approved text, the seed also sets `index_badges` to `spec_stage`, so the topics index shows `[spec_stage: <stage>]` beside every entry and a reader tells a draft from an approved document without opening it. `/lazy-wiki.configure` asks no exclude question for a scope covering the catalog; this seed is the one source. The seed is idempotent and never overwrites an operator's own predicate, exclude list or index-badge list; each is seeded only when the scope has none, so a project that deliberately narrowed or loosened the default keeps its choice on every re-run. A scope seeded with the approved-only default of earlier releases is not rewritten here — core's `wiki` v3 settings migration carries it over to this default the next time the settings ladder runs — `/lazy-core.install`, `/lazy-core.doctor`, or core's `bin/lazy_settings.py migrate` subcommand; reading the settings never migrates them.

Resolve the scope covering each registered product: for every entry in `products` (skip the `_version` meta key), build the repo-relative probe path `<vault_root>/<spec_path>/design.md` — `<vault_root>` is the `spec.vault_root` setting (default `specs`). `--globs-only` makes `resolve-scope` match the path against the configured globs alone: the file need not exist on disk yet, and a `design.md` the scope's frontmatter filter currently rejects (under review, rejected, still an `empty` scaffold) still resolves to the scope that covers it:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "$WIKI_CLI" resolve-scope <vault_root>/<spec_path>/design.md --globs-only --repo <repo-root>)
```

`{"scope_id": null}` → no configured wiki scope covers this product yet; count it under `no-scope` and skip it. Two products resolving to the same scope must not double-trigger the seed — dedupe scope ids across the loop. For every distinct `<id>`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "$WIKI_CLI" ensure-scope-config <id> --filter-json '{"spec_stage": {"in": [null, "draft", "approved", "deferred"]}, "review_result": {"not_in": ["rejected"]}}' --index-badges spec_stage --exclude '<vault_root>/requests/**' '**/*-plan.md' '**/*-report.md' --repo <repo-root>)
```

A non-zero exit from either call is the same non-fatal case as above — count it under `cli-failed`, surface its stderr first line, continue.

**Keep operator requests free of term links.** A request under `<vault_root>/requests/` is the operator's own text and stays verbatim: the terms curator may take new terms from it but never edits it, which the terms scope covering the catalog records as its `link_exclude`. Seed it through the wiki's absent-key-only verb in one call, independent of the product loop above — a catalog with no registered product still has a request intake. The probe is a path inside the intake itself; the verb matches it against the terms scopes' `paths` alone, so the file need not exist:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "$WIKI_CLI" terms-scope-config --repo <repo-root> <vault_root>/requests/request.md --link-exclude '<vault_root>/requests/**')
```

It prints one word: `seeded` — the terms scope covering the intake had no `link_exclude` and now carries this glob; `kept` — that scope already has a `link_exclude`, and it is left as it stands; `no-scope` — no terms scope covers the intake. Exit 1 is the same non-fatal case as above — count it under `cli-failed`, surface its stderr first line, continue. The seed runs before any terms migration of `/lazy-core.setup`, so the migration already leaves requests alone.

Outcome: `skipped-no-wiki`, or `axes-<added: N|unchanged>, preset-<seeded: N-scopes|unchanged>, terms-link-exclude-<seeded|kept|no-scope> (no-scope products: <M>, cli-failed: <K>)` — the parenthetical is omitted when every count is `0`.

## Step 7c: Backfill `spec_doc_type` across the catalog

Every authored catalog document carries a `spec_doc_type` frontmatter key naming its document type (`lazy-spec.file-roles-protocol.md` § Document type). Documents written before typing landed carry none, and a document with no type resolves to no declaration — `lazy-spec.set-stage` refuses it, `lazy-spec.audit` FAILs on it, and the review class it belongs to cannot be found. Run the one-shot backfill:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" doc-type backfill --cwd <repo-root>)
```

It walks the spec content-root, derives each document's type from its `spec_role` (falling back to the filename stem when the document carries no role) and from the place it sits in — the content root, a product root, an asset folder (which holds only the roles its asset type holds), or a release folder — per `lazy-spec.file-roles-protocol.md` § Document type, and writes the key where it is missing. A document whose role names no type in its place is left as it is and listed under `refused` with the reason. Report the returned `touched` / `skipped` / `cleaned` counts and each `refused` entry's `path` and `reason`; a refused document needs its `spec_doc_type` written by hand or the file moved to a place its role is legal in.

Idempotent by construction: a document already carrying the key is counted `skipped` and left byte-identical, so a fresh install reports zeros and a re-run after a bulk content import picks up only what is new. No folder-note is a candidate — neither an asset's status note nor a level note of a product or of the catalog root — and neither is an untyped stranger.

`cleaned` counts the level notes a stale key was taken back off. An earlier release derived a type from the `product` / `catalog` role and wrote `spec_doc_type: <role>` onto the level note itself, which no level-note schema has ever had room for: `note-check` reports it as `unknown-key` and `lazy-spec.audit` FAILs on it. The same walk strips it wherever it is still recorded.

**The backfill does not commit.** It leaves its writes in the worktree; committing them belongs to whoever is driving this install, in that repo's own commit.

Outcome: `backfilled: <touched>/<skipped>/<cleaned>` (`backfilled: 0/0/0` on a fresh install with no catalog yet), followed by `refused: <N>` when the `refused` list is not empty.

## Step 7d: Backfill `spec_asset_type` and rename the renamed document types

Every asset's status folder-note carries a `spec_asset_type` frontmatter key naming what the asset is (`lazy-spec.coordination-playbook.md`, the input-facts chapter). Assets created before the key existed carry none, and the coordinator cannot load a type playbook without it. Two shipped document types were also renamed — `dev-plan` to `code-plan` and `dev-report` to `code-report` — and a document still carrying an old type name resolves to no declaration. Run all three passes:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" asset-type backfill --cwd <repo-root>)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" doc-type rename dev-plan code-plan --cwd <repo-root>)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" doc-type rename dev-report code-report --cwd <repo-root>)
```

The backfill walks the spec content-root, derives each status folder-note's type from the name of the folder holding the asset, writes `unknown` where no declaration claims that folder, and reports `touched` / `skipped`. Each rename moves the declaration key, rewrites every document carrying the old type, renames a document whose basename matched the old type, moves the shipped template, and renames every same-named review class — reporting `declaration` / `docs` / `files` / `template` / `classes`.

All three are idempotent: a second run finds nothing under the old names and reports zeros, so re-running this step on an already-migrated repo is a no-op.

**None of the three commits.** They leave their writes in the worktree; committing them belongs to whoever is driving this install, in that repo's own commit.

Outcome: `migrated: <touched> typed, <docs> retyped, <files> renamed`.

## Step 7e: Migrate the readiness flag

Readiness for a downstream consumer is `spec_released` alone (`lazy-spec.gate-rules.md` § 4). Status notes written before that carry a retired `spec_draft` key, and a release note's old `spec_released` meant "built and tested, not yet published", which is now `spec_built`. `note-check` reports a leftover `spec_draft` as an unknown key. Run the migration:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" migrate-readiness --cwd <repo-root>)
```

It walks the spec content-root and rewrites every status note that still carries `spec_draft`. On an asset note it only drops the key and never changes `spec_released`: an asset out of draft but not released is one re-approved after its release, and it stays not ready. On a release note `spec_built` takes the old `spec_released` (its moment moves to `spec_built_at`), `spec_released` becomes whether the release was published, and `spec_draft` is dropped. It prints `assets` / `releases` / `unchanged` counts and an `unclassified` list.

A note it cannot classify — a non-boolean `spec_draft`, a non-boolean flag on a release, a release carrying both `spec_built` and `spec_draft`, a release published without a build — is left untouched and listed with its reason, and the verb exits 1. Print every `unclassified` entry to the operator verbatim; never edit those notes by hand in this step.

Idempotent: a note without `spec_draft` is counted `unchanged` and left byte-identical, so a re-run reports zero rewrites.

**The migration does not commit.** It leaves its writes in the worktree; committing them belongs to whoever is driving this install, in that repo's own commit.

Outcome: `readiness-migrated: <assets> assets, <releases> releases` (append `, unclassified: <N>` when the list is non-empty).

## Step 8: Register the plugin-CLI Bash allow-pattern

The plugin ships `bin/lazycortex-specs` which other skills invoke via `Bash(lazycortex-specs ...)` — `lazy-spec.create-asset` resolves a product record, `spec.asset-coordinator` flips gates and dispatches jobs through it, etc. Expert subprocesses spawned by the `lazy-core.runtime` daemon run under Claude Code's `dontAsk` permission mode — that mode silently denies any Bash command not on the auto-allow list. Without this entry, every cross-skill CLI invocation from `spec.asset-coordinator` or any other dispatched expert falls back to `Permission to use Bash has been denied because Claude Code is running in don't ask mode`, and the agent drifts off-protocol mid-step. (The apply routine is a `command:`-shape Python primitive, not an LLM dispatch — it does not pass through `dontAsk` mode but still benefits from the allow-pattern when an operator session runs the `apply-request` verb (the `lazy-spec.request-apply` routine's worker) by hand.)

Per `lazy-core.hygiene` § Settings split, per-tool permissions live in `settings.local.json` (gitignored), never tracked `settings.json`. Target file resolves from Step 1's scope:

- project install → `<repo-root>/.claude/settings.local.json`
- user install → `~/.claude/settings.local.json`

Probe first — the probe reads the file and writes nothing, so a repo that already carries the pattern never sees a settings write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <settings-local> 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)' --check)
```

`present` → outcome **cli-allow-already-present**; do not issue the writing call. `absent` → apply via the same verb without the flag:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <settings-local> 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)')
```

Outcome: **cli-allow-added**.

## Step 9: Verify

- Confirm the consumer dir from Step 3 now exists.
- Confirm `<consumer-root>/rules/lazy-spec.decisions.md` exists and is byte-identical to `${CLAUDE_PLUGIN_ROOT}/rules/lazy-spec.decisions.md` (Step 3b).
- Confirm `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold lookup <vault_root>/<spec_path>/releases/plan.md --cwd <repo-root>)` prints a template path (Step 3d); any `<spec_path>` will do, the file need not exist.
- Confirm the `lazy-spec.gate-tick` routine is present — `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get routines --key lazy-spec.gate-tick <settings-flag>)` prints its entry, not `null` — pure script, no `protocols` entry.
- Confirm the `lazy-spec.asset-coordinator-watch` routine is present (the same `settings-get routines` call with `--key lazy-spec.asset-coordinator-watch`) and that its `protocols` list carries `lazycortex-specs:lazy-spec.coordination-playbook`.
- Confirm the `lazy-spec.runtime-gc` routine is present (the same `settings-get routines` call with `--key lazy-spec.runtime-gc`) with `type: schedule` and `command: ["lazycortex-specs", "runtime-gc"]`.
- Confirm the `lazy-spec.asset-coordinator-deletes` routine is present (the same `settings-get routines` call with `--key lazy-spec.asset-coordinator-deletes`) with `watch: deleted_files`, no `filter` block, and the same `protocols` (the coordination playbook).
- Confirm the `lazy-spec.release-plan-watch` routine is present (the same `settings-get routines` call with `--key lazy-spec.release-plan-watch`) with `watch: changed_files`, no `filter` block, and the same `protocols`.
- If Step 4 set a language: confirm `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec <settings-flag>` reports the chosen `language`.
- Project scope only: confirm `<content-root>/vision.md` exists (Step 6.9), or a pre-vision `design.md` without one.
- Unless Step 6 was `skipped-user-scope`: confirm the blocks are present, each read with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get <section> --key <key> <settings-flag>)` (`experts --key spec.asset-coordinator`, in `review --key classes` at least one entry covering `requests/*.md` and `requests/*/*.md` with `terminal.routing` naming `spec.catalog-coordinator` at `position: top`; and `routines --key lazy-spec.request-open` / `routines --key lazy-spec.request-apply` with `paths` of `<vault_root>/requests/*.md` and `<vault_root>/requests/*/*.md`; and, unless 6a-in reported `incoming-refused`, `routines --key lazy-spec.request-incoming` with the `inbox_dir` the `request-incoming` verb prints, whose answer also shows `exists: true` and `ignored` not `false`). Note: no `experts.lazy-spec.request-apply` entry — the apply routine is `command:`-shape, not expert-based.
- Confirm every 6d/6e `review.classes` entry carries `lazycortex-specs:lazy-spec.expert-signals-protocol` in its `protocols` list, with `lazycortex-core:lazy-core.markdown-expert-signals` right after it (Step 6f).
- **Wiki companion check (report-only).** The spec experts (architect above all) work best with the research surfaces `lazycortex-wiki` provides — the structure map, the domain tree, the terms dictionary, wiki query. Check the pairing and append one INFO line to the report; never ask a question, never install anything:
  - `lazycortex-wiki@lazycortex` absent from `installed_plugins.json` → `info: lazycortex-wiki is not installed — spec experts fall back to reading code directly; install and configure it (structure map, domain tree, terms dictionary, wiki scopes) for cheaper, better-grounded expert research.`
  - Installed, but `wiki.scopes` is empty AND `structure.depth_profiles` is empty AND `wiki.domains` is absent → `info: lazycortex-wiki is installed but nothing is configured — run /lazy-wiki.configure to give the spec experts a structure map, domain tree, or wiki scope to research against.`
  - Otherwise → no line.
- When Step 7b resolved `$WIKI_CLI`: confirm, for every scope it reported `ensured` against, that `wiki.scopes[<id>].tag_axes` now includes both `product` and `category`. When Step 7b was `skipped-no-wiki`, there is nothing to confirm.
- When Step 7b's terms seed printed `seeded` or `kept`: confirm the `terms.scopes[<id>]` covering `<vault_root>/requests/` carries a `link_exclude` list.
- Report a summary line per task in the canonical Step list, plus:
  - Scope detected
  - Plugin version/commit from `installed_plugins.json` (`<version>` / `<gitCommitSha>`)
  - Consumer dir state from Step 3
  - Step 3b outcome (`rules-mirrored:<N>`)
  - Step 3d outcome (one `<group>/<file>: <state>` per template, then the registry `status`)
  - Step 4 outcome (`language-on-record:<code>`, `language-default-en`, `language-set:<code>`, or `aborted:vault-root-not-subdir`)
  - Step 5 outcome (`registered`, `refreshed`, or `unchanged`)
  - Step 5b outcome (`<registrar-outcome>+protocol-seeded`), plus 5b-b's `remote-sync-ok` or `remote-sync-not-pull-push:<value>` and 5b-c's `deletes:<registrar-outcome>+protocol-seeded`
  - Step 5c outcome (`registered`, `refreshed`, or `unchanged`)
  - Step 5d outcome (`registered`, `refreshed`, or `unchanged`)
  - Step 6 outcome (`wiring-applied:<N>` or `skipped-user-scope`), with the incoming folder's `dir`, or `incoming-refused:<reason>`
  - Step 6.5 outcome (`seeded` or `unchanged`), with the verb's `entries` lines folded in; surface `sot-missing` / `no-entries` or another refusal if returned
  - Step 6.7 outcome (`registered`, `refreshed`, `unchanged`, or `skipped-no-upstream-configured`)
  - Step 6.9 outcome (`seeded`, `already-present`, or `skipped-user-scope`)
  - Step 7 outcome (`already-registered` or `no-products`)
  - Step 7b outcome (`skipped-no-wiki`, or `axes-<added: N|unchanged>, preset-<seeded: N-scopes|unchanged>, terms-link-exclude-<seeded|kept|no-scope> (no-scope products: <M>, cli-failed: <K>)` — the parenthetical is omitted when every count is `0`)
  - Step 7c outcome (`backfilled: <touched>/<skipped>`)
  - Step 7d outcome (`migrated: <touched> typed, <docs> retyped, <files> renamed`)
  - Step 7e outcome (`readiness-migrated: <assets> assets, <releases> releases`, plus `unclassified: <N>` when any)

## Failure modes

- **`/lazy-spec.install` stops with `aborted:vault-root-not-subdir`** — `spec.vault_root` in `.claude/lazy.settings.json` is `.` (the repository root), an absolute path, or climbs out through `..` → move the spec catalog into a sub-directory of the repository (the default is `specs`), set `spec.vault_root` to that directory, and re-run.
- **`/lazy-spec.install` aborts: plugin not installed** — `lazycortex-specs@lazycortex` has no entry in `~/.claude/plugins/installed_plugins.json` → add `"lazycortex-specs@lazycortex": true` to `enabledPlugins` in your `settings.json` and restart Claude Code, then re-run.
- **`/lazy-spec.install` reports `routine <name> already registered`** — the step registered without its `--managed` list → re-run it through `reconcile-routine` per § Routine registrations are reconciled, never skipped; an already-registered routine is refreshed, never skipped.
- **`/lazy-spec.install` reports `unknown subcommand: ensure-dirs` or `unknown subcommand: move-file`** — the installed lazycortex-core is older than this plugin and lacks the verb → update it with `/plugin update lazycortex-core@lazycortex`, then re-run.
- **`/lazy-spec.install` reports `settings-unparseable` in Step 6** — `.claude/lazy.settings.json` is not valid JSON → fix the file by hand, then re-run.
- **`/lazy-spec.install` reports `RoutineConfigError` on `lazy-spec.asset-coordinator-watch`** — the recorded entry is still the `md-scan` shape an install predating the move to the git-watch shape wrote, and reconcile cannot merge a type change → answer the shape-conflict question with `merge-shipped`, or run `/lazy-routine.unregister lazy-spec.asset-coordinator-watch` and re-run install.

## Notes

- **Idempotent**: running this skill multiple times is safe. Every write follows the File-sync policy — absent → write, cleanly mergeable → merge silently, genuine conflict → the only case that asks. The consumer dir is never recreated and orphaned entries are kept, never deleted.
- **Re-run after `/plugin update`**: this skill creates the one consumer dir and mirrors the plugin's own `rules/` (Step 3b re-syncs on every run). After a plugin update, the plugin's reference docs and templates refresh in cache automatically — no resync needed for those. Steps 5, 5b, and 6 surface any new wiring requirements on the next run.
- **Scope independence**: running at project scope does not affect other projects or the global config.
- **Per-product overrides** are NOT created by this skill — they live under `.claude/templates/spec.<context>/<compound-key>/` (one folder per asset type or the product level that the operator wants to customize).
- **User-scope skip**: Step 6 (request runtime wiring) is a project-scope-only step. Request files live in `<vault-root>/requests/` per-vault; wiring at user scope would point the daemon at the wrong path. The skill detects user scope at Step 1 and silently skips Step 6 (`skipped-user-scope`).
