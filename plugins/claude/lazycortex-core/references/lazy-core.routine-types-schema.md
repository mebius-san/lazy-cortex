---
description: The five runtime routine types (`subprocess`, `inbox`, `schedule`, `git`, `md-scan`) and their per-type cfg shapes, dispatch sub-shapes, common optional keys, and the composite `filter` block.
---
# lazy-core.routine-types — routine types and their cfg shapes

§ 8 of `lazy-core.runtime-schema.md`, extracted and read on demand: open this file when registering, validating, or debugging a `routines[<name>]` entry — which fields a type requires, what the `filter` block accepts, and how `inbox` / `schedule` / `git` / `md-scan` each turn a tick into dispatched work. The daemon's own config block and lifecycle stay in the parent, and a `§ N` cross-reference below that names no file names a section of that parent.

## 8. Routine types

Each entry under `routines` may carry an optional `type` field. Default is `subprocess`. Allowed values + per-type shape:

| Type | Required fields | Optional fields |
|---|---|---|
| `subprocess` (default) | `interval_sec` | `timeout_sec` |
| `inbox` | `inbox_dir`, `interval_sec` | `filter`, `deferred_retry_sec`, `folder_glob`, `timeout_sec` |
| `schedule` | `cron` | `timeout_sec` |
| `git` | `branch`, `watch`, `interval_sec` | `repo_dir`, `remote`, `path_filter`, `filter`, `group`, `watch_runtime_trees`, `timeout_sec` |
| `md-scan` | `paths`, `interval_sec` | `filter`, `timeout_sec`, `can_commit_in_repo`, `change_gate` |

`command`, `expert`, and `request` are absent from both columns on purpose: they sit in every type's optional set, and the dispatch shape across them is enforced separately by `_validate_command_or_expert`. So **every** row above additionally requires EITHER `command` OR `expert` + `request`, never both, never neither — the § 3 contract, uniform across all five types.

Which commands run, which settings file holds one, and how to write your own: `lazy-core.routine-commands.md`.

Every type additionally accepts the common keys `type`, `priority`, `protocol` / `protocols`, `ignore_halt`, `hooks_enabled`, `git_author`, `provider`, `model`, and `run_when` (plus the retired `isolate` / `allow_merge`, accepted but ignored) — `hooks_enabled` is the allow-list of lazycortex hook short names this routine's own subprocess may run (empty or absent silences all of them). `ignore_halt` lets a routine tick while the daemon is halted AND skips the post-tick working-tree check for it, so a routine that carries it must report its own failures.

`git_author` (`{name, email}`, the same shape as an expert entry's block) names the bot identity for any commits the routine's own subprocess makes: the daemon exports `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL` into every command-shape spawn via `build_routine_subprocess_env`, same coverage as the pump gives expert jobs. Committer is deliberately untouched — both consumers of automatic-commit identity (loop-detect and the coordinators' operator-vs-bot check) read the author. Canonical form: `<routine-family>@bot.invalid` (the RFC 2606 `.invalid` TLD is undeliverable by construction). Absent key is not an error — the routine commits under the daemon process's identity, as before. Loop-detect collects `git_author.email` from routines and experts alike, so a deterministic routine cycling on its own diff halts the daemon the same way an expert does.

`can_commit_in_repo` (md-scan only, default `true`) is the routine-side override of the per-expert commit right described in `lazy-core.expert-runtime-schema.md`. An md-scan routine is in-place by contract — the consumer edits the scanned file where it lies — so its dispatched jobs get `true` and may write and commit in the target repository. Setting it to `false` opts one routine out: the job's `config.json` carries `false`, and the pump appends the foreign-execution no-commit clause to the spawn prompt, so that expert must leave the scanned document and every other working-tree file untouched and return its output as data in `response.json` for the dispatcher to apply (its own persona side-channels — `.memory/<self>/`, `.logs/` — stay allowed). The routine's value always wins: md-scan passes an explicit boolean, so the expert entry's own default is not consulted for these jobs. No other routine type reads the field, and none accepts it.

`change_gate` (md-scan `command` shape only, boolean, default `true`) controls the change gate. With the gate on, a candidate is skipped when nothing changed since its last clean run. The recorded signature covers the walked files under the candidate's directory (paths, mtimes, sizes), the resolved command with the version of the plugin that provides it, and the routine's whole configuration. Upgrading the consumer or editing the routine therefore re-runs every candidate once. The signature can never see state that lives outside the candidate's folder: gitignored job markers, a job bundle's `DONE` / `DEAD` files, anything under `.runtime/` or `.experts/`. A routine that polls such state must set `change_gate: false`, which spawns the command for every matching candidate on every tick. A non-boolean value is rejected at validation.

`paths` globs: a pattern containing `**` is matched full-path-anchored with `**` spanning any number of segments (including zero); a pattern without `**` keeps `PurePath.match` semantics (right-anchored, `*` never crosses `/`). In `**`-bearing patterns character classes like `[abc]` are treated as literal text (only `*` and `?` are wildcards); patterns without `**` keep full `PurePath.match` semantics.

Closed-set strict validation: unknown type, unknown field, missing required, or per-type custom constraint violation → `RoutineConfigError` at registration time. The daemon re-validates every entry each time it loads the registry, so an entry written by hand, seeded by an install skill, or left behind by a schema change is rejected on read rather than at first dispatch — see `lazy-core.state-schema.md` § 10.

**Common optional fields (any type):** `protocol: <ref>` or `protocols: [<ref>, ...]` — declares which protocol(s) the routine's dispatched jobs follow. The dispatcher resolves each ref via `reference_resolver.resolve(..., category="protocols", ...)` and threads the resolved paths through to each job's `config.json`. Protocols are routine-side, not expert-side — expert entries in `lazy.settings.json[experts]` do NOT carry a `protocol` field. See `lazy-core.expert-protocols-contract.md`.

**Provider and model of a routine's jobs (any type):** `provider: <name>` and `model: <tier>` go before the expert's own values for every job the routine queues, a `command` routine's included: its subprocess receives `LAZYCORTEX_DISPATCHING_ROUTINE`, and each job it dispatches records the routine as `dispatched_by`.

- `provider`: a name in the local overlay's `providers`, or `claude` for the Claude subscription.
- `model`: one of `fable`, `opus`, `sonnet`, `haiku`, on every provider.
- A key left out keeps the expert's value. A routine that sends an expert to another provider sets `model` too when the expert pins a full model name, because a provider takes a tier only.
- Both are read again when the job starts, so a changed routine moves the jobs already queued.

**Conditions on the spent week (any type):** `run_when: [<rule>, ...]` names when the routine may queue work. Every condition of a rule must hold, and one rule that holds is enough. Without the key the routine always runs.

| Condition | Value | Holds when |
|---|---|---|
| `spent_below_percent` / `spent_above_percent` | 0–100 | the spent percent of the week is strictly below / above the value |
| `window_day_from` / `window_day_to` | whole number 1–7 | the day of the week is not before / not after the value; day 1 starts at the reset |
| `pace_below_percent` / `pace_above_percent` | 0 or more | the spend against the part of the week gone by is strictly below / above the value; 100 is an even spend |
| `hours_to_reset_below` / `hours_to_reset_above` | 0–168 | strictly fewer / more hours than the value are left to the reset |

- The week is that of the routine's `provider`, else of its expert's, else of `claude`. A `command` routine without `provider` is judged by `claude`.
- Spent percent unknown, or measured before the last reset: the routine does not run.
- No rule holds: the tick queues nothing, exits 0 with the note `no rule of run_when holds`, opens no incident, and the next due time asks again. An `inbox` routine still settles its finished jobs; a `git` routine keeps its cursor, so the changes wait for the next tick that runs.
- `daemon.rate_limit_guard.stop_at_percent` still decides whether a queued job starts (`lazy-core.runtime-schema.md` § 2).

`RoutineConfigError` at registration and at every read of the registry. A mistake about the provider leaves out this routine alone, with one `routine:<name>` incident:

- `run_when` for a provider whose `billing` is `api`: it is paid per token and has no window to use up.
- `provider`, or the provider `run_when` is judged by, not declared in the checkout's local overlay or not valid.

A mistake in the entry itself halts the daemon like any malformed entry:

- An empty `run_when` or an empty rule, an unknown condition, a value out of its range, or `window_day_from` after `window_day_to`.
- `model` outside the four tiers.
- Any of the three keys on `lazy-expert.pump`, which runs the jobs of every provider.

Two rules, either of which lets the routine run: on day 6 with less than 60 percent spent, or at any time the spend is behind an even pace.

```json
{ "type": "schedule", "cron": "0 * * * *", "expert": "<name>", "request": { "task": "<text>" },
  "provider": "chatgpt", "model": "opus",
  "run_when": [
    { "window_day_from": 6, "window_day_to": 6, "spent_below_percent": 60 },
    { "pace_below_percent": 100 }
  ] }
```

**Parallel mark of a routine's jobs (any type, `expert` + `request` shape only):** `parallel: {"paths": [...], "keys": [...]}` marks every job the routine queues as allowed to run beside another one and names what the job will change. The meaning of the object, what counts as a conflict, and that the mark does not affect the launch yet: `lazy-core.expert-runtime-schema.md` § Parallel mark.

- Elements of `paths` and `keys` take the same placeholders as this type's `request`: `{file}` for `inbox` and `md-scan`, `{cron_fire_ts}` and `{cron_fire_unix}` for `schedule`, the item's variables for `git`. A `subprocess` routine substitutes nothing, so its elements are literal text.
- An element that is exactly one list placeholder (`"{paths}"` of a `git` routine) adds each member of the list as its own element.
- In `paths`, an absolute path inside the repository becomes a path from its root, so `{file}` and `{file}/**` work. In a `git` routine with `repo_dir`, an element that begins with a path placeholder is read from the root of the watched repository and converted the same way; any other element is read from the root of the daemon's repository.
- An item outside the repository is named in `keys`. In `paths` it is refused: no job is queued for it, and the tick result carries a non-zero `exit` and an `error`. The other items of the tick are dispatched as usual, and a `git` routine retries the refused item on the next tick.
- `RoutineConfigError` at registration: the field beside `command`, a value that breaks the shape above, an element with a malformed placeholder, or an element of `paths` without a placeholder that is absolute or leaves the root. An element with a placeholder is checked at the tick, once rendered.

```json
{ "type": "inbox", "inbox_dir": "inbox", "interval_sec": 60,
  "expert": "<name>", "request": { "file": "{file}" },
  "parallel": { "paths": [ "{file}" ], "keys": [ "mailbox:family" ] } }
```

**Retired worktree-isolation fields (any type):** `isolate` and `allow_merge` belonged to the retired routine-side worktree path. They are still ACCEPTED by validation (a consumer's config must not start failing over a dead flag) but ignored, with a stderr warning per occurrence; `lazy-core.doctor` / `lazy-core.autocheckup` offer the prune. Job-level isolation lives in `experts[<name>].workspace` instead — see `lazy-core.expert-runtime-schema.md` § Workspace.

### `inbox`

Scans `inbox_dir` each tick. An item is never copied into the job bundle: only its **path** is passed, so the inbox is the single source of truth for the item (parity with `git` / `md-scan`, which also pass a path). What the expert receives and may do to the item is the wire contract `lazy-core.inbox-protocol.md`.

**Items.** A regular file in the inbox root is one item. A folder in the inbox root is one item — a folder asset, such as a mail with its attachments — only when the routine declares `folder_glob`, a list of non-empty `fnmatch` masks matched against the folder's name; without the key folders are not seen. A dot name, a symlink and the `_quarantine` subfolder, with everything in it, are never items, whatever the masks. The `filter` block judges a folder as it judges a file, with an empty frontmatter, so its `basename` condition applies.

**A folder becomes an item only when it is complete.** Its root holds `.folder-manifest.json`, a JSON object whose `files` lists one `{"path", "size", "sha256"}` record per file of the folder: `path` relative, written with `/`, never `..` or a leading `/`; `size` in bytes; `sha256` the hex digest of the content. The folder is ready when every listed file lies at its path as a regular file with that size and digest, the tree holds no other regular file besides the manifest, and no symlink. Until then the folder waits in place: the first sighting is recorded, and a folder still incomplete a day (86400 s) after it opens one incident, `inbox-folder:<routine>:<name>`, kind `routine_error`, cause `inbox_folder_incomplete`, severity `warn`, its detail the reason on one line. The incident closes once the folder is ready or gone. A waiting folder never fails the tick.

`command` sub-shape — spawn `command + [<absolute-path-to-item>]` per item (blocking, one at a time); a folder item passes the folder's path. The consumer owns the item; the routine never removes it on success. A consumer that ran and exited non-zero sends the item to quarantine at once, and the tick does not fail for it; an item the consumer already moved away fails the tick instead, as before. A consumer that could not be started fails the tick and counts one spawn failure for the item: a run that starts resets the count, and the fifth failure in a row sends the item to quarantine.

`expert + request` sub-shape — two passes per tick:

1. **Reconcile** finished work via `completed_dedup_jobs`, for every prior job keyed on an inbox path:
   - A **duplicate** (a finished `outcome` carrying the token `duplicate`: the item is already in the domain data) whose item still is the one dispatched moves it to `<inbox_dir>/_quarantine/duplicates/<name>` (`<name>-2`, `<name>-3`, … when the name is taken), consumes the bundle and resets the item's spawn-failure count. It opens no incident. An item that cannot be moved stays parked behind its bundle, fails the tick, and is moved on a later tick.
   - A **success** (any other explicit finished `outcome`) whose item still is the one dispatched removes it — a file is unlinked, a folder removed whole — consumes the bundle and resets the item's spawn-failure count. The identity is a fingerprint taken at dispatch: device, inode, size and mtime for a file; device and inode of the directory plus the sha256 of the manifest bytes for a folder. A path that now holds a different item retires the bundle without touching it, so the fresh arrival is dispatched on its own.
   - A **transient** failure (`category: "transient"`: the spawn faulted, not the work) stays parked while it is younger than `TRANSIENT_RETRY_AGE_SEC` (1 h). Older, it counts one spawn failure for the item and retires the bundle, so pass 2 re-dispatches the item on this tick; the fifth in a row sends it to quarantine instead.
   - A **deferral** (`outcome: "deferred"`: the work ran, judged the input not actionable yet, and left it as it found it) stays parked until it is older than the routine's optional `deferred_retry_sec` (default `86400`, one day), then retires without touching the item. A deferral neither counts nor resets the spawn-failure count.
   - **Any other failure** — the work itself failed, or the response claims no outcome — sends the item to quarantine at once.
   - **A session stopped at a limit** — the pump retries the job itself while `daemon.time_limit_max_retries` (time limit, absent: 1) or `daemon.budget_max_retries` (spend limit, absent: 0) lasts, and the bundle stays unfinished meanwhile, so the routine sees nothing. Once the retries run out the job closes as `logical`: it is never a transient failure, so it is not re-dispatched after `TRANSIENT_RETRY_AGE_SEC` and goes to quarantine at once like any other failure, its attempt count being the item's spawn-failure count plus one.
2. **Dispatch** every remaining item: render `request` (substitute `{file}` with the item's **absolute path** in any string value) and dispatch one job keyed on that path (`dedup_key = <path>`), so an in-flight or parked item is never dispatched twice. A folder's job carries the protocol `lazycortex-core:lazy-core.inbox-protocol` beside the routine's own.

**Quarantine.** A quarantined item moves to `<inbox_dir>/_quarantine/errors/<name>` (`<name>-2`, `<name>-3`, … when the name is taken), its bundle is consumed and its spawn-failure count dropped, and one incident opens: `inbox-quarantine:<routine>:<name in quarantine>`, kind `routine_error`, cause `inbox_item_quarantined`, severity `error`, its detail the name, the number of attempts and the last failure's message. The incident closes on the first tick after the name has left `_quarantine/errors/`: the operator deleted the item or moved it back, and an item moved back is dispatched afresh with a new count. An item that cannot be moved stays parked behind its bundle with its count kept, fails the tick, and is moved on a later tick.

**Quarantine upkeep.** Every tick first moves each visible entry lying directly in `_quarantine/`, other than the `errors` and `duplicates` folders, into `_quarantine/errors/` under its own name (`-2`, `-3`, … when taken), so a quarantine of the older layout keeps its open incidents. It then deletes every entry of `_quarantine/duplicates/` set aside at least 30 days ago; an entry found there without a recorded time is timed from that tick. Nothing in `_quarantine/errors/` is ever deleted by the routine.

**Bookkeeping.** The waiting folders, the spawn-failure counts and the times duplicates were set aside live in `.runtime/lazy-core.inbox.<routine>.json` (`lazy-core.state-schema.md` § 9); an unreadable file reads as empty. An item that has left the inbox loses its count, so a later item under the same name starts from scratch. A tick that cannot write the file fails with the fixed error `inbox: state write failed`, the file named under `errors`.

The expert reads the item at the given path in place. It may move or delete the input **only as its last action on success** — see `lazy-core.expert-runtime-contract.md` ("What you must not touch"). On any failure the original must stay put: it is the only copy left to reprocess.

### `schedule`

Fires when the cron expression has crossed a fire boundary since `last_run`. Skip-on-miss: multiple missed boundaries collapse to one fire (no catch-up).

Cron grammar: standard 5-field POSIX cron (`minute hour day month dow`). Supports `*`, `N`, `*/S`, `N-M`, `N-M/S`, comma lists. Day-of-week uses Sun=0..Sat=6. Day/dow uses AND when both restricted (deviation from POSIX OR — uncommon in real patterns). See `bin/cron.py`.

Sub-shapes:
- `command`: spawn subprocess (delegates to `dispatch_subprocess`).
- `expert + request`: dispatch one job to the expert; request template gets `{cron_fire_ts}` (ISO-8601) and `{cron_fire_unix}` (unix seconds) substituted.

### `git`

Watches local `HEAD` and dispatches one job per item per `watch`. Closed enum + per-watch templating variables:

| `watch` | Variables exposed in `request` template |
|---|---|
| `new_commits` | `{sha}`, `{short_sha}`, `{subject}`, `{author_name}`, `{author_email}`, `{commit_ts}` |
| `new_files` | `{path}`, `{paths}`, `{status}`=A, `{sha}`, `{author_name}`, `{author_email}` |
| `changed_files` | `{path}`, `{paths}`, `{status}` (A or M), `{sha}`, `{author_name}`, `{author_email}` |
| `deleted_files` | `{path}`, `{paths}`, `{status}`=D, `{sha}`, `{author_name}`, `{author_email}` |
| `renamed_files` | `{old_path}`, `{new_path}`, `{paths}`, `{old_paths}`, `{sha}`, `{author_name}`, `{author_email}` |

`new_files`, `changed_files` and `deleted_files` read the range with rename detection off,
whatever the repository's `diff.renames` setting: a renamed file, edited or not, is its old
path in `deleted_files` and its new path (`A`) in `new_files` and `changed_files`, and a
copied file is its new path (`A`). Only `renamed_files` pairs the two paths of a rename, so a
routine that watches it beside one of the other three sees the same rename from both sides.

`pair_renames` (optional boolean, default `false`) is for a routine family that handles renames
through its own `renamed_files` routine. Set to `true` on a `new_files`, `changed_files` or
`deleted_files` routine, it reads the range with git's rename detection on, whatever
`diff.renames` says, and drops every rename: neither path of a renamed file reaches that routine.
Copies are not detected in this mode, so a copied file still arrives as its new path (`A`). The
key has no effect on `new_commits` and `renamed_files`.

Every file-level watch exposes `{paths}` — the same list a grouped item carries, holding the
one path when nothing was grouped. A rename exposes `{old_paths}` beside it, each old path at
its new path's index. Writing a request against `{paths}` therefore serves every `group` mode
alike, and changing the mode later changes how many units are dispatched without changing the
request's shape.

**Whole-leaf placeholders keep their type.** A `request` string leaf that is exactly one
placeholder and nothing else (`"paths": "{paths}"`) substitutes the value itself, so a list
reaches the job as a JSON array. A placeholder with surrounding text formats as text as
before, and a doubled-brace literal (`"{{paths}}"`) stays literal.

**`Lazy-Watch: skip` trailer.** A commit whose message carries the git trailer `Lazy-Watch: skip`
(a trailer line at the end of the body, value case-insensitive) is invisible to every git watch,
whatever its `watch` mode or dispatch shape: the commit item itself is dropped, a path the marked
commit was the last to change is re-keyed to the newest unmarked commit of the range that touched
it, and a path only marked commits changed dispatches nothing. The cursor still advances past the
commit. It is the author's declaration for a mechanical mass commit — a comment template applied
across a catalogue, a formatting sweep, a rename — that no watcher should react to; any other
trailer value leaves the commit visible.

**`path_filter`** (optional) — a git pathspec narrowing the watch before any item exists,
given as one pattern or a list of them. Exclude magic works, so
`[":(exclude).memory/**", ":(exclude)vendor/**"]` subtracts both trees from the whole
enumeration. This is the only filter that costs nothing per skipped path: the composite
`filter` block reads each candidate file, and an `expert`-shape routine pays for a whole job
before the worker can decide the path was irrelevant.

**`group`** (optional, file-level watches only — rejected with `new_commits`, whose items are
always one per commit) — the unit of work one tick dispatches. It governs both dispatch shapes
the same way: an `expert` routine queues one job per unit, a `command` routine spawns the worker
once per unit with the unit's item as its JSON argv. One key, four modes:

| `group` | Unit | Item shape |
|---|---|---|
| `"all"` (default when absent) | Every surviving item of the tick as ONE unit. | `{dir: ".", paths, sha, author_name, author_email}` plus `old_paths` on a rename watch and `status` when every member shares one. |
| `"file"` | One unit per changed file. | The plain file-level item (`{path, paths, status, sha, …}`). |
| `"dir"` | One unit per parent directory of the changed files; a root-level file is its own unit. | `{dir, paths, sha, author_name, author_email}` per directory. |
| `[<glob>, …]` | One unit per directory a glob matches; a path outside every glob stays a file-level unit. | `{dir, paths, …}` per matched directory. |

The default is the whole list because that is the one unit that cannot fan out: a consumer
that omitted the key gets one call or one job per tick and decides for itself how much work
that is — a whole-tree rename reaches a curator as a single batch instead of one job per
directory. A consumer that genuinely wants a job per file says `"file"`; a consumer whose unit
is a folder says `"dir"` or names the folder globs. With a glob list the deepest matching glob
wins — the list is a set, not an ordering; a glob matches segment-by-segment (`*` never crosses
`/`); a file lying AT the glob's depth (a folder-note beside the group dirs) and any path
outside every glob stay ordinary file-level items. A grouped item's `{sha}` /
`{author_name}` / `{author_email}` name the last commit touching its `dir` in the scanned
range (the range's last commit for `"all"`). The unit is also the retry unit of a `command`
routine (below).

Any other value — a boolean, an unknown string, an empty or ill-typed list — is a
`RoutineConfigError`, and so is the retired `group_globs` key: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-migrate --apply`
(`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file, run through the interpreter, never bare)
rewrites a registration that still carries the old shape (`group: false` → `"file"`,
`group: true` → `"dir"`; `group_globs` is dropped so the whole-tick default takes over — a
consumer that really wants a unit per named directory declares the list again under `group`).

`last_seen_sha` tracked in state.json's `git_watch.<name>` block. First run records the current local HEAD and dispatches nothing (no history backfill). Non-ancestor baseline-reset (e.g. after a rebase pull rewrites history) resets the baseline and computes no fresh items over the discarded range.

**`command`-shape retry cursor.** A unit whose spawned worker exits non-zero is recorded in `git_watch.<name>.failed_items` (`{sha, ..., reason}` — the full item dict plus a bounded `reason` string carrying the exit code and a trimmed stderr tail) instead of being silently dropped; `last_seen_sha` still advances past it so one broken unit never stalls the rest of the range. The next tick retries every `failed_items` entry — in order, before any fresh unit — and clears an entry on success; a repeat failure leaves it in place (no retry cap: a permanently failing unit is a permanently visible line in the daemon's routine-tick journal, the operator's diagnostic). An entry whose `sha` history no longer knows (a later force-push rewrote it away) is dropped instead of replayed, using the same ancestry check the baseline-reset guard uses; the tick's `note` field reports the drop. This applies only to the `command` sub-shape — the `expert + request` sub-shape dispatches jobs asynchronously and has no synchronous exit code to observe.

**Partial failure of a multi-path unit.** A worker that handled some of a unit's `paths` and failed on others narrows what is retried by printing, as the LAST line of its stdout, a JSON object carrying `failed_paths` — the subset of the unit's `paths` it could not handle — and exiting non-zero. The retried entry then carries only those paths, in the order the worker reported them (with `old_paths` narrowed index-aligned), instead of the whole unit, so the paths that succeeded are not replayed. A worker names a path that keeps failing last, so it does not hold up the ones behind it. A non-zero exit with no such line, or a `failed_paths` naming no path of the unit, retries the unit whole.

**A spawn that fails loses no finished work.** When spawning the worker itself fails — the worker outlives `timeout_sec`, or the command cannot be started — the tick still ends as a failed tick (`command_dispatch_failed`), but its state is written first. The unit whose spawn failed and every unit of the tick not yet attempted are recorded in `failed_items`; a worker stopped at `timeout_sec` that prints the `failed_paths` line on SIGTERM, before it exits, has its unit narrowed to those paths. The units that already succeeded are not, and `last_seen_sha` advances to the tick's HEAD. The next tick retries the recorded units ahead of fresh ones, so a worker that keeps timing out never makes the scanned range grow.

**A worker past its timeout is asked to stop first.** This holds for every `command` routine, whatever its `type`. At `timeout_sec` the daemon sends the worker SIGTERM and gives it up to 60 seconds to commit or put back what it is writing and exit. Only a worker still running after that is killed. A worker without a SIGTERM handler ends at once. A worker that writes tracked files handles the signal, because a file left written and uncommitted halts the daemon.

**The worker knows its timeout.** Every routine subprocess receives `LAZY_ROUTINE_TIMEOUT_SEC` — the routine's `timeout_sec`, or the default when the key is absent. A worker over a large multi-path unit uses it to stop before the daemon kills it: it handles what fits, reports the rest under `failed_paths`, and exits non-zero, which turns one oversized unit into several ticks of progress instead of a timeout that repeats.

- `lazy-expert.pump`: `LAZY_ROUTINE_TIMEOUT_SEC` carries the routine's own `timeout_sec`, the session limit of an expert without its own; the daemon waits for the pump by the longest session limit plus 60 s.

The `remote` config field is vestigial for the watch — remote sync is the daemon's job (`daemon.git.remote_sync` / `_git_pre`). It is accepted but ignored. By the time `dispatch_git` runs, `_git_pre` has already pulled remote commits into the local branch, so local HEAD reflects both local system commits and pulled-in remote commits — one watch covers both, and a remote-less repo works with no fetch.

The git watch itself is working-tree-neutral: only read-only `rev-parse`/`log`/`diff`. What it dispatches is not — a `command` routine may write and commit, so the halt invariant is the consumer's responsibility, not the watch's.

### Composite `filter` block (`inbox`, `git`, `md-scan`)

The optional `filter` key on `inbox`, `git`, and `md-scan` routines is a composite predicate block. Each declared sub-key must pass (AND semantics), except `any_of` (below), which is itself an OR over composite members. An empty or absent block accepts every item.

**`filter.frontmatter`** — per-key `{ in, not_in }` predicates applied to the item's parsed YAML frontmatter. `in` (allow-list) and `not_in` (deny-list) both AND with each other and with other keys. `null` in either list matches a missing key or an explicit `null`. Non-markdown items and unreadable files parse to `{}` — a `null`-accepting predicate keeps them; a value-requiring predicate drops them. The legacy bare-list/scalar form is rejected.

**`filter.folder_note`** (tri-state) — constrains matches by folder-note status. A file `p` is a folder note iff `Path(p).stem == Path(p).parent.name` (e.g. `plugins/claude/lazycortex-core/lazycortex-core.md`) and its frontmatter carries no non-empty `spec_doc_type`. A file with that key is a spec document that keeps its further files in a folder of its own name: it counts as a document, so `false` keeps it and `true` drops it. Obsidian plugin settings are never consulted; the convention is hardcoded.

| Value | Effect |
|---|---|
| `true` | Match only folder notes. |
| `false` | Exclude folder notes. |
| absent | No constraint — both pass. |

Items with no file path (e.g. `new_commits` git-watch items) are treated as non-folder-notes: `folder_note: true` excludes them, `folder_note: false` keeps them. Must be a boolean when present — a non-boolean value raises `RoutineConfigError`.

**`filter.basename`** — a `{ in, not_in }` predicate applied to the item's file basename (`Path(path).name`). Same allow-list/deny-list semantics as `filter.frontmatter`'s per-key predicates. Items with no file path (e.g. `new_commits` git-watch items) match against `None` — a `null`-accepting predicate keeps them; a value-requiring predicate drops them.

Example combining all three flat sub-keys:

```json
{
  "filter": {
    "folder_note": true,
    "frontmatter": {
      "stage": { "in": ["draft"], "not_in": [] }
    },
    "basename": { "in": ["design.md", "tech.md"], "not_in": [] }
  }
}
```

**`filter.any_of`** — a non-empty list of composite filters (each shaped like the `filter` block itself: `frontmatter` / `folder_note` / `basename`), matching when **any** member matches (OR semantics). Mutually exclusive with a flat `frontmatter` / `folder_note` / `basename` at the same level as `any_of` — declaring both raises `RoutineConfigError`. Each member is validated with the same closed sub-key vocabulary; an unknown key inside a member raises `RoutineConfigError`. Members do not nest further `any_of`. An empty `any_of: []` raises `RoutineConfigError` rather than silently matching nothing forever — the inverted polarity of an absent/empty flat filter, which accepts everything.

Example — matches a status folder-note OR any of a fixed set of sibling doc basenames:

```json
{
  "filter": {
    "any_of": [
      { "frontmatter": { "spec_role": { "in": ["status"], "not_in": [] } } },
      { "basename": { "in": ["design.md", "architecture.md", "code-plan.md"], "not_in": [] } }
    ]
  }
}
```
