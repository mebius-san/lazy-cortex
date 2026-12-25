---
chapter_type: walkthrough
summary: "Bootstrap the per-repo runtime daemon, then recover it with /lazy-runtime.recover from any of its halt reasons."
last_regen: 2026-12-25
diagram_spec:
  - anchor: "Install and daemon setup"
    request: "Sequence diagram: User runs /lazy-core.install, which writes .claude/bin/lazy.runtime.sh + lazy.settings.json[experts] + flat daemon and routines sections with daemon.enabled false and never touches the daemon; then runs /lazy-core.daemon-setup, answers yes to enabling the daemon and to driving it from this checkout, and the skill installs the supervisor unit."
    kind_hint: sequence
  - anchor: "Daemon start and polling"
    request: "Sequence diagram: The daemon starts (supervisor unit or .claude/bin/lazy.runtime.sh) and polls .experts/.jobs/ on interval, user checks .runtime/state.json for a recent last_run."
    kind_hint: sequence
  - anchor: "Dirty-tree halt and recovery"
    request: "Sequence diagram: Working tree goes dirty, daemon writes daemon_halted to .runtime/state.json, user runs /lazy-runtime.recover, skill shows halt context, user picks a cleanup mode (commit/stash/discard), skill clears daemon_halted, daemon resumes on next iteration."
    kind_hint: sequence
source_skills:
  - lazy-core.install
  - lazy-core.daemon-setup
  - lazy-runtime.recover
source_sha: 015d8403f1e31751008539a30ba74ba01e4cac43
surface_sha: 3122d20a52f607af9dfed00d60da80fbda1c92f0c220a199486ea9a1283f18e9
---
# How do I bootstrap the runtime daemon and recover it if it halts?

The expert runtime gives you a serial, per-repo daemon that drains a job queue and runs registered plugin routines. Getting from zero to a daemon that runs in the background is a short journey: install the runtime layer, enable the daemon and its supervisor, confirm every registered expert is actually launchable, confirm the daemon is polling, then know how to unblock it if it halts — from a dirty working tree, a failed remote sync, a local git failure, a rebase that cannot go through, a repeating bot commit, two checkouts sharing one inbox, a routine config gone invalid, a settings value a routine's own CLI rejects, a provider refusing requests or a network outage a pause can cure, or a job barred from committing that committed on your checkout anyway.

## Outcome

After completing this walkthrough you have a running runtime daemon that polls for expert jobs and registered routines on a regular interval, confidence that its registered experts will actually launch when a routine dispatches them, and a working recovery path for every halt reason the daemon can raise, plus a way to release a queue the rate-limit flag defers without any halt.

## What you need

- `lazycortex-core` enabled in `~/.claude/settings.json` and the plugin cache populated (run `/plugin update lazycortex-core@lazycortex` if you have not already).
- A git repository — the runtime is project-scoped and writes state under `.runtime/` and journal logs under `.logs/lazy-core/runtime/`.
- Python 3.12 or later — the daemon and all runtime scripts are Python. `/lazy-core.install` probes `python3`, then `python`, then `py -3` and takes the first that qualifies; with none, it stops with one line naming how to install it for your platform and asks you nothing.

## The journey

### Step 1 — Install the runtime layer

Run `/lazy-core.install` inside the repo. Install seeds the whole runtime layer unconditionally, on every run — routines, `.experts/`, the expert registry, the spawn sandbox, and the flat `daemon` and `routines` settings sections all land whether or not a background daemon ever runs. Install never touches the daemon: it seeds `daemon.enabled` as `false`, asks no daemon question, and installs no supervisor unit. The one daemon-related thing it does on its own is remove a stray supervisor unit found on a checkout the project does not name as its driver. The install's full sequence — what it writes to `lazy.settings.json`, the expert-discovery scan, the expert-spawn sandbox, the git-guard flags it seeds (`git.enabled`, `git.pathspec_enabled`, `git.mutex_enabled`), and the `.gitattributes` LF line-ending pin it writes on every run — is covered in the **Install, audit, and maintain lazycortex-core** block chapter; work through the steps there before continuing here. Come back once install has finished.

Install also derives the `daemon.git` block for you rather than asking: `base_branch` is the branch the checkout is on, and `remote_sync` is `"pull_push"` when the checkout has an `origin` remote, so the daemon's commits reach other clones. A checkout without `origin` gets `base_branch` alone and never pushes; a hand-tuned block is never overwritten on a re-run. On a detached `HEAD` the block is skipped (`skipped-no-branch`) — check out a branch and re-run install.

If the interpreter that qualified is not `python3`, install records it for this machine and then stops, asking you to restart Claude Code and re-run `/lazy-core.install` — the recorded setting only reaches new sessions.

If this repo declares externally-sourced working directories (e.g. a shared inbox it does not carry in git) via `external_dirs.paths`, install resolves them as part of its run. On a fresh checkout it asks once where they live on this machine and remembers the answer for every future run. After linking them it checks that git cannot see the links, and offers to append the missing ignore lines to `.gitignore` — accept, because links left visible keep the tree dirty and a daemon on this checkout halts with `uncommitted_changes` on its first tick.

One more daemon-related repair install keeps: when the project's daemon is enabled and runs from a different checkout on this host, install brings that checkout's gitignored sandbox and permission files current, and refreshes its supervisor unit through the same unit-sync step `/lazy-core.daemon-setup` uses. It never writes that checkout's tracked files, and it never touches the metrics endpoint. If the map names a checkout that is not a git clone yet, install warns you to clone the project there (outside Dropbox) and re-run it; if the daemon runs on another machine, install only prints a line telling you to run `/lazy-core.setup` in that machine's checkout, and changes nothing there.

With the runtime layer in place, decide how you want it driven:

- **By hand, no background process** — run `/lazy-runtime.tick` whenever you want the due routines and job queue processed once; it uses the same primitives and the same serial order a daemon would. Nothing further to set up — skip to Step 3.
- **A background daemon that polls on its own** — continue with Step 2.

### Step 2 — Enable the daemon and install its supervisor

Run `/lazy-core.daemon-setup`. This is the one skill that owns the daemon, and you run it rarely — once per project, or when you move the daemon to another machine or checkout. It stops with a pointer back to `/lazy-core.install` if the repo has no `daemon` section yet. It walks these gates, each answer recorded in the tracked `<repo-root>/.claude/lazy.settings.json` and read first on the next run — a question returns only while nothing is on record:

- **Enable the daemon.** While `daemon.enabled` is `false` it asks whether a background daemon should supervise this project. Answer no and nothing is written and it stops there; routines keep running through `/lazy-runtime.tick`, and a later run asks again because the flag is still `false`.
- **Pick the driving checkout.** It asks whether this checkout on this machine drives the daemon and records the answer in `daemon.run_here`, a map from hostname to checkout path. Answer no and it records an empty map: no supervisor starts anywhere until a checkout is named. A machine or checkout the map already names is not asked again, and a map left in an old boolean or bare host-list shape is replaced by the answer. A machine or checkout the map does not name gets no supervisor, and the daemon refuses to start there. When the map names a different checkout for this machine, the skill does not ask: it prints the path the map names and removes this checkout's own supervisor unit, since a unit for a checkout that must not run here keeps a duplicate daemon alive. Re-pointing the map is a deliberate edit you make yourself. **The checkout you name must be a git-only clone outside Dropbox** — the daemon refuses to start in any checkout whose resolved path has a component named `Dropbox`, starting with `Dropbox` (`Dropbox (Personal)`, `~/Library/CloudStorage/Dropbox…`), or ending in ` Dropbox` (`Acme Dropbox`), printing a one-line refusal and recording a `dropbox_denied` incident instead of ever attempting to run — see **After you're done** below for the fix if your working checkout already lives on Dropbox.
- **Inbox ownership guard.** Before any supervisor exists, it refuses to go on when two checkouts would end up driving the same physical inbox directory — the duplicate imports are not automatically reversible. It names the other checkout and tells you the two projects' `daemon.run_here` maps must not both name a checkout on this host. Which checkout drives a shared inbox is your decision; the skill never resolves it for you. A checkout the map does not name skips this check, since the daemon already refuses to start there on its own.
- **Install the supervisor.** It derives everything else itself — a launchd unit on macOS, a systemd user unit on Linux, and the interpreter the unit runs — and syncs the unit, replacing an old basename-only unit for the same checkout. The unit is written only when its content differs, and the supervisor is reloaded only when the unit was written or is not loaded, so a running daemon whose unit did not change is never restarted. The unit runs the absolute interpreter the skill resolves (an interpreter you pinned for the project if it still exists, otherwise `python3`), and honours any login-shell or env-file options already recorded for the supervisor, so a headless host can still see its token and `PATH`. Whether the daemon runs from the installed plugins or from this checkout's own plugin sources is never derived, asked, or written by the skill: it is the operator's own `daemon.supervisor.dev_mode` key, and only the literal `true` runs the daemon from the checkout's sources — absent, or any other value, runs it from the installed plugins. The skill only reports which way that key currently reads. The whole `daemon.supervisor` block is read only from the checkout's local overlay, `.claude/lazy.settings.local.json`: a value of it in the tracked `lazy.settings.json` is ignored, because the daemon runs outside the sandbox and a job can write the tracked file. On a machine or checkout the map does not name, the skill instead removes this checkout's unit if one is loaded. If the unit cannot be written or the supervisor refuses it, the skill prints the reason, says the running daemon was not restarted on a unit that did not land, and you fix the cause and re-run. On macOS a failed load is retried, and then tried through the older load command, before the skill gives up; a daemon left unloaded also stays on record as an open `daemon-unit` incident, which the next sync that loads the unit closes.
- **Lock plugin auto-update in the daemon checkout.** Right after the supervisor unit syncs successfully, the skill asks you nothing and turns plugin auto-update off for this checkout. Every job is a Claude Code session, and a session updates plugins on its own when it starts; a daemon checkout should get a new plugin version only through a deliberate rollout. The lock is written to the gitignored `.claude/settings.local.json` of the checkout, so there is nothing to commit. The report line reads `autoupdate-locked` when it wrote the lock, `autoupdate-already-locked` when it was already there, and `autoupdate-skipped-not-run-here` when this checkout is not the daemon's driving checkout. If the tracked `.claude/settings.json` sets `env.FORCE_AUTOUPDATE_PLUGINS`, that setting turns updates back on and the skill tells you to remove it there. If `.claude/settings.local.json` is not a JSON object, the skill reports `autoupdate-failed`, prints the error and leaves the file as it was — fix the file, then re-run `/lazy-core.daemon-setup`.
- **Metrics.** Once a supervisor is installed it asks once whether to enable the Prometheus-compatible `/metrics` endpoint. On yes it picks a free loopback port automatically (recorded per machine, not in the tracked file) and refreshes the host's scrape-targets file. On no it records the decline and does not ask again.
- **Checks inside the daemon sandbox.** Also once a supervisor is installed, the skill runs every installed check and test command (the `cli/chk-<language>` and `cli/tst-<language>` wrappers) the way an expert job would run them, confined by this checkout's sandbox. It spends model tokens and runs your whole check and test suites, so expect it to take minutes. A command that wrote outside what the sandbox grants is reported as `denied` with the paths. A temporary file needs no grant from you: on macOS the sandbox already grants the host's per-user temp directory for read and write, so the system's temp-file calls work there whatever `TMPDIR` says. A tool cache written outside the job's cache directory is a defect of the plugin's wrapper and needs no grant either; a project path a job genuinely needs (a key file, a tool's config directory, a working directory outside the tree) is something you declare under `sandbox.filesystem.allowRead` or `allowWrite` in the checkout's local overlay `.claude/lazy.settings.local.json` — the skill never writes the grant itself, so after adding one, re-run `/lazy-core.daemon-setup` to probe again. A check or test that simply fails is reported as a failure of the check, not of the sandbox. With no sandbox file, or with confinement switched off by `sandbox.enabled: false` in the local overlay, the skill says so and probes nothing.

The skill ends with a report line per step. When it wrote the tracked `lazy.settings.json` — it carries the gates to every clone — commit that file.

### Step 3 — Confirm every registered expert is actually launchable (verification gate)

Before you trust the daemon with real routine dispatches, run:

```
/lazy-runtime.preflight
```

The skill emulates a real launch for every routine-dispatched expert — resolving its agent, aspects, and protocols, and initializing its optional MCP servers — with a trivial prompt that does no real work, then renders a per-expert verdict table. A config that looks fine on paper (a typo'd agent name, an MCP server that hangs at init, a missing model pin) fails silently at runtime otherwise: the job just eats the routine's wall timeout and dies with nothing but a stuck queue entry to show for it.

Preflight also checks the daemon checkout itself. A checkout that drives the daemon but has no plugin auto-update lock gets a repo-level failure in the report, since a job session could update plugins under a running daemon. The repair is the `autoupdate-lock` verb, which `/lazy-core.daemon-setup` runs for you in its supervisor step — re-run that skill. `/lazy-core.doctor` and the weekly autocheckup apply the same lock when they find it missing.

If an expert fails, the skill walks you through one fix at a time — dropping a misbehaving MCP server, correcting a bad config path, or pinning a model tier — and only writes anything after you confirm. Re-run `/lazy-runtime.preflight` until every expert shows `ok` before moving on.

### Step 4 — Start the daemon

If `/lazy-core.daemon-setup` installed a supervisor, it has already started the daemon — the launchd unit is bootstrapped and the systemd unit is enabled with `--now`. Otherwise (or to run it in the foreground), start it directly from the repo root:

```
bash .claude/bin/lazy.runtime.sh
```

Run it through `bash` explicitly rather than executing the file directly — install no longer sets an executable bit on the shim (a cloud-sync client or a Windows checkout used to strip it anyway), and the shim itself execs its runner through the Python interpreter rather than relying on its own exec bit, so the file never needs one.

Before the daemon will actually start, it needs its own OAuth token: set `daemon.token_env` in the local overlay `<repo-root>/.claude/lazy.settings.local.json` of the daemon's checkout to the name of an environment variable holding this daemon's token — the value itself lives in the environment or in `~/.claude/.env`, never in settings. The daemon reads `daemon.token_env` only from that gitignored overlay; a value in the tracked `lazy.settings.json` is ignored. (The same holds for `daemon.supervisor`, `daemon.git.worktree_bootstrap_cmd`, the `providers` section and the sandbox switches.) The daemon resolves that variable at startup and exports it as `CLAUDE_CODE_OAUTH_TOKEN` to every job and routine it spawns; without it the daemon refuses to start rather than run silently on whatever account the machine happens to be logged into.

The daemon reads the flat `daemon` and `routines` sections of `lazy.settings.json`, runs the `lazy-expert.pump` routine on each polling iteration, drains any `READY` jobs it finds, and loops. One daemon per repo means no two routines ever contend over the working tree or git state.

### Step 5 — Verify the daemon is polling (verification gate)

After one polling interval, open `.runtime/state.json` and confirm the `last_run` timestamp is recent. If the timestamp is absent or stale, confirm this checkout is the one `daemon.run_here` names for this machine (`/lazy-core.daemon-setup` reports it; a daemon started anywhere else refuses to run), confirm you started the shim with `bash .claude/bin/lazy.runtime.sh` (not by executing the file directly — its own exec bit no longer matters, so a permission error there points elsewhere) and that Python 3.12+ resolves on your `$PATH`.

### Step 6 — Recover if the daemon halts

The daemon halts on one of twelve named reasons and writes a `daemon_halted` block to `.runtime/state.json` in every case. If you notice jobs stop processing, run:

```
/lazy-runtime.recover
```

If the daemon is not halted, the skill says so and skips straight to the resume step, which still removes any live rate-limit flag records the daemon's pump is deferring jobs on (see **Deferred queue without a halt** below). Otherwise it reads the halt context and shows you `triggered_by` (which routine or `lazy-expert.pump` caused the halt), `expert` + `job_id` (when the halt came from inside an expert job), and `reason` (the halt family).

**Working-tree halt (`uncommitted_changes`)** — a routine or expert left uncommitted changes behind. The skill also shows `dirty_paths` (the captured `git status --porcelain` output) and asks how to clean up before resuming:

- **commit** — stages everything and commits with a message you provide. Use when the dirty changes are intentional work you want to keep.
- **stash** — runs `git stash push -u`. Tucks the dirt away so you can restore it manually later.
- **discard** — runs `git checkout -- . && git clean -fd`. Throws away every dirty change. This is irreversible.
- **abort** — leaves everything as-is and exits. The daemon stays halted until you clean up manually and re-run the skill.

**Remote-sync halts (`git_pull_diverged` / `git_push_failed` / `git_remote_unavailable`)** — the daemon's pre- or post-tick remote sync (configured via the `daemon.git` block in `lazy.settings.json`) hit an unrecoverable state. Before you ever see this halt, the daemon retries on its own with backoff whenever a remote-touching operation looks merely unreachable (a network blip, a DNS hiccup) — so a brief outage no longer halts the daemon at all; `git_remote_unavailable` now only fires once those retries are exhausted. The skill does not attempt to fix these automatically (automatic resolution could silently drop your commits). Instead it surfaces reason-specific guidance — for example, inspecting `git log --oneline HEAD origin/<branch>` for a diverged branch (`git_pull_diverged` is raised when `remote_sync` is `"pull"`; see the next paragraph for `"pull_push"`), or checking network and `git remote -v` for a remote-unavailable halt. After you resolve the situation by hand, confirm **resume** to clear the halt block. The daemon's next tick re-evaluates; if the condition persists it will halt again with the same reason.

**Diverged history under `"pull_push"`** — you do not need to recover this by hand. Before the next tick the daemon rebases its unpublished commits onto the fresh branch, goes on, and pushes them; your uncommitted edits are kept. On a real content conflict it discards the unpublished commits, whoever authored them, after writing their hashes and the command that restores them to the day's runtime journal under `.logs/lazy-core/runtime/`. It moves and discards nothing while a halt stands, on a manual `/lazy-runtime.tick`, while a tracked file has uncommitted changes, while a forbidden job commit waits for you, or while a killed job may still be running; the commits stay local and a later iteration replays them.

**Local git halt (`git_local_failed`)** — a pre- or post-tick git operation failed without a recognised transport marker in its stderr — a lock file held past the retry backoff, a bad ref, a checkout permission problem, or a network failure the classifier missed. When the halt came from a sync step (`_git_pre` / `_git_post`), the hourly doctor tick clears it by itself once the remote answers again; otherwise inspect the checkout by hand, then confirm **resume** the same way as the remote-sync halts above.

**Rebase-blocked halt (`git_rebase_not_started`)** — the sync before or after a tick found commits on origin that the checkout does not have, and the local commits could not be replayed onto them. Nothing was discarded: they are still local and unpublished. The cause is in the halt detail (`"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list --kind daemon_halt`), and the fix depends on it:

- **An untracked file is in the way** — move, commit, or delete the file the message names.
- **`another rebase is in progress`** — the daemon has checked the base branch out over that rebase, so a commit you made or amended during the pause is no longer on `HEAD`, and `git rebase --continue` can finish without it. First find such commits with `git reflog` and put them on a branch, then run `git rebase --abort` and redo the rebase.
- **Git could not create a commit** — fix the identity or the signing the message names.
- **The discard could not be journaled** — make `.logs/lazy-core/runtime/` writable.

Then confirm that `git rebase origin/<branch>` goes through or stops only on a content conflict (undo a stopped one with `git rebase --abort`), and confirm **resume**. Unlike the transport failures above, this halt never clears itself: a reachable remote says nothing about the cause.

**Routine-loop halt (`suspected_loop`)** — the daemon's loop detector noticed one identical diff (by `git patch-id --stable`) committed by the same registered bot author `daemon.loop_detect_threshold` times (default 5) within the last `daemon.loop_detect_window` commits (default: the threshold times four) — a routine or expert stuck re-producing the same output tick after tick. The skill shows you the offending patch-id, the bot's email, and the repeated commit subjects; match the email against an entry's `git_author.email` in `lazy.settings.json` to find which routine or expert produced it, then read its recent commits (`git log --oneline --author=<email>`). What to do about it is your call — fix whatever keeps regenerating the same diff, unregister the routine with `/lazy-routine.unregister <name>`, or decide the pattern is expected and raise the detector's threshold. Confirming **resume** alone will not hold: the detector re-tallies the same commit window on the very next tick, so unless the repeated commits actually leave that window, the daemon halts again with the same reason within seconds.

**Inbox-collision halt (`inbox_collision`)** — another checkout on this host registers an inbox routine whose directory resolves to the very same physical path as one of this repo's, so two daemons would drain one inbox and dispatch every file twice. The skill names both routines and both checkouts. The fix is to stop the sharing: point one side at its own inbox by editing that routine's directory setting in the other checkout, resolve the symlink that collapsed the two paths into one, or retire that checkout's background daemon. Either side can yield — both stay halted until someone clears each one separately. This check runs only once, at daemon startup, so confirming **resume** before the inboxes are actually separated puts a duplicating daemon back to work silently, with no second halt to catch it — restart the daemon after separating them so the check runs again.

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the newest copy under `~/.claude/plugins/cache/lazycortex/lazycortex-core/<version>/`, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

**Routine-config halt (`routine_config_invalid`)** — a `routines.<name>` entry in `lazy.settings.json` (or its gitignored `.local.json` overlay) no longer matches its type's schema, so the daemon dropped the routine and stopped rather than silently running on a config it can't trust. The daemon never auto-corrects a rejected entry — an unknown field may be a typo, a leftover of an older schema, or intent the schema hasn't grown to cover yet, and only you know which. The skill points you at the schema error (`"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list`, or the newest `.logs/lazy-core/runtime/<date>.jsonl` record whose `name` matches the routine) so you can fix the entry by hand or re-register it with `/lazy-routine.register --force`. Confirm **resume** once the entry is valid again.

**Config-violation halt (`config_violation`)** — a routine's tick exited with output the daemon read as a rejected settings invariant, typically raised by the same plugin's own CLI the routine drives. The daemon escalates this to a halt because a setting a CLI rejects once will keep being rejected on every future tick. The skill shows you the rejection text from the routine's own incident; fix whatever it names — since the rejection comes from the owning plugin, the setting at fault often lives wherever that plugin reads its own config, not necessarily in the routine entry itself. Re-run the routine's command by hand to confirm the fix, then confirm **resume**.

**Rate-limit halt (`rate_limit`)** — the daemon paused because requests are being throttled or failing in a way a pause can cure. Nothing is broken and no git repair is needed; the daemon lifts the halt itself at `resets_at` (the epoch second the skill shows you). A closed subscription window is not one of the causes — it never halts the daemon (see the next paragraph). Resuming early also deletes the live host-local rate-limit flag records the daemon's pump reads, so the queue is no longer deferred. The halt comes in two variants, and they differ in what an early **resume** does:

- **Provider refusal** — the halt detail reads `provider <name> refused requests (429)`. The host-local flag holds no record for this one, so nothing protects you from a re-spawn: the provider of the expert named in the halt refused the requests of the job named in it, the job is back in the queue with its attempt unspent, and the daemon lifts the halt itself half an hour after the refusal. Resuming early re-spawns that job against the same provider at once, and a provider that still refuses halts the daemon again. Prefer to wait unless you know the provider has recovered.
- **Transient outage** — the halt detail reads `transient outage (<cause>)`. The run of the named job failed on the network or on a provider error that a pause can cure, and the job is back in the queue with its attempt unspent. The daemon lifts the halt itself five minutes after the first such failure and thirty minutes after a repeated one. Resuming early re-spawns that job at once, and the same outage halts the daemon again for thirty minutes.

**Deferred queue without a halt** — a closed subscription rate-limit window never halts the daemon. While the host-local flag under `${XDG_CACHE_HOME:-$HOME/.cache}/lazycortex/rate-limit/` holds a live record, the pump simply defers every expert job, and the daemon stays up. If jobs stay deferred after you reset the subscription limit, run `/lazy-runtime.recover` even though the daemon is not halted: the resume step deletes the live records the pump reads (those of the account the daemon spends under, and those carrying no account), and deferred jobs start on the next pump tick. If the limit was not really reset, the next job raises the flag again and the queue defers again. A halt of any reason other than `rate_limit` leaves the flag alone.

**Forbidden-commit halt (`forbidden_commit`)** — a job dispatched with committing barred nevertheless committed on this checkout under its expert's own identity. The job was closed as failed and its transcript kept in `.experts/.jobs/<expert>/<job_id>/transcript.jsonl`. The skill lists the commits (each with its full hash), the commit the checkout stood at when the first job was claimed, and every job involved. Nothing was reverted, and the daemon publishes nothing until you resume — the commits are local only. Inspect each with `git show --stat <hash>`, then keep the commits or undo them yourself (`git revert <hash>`, or `git reset` while they are unpublished). Before resuming, find out why the expert committed (its protocol, or a sub-skill it ran), or the next such job halts the same way. Resuming releases the publish hold for exactly the jobs the halt listed; a job found later raises the halt again. This halt never clears itself, and it returns after any other halt is lifted until it is resumed.

Once cleanup or manual repair succeeds and the tree is clean, the skill atomically clears the `daemon_halted` block from `state.json`. The daemon resumes scheduling on its next iteration with no restart required — except after an `inbox_collision` repair, which needs the daemon itself restarted so its once-at-startup collision check runs again.

If the tree is still dirty after cleanup (e.g., a submodule left additional changes), the skill reports `still-dirty` and leaves the halt block in place. Run `git status` to inspect, resolve the remaining changes, and re-run `/lazy-runtime.recover`.

## After you're done

The daemon runs continuously, draining jobs and firing registered routines. The built-in `lazy-expert.pump` routine processes them serially per expert so there is never contention. An autonomous `lazy-runtime.doctor` routine runs hourly and handles DEAD expert jobs automatically — retrying recoverable failures and permanently failing jobs the daemon can no longer make progress on — without requiring operator action.

Once at least one expert is registered, `/lazy-core.install` registers six built-in routines in one go: `lazy-expert.pump`, `lazy-runtime.doctor`, `lazy-core.index-guard`, a daily `lazy-core.runtime-gc` sweep (removes expired job bundles and orphaned runtime files, and reports jobs stuck in the queue), a weekly `lazy-core.autocheckup`, and a weekly `lazy-memory.cleanup`. The cleanup runs every Monday at 05:00: it removes the memory of a registered expert that keeps none, rebuilds the tag index, and queues a cleaning job for each expert whose notes changed or whose plugins were updated since its last cleaning; without such a reason no model runs. Re-running install fills in any default key an older registration predates. There is no separate opt-in for the index guard, and it runs every 5 minutes independent of `daemon.enabled`, so `/lazy-runtime.tick` drives it on a checkout with no daemon exactly as it would with one. Cloud-sync clients (Dropbox, iCloud, OneDrive, and similar) occasionally race git's own write of `.git/index` and resolve the conflict by keeping a stale index under the real name while stashing the version git actually wrote last beside it as `index (…conflicted copy…)`; the routine (plus the same heal run as a pre-flight inside the `lazy-core.git-guard` hook) restores the newest copy — deciding by content against `HEAD`, not by file timestamp — and clears the litter automatically. The daemon and manual `/lazy-runtime.tick` also run git with `GIT_OPTIONAL_LOCKS=0` so a background `status` scan can no longer rewrite the shared index in the first place. Nothing to configure here — never hand-copy those conflicted-copy files yourself, and never diagnose staged content before the routine has had a chance to heal it.

A **Dropbox-synced checkout specifically cannot run the background daemon at all**, even though the routine above still protects its index. The supervisor refuses to start whenever the resolved checkout path has a component equal to `Dropbox`, starting with `Dropbox` (`Dropbox (Personal)`, `~/Library/CloudStorage/Dropbox…`), or ending in ` Dropbox` (`Acme Dropbox`) — regardless of what `daemon.run_here` says. It prints a one-line refusal and records a `daemon_error` incident with cause `dropbox_denied` instead of writing a `daemon_halted` block, so `/lazy-runtime.recover` has nothing to clear in this case. If your working checkout already lives on Dropbox, drive the runtime with `/lazy-runtime.tick` there by hand and only ever point `daemon.run_here` at a git-only clone outside Dropbox — `~/lazy-runtime/<repo>` is the pattern the daemon setup suggests — then run `/lazy-core.daemon-setup` from inside that clone to install the supervisor there.

If expert jobs fail with `tool_denied` on a tool that works in your own session (`WebSearch`, for example), the daemon is most likely running from a checkout whose gitignored permission file predates the current plugin. Re-run `/lazy-core.install` in any checkout of the project on that host: it writes the missing permission block into the daemon's checkout as well.

Whenever you wire a new expert into a routine, or a routine's expert spawns start timing out, re-run `/lazy-runtime.preflight` before trusting the daemon with it again — catching a broken spawn config at preflight time is far cheaper than debugging a stuck queue entry after the fact.

If your `daemon.git` block sets `remote_sync: "pull_push"` and you also want automation to fire the moment the daemon's work actually lands on `origin` — a deploy hook, a notification, waking a device to pull — set `daemon.git.post_push_hook` to a shell command. It runs after every push that advances the branch (fast-forward or post-rebase), with the push context available in `LAZY_PUSH_REPO`, `LAZY_PUSH_BRANCH`, `LAZY_PUSH_REMOTE`, `LAZY_PUSH_OLD_SHA`, and `LAZY_PUSH_NEW_SHA` environment variables. The hook is crash-isolated: a non-zero exit, a timeout past `post_push_timeout_sec` (30 seconds by default), or a spawn failure is journaled but never halts the daemon, retries the push, or fails the tick — it also never fires on a tick where nothing was actually pushed.

If you enabled the metrics endpoint in `/lazy-core.daemon-setup`, the daemon exposes runtime health (routine ticks, errors, tokens, queue depth) on the allocated loopback port for a Prometheus-compatible scraper — nothing further to do here, it runs alongside job draining with no separate startup step. If another daemon on the same host already holds that port, this daemon does not crash-loop over it — it records a `metrics_port_conflict` incident naming the current holder and keeps draining jobs with metrics simply unavailable until the port frees up or you re-run `/lazy-core.daemon-setup` to pick a fresh one.

Most halt reasons are expected operational events, not errors in the daemon itself — a rate-limit halt from a provider refusal or a transient outage clears itself at `resets_at`, and a closed subscription window only defers the queue without halting the daemon. When `uncommitted_changes` fires often from a particular routine, that routine's output logic is leaving dirt behind — investigate there, not in the daemon.

## How setup and recovery connect

### Install and daemon setup

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant coreInstall as /lazy-core.install
  participant daemonSetup as /lazy-core.daemon-setup
  participant supervisor as Supervisor unit

  user->>coreInstall: run /lazy-core.install
  coreInstall->>coreInstall: write .claude/bin/lazy.runtime.sh
  coreInstall->>coreInstall: write lazy.settings.json experts section
  coreInstall->>coreInstall: write flat daemon and routines sections
  Note over coreInstall: daemon.enabled is false, install never touches the daemon
  coreInstall-->>user: install done
  user->>daemonSetup: run /lazy-core.daemon-setup
  daemonSetup->>user: enable the daemon?
  user-->>daemonSetup: yes
  daemonSetup->>user: drive it from this checkout?
  user-->>daemonSetup: yes
  daemonSetup->>supervisor: install supervisor unit
  supervisor-->>daemonSetup: unit installed
  daemonSetup-->>user: daemon setup done
```

This phase shows how `/lazy-core.install` lays down the runtime layer with the daemon disabled, and how `/lazy-core.daemon-setup` then enables the daemon and installs its supervisor.

### Daemon start and polling

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant supervisorUnit as Supervisor unit
  participant runtimeScript as .claude/bin/lazy.runtime.sh
  participant daemon as Daemon
  participant jobsDir as .experts/.jobs/
  participant stateFile as .runtime/state.json
  participant user as User

  alt started by supervisor unit
    supervisorUnit->>daemon: start daemon
  else started by script
    runtimeScript->>daemon: start daemon
  end
  loop on interval
    daemon->>jobsDir: poll for jobs
    jobsDir-->>daemon: current job entries
    daemon->>stateFile: write last_run
  end
  user->>stateFile: check state.json
  stateFile-->>user: last_run value
  Note over user,stateFile: recent last_run means the daemon is polling
```

This phase shows the daemon starting and polling the job queue, and how you confirm it is running from `.runtime/state.json`.

### Dirty-tree halt and recovery

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant workingTree as Working tree
  participant daemon as Daemon
  participant stateFile as .runtime/state.json
  participant user as User
  participant recoverSkill as /lazy-runtime.recover

  workingTree->>daemon: goes dirty
  daemon->>stateFile: write daemon_halted
  Note over daemon,stateFile: daemon halted, waiting for recovery
  user->>recoverSkill: run /lazy-runtime.recover
  recoverSkill->>stateFile: read daemon_halted
  stateFile-->>recoverSkill: halt context
  recoverSkill-->>user: show halt context
  user->>recoverSkill: pick cleanup mode (commit/stash/discard)
  recoverSkill->>workingTree: apply cleanup mode
  workingTree-->>recoverSkill: tree clean
  recoverSkill->>stateFile: clear daemon_halted
  daemon->>stateFile: check daemon_halted on next iteration
  stateFile-->>daemon: cleared
  Note over daemon: daemon resumes
```

This phase shows the daemon halting on a dirty working tree and `/lazy-runtime.recover` clearing the halt so the daemon resumes.
