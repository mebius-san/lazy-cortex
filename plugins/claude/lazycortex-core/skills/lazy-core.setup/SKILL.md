---
name: lazy-core.setup
description: "Run after `/plugin update`, on a fresh clone, after enabling a new plugin, or whenever the operator asks to set lazycortex up in this project — the meta-installer that runs every enabled plugin's `<namespace>.install` skill in one ordered pass, so install skills are never invoked one by one."
allowed-tools: Read, Write, AskUserQuestion, Skill, Bash(mkdir -p *), Bash(rm *.runtime/lazy-setup-guard.json*), Bash(git rev-parse *), Bash(git status *), Bash(git add -N *), Bash(git commit *), Bash(git restore *), Bash(rm *.state/lazy-core.setup.*), Bash(date *), Bash(PYTHONPATH=* python3 *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
---
# Run lazycortex meta-installer

Single command that brings the current project up-to-date with every enabled plugin's install + post-install configurator chain. Discovery is convention-based: any `<namespace>.install` skill in an enabled plugin runs automatically, and any skill that opts in via `lazy_setup_phase:` frontmatter participates without an edit to this skill.

## When to invoke

- After `/plugin update` to re-sync rule templates and pick up new configurators.
- On a fresh project clone, to bootstrap end-to-end.
- After enabling a new plugin.

## Arguments

- `--dry-run` — build the plan and render the preview, then stop without confirming or executing.

## Execution discipline (MANDATORY — read before any action)

This skill has 8 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 0 — Snapshot and migrate settings`
   - `Step 1 — Discover`
   - `Step 2 — Plan`
   - `Step 3 — Preview`
   - `Step 4 — Proceed`
   - `Step 5 — Execute`
   - `Step 6 — Stamp`
   - `Step 7 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a report line for it". No-ops count only if they produced an explicit outcome line (e.g. `up-to-date`, `migrated`, `discovered`, `planned`, `previewed`, `proceed`, `ran`, `failed`, `dry-run`, `nothing-to-do`).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 0: Snapshot and migrate settings

First record which files are already uncommitted, before this run writes anything. The closing migration stage reads the snapshot to tell the install chain's own writes, which it commits before its steps run, from the operator's uncommitted work, which it never commits. With `--dry-run` nothing is written and nothing is migrated, so no snapshot is taken: skip to the settings migration below. Otherwise run exactly:

```
Bash(PYTHONPATH=${CLAUDE_PLUGIN_ROOT}/bin "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazy_setup.py" snapshot .)
```

It prints `{"snapshot": <file>, "dirty": [<paths>]}`; keep `snapshot` for Step 5. A non-zero exit is `failed: snapshot: <stderr>` — stop the run, surface it in Step 7, and skip Steps 1–6 with outcome `aborted-by-snapshot-failure`.

Then bring `.claude/lazy.settings.json` up to the current per-section schema version before any installer reads or writes it. The migration ladder lives in `${CLAUDE_PLUGIN_ROOT}/bin/lazy_settings_migrations/` and is exposed via the `lazy_settings.py` CLI.

Run exactly:

```
Bash(PYTHONPATH=${CLAUDE_PLUGIN_ROOT}/bin "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazy_settings.py" migrate .claude/lazy.settings.json)
```

The script prints one summary line, optionally followed by per-section upgrade lines. Examples:

- `migrated: 0 sections (6 up-to-date)` — no migrations needed (also the result when the settings file is absent — every section starts at its current version).
- `migrated: 2 sections (4 up-to-date)` followed by `  review: v1 -> v2` etc. — ladder applied.
- `  unmigrated: <section> in <settings path> — …` — a section with no `_version` whose data does not tell its version: either the tracked file's `review` section, or a local-overlay section to which the tracked file gives no version (it holds no such section with content, or its own `review` section is of unknown version); the ladder left it as stored and names it again on every run until it is stamped. The line names the fix: stamp `_version` in that section of the named file and run the migration again.

Capture the summary line, any per-section lines and every `unmigrated:` line for the Step 7 report.

Then name the keys the tracked file records but nothing obeys. A few keys count only from the local overlay `.claude/lazy.settings.local.json`, because a job can write the tracked file; no step of this run copies one there. Run exactly:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-ignored --cwd .)
```

It prints `{"ignored": [<dotted key>, ...], "file": <path>}`; `commands` is present only when the tracked file records `daemon.git.post_push_hook`, and maps that key to the recorded command:

- Exit 0 → keep one line per key for Step 7: `ignored: <key> in .claude/lazy.settings.json enables nothing; to enable it, set it yourself in .claude/lazy.settings.local.json of the checkout that needs it (for jobs and the daemon, the one the daemon runs from)`. The closing migration stage may remove the key from the tracked file; the line is reported all the same. For a key `commands` holds, append ` — command: <the command, whole and verbatim>` to its line, so the operator can carry it over. Never print or read any other value, and never write the overlay for the operator.
- Exit 1 with that JSON on stdout → no such key, no line.
- Anything else → `failed: ignored-keys: <stderr>`; stop the run and skip Steps 1–6 with outcome `aborted-by-migration-failure`.

Outcome:

- `up-to-date` if zero sections were migrated.
- `migrated: N sections (M up-to-date)` if any section was upgraded.
- Either outcome carries every `unmigrated:` line verbatim and every `ignored:` line beneath it; Step 7 prints them under the Step 0 line.
- When `lazy-core.install` names a directory or link closed to jobs, Step 7 repeats each such line verbatim, its path, target and command included: jobs that work there fail until the operator runs the command.
- `failed: <stderr>` if the CLI exits non-zero — stop the run, surface the failure in Step 7, and skip Steps 1–6 with outcome `aborted-by-migration-failure`.

## Step 1: Discover

Scan plugin sources for two opt-in mechanisms — both convention-based, no central registry:

1. **Plugin installers** — any skill whose directory name matches `*.install` inside an enabled plugin. Resolve the enabled set per `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.setup-phases-contract.md` § "Resolving a repo's enabled plugin set": the union of the `enabledPlugins` maps in `./.claude/settings.json` and `./.claude/settings.local.json`, every key whose value is `true`, with the `@<marketplace>` suffix stripped off each key. That union is the only authority for enablement. `~/.claude/plugins/installed_plugins.json` is a machine-wide registry spanning every project on this host, so it MUST NOT be read as an enablement signal — consult it solely to resolve an enabled plugin's `installPath` (any entry for that plugin will do; the cache path is per-plugin-version, not per-project).
2. **Cross-cutting / configurator skills** — any skill whose `SKILL.md` frontmatter declares `lazy_setup_phase:` with a value in `{pre-install, per-plugin, post-install}`.

Both mechanisms are resolved by one primitive — run exactly:

```
Bash(PYTHONPATH=${CLAUDE_PLUGIN_ROOT}/bin "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazy_setup.py" discover .)
```

It prints one JSON object. `skills` is the chain already in execution order (Step 2's order), each entry carrying `dispatch` (`<plugin>:<namespace>.<name>`), `phase`, `path` (absolute `SKILL.md`), `plugin`, and `live_session` (ignored here — the interactive chain runs such skills normally). `plugins` maps every enabled plugin to the source root the chain reads it from, resolved like the `plugin-root` verb: a `$LAZYCORTEX_PLUGIN_DIRS` entry, then the dev-vault sibling, then the install recorded for this repo or the user. By default the chain runs from the installed plugins; a repo's own `plugins/claude/<plugin>/` sources are read only when an export names them or the setup itself runs from them (the sibling stage), never merely because the repo carries them. `skipped` lists enabled plugins no stage resolves — report each as `skipped: plugin not installed for this repo or the user`, never a hard failure. Skills inside plugins outside the enabled union never appear — a cache hit for a plugin this repo does not enable belongs to some other project on this host.

The primitive is the whole step: no listing of the plugin cache or of `plugins/claude/*/skills/` by this skill, whatever tool the session offers. A non-zero exit is `failed: <stderr>` — stop the run and surface it in Step 7.

Outcome: `discovered: N skills (M install + K configurator)`.

## Step 2: Plan

Group discovered skills by phase. Execution order is fixed:

1. **`pre-install`** — runs before any plugin templates land. Reserved for future use.
2. **`per-plugin`** — every `<namespace>.install` discovered above. Sort with `lazy-core.install` first (it seeds `lazy.settings.json` consumed by later steps), then alphabetical for the rest.
3. **`post-install`** — cross-cutters that depend on plugin templates already being in place. Sort alphabetical, except the skill whose frontmatter declares `lazy_setup_last: true`: it closes the phase, after every other post-install skill.

If the plan is empty (no enabled plugins ship `*.install` and no skill opts in), set outcome `nothing-to-do` and go to Step 6.

Outcome: `planned: N total (P pre + Q per-plugin + R post)`.

## Step 3: Preview

Render the plan as a bullet list grouped by phase, in the order it will run:

```
pre-install:
  (none)
per-plugin:
  • lazycortex-core:lazy-core.install
  • lazycortex-obsidian:lazy-obsidian.install
post-install:
  • lazycortex-core:lazy-guard.allow-mcp
  • lazycortex-core:lazy-core.agent-models
```

Each line is the exact `<full-dispatch-string>` that will be passed to `Skill`. Outcome: `previewed`.

If invoked with `--dry-run`, set the outcomes of Steps 4, 5 and 6 to `dry-run` and skip directly to Step 7.

## Step 4: Proceed

No confirmation prompt — running the install chain is the whole point of invoking `/lazy-core.setup`, and `--dry-run` (handled in Step 3) is the only preview-without-execute path. Each child owns its own interactivity, so the meta-installer never adds a redundant top-level gate.

Proceed straight to Step 5. Outcome: `proceed` (or `dry-run` when Step 3 already short-circuited).

## Step 5: Execute

For each skill in the plan, in plan order:

1. Invoke via `Skill(skill: "<full-dispatch-string>")`; `lazycortex-core:lazy-core.migrate` alone gets `args: "--snapshot <snapshot>"`, the file Step 0 printed. The child owns its own interactivity (its own `AskUserQuestion` prompts, sub-confirmations) and its own `./.logs/claude/<child>/...` log.
2. Capture the child's outcome:
   - `ok` — the child reached its own Report step and reported success or no-op.
   - `failed: <reason>` — the child errored, was aborted, or surfaced an error in its report. Capture the reason verbatim.
   - `skipped` — the child's own confirmation was declined.
3. **On failure: log the entry and CONTINUE.** Never abort the loop — collect every result so the user gets a single coherent summary.

Per-skill outcomes accumulate in three lists for Step 7: `ok`, `failed`, `skipped`. Outcome: `ran: <ok>/<total> ok, <failed> failed, <skipped> skipped`.

## Step 6: Stamp

Record in the project which plugin versions setup succeeded on. `setup-check` compares that record with the installed versions, so a rollout runs setup again only where it is needed.

- Step 5 ended with at least one `failed` child, or a step before it stopped the run: write no stamp. The earlier stamps stay as they are, and the next `setup-check` still answers that setup is needed. Outcome `not-stamped: <Y> failed`.
- Every child ended `ok` or `skipped`: write the stamps. A declined child is the operator's decision, not a failure.

1. Run the dirty check on the stamp files:

   ```
   Bash(git status --porcelain=v1 --untracked-files=all -- ":(glob).state/lazy-core.setup.*.json")
   ```

   Any output is `failed: dirty: <paths>`, and nothing is written.
2. Run exactly:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" setup-stamp --repo . --ran "${CLAUDE_PLUGIN_ROOT}" --ran "<base directory>" …)
   ```

   Give one `--ran` per child of Step 5, with the base directory the session printed when it loaded that child's skill. That directory names the version whose steps really ran: a session opened before `/plugin update` still runs the old skills, so the installed version is no evidence. Never take the directory from Step 1's `path` or from the plugin registry. A child whose base directory was not printed gets no `--ran`, and its plugin stays unstamped.

   It prints `{"status": "ok", "stamped": [<paths>]}`, the stamp files it wrote. A stamp that already holds the version that ran is left untouched. An empty `stamped` is the outcome `already-current`. A non-zero exit prints `{"status": "error", "reason": ...}`, and the outcome is `failed: <reason>`. Rerun the item 1 command then, and take back every stamp it lists as item 3 does after a refused commit.
3. Rerun the item 1 command. A `??` line means the stamp file is new; register all new ones in one call, `Bash(git add -N -- "<path>" "<path>" …)`. Then commit every path in `stamped` by name:

   ```
   Bash(git commit -m "chore(setup): stamp setup versions" -m "Lazy-Watch: skip" -- "<path>" "<path>" …)
   ```

   A refused commit is `failed: commit-refused: <message>`, quoted verbatim, and the stamps are taken back. Run `Bash(git restore --staged -- "<path>" …)` and then `Bash(rm "<path>" …)` over the new ones, and `Bash(git restore --worktree -- "<path>" …)` over the others. A kind with no paths makes no call.

Outcome: `stamped: N plugins`, `already-current`, `not-stamped: <Y> failed`, `dry-run`, or `failed: <reason>`.

## Step 7: Report

When Step 0 took a snapshot, remove it first, whatever the earlier steps ended in, so no snapshot file outlives the run:

```
Bash(rm "<snapshot>")
```

A failed removal is reported as `snapshot not removed: <stderr>` under the Step 0 line; it never fails the run.

Then read the providers of this checkout:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-usage --cwd "<repo-root>")
```

It prints a JSON list, one row per provider, and exits 1 when a row carries an `error`. Under the step lines render `provider <provider>: no weekly limit, its spend never stops it — /lazy-core.providers account` for each row with `unlimited` true, and `provider <provider>: <error> — /lazy-core.providers` for each row with an `error`; no such row renders nothing. Output that is not a JSON list renders `providers not checked: <stderr>`. These lines change nothing, ask nothing and never fail the run.

Render three sections plus a per-step status line. The Report MUST contain one line per Step 0–6 task and one line per child:

```
Step 0 — up-to-date | migrated: N sections (M up-to-date) | failed: <stderr> | failed: snapshot: <stderr> | failed: ignored-keys: <stderr>
Step 1 — discovered: N skills (M install + K configurator)
Step 2 — planned: N total (P pre + Q per-plugin + R post)
Step 3 — previewed
Step 4 — proceed | dry-run
Step 5 — ran: X/N ok, Y failed, Z skipped | dry-run | aborted-by-migration-failure | aborted-by-snapshot-failure
Step 6 — stamped: N plugins | already-current | not-stamped: <Y> failed | dry-run | failed: <reason> | aborted-by-migration-failure | aborted-by-snapshot-failure

✓ ran successfully:
  • <full-dispatch-string>
  …
✗ failed:
  • <full-dispatch-string> — <reason>
  …
• skipped (declined inside child):
  • <full-dispatch-string>
  …
```

If failures exist, append: `Re-run /lazy-core.setup after fixing — idempotent.` Never offer interactive retry mid-run.

## Failure modes

- **`/lazy-core.setup` stops at Step 0: migration ladder errored** — `lazy_settings.py migrate` exited non-zero → read the captured stderr in the Step 7 report, fix the underlying ladder bug (typically a malformed `MIGRATIONS = {...}` callable in `lazy_settings_migrations/<section>.py`), then re-run `/lazy-core.setup`. Steps 1–6 do not run until the settings file is current.
- **`/lazy-core.setup` stops at Step 0 with `failed: ignored-keys: <stderr>`** — `.claude/lazy.settings.json` could not be read as one JSON object → repair what the line names and re-run `/lazy-core.setup`.
- **`/lazy-core.setup` ran a child you didn't want** — there is no top-level confirmation; the chain runs every discovered installer. Use `--dry-run` first to preview the plan, or disable the unwanted plugin before re-running. Individual children are idempotent and safe to re-run.
- **One or more child skills failed during Step 5** — the report shows which children returned `failed: <reason>` → fix the root cause reported per child, then re-run `/lazy-core.setup` (idempotent).
- **Step 6 reports `failed: dirty: <paths>` or `failed: commit-refused: <message>`** — a stamp file was already changed, or git refused the commit → clear what the message names and re-run `/lazy-core.setup`; until then the project still counts as needing setup.

## Notes

- **Idempotent.** Children are individually idempotent; re-running after fixing a failure brings everything to current.
- **No fingerprint or SessionStart hook.** Manual invocation only.
- **No `--scope` flag.** Each child self-detects scope.
- **Adding a new install skill** to any enabled plugin is automatic — no edit to this skill needed. Adding a new configurator opts in via `lazy_setup_phase:` frontmatter.
- **Anti-pattern**: skills already chained from inside another install flow MUST NOT carry `lazy_setup_phase:`. See `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.setup-phases-contract.md` for the contract.
