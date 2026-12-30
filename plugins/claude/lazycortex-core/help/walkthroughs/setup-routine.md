---
chapter_type: walkthrough
summary: "Register a dot-namespaced periodic routine with the runtime daemon and remove it cleanly when it is no longer needed."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How registration and pickup flow"
  request: "Sequence diagram showing the user running /lazy-routine.register, the skill writing the routine to a settings file (the shared lazy.settings.json for an expert routine or a plugin-declared command, the local lazy.settings.local.json for any other command), the daemon reading the routines on its next pass without restart and dispatching the new one, and the user later running /lazy-routine.unregister, which removes it from both files. The daemon performs no protection check when it dispatches. The only protection is at removal: the removal command refuses the built-in routines lazy-expert.pump and lazy-runtime.doctor, with or without --force."
source_skills:
  - lazy-routine.register
  - lazy-routine.unregister
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: a79ad7548384574ca5b5e3600438cfc491b1f0495c209179bf4d490be641f7da
code_sha: 9be491afd777a1a35dd22d09e49d7f35673eb3a51579efc4c45b1f6f887213e8
---
# Register a periodic routine with the runtime daemon

The runtime daemon runs registered routines in serial order on a schedule you control — no two routines ever contend over the working tree or git state. This walkthrough covers the full round-trip: add a routine, confirm the daemon picks it up on its next cycle without a restart, and remove it cleanly when the work is done. The two skills are `/lazy-routine.register` (a type-aware wizard that validates and writes the routine to your project's settings) and `/lazy-routine.unregister` (an idempotent removal that refuses to delete the built-in `lazy-expert.pump` and `lazy-runtime.doctor` routines).

## Outcome

After this walkthrough you know how to register any of the five routine types, verify the daemon picks the new routine up without a restart, and remove it cleanly. At the end of the register path the routine's name appears in the `routines` section of one of two settings files, and the daemon is scheduling it automatically. At the end of the unregister path the entry is gone and the daemon skips it from the next cycle forward.

## What you need

- `lazycortex-core` installed in the project with the expert runtime enabled (`/lazy-core.install` complete, then `/lazy-core.daemon-setup` so a background daemon drives this checkout). Without a daemon you can still run routines by hand with `/lazy-runtime.tick`.
- `.claude/lazy.settings.json` already bootstrapped and writable — re-run `/lazy-core.install` if it is absent.
- A dot-namespaced routine name in `<plugin>.<verb>` form (e.g. `lazy-review.tick`, `acme-lint.sweep`). A third `.<scope>` segment is allowed for a routine registered once per scope (e.g. `lazy-wiki.mirror-sync.<scope-id>`). For a routine of your own, the first part is a word for what the routine is about (e.g. `notes.backup`), never something starting with `lazy-`.
- For `inbox`-type routines: the inbox directory should be gitignored — the wizard checks and offers to add it if not.

## The journey

### Step 1 — Decide which routine type fits your use case

Before running the wizard, decide which of the five types matches what your routine does. All types share the same serial no-contention guarantee — the daemon runs one routine at a time.

Every type also takes one of two dispatch shapes:

- `command` — run a program on each fire. Use it when the work is always the same steps.
- `expert` + `request` — dispatch a job to a named expert via the expert-runtime queue. Use it when the work needs reading and judgement.

The validator enforces exactly-one of the two dispatch shapes. Choose the type, then you will be asked for the type-specific fields followed by the dispatch shape question.

A `command` is a list: the program first, then each argument as a separate string. The program is a full path, a `~/` path, a name on `PATH`, or the name of an installed plugin. A path relative to the checkout is refused. It is not a shell line, so `|`, `>`, `&&`, `*` and `$NAME` have to live in a script that you name instead. Keep your own scripts outside the project, because an expert's job can rewrite files inside it.

- **subprocess** — fire on a fixed interval (e.g. every 300 seconds). Required: `interval_sec`. Optional: `timeout_sec` (caps how long a spawned command may run; 300 seconds when absent). Good for lint sweeps, data refreshes, and any periodic invocation.
- **inbox** — watch a directory and fire once per item found. Required: `inbox_dir`, `interval_sec`. Optional: `filter`, `folder_glob` (name masks that let a folder count as one item, once it carries a complete `.folder-manifest.json`), `deferred_retry_sec`, `timeout_sec`.
  - With `expert + request`, the item's path is passed to the expert (`{file}` in the request) and the item is never copied. A succeeded job removes its item. A transient failure waits about an hour and is retried. Any other failure moves the item to `_quarantine/errors/` inside the inbox and opens an incident; so does a fifth transient failure in a row. Move the item back to have it processed again.
  - When the expert reports the reserved `deferred` outcome — work it cannot finish until something outside the runtime changes — the item stays in place and is offered again once it has waited `deferred_retry_sec` (default one day).
  - With `command`, the program gets the item's path and owns the item: the routine never removes it on success. A program that exits non-zero sends the item to quarantine.
- **schedule** — fire once per cron boundary (5-field cron expression). Required: `cron`. Use when wall-clock timing matters more than a fixed cadence. Missed boundaries collapse into one fire.
- **git** — watch local HEAD for new commits, new files, changed files, deleted files, or renamed files. Required: `watch`, `interval_sec`, `branch`. The `branch` field has to be present but has no effect: the watch always targets local HEAD, and remote sync is the daemon's own job. The optional `remote` field has no effect either. `repo_dir` defaults to `.` — change it only when the routine should watch a different checkout than the one the daemon runs in. Other optional fields:
  - `filter` — the same composite filter block `md-scan` takes, for watched paths worth narrowing by frontmatter.
  - `path_filter` — a git pathspec narrowing the watch before any item exists: one pattern or a list, exclude magic such as `:(exclude)<glob>` included.
  - `watch_runtime_trees` — default false; true lets the watch see the runtime's own tracked trees, which are otherwise subtracted from every watch.
  - `pair_renames` — default false; true makes a `new_files`, `changed_files`, or `deleted_files` watch drop renamed files instead of seeing each as a deletion plus an addition, for a routine family that handles renames through its own `renamed_files` routine.
  - `group` — the unit of work. The default `"all"` folds every changed path of a tick into one run carrying `dir: "."` and the `paths` list. `"file"` fires once per changed file, `"dir"` once per parent directory, and a list of directory globs once per matched directory, the deepest matching glob winning.

  A commit whose message ends with the git trailer `Lazy-Watch: skip` never produces an item for any `git` routine. Its changes are dropped, and the watch cursor still advances past it. Use the trailer on your own commits (a comment sweep, a formatting pass, a mechanical rename) when no `git` routine should react to them.
- **md-scan** — scan markdown files matching vault-relative globs, filter by frontmatter values, and fire once per match. Files are edited in place by the consumer — no move. Required: `paths` (list of globs), `interval_sec`. A plain glob (e.g. `requests/*.md`) does not reach into subdirectories; a glob containing `**` (e.g. `requests/**/*.md`) matches across any number of nested directories, including zero — use it for a coarse scope-root sieve and let the `filter` narrow it down. Optional: `filter` (composite filter block, e.g. `{"frontmatter": {"key": {"in": [...], "not_in": [...]}}}`) — a `null` value in the `in` list matches files where the key is absent or explicitly null, which is useful for picking up files that have never been processed; an absent `filter` matches all files. Also optional: `timeout_sec`, `can_commit_in_repo` (default true; false stops the expert from changing or committing files), and `change_gate` (`command` shape only; default true, which skips a file when nothing changed since its last clean run).

Several more fields apply to every type, asked after the type-specific fields and the dispatch shape:

- `hooks_enabled` (list of lazycortex hook short names) — which hooks may run inside this routine's own subprocesses. Defaults to empty, which keeps every lazycortex hook silent — the guard that stops a tree-writing hook from dirtying the worktree behind an autonomous commit. Set it only when the routine's command genuinely needs a specific hook to fire.
- `ignore_halt` (bool, default false) — let the routine tick while the daemon is halted. It also skips the post-tick working-tree check for that routine, so reserve it for routines whose entire job is clearing the stuck state.
- `git_author` (`{name, email}`) — the bot identity stamped on any commits the routine's own `command:` consumer makes (exported as `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL`). Set it whenever the routine's command commits on its own; the canonical form is `{name: <routine-family>, email: <routine-family>@bot.invalid}`. An address outside `@bot.invalid` is refused. Leave it unset and the routine's commits carry the daemon process's own identity.
- `parallel` (`{"paths": [...], "keys": [...]}`, `expert` + `request` only) — marks the routine's jobs as allowed to run beside another one and names what they will change. The mark does not affect the launch yet.
- `provider` and `model` — where the routine's jobs run and on which tier (`fable`, `opus`, `sonnet`, `haiku`). Absent means the expert's own values.
- `run_when` (list of rules) — spend conditions on the week's subscription window under which the routine may queue work, e.g. `[{"pace_below_percent": 100}]` to run only while spend is behind an even pace. Every condition of one rule must hold, and one rule that holds is enough. Without the key the routine always runs.

### Step 2 — Run the register wizard

Run `/lazy-routine.register`. The wizard asks for a name, then the type, then the type-specific fields in sequence.

For a `subprocess` routine the minimal exchange looks like:

```
Name:         notes.backup
Type:         subprocess
Command:      ["~/bin/backup-notes", "--daily"]
interval_sec: 86400
```

Where the routine lands depends on its command:

- A routine that asks an expert, or whose command an installed plugin declares as a routine command, goes to `.claude/lazy.settings.json`, which is shared through git.
- Any other command, such as the script above, goes to `.claude/lazy.settings.local.json`, which stays on this machine. The daemon runs commands with your rights, so it does not run a command of your own from the shared file.

Because the local file does not travel by git, register your own command in the checkout the daemon runs in. When you register it elsewhere, the wizard tells you.

For an `inbox` routine the wizard additionally checks whether `inbox_dir` is gitignored. If it is not, it asks whether to add `<inbox_dir>/` to `.gitignore` now (recommended), continue anyway and commit the moves yourself, or abort the registration — accept the recommended option. The `.gitignore` change is left uncommitted for you to commit when ready. Inbox routines move and remove files in the directory, so a tracked inbox directory would dirty the working tree and trip the daemon's halt protection. If your expert can report the reserved `deferred` outcome for this routine's work, set `deferred_retry_sec` to match how long you expect the blocking condition to take to resolve — the default of one day is a sensible starting point for anything that waits on a human or an external process.

For an `md-scan` routine the wizard asks for the glob list, the optional frontmatter filter dict, and the dispatch shape. Use a `**` segment in a glob (e.g. `requests/**/*.md`) when the routine should sieve an entire directory tree rather than one flat directory. A `null` value in the filter's `in` list matches files where the key is absent — useful for picking up files that have never been processed (e.g. `{"frontmatter": {"request_status": {"in": [null, "draft"], "not_in": []}}}`).

For a `git` routine, supply `watch` (one of `new_commits` / `new_files` / `changed_files` / `deleted_files` / `renamed_files`), `interval_sec` and `branch` (any branch name; it does not change what is watched). The `group` key sets the unit of work and defaults to `"all"`: every changed path of a tick is folded into one run carrying `dir: "."` and the `paths` list, whichever dispatch shape the routine uses. Set `"file"` for one run per changed file, `"dir"` for one per parent directory, or a list of directory globs (e.g. all the parts of one asset living under `specs/*/*`) for one run per matched directory. Whatever `watch` or `group` you pick, a commit carrying the `Lazy-Watch: skip` trailer at the end of its message stays invisible to this routine — no run fires for it, and the watch cursor moves past it as if it never happened. Add that trailer to your own commits when you want a mechanical or narration-only change to bypass every `git` routine watching the repo.

After the type-specific fields and the `command`/`expert`+`request` question, the wizard collects the shared fields. Accept the defaults (all unset) unless your routine needs a specific hook, needs to keep ticking through a daemon halt, commits under its own bot identity, or should run on another provider, model or spend condition.

The `group` setting is rejected together with `new_commits`, a boolean `group` value fails validation, and the retired `group_globs` key is no longer accepted — use `group` with a list of directory globs instead.

The skill validates the `<plugin>.<verb>` (or `<plugin>.<verb>.<scope>`) naming pattern and the per-type schema before writing anything. If validation fails it aborts with a clear message and nothing is written — fix the reported field and re-run. If `.claude/lazy.settings.json` is read-only or missing, the write fails; re-run `/lazy-core.install` to bootstrap it and check its permissions.

### Step 3 — Confirm the routine is registered

After the wizard completes it prints:

```
registered routine `<name>` in `<file>` (type=<type>, <key params>)
```

For a command of your own it adds that the routine is kept on this machine only.

To double-check, run `/lazy-core.doctor`, which names every routine that will not run and says why. You can also re-run `/lazy-routine.register` with the same name — it refuses with "already registered", which confirms the entry exists.

Registration never overwrites silently. To change an existing routine's shape you have two options: run `/lazy-routine.unregister` first and register again, or re-run `/lazy-routine.register` with `--force` to overwrite the entry in place. A plugin's install skill uses a third form, `--managed <key>,<key>`, which reconciles only the keys that plugin owns (its request template, path mask, filter block, protocol list) and leaves every other key — your answers — exactly as they stand. Keys the old entry never carried are filled in. In this mode the closing line reads `<outcome> routine <name> (managed: <keys>)`, where the outcome is `registered`, `refreshed`, or `unchanged`.

If the shared file already holds the name with settings your own command cannot be combined with, the registration is refused. Run `/lazy-routine.unregister <name>` and register again.

### Step 4 — Let the daemon pick it up

No restart is needed. The daemon re-reads the settings on every pass of its loop. A new `subprocess` routine runs at once and then every `interval_sec`.

If no daemon drives this checkout yet, set one up with `/lazy-core.daemon-setup`, or run the due routines by hand with `/lazy-runtime.tick`.

If the daemon has halted on a dirty working tree, run `/lazy-runtime.recover` to walk through cleanup and clear the halt block.

### Step 5 — Verify the routine fires

Every run of a routine leaves a line in `.logs/lazy-core/runtime/<date>.jsonl` with the routine's name, its exit code and the end of what it printed. A failed run also opens an incident for the routine.

For `expert` routines, run `/lazy-expert.list-jobs` to confirm jobs are appearing after the first fire. For an `inbox` routine whose expert can defer, the listing also shows a `deferred` job status while an item waits out its `deferred_retry_sec` window — the item is untouched in the inbox during that wait.

A new `git` routine records the current HEAD on its first run and dispatches nothing. It reacts to commits made after that.

A command that may not run from the shared file leaves only that routine out, with an incident; the others keep running.

### Step 6 — Remove the routine when no longer needed

Run `/lazy-routine.unregister <name>` (e.g. `/lazy-routine.unregister notes.backup`).

The skill checks the settings, removes the entry from the shared file and the local one, whichever hold it, and prints a confirmation. Unregistering a routine that does not exist is a no-op — it prints an INFO message and exits cleanly without an error.

Two built-in routines cannot be removed: `lazy-expert.pump`, which processes expert jobs, and `lazy-runtime.doctor`, which repairs stuck jobs and daemon halts. The removal command refuses both, even when you pass `--force` to the skill. Only uninstalling the plugin removes them.

A routine name is required; the skill aborts without one. If the removal fails because `.claude/lazy.settings.json` is unwritable, check that the file exists and is not read-only, and run `/lazy-core.install` if it is absent.

The daemon picks up the removal on its next cycle — no restart needed.

## After you're done

The routine is no longer in `routines` and the daemon skips it from the next cycle forward. To bring it back, call `/lazy-routine.register` again with the same name and configuration. Plugin install skills can re-register their routines automatically on the next install pass. Run `/lazy-core.doctor` at any time to verify the current routine registry and daemon state are consistent.

## How registration and pickup flow

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant registerSkill as /lazy-routine.register
  participant unregisterSkill as /lazy-routine.unregister
  participant sharedSettings as lazy.settings.json
  participant localSettings as lazy.settings.local.json
  participant daemon as Daemon

  user->>registerSkill: run /lazy-routine.register
  alt expert routine or plugin-declared command
    registerSkill->>sharedSettings: write routine
  else any other command
    registerSkill->>localSettings: write routine
  end

  Note over daemon: next pass, no restart
  daemon->>sharedSettings: read routines
  daemon->>localSettings: read routines
  daemon->>daemon: dispatch new routine
  Note over daemon: no protection check at dispatch

  user->>unregisterSkill: run /lazy-routine.unregister
  alt built-in routine lazy-expert.pump or lazy-runtime.doctor
    unregisterSkill-->>user: refuse removal, with or without --force
  else any other routine
    unregisterSkill->>sharedSettings: remove routine
    unregisterSkill->>localSettings: remove routine
  end
```
