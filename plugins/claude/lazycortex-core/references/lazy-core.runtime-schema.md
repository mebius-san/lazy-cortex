---
description: Architecture reference for the per-repo runtime daemon — lifecycle, routine registration, plugin-cache resolution and the plugin auto-update lock of the daemon checkout, and the flat `daemon` / `routines` sections of `lazy.settings.json`.
---
# lazy-core.runtime

Architecture reference for the per-repo runtime daemon. Audience: plugin authors who need to register routines or understand how the daemon behaves at runtime.

---

## 1. Daemon lifecycle

One runtime daemon process runs per repo. It runs as a supervised service; the supervisor (launchd on macOS, systemd on Linux) restarts it if it crashes. The daemon itself is single-threaded and runs routines serially — no two routines execute concurrently.

On every iteration the daemon re-reads `.claude/lazy.settings.json` (the flat top-level `daemon` and `routines` sections). Config changes take effect on the next iteration without a restart.

The daemon's main cycle:

1. Re-read the `daemon` and `routines` sections from settings.
2. Execute pre-iteration git ops (if `daemon.git` is set).
3. Run all due routines in ascending `priority` order (missing `priority` counts as `100`); routines sharing a priority keep registry insertion order.
4. Execute post-iteration git ops (if `daemon.git` is set).
5. Sleep until the earliest next-due routine (capped at `polling_interval_sec`).

---

## 2. `daemon` block fields

The `daemon` key is optional. When absent, no git ops are performed and `polling_interval_sec` defaults to 5 seconds.

| Field | Type | Default | Description |
|---|---|---|---|
| `enabled` | bool | `false` | Whether this checkout may run a **supervised** daemon. Seeded `false` by `/lazy-core.install`, which never asks about it. `/lazy-core.daemon-setup` reads it as the one gate on installing the launchd / systemd unit (Gate 1, before the `run_here` pairing of `lazy-core.state-schema.md` § 15) and is the one place that offers to flip it. The daemon process itself never reads the flag — every routine still runs by hand through `/lazy-runtime.tick` on a checkout where it stays `false`. Its other reader is the inbox-collision guard (`inbox_guard.daemon_inbox_findings`), which treats a disabled checkout as contesting no shared inbox. |
| `git` | `null` or object | `null` | Git integration block. `null` means no git ops. |
| `rate_limit_guard` | object | every trigger on | Per-provider stop guard, comparing what is spent of a provider's window with this project's boundary before each spawn. See `daemon.rate_limit_guard` sub-fields below. |
| `polling_interval_sec` | int | `5` | Maximum sleep between runtime iterations. |
| `cleanup_completed_after` | duration string | `"7d"` | Age after which a completed job dir is deleted. |
| `cleanup_failed_after` | duration string | `"30d"` | Age after which a failed job dir is deleted. |
| `cleanup_dead_after` | duration string | `"7d"` | Age after which a DEAD-marked stuck job dir is deleted. DEAD jobs are marked by `expert_pump._detect_dead_jobs` when their PID file references a dead process; the forensic window before cleanup matches `cleanup_completed_after` by default. |
| `stream_idle_timeout_sec` | int | `900` | Seconds of stdout silence from a `claude -p` expert spawn before it is treated as a frozen stream, its process group killed, and the spawn re-tried. Sized for opus-tier experts, which legitimately stay silent for minutes while thinking. |
| `stream_max_retries` | int | `3` | Maximum number of in-memory re-spawns on stream-idle-stall before the job is left with a transient error for the next tick. Separate from the on-disk `attempts` counter. |
| `transient_max_retries` | int | `2` | Transient-error budget per expert job bundle. Each transient failure (non-zero spawn exit, missing `response.json`, a routine-timeout SIGTERM) increments the bundle's own on-disk counter and leaves the job in `READY+ERROR` for the next pump tick to retry; once the counter reaches this budget the pump closes the bundle as failed instead of releasing it again. Separate from `stream_max_retries`, which caps in-memory re-spawns inside a single tick. A missing or unreadable counter file restarts the budget from zero — the cap exists to stop retry storms, not to lose work. A non-zero exit that a pause can cure (no HTTP response, a 5xx, an unannounced 429 — `lazy-core.state-schema.md` § 9, `provider_holds`) spends nothing: the job stays queued and only its provider's jobs wait, 300 seconds, 1800 on a repeat in a row. |
| `budget_max_retries` | int | `0` | Retries per expert job bundle after its session stopped at its spend limit (a result frame of subtype `error_max_budget_usd`). Each stop increments the bundle's own `spend_limit_stops` counter; while the count stays at or below this value the job is left in `READY+ERROR` for the next pump tick, after that the pump closes it as a logical failure. Independent of `transient_max_retries`. Not seeded by install. |
| `time_limit_max_retries` | int | `1` | Retries per expert job bundle after its session was killed at its time limit. Same mechanics as `budget_max_retries`, with its own `time_limit_stops` counter. Independent of `transient_max_retries`. Not seeded by install. A value of either key, or of `transient_max_retries`, that is not a non-negative integer (a string, a bool, a negative number, `null`) closes the job being judged as a `logical` error whose message names the key. |
| `token_env` | string | — (required) | Name of the environment variable holding this daemon's OAuth token, resolved from the environment first, then from `~/.claude/.env`, and exported as `CLAUDE_CODE_OAUTH_TOKEN` to every spawn. It is resolved at startup and again on every loop pass, so a token rotated in `~/.claude/.env` or a changed `token_env` reaches a running daemon. A value the daemon exported itself, which an in-place restart carries over, never shadows the file. A pass that fails to resolve keeps the previous token and names the reason in the journal, never the token. The daemon refuses to start without it — running on the machine's ambient login is unpredictable and burns a usage window nobody chose. The secret itself never lands in settings; only the variable's name does. It counts only from the local overlay `.claude/lazy.settings.local.json`; a value in the tracked `lazy.settings.json` is ignored, because a job can write the tracked file and would hand the token away. |
| `cleanup_runtime_log_after` | duration string | `"30d"` | Age after which a dated `<YYYY-MM-DD>.jsonl` journal is deleted. The hourly sweep walks all of `.logs/`, so a journal written by any plugin (`.logs/lazy-review/runs/…`, and whatever a future plugin adds) is retained on the same window without registering itself. Journals with no date in the name — `tokens.jsonl`, `jobs.jsonl` — are append-only ledgers whose age says nothing about which lines are still wanted; operators rotate those. |
| `loop_detect_threshold` | int | `5` | How many commits carrying the same (bot author email, patch-id) signature must fall inside the detection window before the post-iteration loop check halts the daemon with `reason: suspected_loop` (`lazy-core.state-schema.md` § 9) — i.e. how many times a bot may re-commit the identical diff. Bot identities come from `experts.<name>.git_author.email` and `routines.<name>.git_author.email`, so operator commits never trip it. Any value below `2` disables the rule outright. |
| `loop_detect_window` | int | `threshold * 4` | Number of recent commits to inspect for the per-(author, patch-id) loop-detection heuristic. Must be ≥ `loop_detect_threshold`. Larger values give better accuracy at the cost of a slightly slower `git log` query. |

Duration strings: a number followed by a unit suffix — `s`, `m`, `h`, or `d` (e.g. `"30d"`, `"12h"`, `"300s"`).

### `daemon.errors` sub-fields

The `errors` key (nested under the flat `daemon` section) is optional and tunes the error-ledger retention. It is the only setting the error registry has — display and delivery of errors live in consumer plugins (observe / Grafana), not here.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `retention_days` | int | `30` | On its hourly maintenance pass the daemon drops a whole incident from the error journal (`.runtime/errors.jsonl`) once it is closed and its last event is older than this window. An open or needs-operator incident is never dropped by age, and a closed incident with a recent last event keeps all its events. The same pass caps every incident at its first 10 and last 40 events, dropping the ones between; up to seven events more stay when they lie between: those its current opening began with, the last ones that recorded its kind, cause and severity, and the last one that opened it. |

### `daemon.rate_limit_guard` sub-fields

The `rate_limit_guard` key is optional and tunes the stop guard of every provider: the Claude subscription, a ChatGPT subscription and an API with a weekly limit (`lazy-core.expert-runtime-schema.md` § Providers). Every field defaults to the protective value, so a section without the guard is guarded too (`rate_limit_flag.resolve_config`).

| Field | Type | Default | Meaning |
|---|---|---|---|
| `enabled` | bool | `true` | Master switch. `false` and no spent or closed window holds this project's jobs, nor `/lazy-runtime.preflight`'s live probe; a refusal or an outage (`provider_holds`) still does. The readings its jobs take are still shared with the other projects of the account. |
| `on_allowed_warning` | bool | `true` | Whether a spent percent at or above the provider's `stop_at_percent` holds this project's jobs of that provider. |
| `on_rejected` | bool | `true` | Whether a window the provider has closed (`rejected`) holds this project's jobs of that provider. |
| `on_overage` | bool | `true` | Whether spend that has crossed into paid overage holds this project's jobs of that provider. |
| `stop_at_percent` | object | `{}` | `{"<provider>": <percent>}`, for example `{"claude": 97, "kimi": 80}`: the spent percent of any of the provider's windows at or above which this project starts no job of it. A number above 0 and up to 100; a provider with no key stops at 97. Projects of one account may set different values: the one with the lower value stops first and leaves the rest to the others. A changed value applies before the next job. A provider whose value has another shape starts no job until it is corrected; the jobs of other providers go on. |

A held provider holds only its own jobs: they stay queued with no attempt spent, and the jobs of every other provider, routines without a model and git sync go on. A provider whose spent percent is unknown, or an API with no weekly limit, is held only by a stop of its own, a refusal or an outage.

A routine's `run_when` (`lazy-core.routine-types-schema.md`) is asked earlier: it decides whether the routine queues a job, `stop_at_percent` whether a queued job starts. With the percent unknown a queued job starts, while a routine with `run_when` queues nothing.

What the host shares is the reading, not the stop. The records live outside any repository, under `${XDG_CACHE_HOME:-$HOME/.cache}/lazycortex/rate-limit/`:

- `readings/<window>--<account>.json` — the last reading of one window (`seven_day`, `five_hour`) of one subscription account, Claude or ChatGPT: `utilization`, `resets_at`, `overage_resets_at`, `status`, `is_using_overage`, `measured_at`, `writer`, `account`. Every job, live probe and `lazy-claude` stream stores every reading its frames carry, whatever the settings of its own project; a ChatGPT login is asked through `codex` at most once in 15 minutes per host. A reading never replaces one measured after it.
- `<window>--<account>.json` directly in the directory — a stop by the provider (`rejected` or paid overage). A daemon of an earlier version knows only these files and holds on any of them. A stop stands until its reset, or until a reading of the same window taken later says otherwise. An `allowed_warning` record there was written by an earlier version and holds nobody.

An API's spend is summed from its account's ledger instead (`lazy-core.expert-runtime-schema.md` § Providers).

Each project judges by its own guard settings, before the pump picks a job and before `/lazy-runtime.preflight`'s live probe. The pump defers the tick only when every queued job waits for its provider, without a halt and without an incident. A reading counts until its window resets. The `lazy-claude` wrapper has no settings: it always runs on the Claude subscription and holds at a fixed 97 percent.

The operator releases every provider early with `/lazy-runtime.recover`: its `recover resume` verb ends the terms in `provider_holds` and records the moment in `state.json` `rate_limit_released_at` (`lazy-core.state-schema.md`), whether or not the daemon is halted, and nothing measured before it holds this project any more. No other project is released and no shared record changes. The next reading at or above the boundary, and for an API the next session that is counted, holds the provider again. A halt of a reason other than `rate_limit` releases nothing.

### `daemon.git` sub-fields

| Field | Type | Description |
|---|---|---|
| `base_branch` | string | **Required.** The operator's base branch the daemon checks out and rides each iteration — no longer reset. Operator commits arrive via the pre-iteration fast-forward pull; routine output lands on this branch directly. |
| `remote_sync` | `"pull"` / `"pull_push"` | Optional. `"pull"` does pre-iteration fetch+ff-pull. `"pull_push"` additionally does fetch+rebase+push after routines run. Absent = no remote sync. |
| `worktree_root` | string | Optional. Repo-relative directory that holds per-job worktrees for `workspace: branch` jobs (see § 13). Default `".worktrees"`. `WorktreeTaskManager.create()` drops its own self-ignoring `.gitignore` into it the first time it materialises the directory, so in-tree worktrees stay untracked with no operator setup. |
| `worktree_bootstrap_cmd` | string | Optional, and read only from the local overlay `.claude/lazy.settings.local.json`: the pump runs it outside the sandbox, so a value in the tracked `lazy.settings.json`, which a job can write, is ignored. Shell command (`sh -c`) run inside every freshly created job worktree, after config provisioning and before the spawn, to rebuild the gitignored execution environment (venv and the like) a worktree does not materialise. Absent = no bootstrap. A non-zero exit fails the job (`transient`) before any spawn. Whatever new untracked paths the command produces (the diff between the worktree's untracked-path set before and after the run) are recorded automatically, exactly as git lists them, in a record file inside the worktree's private git directory, next to the paths `worktree_links` recorded; a private excludes file beside it holds the operator's global excludes plus one anchored literal line per recorded path, and git runs for the job — the agent spawn and the post-job dirty-tree check — with it as `core.excludesFile`. No `.gitignore` and no shared `info/exclude` is written, and both files die with the worktree — the operator never gitignores bootstrap artifacts by hand. A produced name holding a newline or carriage return, or an untracked listing that cannot be read, fails the job (`transient`). This covers only what the command itself creates: an artefact that appears later, during the spawn, still has to be ignored by the repository's own `.gitignore` / `.lazyignore` or it fails the post-job dirty-tree check like any other uncommitted change. `settings.local.json` / `lazy.settings.local.json` are already gitignored by install and are unaffected. |
| `worktree_links` | list | Optional. Repo-relative paths of gitignored execution environment (a venv, `node_modules`, …) that every freshly created job worktree carries from the primary checkout as links, created after config provisioning and before `worktree_bootstrap_cmd` runs. Absent or empty = nothing extra is carried. A path that is a symlink in the checkout arrives as a link pointing where the checkout's link points: an absolute target is copied as is, a relative one is resolved against the checkout link's own parent directory into an absolute target (no further link is followed); a real file or directory arrives as a link pointing at the checkout's path. A path absent from the checkout, or one the worktree already holds, is skipped. An entry that is not a string, or names no path inside the repository (empty, absolute, or climbing out with `..`), fails the job (`logical`) before any worktree is created; a link that cannot be created or recorded removes the worktree and fails the job the same way. The created links go through the same automatic recording `worktree_bootstrap_cmd` uses — the worktree's private byproduct record and excludes file — so they never count against the post-job dirty-tree check. `settings.local.json` / `lazy.settings.local.json` are always copied as regular files and are never listed here. A language plugin's install skill adds the environment its own runners need through the core `worktree-links-add` verb: `/lazy-python.install` a project venv kept inside the checkout, `/lazy-js.install` the project's `node_modules`. |
| `post_push_hook` | string | Optional, and read only from the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout: the daemon runs it outside the sandbox, so a value in the tracked `lazy.settings.json`, which a job can write, is ignored. Shell command run via `sh -c` (cwd = repo root) after each post-iteration push that actually advances `origin/<base_branch>`. Absent or empty = disabled. Fully isolated: non-zero exit, timeout, or spawn failure is journaled and never affects the tick. |
| `post_push_timeout_sec` | int | Optional. Wall-clock cap on the post-push hook process. Default `30`. On expiry the hook is killed and the timeout journaled. |
| `allowed_hooks` | list | Optional, and read only from the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout: a hook runs outside the sandbox, so a value in the tracked `lazy.settings.json`, which a job can write, is ignored. Operator git-hook filenames (`pre-commit`, `commit-msg`, …) allowed to run under the daemon. The daemon rebuilds `<git-common-dir>/lazy-hooks/` with a symlink per vetted name and points `core.hooksPath` at it through the environment, so a hook absent from the list never fires on a routine's commit. It builds the directory at startup and re-reads the list on every loop pass, rebuilding whenever the list changed, so an edit takes effect on the next pass without a restart. Absent or empty = no operator git hook runs under the daemon; the operator's own sessions are untouched. |

`base_branch` and `remote_sync` are seeded by `lazy-core.install` from the checkout itself — the current branch, and `"pull_push"` when an `origin` remote exists. The block is written only when absent or `null`, so a hand-tuned one survives re-installs; `post_push_hook` is never seeded. A repo whose `git` block stays `null` is a `lazy-core.audit` D3 finding — the block is what routine commits ride, under a daemon or under a manual tick alike.

**Pre-iteration ops** (when `daemon.git.remote_sync` is `"pull"` or `"pull_push"`):

1. `git checkout <base_branch>` (plain checkout — NOT `-B`; the base branch is never reset to HEAD).

   A commit that tracks a file rights are read from is never taken or pushed (`lazy-core.state-schema.md`, `rights_file_in_commit`).
2. `git fetch origin <base_branch>`.
3. Compare `HEAD` against `origin/<base_branch>` via `merge-base`:
   - **In sync** (HEAD == origin/base_branch) → no-op.
   - **Local-ahead** (origin is an ancestor of HEAD) → no-op; unpushed local commits will be pushed by the next post-iteration ops.
   - **Remote-ahead** (HEAD is an ancestor of origin) → `git merge --ff-only <the checked commit>` (absorbs operator commits).
   - **Diverged** (both sides have commits the other doesn't; typically the daemon restarted between a commit and its push), `remote_sync: "pull_push"` → the unpushed local commits are rebased onto `origin/<base_branch>` and the tick goes on; the post-iteration ops push them. A content conflict discards them exactly as in the post-iteration ops below, and the tick goes on. A rebase that does not start or stops without a content conflict halts with `reason: git_rebase_not_started`. This pre-iteration step rebases and discards nothing when a halt stands, on a manual tick, while a tracked file carries an uncommitted change, while a barred job's commit waits for the operator, or while a killed pump's job may still be running: the iteration goes on with the local commits as they stand, publishes nothing and writes no halt for the divergence, and a later iteration replays them once the reason is gone.
   - **Diverged**, `remote_sync: "pull"` → halt with `reason: git_pull_diverged`. The daemon publishes nothing in this mode, so the local commits are the operator's to place; requires `/lazy-runtime.recover`.

**Post-iteration ops** (when `daemon.git.remote_sync` is `"pull_push"`):

The publish runs once at the end of the tick and, before that, immediately after every routine whose run moved `HEAD` — so a routine's commits are on origin before the next routine starts, and a later routine's conflict can discard only its own commits. A routine that left the tree dirty is not published: the dirty-tree halt (`lazy-core.state-schema.md` § 10) comes first.

A retry loop (max 3 attempts):

1. `git fetch origin <base_branch>`.
2. Compare HEAD vs `origin/<base_branch>`:
   - **Equal** → nothing to push; exit.
   - **Local-ahead** (origin is ancestor of HEAD) → fast-forward `git push origin <base_branch>`. On race (push refused because origin moved between our fetch and our push), retry.
   - **Diverged** → `git rebase origin/<base_branch>`. On a content conflict (git left an unmerged path), `git rebase --abort && git reset --hard origin/<base_branch>` — every unpublished commit is discarded, whoever authored it, merges included. Before the reset one journal record (§ 6) names what goes: `discarded_tip`, `discarded_commits` and `restore_command`; when it cannot be written, nothing is discarded and the daemon halts with `reason: git_rebase_not_started`. The side effects of the discarded commits are wound back: every expert job consumed since the last publish loses its `CONSUMED` marker again (the unpushed-consume record, `lazy-core.state-schema.md` § 9) so the next collector lands it anew, and every `git_watch.<name>.last_seen_sha` no longer reachable from the new `HEAD` is rewound to the merge-base so the routine rescans from the last published commit. Exit cleanly (NO halt); a git-watch routine re-runs on its next tick, an interval routine at its next interval. On clean rebase, push; on race, retry. A clean rebase also rewinds to the merge-base every `last_seen_sha` that sat on a rebased commit, since the commit has a new hash: the routine sees the operator's commits and may see a rebased commit twice. The cursor of a routine whose `repo_dir` names another checkout is never touched. A rebase that did not start, or stopped without an unmerged path (an untracked file in the way of a later commit, a commit git could not create), is undone and halts with `reason: git_rebase_not_started`, the commits kept.

**Post-push hook** (when `daemon.git.post_push_hook` is set in the local overlay): immediately after either successful push above (fast-forward or post-rebase), the daemon runs the configured command via `sh -c` with cwd = repo root and five env overrides: `LAZY_PUSH_REPO` (absolute repo path), `LAZY_PUSH_BRANCH` (the pushed branch), `LAZY_PUSH_REMOTE` (`origin`), `LAZY_PUSH_OLD_SHA` (the `origin/<branch>` tip before the push), `LAZY_PUSH_NEW_SHA` (local HEAD after the push — re-read after any rebase). The hook does NOT fire when nothing was pushed: in-sync ticks, the already-published fallthrough, and the rebase-conflict discard all skip it. Hook failures (non-zero exit, timeout past `post_push_timeout_sec`, spawn errors) land in the runtime journal as a `_post_push_hook` record and never halt, retry, or fail the tick.

After the third failed push attempt, halt with `reason: git_push_failed`.

Any other git failure during pre-iteration or post-iteration ops halts with `reason: git_remote_unavailable` when stderr names an unreachable remote (network unreachable, could-not-resolve-host, remote read failure), and with `reason: git_local_failed` otherwise — a purely local failure (a held `index.lock` past the retry backoff, a bad ref, permission on the checkout) never blames the remote. A transient `index.lock` race is retried in place before it can halt at all.

The daemon rides the operator's base branch directly rather than a perpetual daemon-exclusive branch: operator commits flow in every tick via the pre-tick fast-forward pull, and routine output lands on the base branch and is pushed by the post-tick ops. Operator pushes from a second machine coexist safely — they are absorbed by the pre-tick pull or rebase, or by the post-tick rebase. Because the pre-tick checkout is plain (never `-B`), it does not reset the branch and does not clobber operator history.

### Example `daemon` + `routines` sections

The daemon reads two flat top-level sections — `daemon` and `routines`. Each carries its own `_version`. There is no nested wrapper object; `lazy_settings.load_section` reads each section directly off the top-level JSON keys.

```json
{
  "daemon": {
    "_version": 4,
    "supervisor": {
      "dev_mode": false
    },
    "git": {
      "base_branch": "main",
      "remote_sync": "pull_push"
    },
    "polling_interval_sec": 5,
    "cleanup_completed_after": "7d",
    "cleanup_failed_after": "30d",
    "cleanup_dead_after": "7d",
    "stream_idle_timeout_sec": 900,
    "stream_max_retries": 3
  },
  "routines": {
    "_version": 7,
    "lazy-expert.pump": {
      "interval_sec": 5,
      "timeout_sec": 1800,
      "priority": 100,
      "command": ["lazycortex-core", "expert-pump-once"]
    },
    "lazy-runtime.doctor": {
      "interval_sec": 3600,
      "timeout_sec": 60,
      "priority": 30,
      "ignore_halt": true,
      "command": ["lazycortex-core", "doctor-tick"]
    },
    "my-plugin.nightly-sync": {
      "interval_sec": 3600,
      "command": ["lazycortex-core", "runtime-gc"],
      "timeout_sec": 120
    }
  }
}
```

### `daemon.supervisor` block fields

The `supervisor` key (nested under the flat `daemon` section) is optional, is read only from the local overlay `.claude/lazy.settings.local.json` — a block in the tracked `lazy.settings.json` is ignored, because the unit it renders runs outside the sandbox and a job can write the tracked file — and records install-time choices about how the supervisor unit (launchd plist / systemd service) was rendered. The daemon process itself does not read this block — the core `daemon-unit sync` verb reads `login_shell` and `env_files` from it when it (re-)renders the unit, and `start_at_boot` to choose the unit, called by `/lazy-core.daemon-setup` and by `/lazy-core.install` Step 13.6.

| Field | Type | Default | Description |
|---|---|---|---|
| `dev_mode` | bool | absent | Set by the operator, never by a skill: `true` runs the daemon from the checkout's plugin sources; absent, or any value other than the literal `true`, runs it from the installed plugins, whatever plugin sources the checkout carries. Only with `true` does `daemon-unit sync` invoke `lazy.runtime.sh` with `--dev-mode`. The shim then scans `<repo-root>/plugins/claude/*/.claude-plugin/plugin.json` and injects one `--plugin-dir <plugin-root>` per match before the runner's positional repo-root. The runner consults those paths first and falls back to the plugin cache. Useful when this repo IS the authoring vault for the plugins the daemon needs — local source edits take effect without a `/plugin update` cycle. |
| `login_shell` | bool | `false` | When `true`, the rendered supervisor invokes `lazy.runtime.sh` with `--login-shell`. The shim re-execs itself through a login shell (`$SHELL -lc`, default `/bin/zsh`) so the daemon inherits the operator's login environment (`.zprofile` / `.zshrc` → `CLAUDE_CODE_OAUTH_TOKEN` + full PATH). See § Headless hosts below. |
| `env_files` | `[string]` | `[]` | A list of env-file paths. Each is rendered as a `--env-file <path>` flag on the shim invocation; the shim sources each (`set -a; . <path>; set +a`) so its exported vars reach the runner → daemon → `claude`. A leading `~` is expanded by the shim. Surgical alternative to `login_shell` when only a token file is needed, not a full login PATH. |
| `start_at_boot` | bool | absent | macOS only, ignored on Linux. The literal `true` runs the daemon as a system service, `/Library/LaunchDaemons/com.lazycortex.runtime.<REPO_ID>.plist` with `UserName` set to the operator, which starts at boot without a login; anything else runs it from `~/Library/LaunchAgents`, which starts at login. Written by `/lazy-core.daemon-setup`. See § Start at login or at boot below. |

`LAZYCORTEX_PYTHON` — absolute interpreter derived by `/lazy-core.daemon-setup` and exported by the supervisor unit to the shim, which starts the runner through it. It lives nowhere but the unit file: an interactive session runs skills and hooks as `"${LAZYCORTEX_PYTHON:-python3}"` and resolves `python3` from its own `PATH`.

`dev_mode`, `login_shell`, `env_files`, and `start_at_boot` are install-skill state, not runtime config — changing them in `lazy.settings.local.json` does NOT affect the running daemon. To apply a change, re-run `/lazy-core.daemon-setup` (or `/lazy-core.install` from another checkout of the project on this host): `daemon-unit sync` re-renders the unit and reloads the supervisor when the unit changed. While an expert job runs, a due change is put off: the verb reports `<kind>-deferred`, touches `.runtime/daemon-reload.pending`, and the daemon runs the sync itself between passes once the job has ended.

### Start at login or at boot (macOS)

- **Who changes the unit**: the unit started at login is written and loaded by `daemon-unit sync`. The one started at boot needs a password, so `sync` only reports `launchd-awaiting-operator` with the exact `operator_command` and `daemon_loaded`, leaves the running daemon alone, and never calls `sudo`.
- **What makes it stale**: a different value in the plist — an option of this block, a changed template, an interpreter that is gone. A plugin update alone does not: the shim finds the installed version itself, comments and layout do not count, and an interpreter that still works is kept unless the operator pins another one.
- **One daemon per checkout**: the command takes the old unit down and removes its file before the new one is loaded, in either direction. While a system unit is installed or loaded, `sync` never loads the other one. A move that broke off is completed by running the command again.
- **Environment**: the plist names `HOME`, `USER`, `LOGNAME` and the `PATH` launchd gives a login service. `SSH_AUTH_SOCK` exists only after a login.
- **Logs**: the service's own shell opens `launchd.out.log` and `launchd.err.log`; the plist carries no `StandardOutPath`, since a job can write that folder and launchd starts the service as root.
- **Restart**: `daemon-unit restart` needs no password; it ends the operator's own process and `KeepAlive` starts it again.
- **Not available before a login**: the login keychain, `ssh-agent`, apps of the login session such as Dropbox, and with FileVault on the disk itself. macOS may also refuse the service its protected folders.

### Headless hosts: giving the daemon a login environment

launchd and systemd `exec` the shim directly — not through a login shell — so the daemon does not run the operator's `.zprofile` / `.zshrc`. On an interactive box this is invisible (the operator's own shell already exported everything), but on a headless host the daemon spawns `claude -p` with no `CLAUDE_CODE_OAUTH_TOKEN` (→ "Not logged in") and an incomplete PATH (→ `claude` may not resolve). The environment the shim sets up flows all the way down: shim → runner → daemon → `expert-pump` `claude` spawn and routine commands all inherit it.

Two opt-in remedies, both off by default (absent → byte-identical to the historical behaviour):

- `supervisor.login_shell: true` — full login-equivalent environment (token **and** PATH), host-agnostic, no personal paths in plugin code. This is the minimally-sufficient fix for both symptoms.
- `supervisor.env_files: ["~/.claude/.env"]` — sources just the named file(s); fixes the token without a full login PATH. Combine with `login_shell` when both a custom env file and a login PATH are wanted.

Edge: under launchd `$SHELL` is often unset, so the shim falls back to `/bin/zsh` (present on macOS); the chosen login shell must exist and read the dotfiles that export the token.

---

## 3. `routines` block fields

Each key under `routines` is the routine name (dot-namespaced, e.g. `lazy-expert.pump`). The value is:

| Field | Type | Required | Description |
|---|---|---|---|
| `interval_sec` | int | yes (interval types) | How often to run this routine (in seconds). Required for `subprocess`, `inbox`, `git`, `md-scan`; `schedule` uses `cron` instead (see `lazy-core.routine-types-schema.md`). |
| `command` | array of strings | one of `command` / `expert`+`request` | `[<plugin-name>, <args>...]`, or in the local overlay `[<program>, <args>...]` (see § 4). Which file may hold which command: `lazy-core.routine-commands.md`. A routine sets EITHER `command` OR `expert` + `request`, never both, never neither. |
| `expert` | string | one of `command` / `expert`+`request` | Expert name. When set, `request` is also required. The mutually-exclusive alternative to `command`. |
| `request` | string \| object | with `expert` | Request template dispatched to `expert`. Required whenever `expert` is set; ignored when `command` is used. |
| `timeout_sec` | int | no | Per-run timeout. Default: 300 seconds. On `lazy-expert.pump`: the session limit of every expert without its own `timeout_sec`; the daemon waits for the pump by the longest session limit plus 60 s (`lazy-core.settings-schema`, the `timeout_sec` field of an expert). |
| `provider`, `model`, `run_when` | string, string, array | no | Where the jobs the routine queues run, and the spend conditions under which it queues any (`lazy-core.routine-types-schema.md`). Refused on `lazy-expert.pump`. |

A routine is considered due when `now - last_run >= interval_sec`. If the daemon was down, overdue routines run on the first iteration after restart — there is no skip-if-late logic.

The `command` / `expert`+`request` choice is the EITHER/OR dispatch contract enforced uniformly across every routine type by `validate_routine_entry` — see `lazy-core.routine-types-schema.md` for the per-type required/optional field split.

---

## 4. Plugin resolution

The first element of `command` is a plugin name, or, when no such plugin exists, a program (`lazy-core.routine-commands.md` § 4). The daemon (`resolve_command` in `routine_commands.py`) resolves a plugin name at runtime to `<root>/bin/<plugin>`, where `<root>` is found in this order:

1. A dev-plugin directory registered via `--plugin-dir` / `LAZYCORTEX_PLUGIN_DIRS` whose manifest names the plugin, when one exists.
2. Otherwise the `installPath` of the highest-version `<plugin>@<marketplace>` record in Claude Code's install registry, `~/.claude/plugins/installed_plugins.json`, among the records made for the whole user (`scope: user` / `managed`) or for the main checkout of the daemon's repo (`scope: project` / `local` with that `projectPath`); a record made for another project is never used. The lookup is `plugin_locator.installed_plugin_root`. Versions are compared numerically component by component — the dotted version is split on `.` and each numeric component becomes an integer, so `10.0.0` outranks `9.1.1`; string comparison is never used. The plugin cache (`~/.claude/plugins/cache/`) is never walked: it keeps every version ever installed, so its newest directory is not necessarily the one this machine has enabled.
3. Assert `<root>/bin/<plugin>` exists; otherwise the routine fails with `FileNotFoundError`.

**Always-installed semantics**: no pin syntax. The daemon always runs the version the install registry records for the plugin.

### No plugin update inside a daemon checkout

The runtime never updates a plugin itself, and the daemon checkout gets a new plugin version only through rollout. Claude Code updates plugins on its own when a session starts, and every expert job is such a session, so the daemon checkout turns that pass off in its gitignored `.claude/settings.local.json` — the `local` scope every job loads:

- `env.DISABLE_AUTOUPDATER` is `"1"`: Claude Code skips the whole update pass.
- `env.FORCE_AUTOUPDATE_PLUGINS` is absent: it would turn the pass back on for plugins.
- Every marketplace the tracked `.claude/settings.json` declares under `extraKnownMarketplaces`, and every one the local file already declares, has `autoUpdate: false` there. A marketplace the local file lacks is copied from the tracked entry, so its `source` stays; an entry already there keeps its other keys. Each copy follows the tracked entry (`lazy-core.settings-schema.md`).

`"${LAZYCORTEX_PYTHON:-python3}" <core-cli> autoupdate-lock --repo-root <repo>` (`<core-cli>` is the core plugin's `bin/lazycortex-core` file, run through the interpreter) writes these keys and keeps every other key of the file and its order. It writes only in the daemon checkout — the checkout `daemon.run_here` names for this host — and changes nothing anywhere else, so an interactive working copy keeps updating as before. It prints one JSON line `{"status", "path", "changed", "unfixable"}`, `status` one of `locked` (it wrote `changed`), `unchanged`, `not-daemon-checkout`. A local file that is not a JSON object is refused with `{"status": "error", "path", "error"}` and exit 1, and nothing is written. `--check` writes nothing and prints `{"status", "path", "missing", "unfixable"}`, `status` `locked`, `unlocked` (exit 1) or `not-daemon-checkout`. `unfixable` names `env.FORCE_AUTOUPDATE_PLUGINS` when the tracked `.claude/settings.json` sets it: the verb never writes a tracked file, so the operator removes it there.

The expert pump runs the verb's write before every job, beside the sandbox rebuild; a failure leaves the job queued. `/lazy-runtime.preflight` reports a daemon checkout without the lock as `fail`, and `/lazy-core.doctor` and `/lazy-core.daemon-setup` write it.

---

## 5. Retry policy boundary

**The runtime daemon does not retry plain routine commands.** If a routine exits non-zero, the daemon logs the result and moves on. No automatic backoff or re-schedule.

`expert-pump-once` processes AT MOST ONE Claude spawn per invocation; transient Claude failures (non-zero exit, missing `response.json`) and a session stopped at a limit with retries left (`time_limit_max_retries`, `budget_max_retries`) leave the job in `READY+ERROR` state, and the next pump tick retries it from scratch. There is no in-loop retry inside pump — retry granularity is one Claude attempt per pump tick (= every `interval_sec` seconds, default 5s).

Plugin authors writing their own routine commands are responsible for their own retry and backoff logic.

**Working-tree protection (`lazy-core.state-schema.md` § 10) is a separate invariant from retry.** A routine that leaves the working tree dirty is halted permanently — no retry, no backoff, no re-schedule. The operator must run `/lazy-runtime.recover` before any routine fires again.

---

## 6. Where logs land

Each routine result is appended as a JSON line to:

```
<repo>/.logs/lazy-core/runtime/<YYYY-MM-DD>.jsonl
```

Dates are UTC. A new file is created each calendar day; no rotation beyond daily files.

Per-routine record shape:

```json
{
  "ts": 1746230400.0,
  "name": "lazy-expert.pump",
  "exit": 0,
  "duration_sec": 1.23,
  "stdout_tail": "...",
  "stderr_tail": "...",
  "error": "timeout"
}
```

`error` is present only on exception-level failures (timeout, resolve failure, unexpected exception). `exit` is `-1` on those failures; `stdout_tail` / `stderr_tail` may be absent. `error` is absent on normal subprocess completion (even if exit != 0).

The record written before a sync step (`_git_pre` or `_git_post`) discards unpublished commits carries three more fields: `discarded_tip` (full hash of the local tip), `discarded_commits` (one `{"sha", "author", "subject"}` object per commit origin did not have) and `restore_command` (`git branch discarded-<hash prefix> <discarded_tip>`, runnable as is while git still keeps the unreferenced commits).

A tick that did nothing is not journaled. Every routine runs every few seconds, so recording quiet ticks would add thousands of identical lines a day and bury the ones that matter. A tick is quiet when it exited zero, reported no error, ran under 1.5 s, and reported no dispatched work — whether that count arrives as a `dispatched_count` result field or inside the stdout tail. Metrics still count the tick, so rates and latencies stay complete.

**Supervisor captures.** On macOS the unit redirects the daemon's stdout and stderr to `.logs/lazy-core/runtime/launchd.out.log` and `launchd.err.log`. Neither carries a date, both are held open for the life of the daemon, and nothing else writes them, so the hourly sweep trims a capture in place once it passes 1 MB, keeping the last 256 KB from the first whole line onward. Deleting them instead would leave the supervisor writing to an unlinked inode while the visible file stayed empty. On Linux the unit has no file redirect — stdout and stderr go to the systemd journal, which journald rotates.

---

## 7. Public API

**Adding a routine from Python:**

```python
from routine_types import register_routine
# Legacy subprocess shape (still supported)
register_routine(repo, "my-plugin.task", command=["my-plugin", "run-task"], interval_sec=5)
# Typed cfg shape (required for inbox / schedule / git — see lazy-core.routine-types-schema.md)
register_routine(repo, "docs.inbox", {
    "type": "inbox",
    "inbox_dir": ".inbox/docs/",
    "expert": "doc-ingester",
    "request": {"role": "process", "file": "{file}"},
    "interval_sec": 5,
})
```

Both call shapes go through `routine_types.validate_routine_entry` before write — bad cfg raises `RoutineConfigError` at the boundary. Or use the `lazy-routine.register` skill (interactive wizard, which picks the file). `register_routine` always writes the tracked file, so its command must be a declared one.

**Removing a routine:**

```python
from routine_types import unregister_routine
unregister_routine(repo, "my-plugin.task")
```

Or via the `lazy-routine.unregister` skill.

Both helpers are idempotent and use the atomic write path in `lazy_settings.py`.

### Personal-overlay file (`lazy.settings.local.json`)

`lazy_settings.py` reads a two-file stack, mirroring Claude Code's own `settings.json` / `settings.local.json` semantics:

| File | In git | Owns |
|---|---|---|
| `.claude/lazy.settings.json` | tracked | shared, team-visible config — `routines`, `experts`, `daemon`, `agent_models`, etc. |
| `.claude/lazy.settings.local.json` | gitignored | per-machine / personal overrides applied on top of the tracked file |

**Read semantics** — `lazy_settings.load_section(path, key)` returns the merged view: tracked content with the sibling `.local.json` overlay deep-merged on top, per Claude Code's rules.

| Value shape | Merge behaviour |
|---|---|
| scalar (`interval_sec`, `git_author`) | local replaces tracked |
| array (`aspects[]`, `additionalDirectories[]`) | union with dedupe — tracked order first, novel local entries appended |
| object (`experts`, `routines`, nested dicts) | recursive deep merge with the rules above |

`_version` is sticky to tracked — migration ladders never run against the local file, and any `_version` field in the overlay is ignored.

**Write semantics** — `save_section(...)` writes **only** to the tracked file. The local overlay is written only on an explicit request — `settings-get` / `settings-set --scope local`, which a plugin's migration verb uses to migrate the overlay's own keys; nothing else writes it, and the operator otherwise edits it by hand. Callers that perform a load → modify → save round-trip on a single layer (e.g. `register_routine`, `unregister_routine`) call `load_tracked_section(...)` instead of `load_section(...)` to avoid leaking overlay entries into the shared tracked file.

**Read-only inspection** — `load_local_only_section(path, key)` returns just the overlay's view of one section (or `{}` when the file is absent). Used by diagnostics and audits.

**Gitignore** — `bootstrap_lazy_settings_local_gitignore` (invoked by `/lazy-core.install` Step 7) ensures `.claude/lazy.settings.local.json` is listed in the consumer's `.gitignore`. No directory is created — the file is opt-in.

---

## 8. Routine types

**Extracted — see `lazy-core.routine-types-schema.md`.** The five `type` values (`subprocess`, `inbox`, `schedule`, `git`, `md-scan`), their required and optional fields, the common keys every type accepts (`priority`, `protocol` / `protocols`, `ignore_halt`, `hooks_enabled`, `git_author`, `provider`, `model`, `run_when`, `can_commit_in_repo`), the per-type dispatch sub-shapes, and the composite `filter` block all live in that sibling. Read it when registering, validating, or debugging a `routines[<name>]` entry; the rest of this file needs none of it.

---

## 9. State persistence

**Extracted — see `lazy-core.state-schema.md`.** The `<repo>/.runtime/state.json` schema (`last_run`, `git_watch`, `daemon_halted`, `provider_holds`), the thirteen halt reasons with their recovery paths, the unpushed-consume record, and what survives a daemon restart all live in that sibling, next to the halt invariants of § 10 that write them. Read it when a daemon is halted, or when reasoning about state that outlives a restart.

---

## 10. Working-tree protection and halt invariants

**Extracted — see `lazy-core.state-schema.md`.** Which conditions halt the daemon, the per-job attribution of a dirty-tree halt, why a post-tick rebase conflict is a discard rather than a halt, and the single recovery entry point live in that sibling, beside the § 9 schema they write into. Read it when judging whether a routine may leave the working tree dirty.

---

## 11. Expert runtime contract

**Extracted — see `lazy-core.expert-runtime-schema.md`.** How the runtime configures one expert spawn — commit rights, hermetic MCP servers, settings sources and lazycortex hooks, `workspace: branch` and its linked worktree, the filesystem sandbox, and foreign providers — lives in that sibling. Read it when wiring an `experts[<name>]` entry. It is not `lazy-core.expert-runtime-contract.md`, which is the prompt text the expert agent itself receives at spawn.

---

## 12. Metrics

**Extracted — see `lazy-core.metrics-schema.md`.** The `daemon.metrics` settings block, multi-daemon port allocation on one host, the closed metric and label vocabulary, and how to ship the endpoint to a Prometheus + Grafana stack live in that sibling. Read it when turning metrics on, or when reading a metric name off a dashboard.

---

## 13. Job worktrees

Isolated expert jobs (`workspace: branch` — see `lazy-core.expert-runtime-schema.md` § Workspace) run inside linked git worktrees under `<repo>/<worktree_root>/job-<job_id>/`, owned by `WorktreeTaskManager` in `bin/worktree_tasks.py` and driven synchronously by the pump inside one `_process_one` run. The manager never merges, never opens pull requests, and keeps no registry — reintegration is the coordinating dispatcher's business, and a worktree lives exactly as long as the pump run over its job.

The retired routine-side path (`isolate: true` routines, `allow_merge`, `max_concurrent_tasks`, the `worktree_tasks` registry in `state.json`) is gone: those settings keys are ignored with a stderr warning when present, and `lazy-core.doctor` / `lazy-core.autocheckup` offer the prune.

### Sweep

On the same hourly cadence as runtime-log cleanup, `mgr.sweep()` runs `git worktree prune` and force-removes every directory under `worktree_root` — each one is an orphan left by a crashed pump run, since a live worktree exists only inside one synchronous run of the serial main loop.

---

## 14. Daemon self-restart on own code change

The daemon watches its own loaded `.py` source and restarts at an iteration boundary when that source changes — so a `/plugin update` (or a dev-vault source edit under `--dev-mode`) takes effect without a manual restart. Owned by `CodeFingerprint` in `bin/code_fingerprint.py`.

- At `run()` startup the daemon snapshots the hashes of every loaded module whose file lives under a watched plugin root. Watched roots are the `--plugin-dir` source trees in `LAZYCORTEX_PLUGIN_DIRS` (the variable never carries a cached version — a cached install never changes in place, and a `/plugin update` lands a new version directory that the newer-runner check picks up) plus the running module's own parent directory.
- After each iteration (and only when the daemon is not halted), the fingerprint is re-checked. A change is acted on **only once it is stable across two consecutive observations**, so an in-flight half-written update never triggers a premature restart.
- On a stable change the daemon logs `restart: own code changed` and restarts:
  - Under a supervisor (`LAZYCORTEX_SUPERVISED=1`, exported by the launchd plist / systemd unit) → clean `SystemExit(0)`; the supervisor relaunches the process with fresh code. The systemd unit uses `Restart=always` (not `on-failure`) so the clean exit-0 still relaunches; launchd's `KeepAlive` relaunches on any exit.
  - Unsupervised → `os.execv` replaces the process image with a fresh interpreter.
- The restart happens at the iteration boundary, after any commit has landed and outside the halt path (except the self-lifting `rate_limit` halt, where restarting is allowed), so it never interrupts mid-commit work or masks a halt the operator still needs to recover from. A worktree left by an interrupted job (§ 13) is collected by the next hourly sweep.

---

## 15. `external_dirs` — externally-sourced working directories

**Extracted — see `lazy-core.state-schema.md`.** The two-layer `external_dirs` declaration, the per-path status and ignore verdicts, the inbox-collision halt, and the `daemon.run_here` gate live in that sibling. Read it when a checkout's working directories are symlinked in from outside the repository, or when deciding which machine drives a project's daemon.
