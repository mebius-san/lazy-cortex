---
name: lazy-spec.drive
description: "Use when the operator wants to drive one spec asset through its ladder by hand, in one session, with no runtime daemon acting on this checkout — `/lazy-spec.drive <asset-note-path>`. It performs each gesture only on the operator's word, never as its own decision, and refuses to start while a live daemon could act on the same checkout."
allowed-tools: Read, Write, Edit, Bash, AskUserQuestion, Agent
---
# lazy-spec.drive

The no-daemon session orchestrator for the spec system (taskdoc `lazycortex-specs.optional-plan-and-auto-implementation.md` § 8; playbook trigger 6 / mode "Drive-hook"). It drives exactly ONE note through its own ladder — a design-only asset's `spec_design_done` → `spec_released`, a release's six-gate S0..S6 ladder, or a level's five level gates — on a checkout where the runtime daemon is not acting — every gesture that would normally reach `spec.asset-coordinator` as a pushed-and-pulled commit from a separate daemon checkout instead lands directly in this checkout and is dispatched synchronously, in the same session. The skill never decides the ladder itself: it is a thin translator from the operator's spoken word to the exact gesture an operator would make in daemon mode (a checkbox tick, a `[!question]` answer, a `# Coordinator commands` line), then drives the same `coordinator-dispatch` CLI and the same primitive verbs the daemon's routines call.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered phases. The executing agent MUST NOT skip, merge, reorder, or silently omit any phase. To make dropped phases structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per phase below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 1 — Resolve asset + preflight`
   - `Phase 2 — Resume: settle outstanding state`
   - `Phase 3 — Drive the dialog loop`
   - `Phase 4 — Close the session`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the phase's logic AND produced an outcome word for it".
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above.

## The drive loop (used by Phases 2 and 3)

One named subroutine, invoked after every gesture and once on entry (Phase 2's resume). It mirrors, in one session, what the daemon's two routines (`lazy-spec.asset-coordinator-watch` git-watch, `lazy-spec.gate-tick` md-scan) do over many ticks:

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" core-cli)` prints its absolute path — this plugin's own resolver tries the daemon's `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling `plugins/claude/lazycortex-core/`, then the install `~/.claude/plugins/installed_plugins.json` records; exit 1 with an `error:` line means core is not installed — abort and say so. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

```
repeat up to 20 times (ponytail: fixed ceiling — a real ladder settles in a handful of
                        iterations; a run that still hasn't converged at 20 is a bug to
                        report, not a loop to keep spinning):
  1. Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" gate-tick "<repo-relative asset-note-path>")
     — clears a just-finished job's active_job / coordinator_job marker in the runtime
       sidecar, runs the structural note-check. Mirrors the daemon's lazy-spec.gate-tick worker.
  2. Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" coordinator-dispatch '{"path": "<repo-relative asset-note-path>"}')
     — wakes spec.asset-coordinator through the SAME trigger-resolution logic the daemon's
       git-watch routine uses (reads git log on this checkout; no push/pull needed —
       the commit already landed here). Parse the JSON action field.
  3. If action is "noop" or "dispatch-stale": the ladder has settled — stop the loop.
  4. Otherwise (`action == "dispatched"`) a fresh job was queued — drain it:
       run Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> expert-pump-once) again as long as it reports processed > 0.
       (Parses "experts=N processed=P cleaned=C" from stdout; a bounded drain, same
       ceiling as the outer loop — 20 pump calls without processed=0 is a bug.)
  5. Go back to step 1 — a job that just finished may have hung a fresh checkbox or
     opened a document's review, which needs its own gate-tick + coordinator-dispatch
     pass to reconcile.
```

Every commit either loop step produces lands under a `@bot.` identity already (gate-tick as `lazy-spec.gate-tick@bot.invalid`, coordinator-dispatch's own rewrites of a note — a dead job's line, a stage lag — as `lazy-spec.asset-coordinator-watch@bot.invalid`, the coordinator's own pen as `spec.asset-coordinator@bot.invalid`) — none of this needs the operator's git identity; only the GESTURE that kicks the loop off (Phase 3) does.

## Phase 1 — Resolve asset + preflight

**Resolve the note.** `$ARGUMENTS` names a coordination folder-note — an asset's status note (a repo-relative path `specs/<product>/<slug>/<slug>.md`, or a bare `<slug>` or `<folder>/<slug>` token — the asset's path relative to the product root), a product's level note (`<spec_path>/<leaf>.md`), or the catalog root's level note (`<content-root>/<basename>.md`). For the shorthand, `Bash(find <content-root> -path "*/<slug>/<slug>.md")` under the vault's spec content root (`spec.vault_root`, default `specs/`; `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec --key vault_root --scope merged)` prints it, `null` when unset) and pick the status note whose product-relative folder path, its `released/` and `cancelled/` segments left out, equals the token. `Read` the result and confirm its `spec_role` is one of `status`, `product`, `catalog` — refuse (outcome `not-a-coordination-note`) otherwise. The role decides which coordinator the drive loop wakes: `status` drives an asset through its ladder under `spec.asset-coordinator` — a design-only asset's `spec_design_done` → `spec_released`, or a release's S0..S6 (a release note is an ordinary `status` note) — while `product` and `catalog` drive a LEVEL through the five level gates under `spec.catalog-coordinator` (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.catalog-playbook.md`) — the loop, the gestures, and the CLI calls below are identical either way, since `coordinator-dispatch` routes by the note's own role. With no argument at all: `Bash(find <content-root> -name "*.md")` lists every note under the content root; `Read` each frontmatter, list those with `spec_released` false and `spec_cancelled` false; if the list is short enough to offer, `AskUserQuestion` with one option per asset (label = product/path) — context first: where (`/lazy-spec.drive · Phase 1 — Resolve asset + preflight`, target the spec content root), found (no argument; the `<n>` open assets — neither released nor cancelled — listed), why asking (the skill drives exactly one asset and never guesses which), answers (one option per asset — this session drives that note; nothing persisted, asked again on the next argument-less run); header "Asset", question "Which open asset under `<content-root>` should this drive session work?", each option's description its `# Status brief` first line; otherwise print the count and ask the operator to re-invoke naming a path — never guess. Outcome: `asset-resolved` or `no-asset-picked`.

**Derive `LAZYCORTEX_PLUGIN_DIRS` for this session's own CLI calls.** `coordinator-dispatch` internally subprocesses `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> dispatch-job` via the `$LAZYCORTEX_PLUGIN_DIRS` walk (the blessed cross-plugin CLI contract) — with the var unset it raises `lazycortex-core CLI not resolvable`, not a soft failure. Export it before any other Bash call this session makes to these CLIs, mirroring the daemon's own export (`plugin_dirs.set_plugin_dirs` / `plugin_dirs_cli.derive_plugin_dirs`): the dev-vault sources under `<repo>/plugins/claude/*/.claude-plugin/plugin.json` only when the operator set `daemon.supervisor.dev_mode` to `true` in this checkout's `.claude/lazy.settings.local.json`, and nothing else — any other checkout gets an empty value, and each CLI resolves a sibling's install from `~/.claude/plugins/installed_plugins.json` itself, at call time.

```
Bash(export LAZYCORTEX_PLUGIN_DIRS="$("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-dirs)")
```

This is a session-local shell export (Bash tool state persists for the session's cwd/env within this skill's run) — every subsequent `lazycortex-specs` / `lazycortex-core` Bash call in this skill inherits it. If a downstream call still fails with `agent not found in dev plugin: ... cache/.../<version>/agents/<x>.md`, the installed plugin cache is behind the source that shipped this agent — see Failure modes.

**Daemon-liveness preflight.** Refuse to start while a daemon could act on this same checkout — its clean-tree invariant would conflict with this skill's own uncommitted state, and a coordinator job dispatched twice (once by it, once by this skill) races. Reuse `lazy-core.audit`'s D7 three-signal check (any one passing = a daemon is live):

1. `Bash(pgrep -f bin/runner 2>/dev/null && echo running || echo stopped)`
2. `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> daemon-unit status --repo-root "$PWD")` → `"state": "running"`; it knows a daemon started at login and one started at boot alike
3. Newest `.logs/lazy-core/runtime/*.jsonl` mtime within `5 × max(routine polling_interval_sec)` (default 300s when unavailable).

Any signal `running`/`ok` → refuse: print which signal fired and that the daemon must be stopped (or this checkout removed from `daemon.run_here`) before driving by hand; outcome `refused-daemon-live`. All three `stopped`/`stale`/skipped → proceed; outcome `daemon-clear`.

## Phase 2 — Resume: settle outstanding state

Re-running this skill on an asset MUST resume, never blindly restart. `Read` the note's current frontmatter (`spec_halted`, `spec_cancelled`, and its gates — `spec_design_done` and `spec_released` on a design-only asset's status note, the six-gate ladder on a release's, the five level gates on a `product` / `catalog` note), run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" note-check <asset-note>)` for its `job_markers` block (the two job markers live in the runtime sidecar, not in the note), and `Bash(git status --porcelain -- <spec content root>)` for anything left uncommitted by a prior interrupted session.

Run **the drive loop** once, unconditionally — this catches a job that finished while nobody was watching (a stale `active_job` / `coordinator_job` marker) and lets the ladder settle before the operator sees anything. `spec_cancelled: true` still runs the loop (gate-tick/coordinator-dispatch are read-first and no-op safely on a cancelled asset) but the render below says so plainly.

Render the current state to the operator: `# Status brief`, every hung launch row (each `- [ ] <Label>` checkbox of a `[!gate]` callout) under `# Gates`, every unticked `[!question]` callout, a non-empty `# Coordinator commands` section, and the `git status --porcelain` dirty-path list if non-empty (this is the operator's own prior manual edits still awaiting a commit — see Phase 3's commit option). Outcome: `resumed`.

## Phase 3 — Drive the dialog loop

Repeat until the operator says stop:

**Build the menu from current state.** `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" drive-gesture menu <asset-note-path>)` prints one JSON line: `checkboxes` (each `label` and `ticked`, every launch row of `# Gates`), `questions` (each coordinator-signed `[!question]` with its `index`, `summary` and `options`, each option with its own `index`, `text` and `ticked`) and `commands_pending`. Then `AskUserQuestion` with one option per row (never a bulk prose list) — one context block per round, filled from the state just rendered:

```
Context (print before asking):
- Where: /lazy-spec.drive · Phase 3 — Drive the dialog loop; target <asset-note-path>
- Found: gates <the note's own booleans — two on a design-only asset, five on a release, five on a level>; hung checkboxes <labels>; open questions <summaries>; coordinator commands <n>; dirty paths <list | none>; last drive-loop action <noop | dispatched | dispatch-stale>
- Why asking: every gesture is the operator's decision — the skill only performs the edit and commits it on their behalf
- Answers: `Tick <Label>` — the box is ticked and committed, then the drive loop runs; `<question option>` — that option is ticked under its [!question] and committed; `Add a Coordinator command` — a follow-up free-text question collects the line, then it is appended and committed; `Commit accumulated changes` — the dirty pathspec is shown and confirmed, then committed; `Stop driving this asset` — ends Phase 3 (`driving-stopped`). The menu is rebuilt after every gesture
AskUserQuestion: header "Next gesture", question "What should happen next on <product>/<path>?", options below with descriptions.
```

- One option per hung checkbox row — a `checkboxes` entry with `ticked: false`: "Tick `<Label>`".
- One option per option under each unanswered `[!question]` callout — a `questions` entry none of whose `options` is ticked.
- "Add a Coordinator command" — a follow-up free-text question for the command line.
- "Commit accumulated changes" — only offered when `git status --porcelain` on the spec content root is non-empty (the operator's own hand-edits made outside this tool between rounds, per taskdoc § 8's no-commit-until-said phase).
- "Stop driving this asset" — always offered, ends Phase 3.

**Translate the chosen word into the gesture** — the tick/answer/command is the OPERATOR's decision (they picked the menu row); this skill only performs the mechanical edit on their behalf, exactly as an operator's own hand in daemon mode would:

Each gesture is one `drive-gesture` call: it changes exactly the one line the gesture names in the note, commits the note alone under the ambient (non-bot) git identity with the subject the verb composes (`${CLAUDE_PLUGIN_ROOT}/bin/drive_gestures.py` owns it), and prints `{"status", "sha", "reason"}` — `committed` with the new commit's `sha`, `noop` when the box or option was already ticked (nothing committed), or `refused` with exit 1 when the label or index names nothing on the note (report the `reason` and rebuild the menu).

- **Tick a checkbox** — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" drive-gesture tick <asset-note-path> "<Label>")`. Before ticking a box whose dispatch reads `design.md` / `architecture.md` (which rows exist is the asset's type playbook's, what a row's job reads is `lazy-spec.coordination-playbook.md` Chapter 5), the operator may run `/lazy-spec.sync-with-code <asset>` first — its asset mode is an available pre-step to check those docs against current code before trusting them.
- **Answer a question** — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" drive-gesture answer <asset-note-path> --question <question index> --option <option index>)`, both indices as the menu printed them.
- **Add a command** — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" drive-gesture command <asset-note-path> --text "<text>")` appends the line to the end of `# Coordinator commands`.
- **Commit accumulated changes** — show the dirty pathspec, ask the operator to confirm (or narrow) it — context first: where (`/lazy-spec.drive · Phase 3 — Drive the dialog loop`, target the spec content root), found (the `git status --porcelain` list, quoted), why asking (these are the operator's own hand-edits and the index is theirs), answers (`confirm` — the listed paths ride one commit; `narrow` — type the subset to commit; declining leaves everything uncommitted, offered again next round); header "Commit", question "Commit these `<n>` dirty paths under `<content-root>`?" — then `Bash(git commit -m "<operator-supplied or default message>" -- <confirmed pathspec>)`. New untracked files need `git add -N <path>` first (registers the path, stages no content) before the pathspec commit picks them up.

**Run the drive loop** after every gesture, then re-render the refreshed state (same fields as Phase 2's render) before asking the next question.

**Stop** ends the loop with outcome `driving-stopped`.

## Phase 4 — Close the session

Final `Bash(git status --porcelain -- <spec content root>)`. Non-empty → warn plainly: this checkout must not run the daemon (or have `daemon.run_here` point at it) until everything here is committed — its clean-tree invariant would halt on exactly this state. Print the final `# Status brief`. Outcome: `closed-clean` or `closed-dirty`.

**Branch check.** This session's manual `expert-pump-once` calls (the drive loop, step 4) run with none of the daemon's own per-iteration `_git_pre` safety net — an interrupted pump mid-`workspace: branch` job can leave this checkout on the job's branch with nothing to restore it (`lazy-core.expert-runtime-schema.md` § Workspace, "A claimant killed mid-job leaves only an orphan directory", describes the daemon-only case; this session has no equivalent). `Bash(git rev-parse --abbrev-ref HEAD)`; compare against `daemon.git.base_branch` when configured (`Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get daemon --key git/base_branch --scope merged)` prints it, `null` when unset). Match (or `base_branch` unset) → outcome `branch-clean`. Mismatch → first `Bash(git status --porcelain)` over the whole checkout: any output means uncommitted work that a branch switch would carry onto the base branch or refuse over, so skip the checkout, warn plainly that the checkout sits on the job branch with uncommitted work and must be resolved by hand, outcome `branch-stranded`. Clean → `Bash(git checkout <base_branch>)`; success → outcome `branch-restored`; failure → warn plainly that the checkout is stranded on the job branch and must be resolved by hand before the daemon (or another drive session) touches it, outcome `branch-stranded`.

## Report

One line per task in the canonical list, with its outcome word.

## Failure modes

- **`lazycortex-core CLI not resolvable: $LAZYCORTEX_PLUGIN_DIRS and the plugin registry yield no match`** — Phase 1's export step did not run, or found no dev-vault sources and no `lazycortex-core@lazycortex` record in `~/.claude/plugins/installed_plugins.json` → re-run Phase 1's export, or install/update the plugin so the registry records it.
- **`agent not found in dev plugin: <ref> → .../plugins/claude/<plugin>/agents/<name>.md`** — the exported dev source dir for that plugin does not carry the agent this job needs → add the agent to that source tree, or drop the stale dev dir from the export. A missing agent in a cached version surfaces as `agents not found: …/cache/…` instead — update the plugin so its cache carries the agent.
- **The drive loop hits its 20-iteration ceiling without settling** — either a genuine ladder bug (report it, do not raise the ceiling to paper over it) or the asset is caught in a legitimate multi-round cascade (playbook Ch. 4) that outgrew one session's patience → re-invoke `/lazy-spec.drive` on the same asset; Phase 2's resume picks up exactly where the loop left off.
- **`drive-gesture` reports `reason: no-such-checkbox`, `no-such-question` or `no-such-option`** — the label or index names nothing on the note any more (the coordinator rewrote `# Gates` or the callout since the menu was built) → rebuild the menu and pick again.
- **`drive-gesture` reports `reason: no-such-note`, `no-gates-section` or `no-commands-section`** — the note path is wrong, or the note lacks the section the gesture writes into → check the path, or let the coordinator's next wake restore the section, then re-run.
- **`refused-daemon-live`** — a live daemon owns this checkout → stop it (or drop this checkout from `daemon.run_here`) before driving by hand; per taskdoc § 8, going back to daemon mode after a drive session requires Phase 4 to report `closed-clean` first.
