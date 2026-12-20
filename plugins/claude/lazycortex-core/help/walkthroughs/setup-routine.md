---
chapter_type: walkthrough
summary: "Register a dot-namespaced periodic routine with the runtime daemon and remove it cleanly when it is no longer needed."
last_regen: 2026-12-20
diagram_spec:
  anchor: "How registration and pickup flow"
  request: "Sequence diagram showing the user running /lazy-routine.register, the skill writing lazy.settings.json, the daemon picking up the new routine on its next cycle without restart, and the user later running /lazy-routine.unregister to remove it. Include the built-in protection check for lazy-expert.pump."
source_skills:
  - lazy-routine.register
  - lazy-routine.unregister
source_sha: af2cec610e67efd656786250852436704318a125
surface_sha: 1b42b134ebdec06d0717fc1210e09407546f401c680f43815dc80cc7edeb8ebe
---
# Register a periodic routine with the runtime daemon

The runtime daemon runs registered plugin routines in serial order on a schedule you control — no two routines ever contend over the working tree or git state. This walkthrough covers the full round-trip: add a routine for your plugin, confirm the daemon picks it up on its next cycle without a restart, and remove it cleanly when the work is done. The two skills are `/lazy-routine.register` (a type-aware wizard that validates and writes to `lazy.settings.json`) and `/lazy-routine.unregister` (an idempotent removal that protects the built-in `lazy-expert.pump` and `lazy-runtime.doctor` routines from accidental deletion).

## Outcome

After this walkthrough you know how to register any of the five routine types, verify the daemon picks the new routine up without a restart, and remove it cleanly. At the end of the register path the routine's name appears in the `routines` map in `.claude/lazy.settings.json` and the daemon is scheduling it automatically. At the end of the unregister path the entry is gone and the daemon skips it from the next cycle forward.

## What you need

- `lazycortex-core` installed in the project with the expert runtime enabled (`/lazy-core.install` complete, then `/lazy-core.daemon-setup` so a background daemon drives this checkout).
- `.claude/lazy.settings.json` already bootstrapped and writable — re-run `/lazy-core.install` if it is absent.
- A dot-namespaced routine name in `<plugin>.<verb>` form (e.g. `lazy-review.tick`, `acme-lint.sweep`). A third `.<scope>` segment is allowed for a routine registered once per scope (e.g. `lazy-wiki.mirror-sync.<scope-id>`).
- For `inbox`-type routines: the inbox directory should be gitignored — the wizard checks and offers to add it if not.

## The journey

### Step 1 — Decide which routine type fits your use case

Before running the wizard, decide which of the five types matches what your routine does. All types share the same serial no-contention guarantee — the daemon runs one routine at a time.

Every type also takes one of two dispatch shapes:

- `command` — spawn a subprocess on each fire, with PID-based dedup for per-item types so a slow consumer is not re-spawned for the same item.
- `expert` + `request` — dispatch one job to a named expert via the expert-runtime queue.

The validator enforces exactly-one of the two dispatch shapes. Choose the type, then you will be asked for the type-specific fields followed by the dispatch shape question.

- **subprocess** — fire on a fixed interval (e.g. every 300 seconds). Required: `interval_sec`. Optional: `timeout_sec` (caps how long a spawned command may run). Good for lint sweeps, data refreshes, and any periodic invocation.
- **inbox** — watch a directory and fire once per file found. With `expert + request` the file's path is passed to the expert (`{file}` template + `dedup_key`) — the inbox stays the single source of truth. A succeeded job drains its input on the next tick; a failed job is left parked as a dead letter, and its dedup key blocks re-dispatch until you clear it. When the expert reports the reserved `deferred` outcome instead — work it cannot finish until something outside the runtime changes — the bundle is parked the same way, but ages out on its own: once it has waited `deferred_retry_sec`, the next tick offers the same untouched file back to the queue, no manual triage needed. With `command`, the file stays in the inbox until the consumer command moves or deletes it. Required: `inbox_dir`, `interval_sec`. Optional: `deferred_retry_sec` (seconds a deferred bundle stays parked before retry; default one day), `timeout_sec`.
- **schedule** — fire once per cron boundary (5-field cron expression). Required: `cron`. Use when wall-clock timing matters more than a fixed cadence.
- **git** — watch local HEAD for new commits, new files, changed files, deleted files, or renamed files; fire once per item. Required: `watch`, `interval_sec`. The `branch` and `remote` fields are vestigial — the watch always targets local HEAD regardless of their values, and remote sync is the daemon's own job. The wizard may surface them for schema compatibility; leave them blank or skip them. `repo_dir` defaults to `.` — change it only when the routine should watch a different checkout than the one the daemon runs in. Optional: `filter` (the same composite frontmatter block `md-scan` takes, for watched paths worth narrowing by frontmatter), `path_filter` (a git pathspec narrowing the watch before any item exists — one pattern or a list, exclude magic such as `:(exclude)<glob>` included), `watch_runtime_trees` (default false; true lets the watch see the runtime's own tracked trees, which are otherwise subtracted from every watch), `pair_renames` (default false; true makes a `new_files`, `changed_files`, or `deleted_files` watch drop renamed files instead of seeing each as a deletion plus an addition — for a routine family that handles renames through its own `renamed_files` routine), `group` (the unit of work, default `"all"` — every changed path of a tick is folded into one run carrying `dir: "."` and the `paths` list, for `command` and `expert` routines alike; `"file"` fires once per changed file, `"dir"` once per parent directory, and a list of directory globs once per matched directory, the deepest matching glob winning). A commit whose message ends with the git trailer `Lazy-Watch: skip` never produces an item for any `git` routine, regardless of `watch` mode or `group` setting — its changes are dropped, a path it last touched is re-attributed to the newest ordinary commit that changed it the same way, and the watch cursor still advances past it. Use the trailer on your own commits (a comment sweep, a formatting pass, a mechanical rename) when no `git` routine should react to them.
- **md-scan** — scan markdown files matching vault-relative globs, filter by frontmatter values, and fire once per match. Files are edited in place by the consumer — no move. Required: `paths` (list of globs), `interval_sec`. A plain glob (e.g. `requests/*.md`) matches only direct children of that directory; a glob containing `**` (e.g. `requests/**/*.md`) matches recursively across any number of nested directories, including zero — use it for a coarse scope-root sieve and let the `filter` narrow it down. Optional: `filter` (composite filter block, e.g. `{"frontmatter": {"key": {"in": [...], "not_in": [...]}}}`) — a `null` value in the `in` list matches files where the key is absent or explicitly null, which is useful for picking up files that have never been processed; an absent `filter` matches all files. Also optional: `timeout_sec`.

Three fields apply to every type, asked after the type-specific fields and the dispatch shape:

- `hooks_enabled` (list of lazycortex hook short names) — which hooks may run inside this routine's own subprocesses. Defaults to empty, which keeps every lazycortex hook silent — the guard that stops a tree-writing hook from dirtying the worktree behind an autonomous commit. Set it only when the routine's command genuinely needs a specific hook to fire.
- `ignore_halt` (bool, default false) — let the routine tick while the daemon is halted. It also skips the post-tick working-tree check for that routine, so reserve it for routines whose entire job is clearing the stuck state.
- `git_author` (`{name, email}`) — the bot identity stamped on any commits the routine's own `command:` consumer makes (exported as `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL`). Set it whenever the routine's command commits on its own; the canonical form is `{name: <routine-family>, email: <routine-family>@bot.invalid}` — never the operator's own identity, and never a domain other than `@bot.invalid`, since loop-detection and operator-vs-bot checks key on it. Leave it unset and the routine's commits carry the daemon process's own identity.

### Step 2 — Run the register wizard

Run `/lazy-routine.register`. The wizard asks for a name, then the type, then the type-specific fields in sequence.

For a `subprocess` routine the minimal exchange looks like:

```
Name:         lazy-review.tick
Type:         subprocess
Command:      ["python3", "bin/review_tick.py"]
interval_sec: 300
```

For an `inbox` routine the wizard additionally checks whether `inbox_dir` is gitignored. If it is not, it asks whether to add `<inbox_dir>/` to `.gitignore` now (recommended), continue anyway and commit the moves yourself, or abort the registration — accept the recommended option. The `.gitignore` change is left uncommitted for you to commit when ready. Inbox routines remove a file from the directory once its dispatched job succeeds; a tracked inbox directory would then dirty the working tree and trip the daemon's halt protection. If your expert can report the reserved `deferred` outcome for this routine's work, set `deferred_retry_sec` to match how long you expect the blocking condition to take to resolve — the default of one day is a sensible starting point for anything that waits on a human or an external process.

For an `md-scan` routine the wizard asks for the glob list, the optional frontmatter filter dict, and the dispatch shape. Use a `**` segment in a glob (e.g. `requests/**/*.md`) when the routine should sieve an entire directory tree rather than one flat directory. A `null` value in the filter's `in` list matches files where the key is absent — useful for picking up files that have never been processed (e.g. `{"frontmatter": {"request_status": {"in": [null, "draft"], "not_in": []}}}`).

For a `git` routine, supply `watch` (one of `new_commits` / `new_files` / `changed_files` / `deleted_files` / `renamed_files`) and `interval_sec`. The `branch` and `remote` fields are accepted by the schema for compatibility but have no effect on which changes the watch observes — skip them. The `group` key sets the unit of work and defaults to `"all"`: every changed path of a tick is folded into one run carrying `dir: "."` and the `paths` list, whichever dispatch shape the routine uses. Set `"file"` for one run per changed file, `"dir"` for one per parent directory, or a list of directory globs (e.g. all the parts of one asset living under `specs/*/*`) for one run per matched directory. Whatever `watch` or `group` you pick, a commit carrying the `Lazy-Watch: skip` trailer at the end of its message stays invisible to this routine — no run fires for it, and the watch cursor moves past it as if it never happened. Add that trailer to your own commits when you want a mechanical or narration-only change to bypass every `git` routine watching the repo.

After the type-specific fields and the `command`/`expert`+`request` question, the wizard asks about the three shared fields — `hooks_enabled`, `ignore_halt`, `git_author`. Accept the defaults (all unset) unless your routine's command needs a specific hook, needs to keep ticking through a daemon halt, or commits under its own bot identity.

The `group` setting is rejected together with `new_commits`, a boolean `group` value fails validation, and the retired `group_globs` key is no longer accepted — use `group` with a list of directory globs instead.

The skill validates the `<plugin>.<verb>` (or `<plugin>.<verb>.<scope>`) naming pattern and the per-type schema before writing anything. If validation fails it aborts with a clear message and nothing is written — fix the reported field and re-run. If `.claude/lazy.settings.json` is read-only or missing, the write fails; re-run `/lazy-core.install` to bootstrap it and check its permissions.

### Step 3 — Confirm the routine is registered

After the wizard completes it prints:

```
registered routine `<name>` (type=<type>, <key params>)
```

To double-check, run `/lazy-core.doctor` to inspect the current routine registry, or attempt to re-run `/lazy-routine.register` with the same name — it refuses with "already registered", which confirms the entry exists.

Registration never overwrites silently. To change an existing routine's shape you have two options: run `/lazy-routine.unregister` first and register again, or re-run `/lazy-routine.register` with `--force` to overwrite the entry in place. A plugin's install skill uses a third form, `--managed <key>,<key>`, which reconciles only the keys that plugin owns (its request template, path mask, filter block, protocol list) and leaves every other key — your answers — exactly as they stand. Keys the old entry never carried are filled in. In this mode the closing line reads `<outcome> routine <name> (managed: <keys>)`, where the outcome is `registered`, `refreshed`, or `unchanged`.

### Step 4 — Let the daemon pick it up

No restart is needed. The daemon re-reads `lazy.settings.json` at the start of every sleep cycle. On the next cycle after registration it begins scheduling the new routine according to its `interval_sec` or `cron` expression.

If the daemon is not yet running, start it:

```
./run.sh
```

If the daemon has halted on a dirty working tree, run `/lazy-runtime.recover` to walk through cleanup and clear the halt block before starting.

### Step 5 — Verify the routine fires

For `subprocess` routines, watch for the command's output in the daemon's log (the standard output of `./run.sh`). For `inbox`, `git`, and `md-scan` routines the daemon dispatches agent jobs — run `/lazy-expert.list-jobs` to confirm jobs are appearing after the first cycle fires. For an `inbox` routine whose expert can defer, `/lazy-expert.list-jobs` also shows a `deferred` job status while a bundle waits out its `deferred_retry_sec` window — its input file is untouched in the inbox during that wait.

### Step 6 — Remove the routine when no longer needed

Run `/lazy-routine.unregister <name>` (e.g. `/lazy-routine.unregister lazy-review.tick`).

The skill checks the settings file, prints a confirmation, and removes the entry. Unregistering a routine that does not exist is a no-op — it prints an INFO message and exits cleanly without an error.

Two built-in routines are protected from accidental removal: `lazy-expert.pump`, which processes expert jobs, and `lazy-runtime.doctor`, which repairs stuck jobs and daemon halts. Attempting to unregister either one without `--force` aborts with an explanation. Only pass `--force` if you intentionally want that work to stop; with `--force` the skill prints a warning and proceeds. Re-register the routine or re-run `/lazy-core.install` to restore it.

A routine name is required; the skill aborts without one. If the removal fails because `.claude/lazy.settings.json` is unwritable, check that the file exists and is not read-only, and run `/lazy-core.install` if it is absent.

The daemon picks up the removal on its next cycle — no restart needed.

## After you're done

The routine is no longer in `routines` and the daemon skips it from the next cycle forward. To bring it back, call `/lazy-routine.register` again with the same name and configuration. Plugin install skills can re-register their routines automatically on the next install pass. Run `/lazy-core.doctor` at any time to verify the current routine registry and daemon state are consistent.

## How registration and pickup flow

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant skill as lazy-routine.register
  participant settings as lazy.settings.json
  participant daemon as Daemon

  user->>skill: run /lazy-routine.register
  skill->>settings: write new routine entry
  settings-->>skill: write confirmed
  skill-->>user: registration complete
  Note over daemon: next scheduled cycle
  daemon->>settings: read routines on cycle tick
  settings-->>daemon: routine list including new entry
  alt routine targets lazy-expert.pump
    daemon->>daemon: run built-in protection check
    daemon-->>daemon: guard confirms safe to dispatch
  else other routine kind
    daemon->>daemon: dispatch routine normally
  end
  daemon-->>daemon: pick up new routine, no restart needed
  user->>skill: run /lazy-routine.unregister
  skill->>settings: remove routine entry
  settings-->>skill: removal confirmed
  skill-->>user: unregistration complete
```
