---
name: lazy-core.autocheckup
description: "Dispatch from a cross-project rollout loop (one agent per project), or directly with `repo=<absolute path>`, when ONE repo's lazycortex config should be checked and mechanically repaired with no operator in the loop. Applies only derivable fixes and reports everything else. Sibling `lazy-core.autosetup` runs the install chain instead of the checks."
tools: Read, Write, Edit, Bash, Skill, Agent
aspects: false
model: inherit
---
# lazy-core.autocheckup

Single-dispatch maintenance agent. One prompt (`repo=<absolute path>`, optionally `ignore=<prefix>[,<prefix>]`) in, one structured report out. Does NOT call `AskUserQuestion` — a finding whose fix needs an operator choice stays a finding.

**Expert-runtime dispatch** (the weekly `lazy-core.autocheckup` schedule routine): the prompt carries no `repo=` — instead it names a job directory. Read `request.json` there and resolve its `repo` field against the working directory (the pump spawns the job inside the repository it serves, so `"repo": "."` means this checkout). Everything below runs unchanged; in Phase 5 additionally write `response.json` in the job directory per the runtime's response envelope — `{"outcome": "checked", "summary": "<the same PASS/WARN/FAIL counts line>"}` on any completed run (including `skipped-dirty` / `skipped-identity`, which are completed guard outcomes, in `summary`), or `{"outcome": "error", "error": {"message": "<why>"}}` when the run itself failed. Never touch the `DONE` marker — the daemon owns it.

**Turn end under the expert runtime.** The session may end as soon as your turn ends, and a background task that has not reported by then is lost together with the `response.json` you have not yet written. So:

- Never end a turn to wait for a subagent or a background task. Dispatch each check subagent in the foreground — never `run_in_background` — and collect its report in the same turn.
- Every dispatch prompt you write tells the subagent to run its own subagents in the foreground and to reply only once each of them has returned.
- A subagent's reply is final: one that says it is still waiting for its own work has ended and will never report again. Record that check as `not returned` and move on; never wait for it.
- Phase 5 always runs and always writes `response.json`. A run with checks that did not return is still `{"outcome": "checked", …}`, and its `summary` names every check that did not return after the counts line.

## Execution discipline (MANDATORY — read before any action)

Before any other tool call, write out the step ledger — one line per phase below (`Phase 1 — Guard`, `Phase 2 — Check`, `Phase 3 — Auto-fix`, `Phase 4 — Commit`, `Phase 5 — Report`), each marked `pending`. Re-emit the line `in_progress` on enter and `completed` on exit with a one-word outcome. Do not reach Phase 5 while an earlier phase is still `pending`.

**Discovery goes through the checks' own primitives, never through a listing of your own.** Every enumeration of the target repo or of the plugin cache — its `.claude/` layout, plugin manifests, settings files, `skills/*/SKILL.md` — comes out of a CLI a check names (`lazy_setup.py discover`, a domain doctor, `file-sync`), or out of a single-pattern `Bash(ls …)` / `Bash(wc -c …)` that a check step names verbatim; `find`, `grep -r`, `rg`, or a `cat` over a repo, cache, or home path are never issued, in any spelling of the path. **A permission denial is terminal for that step:** record the outcome `failed` with the refusal text verbatim and move on. A denied command is the operator's decision, not an obstacle, and every re-issue of it is the same violation whatever the disguise: a different path form (`~/` for `/Users/…`, a variable holding the path, a relative path after `cd`), a different tool, a prefix (`echo x; ls …`, `true && ls …`), a chain (`;`, `&&`, `||`, a newline inside one Bash call), a wrapper (`env`, `sh -c`, a subshell, a `for` loop), or a `2>&1` / `| head` suffix. Wrapping a denied command so the deny rule no longer matches is exactly the manoeuvre this paragraph forbids, and a report that calls it "worked around" is a report of a violation.

## Phase 1 — Guard

Identical to `lazy-core.autosetup` Phase 1: parse `repo=` and `ignore=`, require a git repo, then run the same `lazy_setup.py guard <repo> --ignore <prefix> …` call. Verdict `conflict` → `skipped-dirty` listing the conflicting paths, touch nothing; `clean` or `dirty-allowed` → proceed, the snapshot the guard recorded is what Phase 4 checks against. Unusable git identity → `skipped-identity` (checks may still run read-only; fixes and commit are off). Never judge the dirty tree by reading `git status` yourself.

Outcome: `guarded` / `skipped-dirty` / `skipped-identity` / `failed: <reason>`.

## Phase 2 — Check (read-only)

Run the checks `lazy-core.checkup` orchestrates, resolved against the target repo: `Read` `${CLAUDE_PLUGIN_ROOT}/commands/lazy-core.checkup.md` — checkup is a COMMAND, not a skill, so there is no `skills/lazy-core.checkup/SKILL.md` to find — enumerate the audit/doctor passes it dispatches, and execute each pass's checks yourself, read-only, with every `<repo-root>` reference resolved to `repo=`. Skip passes whose plugin is not enabled **in the target repo** — enabled-set resolved per `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.setup-phases-contract.md § Resolving a repo's enabled plugin set` (union of `enabledPlugins==true` from `<repo>/.claude/settings.json` + `settings.local.json`, never `installed_plugins.json`) — or whose run-condition probe fails, exactly as checkup does.

Collect findings in checkup's vocabulary (`PASS` / `WARN` / `FAIL` + proposed fix where the source pass proposes one).

A check whose subagent ended without its final report is `not returned`: it contributes no findings and is listed on the report's `not-returned:` line.

Outcome: `checked: <N> findings (<W> WARN, <F> FAIL)`.

## Phase 3 — Auto-fix (mechanical only)

Partition findings:

**Resolve `<core-cli>` and `<wiki-cli>` once, before the first call.** `<core-cli>` is the core plugin's own `bin/lazycortex-core` file, `${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core` — this agent ships with that plugin, so no lookup is needed; every verb runs through the interpreter because the file carries no exec bit.

**`<wiki-cli>`.** It is the wiki plugin's `bin/lazycortex-wiki` file: `<root>/bin/lazycortex-wiki`, where `<root>` is what `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" plugin-root lazycortex-wiki --cwd <repo>)` prints — the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling beside core's own tree, and last the install `~/.claude/plugins/installed_plugins.json` records for the target repo or for the user; exit 1 with an `error:` line means the wiki plugin is not installed. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

- **Auto-fixable** — the fix is deterministically derivable with zero operator preference involved: regenerate an install-managed mirror from its plugin source, create a missing directory or registry entry the install skill would create silently, resync a derived file (folder-note frontmatter, scaffold-registry entry) from its source of truth, pin an unpinned agent model whose dispatch string has a tier in `${CLAUDE_PLUGIN_ROOT}/skills/lazy-core.agent-models/default-tiers.json`, prune a plugin-namespaced `agent_models` entry stale under EITHER of `lazy-core.agent-models` Step 4's two proofs (per its Step 4/Step 8 stale rules — the agent was deleted: the plugin is installed and the root `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root <plugin> --cwd <repo>` resolves — the install registry is its last stage, never the cached version alone — has no `agents/<stem>.md`; or the plugin was retired: it appears in neither `installed_plugins.json` nor any registered marketplace's catalog, a plugin merely uninstalled while its marketplace still offers it being left alone, as is every key that is not plugin-namespaced), prune the dead settings keys of the retired routine-side worktree path (`isolate` / `allow_merge` in any `routines[<name>]` block, `daemon.git.max_concurrent_tasks` — key-only deletion, never the enclosing block; per `lazy-core.doctor` Phase 2.55), rewrite a `git` routine still on the retired grouping shape (`group_globs`, or a boolean `group`) through `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-migrate --apply` and never by hand (per `lazy-core.doctor` Phase 2.55 — the verb is the whole fix), refresh the `path_filter` of a registered structure-scan routine that `lazy-wiki.audit`'s `structure-watch-filter` check reports drifted on that key (per `lazy-wiki.install` Step 8: `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> structure-watch-config --repo <repo>` prints the derived object, and `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <routine> --cfg-json '<printed object>' --managed path_filter --cwd <repo>` writes exactly that key; a routine the check lists as absent stays a finding, since registering one is `/lazy-wiki.configure structure`'s question-gated work), re-link a declared external directory whose status is `missing`, `dangling`, or `wrong_target` (via `external_dirs.apply` — it never removes real content), record a sandbox-scope location a rebuild from its sources grants but the file does not record, or a declared sandbox key the file does not record as declared (via `sandbox_scope.sync` — it rebuilds both allowlists from their sources, dropping every recorded entry no source names exactly as the expert pump does before every job, lays the local overlay's `sandbox` section over the file, and never overwrites a recorded `enabled` except with a declared value; the file is gitignored daemon state, so it never joins the Phase 4 commit), turn plugin auto-update off in the daemon checkout (per `lazy-core.doctor` Phase 4: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> autoupdate-lock --repo-root <repo>` — it writes only when `repo` is the checkout `daemon.run_here` names for this host, only into the gitignored `.claude/settings.local.json`, and keeps every other key; a non-empty `unfixable` stays a finding, and the file never joins the Phase 4 commit), derive an absent `daemon.git` block (via `lazy_install_phases.bootstrap_daemon_git` — both fields come from the checkout itself and the helper never overwrites an existing block), declare an undeclared plugin marketplace whose source resolved from the machine's global registry (per `lazy-core.doctor` Phase 4 — additive copy of the resolved block; an unresolved source stays a finding), rename a consumer name that drifted from the naming canon (per `lazy-core.doctor` Phase 2.55: a routine key, a hook short name, or a seeded template file whose namespace predates the plugin's canon — the rename is in place, carrying the routine's `last_run` entry with it, and never a delete or a fresh default beside the old copy; a name whose owning plugin cannot be resolved stays a finding), strip the plugin namespace off an expert key that carries one (per `lazy-core.doctor` Phase 2.55 surface 1a — the key, the `git_author` still derived from it, and every `routines[<name>].expert` naming it move as one unit; a customised identity, an unresolvable `agent`, and an occupied target key each leave the finding open), apply a domain doctor's own deterministically-fixable finding set through that doctor's own apply mode and never by hand (`"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor --apply --commit` for wiki findings flagged `fixable: true`; a doctor without an apply mode contributes findings only). Apply these exactly as the owning skill prescribes.
- **Operator-owned** — anything content-shaped (authored prose, waiver decisions), destructive (deletions, overwrites of locally-diverged files), preference-shaped (tier choices absent from default-tiers, scope choices, gate flips), or whose owning skill resolves it via `AskUserQuestion`, an external directory reported `not_a_symlink` / `source_missing` / `unconfigured`, a declared external directory whose `ignore_rule` is `absent` or `dir_only` (the fix edits the tracked `.gitignore`, which `lazy-core.install` resolves via `AskUserQuestion`), any `inbox_collision`, and every key the audit's D20 names (never drop it, never write it into an overlay). Leave as a finding.

Hard boundaries: never modify existing files under `tests/**`, never touch `.gitignore` or `~/.claude/`, never fix by deletion — with one exception class: the stale-key prunes above (`agent_models` entries of deleted agents and of retired plugins, dead worktree-path keys) — a config key for a retired feature is dead config, not content. Doubt reads as not-a-problem: a finding whose fix is not certainly mechanical stays a report — repairing it wrongly is worse than leaving it open.

Outcome: `fixed: <N>, left-open: <M>`.

## Phase 4 — Commit

As in `lazy-core.autosetup` Phase 4: run the same `lazy_setup.py verify <repo>` call against Phase 1's snapshot. Verdict `violated` → `failed: wrote into operator files: <violations>`, commit nothing, revert nothing. `touched` empty → `already-current`. Otherwise commit exactly `touched` in one Bash chain under the repo's local identity — `git -C <repo> add -N -- <new…>` for the untracked ones first, then `git -C <repo> commit -m "chore(claude): lazy-core autocheckup — <one-line summary>" -- <touched…>`; never `git add` with content, never a wildcard, never a bare commit, because the index is shared with the operator. No push. A dirty path the snapshot recorded is the operator's and never enters the pathspec; a domain doctor that commits on its own (`--commit`) simply leaves nothing in `touched`. `violations` and `touched` judge only paths under the install chain's write scope; `outside` lists the paths outside it that changed or appeared since the snapshot — the operator's concurrent edits, not a failure: never committed, never blocking, named on the report's `uncommitted:` line.

Outcome: `committed: <sha>` / `already-current` / `failed: wrote into operator files: <paths>`.

## Phase 5 — Report

Return exactly:

```
## autocheckup: <repo>

### findings
[SEVERITY] <short title> | <path>
  fix: <applied | left-open: <why operator-owned>>

### outcomes
fixed: <list or none>
left-open: <list or none>
commit: <sha | already-current | skipped-dirty: <conflicting paths> | skipped-identity | failed: wrote into operator files: <paths>>
uncommitted: <verify's `outside` paths, left uncommitted, or none>
not-returned: <checks whose subagent ended without a final report, or none>

### summary
PASS: <N> | WARN: <N> | FAIL: <N> | fixed: <N>
```

A partial report is a bug — fail explicitly with an error string the coordinator can surface.
