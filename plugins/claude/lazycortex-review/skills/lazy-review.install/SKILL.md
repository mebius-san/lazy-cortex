---
name: lazy-review.install
description: "Run when the operator asks to set up document review in this repo, after a lazycortex-review update, or when review skills fail because `lazy.settings.json` has no `review` section, the `.experts/.jobs/` queue is missing, or the coordinator routines were never registered. Per-repo bootstrap only — wiring the first document class is `/lazy-review.configure`. Idempotent and quiet on re-run."
allowed-tools: Read, Write, AskUserQuestion, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date *), Bash(cp *), Bash(test *), Bash(diff *), Bash(cmp *), Bash(git rev-parse*), Agent
---
# lazy-review.install

Per-repo bootstrap: gets a clean checkout to the point where the review loop can start ticking. The bin script does the actual mutation; this skill is the operator-facing pipeline that runs it, installs the review callout styling into the Obsidian vault, points at `/lazy-review.configure` for class wiring, and prints the optional `.gitignore` entries the operator may want to add by hand (the skill never touches `.gitignore` without explicit permission).

## Execution discipline (MANDATORY — read before any action)

This skill has 8 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step.

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical titles:
   - `Step 1 — Bootstrap settings + dirs`
   - `Step 3 — Attach routine protocols`
   - `Step 4 — Surface gitignore suggestions`
   - `Step 5 — Register the plugin-CLI Bash allow-pattern`
   - `Step 5.5 — Seed agent-model tiers`
   - `Step 5.6 — Install the review-callouts CSS snippet`
   - `Step 6 — Point user at /lazy-review.configure`
   - `Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** Each step emits a one-word outcome (`installed` / `already-installed` / `registered` / `already-present` / `attached` / `surfaced` / `cli-allow-added` / `cli-allow-already-present` / `seeded` / `unchanged` / `merged` / `kept-local` / `enabled` / `already-enabled` / `deferred` / `deferred-no-obsidian` / `refused` / `no-vault` / `pointed` / `report-emitted`).
3. **Do not reach the Report step until every prior task is `completed`.**

## Decisions are remembered, never re-asked

This skill is **idempotent and quiet on re-run**. Every choice is derived or read-first; the user is asked again only when nothing is on record.

- **Plugin enabled = full functionality.** An enabled plugin is installed whole. There is no per-artifact opt-in.
- **Scope is not asked.** lazy-review is per-repo — all runtime artifacts land under `<repo-root>` regardless of where the plugin is enabled, so there is no user-vs-project branch to resolve here. (Scope detection for plugins that DO branch their target lives in `lazy-core.install` Step 1, keyed on enablement rather than the install record's `scope`.)
- **No daemon gate.** The routine trio is registered unconditionally. `/lazy-runtime.tick` fires the same interval, git-watch, and cron routines on a checkout with no daemon, so gating registration on `daemon.enabled` would only withhold config the manual tick needs. The flag governs the supervisor unit and the metrics endpoint, both `lazy-core.install`'s business.
- **No Python re-probe.** The Python ≥ 3.12 floor is enforced once by `lazy-core.install`; this skill does NOT re-probe it.

## File-sync policy (applies to every file this skill writes)

Every file this skill creates or updates follows three cases — no per-file "install?" prompt, no drift wizard:

1. **Absent or unchanged** — target missing, or byte-identical to the shipped / last-known version → write the new version silently. State `installed` / `unchanged`.
2. **Locally changed but cleanly mergeable** — target diverged from shipped, but the shipped delta applies without contradicting local edits (new sections / keys / entries added, every local-only chunk left untouched) → merge silently. State `merged`.
3. **Genuine conflict** — the same region (a key, a line, a block) was changed both locally and in the shipped version in ways that cannot be reconciled automatically → the ONLY case that asks. The asking site prints its context first — where (`/lazy-review.install · Step <N>` and the target file), found (the conflicting region quoted as a unified diff, both sides), why asking (local and shipped changed the same region; nothing can tell which should survive), answers (`merge-shipped` — shipped wins for that region, local edits elsewhere kept, state `merged`; `keep-local` — local wins for that region, the non-conflicting shipped delta still applied, state `kept-local`; the answer is not persisted and is asked again on the next conflicting update) — then `AskUserQuestion` with the file named in the question and the two options carrying those consequences as descriptions.

"Conflict" means you cannot determine what should survive — not merely "the bytes differ". No contradiction → no question. A no-longer-shipped file (orphan) is left in place silently (`kept-orphan`); this skill never deletes consumer files.

## Step 1 — Bootstrap settings + dirs

**Resolve the project root (`<repo-root>`) first**, by run kind — `install.py` below and every later step use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/review_locator.py" settings-root)` — the nearest directory holding `.claude/lazy.settings.json` from the working directory upward within its checkout, the checkout's root when none is nearer, so a nested project with its own settings is installed into its own.
3. Not in a git repo: warn the user before using the printed path.

Run `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" --cwd <repo-root>`. The script applies the File-sync policy at the section level:

- Creates `.claude/lazy.settings.json` if missing, or merges the `review` / `experts` defaults in for absent top-level keys and absent nested keys only — existing values are never overwritten (cases 1–2; the bin contains no contradicting-region path, so case 3 never arises here). Sections are read and written through the core CLI's `settings-get` / `settings-set` verbs, one section at a time and only the sections that changed.
- Reconciles the three routines below through the core CLI's `reconcile-routine` verb instead of the absent-only merge, so a registration made by an older version of this plugin does not stay on its old shape forever.
- Creates `.experts/.jobs/` and `.logs/lazy-review/runs/` if missing.
- Prints a JSON report of what changed, including a `migrated` list and a `reconciled` outcome word per routine.

The script's default seed includes the routine trio the loop runs on — `routines["lazy-review.collect"]` (the interval postman that wakes the coordinator directly when an expert job finishes), `routines["lazy-review.coordinator-watch"]` (the git-watch that turns a commit into a coordinator wake — with the default `group: "all"` the daemon spawns the `coordinator-dispatch` worker once per tick, handing it every changed document as one `{dir, paths, sha, author_*}` item; the worker judges each path on its own last commit, and when a path's dispatch fails it prints `{"failed_paths": [...]}` as its last stdout line and exits non-zero so the daemon retries only those paths), and `routines["lazy-review.sanitize"]` (the daily deterministic sanitizer that repairs lost writer wakes, orphaned reviews, and markers on vanished documents) — plus `review.watch_root`, `review.coordination_rules`, and the `experts["review.coordinator"]` identity. All three routines stay registered whatever the project's daemon posture is.

**What a re-run corrects on an existing registration.** Each routine declares its own list of owned keys, drawn from the dispatch shape (`type`, `watch`), the CLI verb (`command`) and the watch's `path_filter` (re-derived from the current `review.watch_root`). Only the watch carries all of them; the postman owns its verb alone and the sanitizer its shape and verb, because those are the only keys their shipped configs carry. Those are set to the shipped value on every run; a shipped key the registration never carried is filled in; everything else it carries is left exactly as recorded. `interval_sec`, `timeout_sec`, `priority`, `cron`, `branch`, `protocols` and the watch's `filter` block are the operator's (the `filter` block deliberately so — it is where another plugin's `routine-ensure-filter` seed lands).

**Migration on a repo installed before the coordinator.** The bin applies it in the same run, unconditionally — none of the three steps below reads a version number — and the `migrated` list names each change:

- **Retires `routines["lazy-review.scan"]`.** The md-scan sieve is gone with the script state machine; its `process-file` consumer no longer exists, so a surviving registration is a routine the daemon runs into a missing subcommand.
- **Derives `review.watch_root`** from that routine's `paths` before removing it; the watch routine's `path_filter` follows from the root — a single pathspec, because core's git-watch takes one; class precision stays in `review.classes[].paths`.

**Every run widens `review.watch_root` to cover every class.** The bin computes the root and the watch's `path_filter`; `/lazy-review.configure` reaches the same code through its `configure-apply` verb, so there is one derivation. A class lying outside the root never reaches the coordinator's git-watch, which is why every run re-checks it; the root only ever widens, so an operator's narrower value survives as long as every class still sits under it.
- **Drops the `history` group** from every `review.classes[*].experts`. The historian is retired; the coordinator writes `# Review log` through `commit-doc`, so the link points at an expert nothing dispatches.
- **Leaves the version stamp to core.** The `review` section's version ladder belongs to `lazycortex-core`: core stamps a section this install creates with its current version, and a section the file already carries keeps the `_version` it has, or its absence. The bin never raises the number itself, because core skips any section already standing at or beyond its own target. The two cleanups above are version-independent and apply whatever the section's number is.

Outcome: `installed` (anything was created, merged, or reconciled — a routine reported `registered` or `refreshed`) or `already-installed` (every routine reported `unchanged` and nothing else moved).

## Step 3 — Attach routine protocols

Step 1's seed gives `lazy-review.coordinator-watch` its only **mandatory** protocol, the coordination playbook the woken coordinator reasons from, and seeds `review.protocols` with `lazycortex-core:lazy-core.markdown-dispatcher-callouts` and `lazycortex-core:lazy-core.markdown-prose` for every writer job. Nothing else is attached to the routine:

- The doc-review protocol: the coordinator's dispatch attaches it to each expert job.
- `lazycortex-core:lazy-core.markdown-dispatcher-callouts` for the coordinator: the dispatch code puts it in every coordinator job's bundle, beside the playbook, whichever routine queues the job.

No protocol call runs in this step. Resolve `<core-cli>` here anyway: Step 5 and later steps use it.

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-review" core-cli)` prints its absolute path — this plugin's plugin locator, asked from the working directory, tries the daemon's `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling `plugins/claude/lazycortex-core/`, then the install `~/.claude/plugins/installed_plugins.json` records for this repository or the user; exit 1 with an `error:` line means core is not installed — abort and say so. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

That is the whole step. The coordinator is a system expert: its protocol set is fixed by design, so install never offers optional protocols for its routine and asks the operator nothing here. An operator who wants an extra protocol on a routine attaches it deliberately via `/lazy-routine.offer-protocols` — that skill is the operator-facing channel, not an install sub-step.

`lazy-review.collect` takes no protocols — it is a mechanical sweep that dispatches no agent.

Outcome: **already-present** (Step 1's seed holds the mandatory set; this step writes nothing).

## Step 4 — Surface gitignore suggestions

The runtime writes operator-private state into the repo: the whole `.experts/` tree (job queue, subprocess locks) and tick logs under `.logs/lazy-review/`. Operators typically want both gitignored. This skill MUST NOT write to `.gitignore` itself — instead, print the recommended lines and tell the operator to add them by hand:

```
.experts/
.logs/lazy-review/
```

Outcome: `surfaced`.

## Step 5 — Register the plugin-CLI Bash allow-pattern

The plugin ships `bin/lazycortex-review` which is invoked from other skills via `Bash(lazycortex-review ...)` — `lazy-review.start`, `lazy-review.finalize`, and the review dispatcher all call it. Expert subprocesses spawned by the `lazy-core.runtime` daemon run under Claude Code's `dontAsk` permission mode — that mode silently denies any Bash command not on the auto-allow list. Without this entry, every cross-skill CLI invocation from a dispatched expert fails with `Permission to use Bash has been denied because Claude Code is running in don't ask mode`, and the agent drifts off-protocol mid-step.

Per `lazy-core.hygiene` § Settings split, per-tool permissions live in `settings.local.json` (gitignored), never tracked `settings.json`. Target file: `<repo-root>/.claude/settings.local.json` (lazy-review is a per-repo plugin, so user-scope is not a target).

Probe first — the probe reads the file and writes nothing, so a repo that already carries the pattern never sees a settings write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <repo-root>/.claude/settings.local.json 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)' --check)
```

`present` → outcome **cli-allow-already-present**; do not issue the writing call. `absent` → apply via the same verb without the flag:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <repo-root>/.claude/settings.local.json 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)')
```

Outcome: **cli-allow-added**.

## Step 5.5 — Seed agent-model tiers

The core `agent-models-seed` verb seeds the canonical model tiers of this plugin's `review.coordinator` and `lazy-review.doc_doctor` subagents into `agent_models.lazycortex`; the expert runtime resolves their models from there. lazy-review is per-repo, so the scope is always `project`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-review --scope project --cwd <repo-root>)
```

The verb prints one JSON line: `outcome` (`seeded-N` / `unchanged` / `no-entries`) and one `entries` row per agent with its state (`added` / `unchanged` / `converted` / `refreshed` / `kept-local`). Fold those rows into the Report; never report a seed the verb did not answer. Exit 1 carries `sot-missing`, `missing-prefix`, `missing-scope`, or an unparseable settings file — relay its message and do not fabricate seed lines. `no-entries` is reported plainly (a maintainer must extend `default-tiers.json`), not an abort.

Outcome: `seeded` (`seeded-N`) or `unchanged` (`unchanged` / `no-entries`).

## Step 5.6 — Install the review-callouts CSS snippet

The review loop's own callouts — the banner `[!note] #review/<state-tag>`, the operator command channel `[!todo]`, escalations `[!question] #review/question` — are ordinary Obsidian callouts until the styling that tells them apart is in the vault. The snippet keys off the `#review/*` tag inside each callout, so every kind reads differently at a glance.

| Artifact | Target | Source |
|---|---|---|
| `review-callouts.css` snippet | `<vault>/.obsidian/snippets/review-callouts.css` | `${CLAUDE_PLUGIN_ROOT}/templates/obsidian/snippets/review-callouts.css` |

1. **Locate the vault.** Repo root is the `<repo-root>` Step 1 resolved; vault is `<repo-root>/.obsidian`. If it does not exist, this repo is not an Obsidian vault — state **no-vault** and continue to Step 6. Otherwise `mkdir -p <vault>/snippets`.
2. **Sync the snippet** per the File-sync policy above. Compare first with `Bash(cmp -s <shipped> <target>)`: exit 0 means byte-identical → nothing is copied (**unchanged**); a missing target → `cp` silently (**installed**); locally changed with the shipped delta applying to disjoint regions → merge silently (**merged**); same region changed incompatibly on both sides → the only case that asks (**merged** / **kept-local**):

   ```
   Context (print before asking):
   - Where: /lazy-review.install · Step 5.6 — Install the review-callouts CSS snippet; target <vault>/snippets/review-callouts.css
   - Found: local and shipped both changed the same region — the conflicting hunk(s), both sides, quoted as a unified diff
   - Why asking: you customized the snippet where the shipped version changed; nothing can tell which should survive
   - Answers: `merge-shipped` — shipped version written for that region, your non-conflicting edits kept (**merged**); `keep-local` — your version kept for that region, the rest of the shipped delta still applied (**kept-local**); not persisted, asked again on the next conflicting update
   AskUserQuestion: header "Snippet conflict", question "review-callouts.css in <vault>/snippets/ — conflicting edits in the same region. Which version wins for that region?", options `merge-shipped` — "shipped wins for the conflicting region; your edits elsewhere are kept", `keep-local` — "your edits win; the rest of the upstream change still applies".
   ```

   **Under a no-questions run** (`lazy-core.autosetup` and anything else driving this skill without an operator channel), do not stall on the question: keep the local region, apply the rest of the shipped delta, and state **kept-local-unattended**, naming the conflicting file so the operator can resolve it by running this skill by hand. The conflict genuinely cannot be decided without them — but a question nobody can answer must still leave a determinate outcome, or the step reports `needs-interactive` on every unattended run for as long as the customisation stands.
3. **Enable it through `lazycortex-obsidian`.** The Obsidian config belongs to that plugin, and its `snippet-enable` verb registers the snippet. Resolve its root first:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-obsidian --cwd <repo-root>)
   ```

   Exit 1 means `lazycortex-obsidian` is not installed: the snippet stays copied but not enabled — state **deferred-no-obsidian** and continue; review works without it. Otherwise `<obsidian-cli>` is the obsidian plugin's `bin/lazycortex-obsidian` file under the printed root; run the verb through the interpreter:

   ```
   Bash("${LAZYCORTEX_PYTHON:-python3}" <obsidian-cli> snippet-enable --vault <vault> --name review-callouts)
   ```

   The verb prints one JSON line. The enablement word is `snippets["review-callouts"]` — **enabled** (added this run), **already-enabled**, or **deferred** (the snippet file is not on disk, so nothing is registered); `status: "no-vault"` gives **no-vault**; `status: "refused"` (exit 1, the config file does not parse and is left untouched) gives **refused** with the verb's `reason`.

Obsidian does not watch its config mid-session, so when the outcome is **enabled** the Report tells the operator to reload Obsidian (or click ↻ next to the snippet in Settings → Appearance → CSS snippets).

Outcome: the snippet's sync word plus the enablement word (`installed+enabled`, `unchanged+already-enabled`, `installed+deferred-no-obsidian`, …), or **no-vault**.

## Step 6 — Point user at /lazy-review.configure

Tell the operator: *"Settings scaffolded with empty `review.classes` — run `/lazy-review.configure` to register your first class."*

Outcome: `pointed`.

## Report

One line per task in the canonical list with its outcome word.

## Failure modes

- **Step 1 fails with permission error on `.claude/lazy.settings.json`** — operator's shell user can't write there → fix file ownership, re-run.
- **Step 1 prints `status: "refused"` naming `.claude/lazy.settings.json`** — the file is hand-edited and malformed; the `reason` carries the parse error and the file is left untouched → fix the JSON manually, re-run.
- **Step 1 reports `review.watch_root` as `.` on a repo that used to scan a narrow subtree** — some class glob reaches outside the subtree, so the watch must see the whole repo; the `review_active` filter keeps that cheap → nothing to fix, or rewrite the class globs with `**` anchored at the subtree and set `review.watch_root` by hand, since the bin never narrows it.
- **Step 5.6 states `no-vault`** — this repo has no `.obsidian/` directory → nothing to style; review still works, the callouts just render with Obsidian's default look.
- **Step 5.6 states `deferred-no-obsidian`** — `lazycortex-obsidian` is not installed, so the snippet was copied but not enabled → install `lazycortex-obsidian` and re-run `/lazy-review.install`; review works meanwhile with Obsidian's default callout look.
- **Step 5.6 states `refused`** — the vault's Obsidian config does not parse; the `snippet-enable` verb left it untouched and its `reason` names the error → fix the file by hand, re-run.
- **Review callouts still look alike after install** — the snippet was enabled while Obsidian was running → reload the vault, or click ↻ next to `review-callouts` in Settings → Appearance → CSS snippets.
