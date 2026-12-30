---
description: The daemon's persisted state — the `.runtime/state.json` schema and its thirteen halt reasons, the working-tree protection invariants, and the `external_dirs` section with its `run_here` gate.
---
# lazy-core.state — persisted state, halt invariants, external dirs

§§ 9, 10 and 15 of `lazy-core.runtime-schema.md`, extracted and read on demand: open this file when a daemon is halted and you need the reason's meaning and its recovery path, when judging whether a routine may leave the working tree dirty, or when a checkout's working directories are symlinked in from outside the repository. The three sections keep the numbers they carried in the parent, and a `§ N` cross-reference below that names no file names a section of that parent.

## 9. State persistence

The daemon persists scheduling and halt state at `<repo>/.runtime/state.json`. Atomic temp+rename writes; load returns an empty schema on absent or unparseable file (so a corrupt state file never crashes the daemon). The directory is bootstrapped alongside `.logs/` by `/lazy-core.install` Step 7 and is listed in `.gitignore`.

Schema:

```json
{
  "last_run": {
    "<routine_name>": <unix_ts>
  },
  "git_watch": {
    "<routine_name>": {
      "last_seen_sha": "<full_hex>",
      "first_seen_sha": "<full_hex, optional>",
      "failed_items": [{ "sha": "<full_hex>", "...": "<rest of the item dict>", "reason": "<exit code + trimmed stderr tail>" }]
    }
  },
  "daemon_halted": {
    "halted_since": <unix_ts>,
    "triggered_by": "<routine_name|_git_pre|_git_post|_loop_detect|_commit_guard|run|lazy-expert.pump>",
    "reason": "uncommitted_changes|git_pull_diverged|git_push_failed|git_remote_unavailable|git_local_failed|git_rebase_not_started|suspected_loop|inbox_collision|routine_config_invalid|config_violation|rate_limit|forbidden_commit",
    "dirty_paths": ["<git status --porcelain line>", ...],
    "resets_at": <unix_ts, rate_limit only>,
    "commits": ["<full_hex> <subject>", ..., forbidden_commit only],
    "claim_head": "<full_hex, forbidden_commit only>",
    "jobs": ["<expert>/<job_id>", ..., forbidden_commit only],
    "expert": "<expert_name|null>",
    "job_id": "<job_id|null>",
    "metric_pending": <true, while a halt counted by no process waits for the daemon to count it>
  },
  "forbidden_commits": [
    { "expert": "<expert_name>", "job_id": "<job_id>", "claim_head": "<full_hex>", "commits": ["<full_hex> <subject>", ...] }
  ],
  "provider_holds": {
    "<provider>": { "until": <unix_ts>, "cause": "provider_refused|provider_outage", "streak": <int> }
  },
  "rate_limit_released_at": <unix_ts>
}
```

`rate_limit_released_at` is the moment of the operator's last `/lazy-runtime.recover` that released this project's queue. A reading, a stop or an API's counted spend measured no later than it does not hold this project; other projects are not affected (`lazy-core.runtime-schema.md` § 2, `rate_limit_guard`). Absent when the queue was never released.

`provider_holds` records the stop of one provider after a run failed in a way a wait cures. Jobs of that provider stay queued until `until`; the daemon is not halted, and the jobs of every other provider, routines without a model and git sync go on. `claude` names the Claude subscription.

- `provider_refused` — a run bound to a `providers` entry exited non-zero with at least one `system` frame of subtype `api_retry` and `error_status` 429 in its stream. Term: 1800 seconds; the streak does not change.
- `provider_outage` — a run exited non-zero, and its last `api_retry` frame shows a failure a pause can cure: `error_status` null (the request got no HTTP response), 5xx, or 429. A frame whose `error` is `authentication_failed`, `oauth_org_not_allowed`, `account_on_hold`, `billing_error`, `invalid_request`, `model_not_found`, `cloud_credential_error` or `max_output_tokens` is not curable, and neither is a 429 while the Claude subscription's own window holds this project. Term: 300 seconds for the first outage in a row, 1800 for a repeated one; `streak` counts them.
- Job: stays queued, `PID` and `CLAIM_HEAD` removed, `attempts` as before the claim, no `transient_errors` entry, no `response.json`; its transcript is kept after an outage.
- Incident: `provider-hold:<repo>/<provider>`, kind `daemon_error`, severity `warn`, the cause as above, carrying the run's `expert` and `job_id`.
- End: once `until` has passed one job tries again, and a new failure holds the provider anew. The first run on the provider that exits 0 removes its entry and closes the incident; the block goes with its last entry. `/lazy-runtime.recover` ends every term at once.
- A run with no `api_retry` frame, or whose last one is not curable: transient error, no hold.

`forbidden_commits` is absent when no forbidden commit is recorded. Each record is one barred job found to have committed (or whose commits could not be listed — then `commits` holds one line saying so). The list holds every publish of the daemon — the publish after each routine and the tail publish — for as long as it is non-empty, whatever halt stands or lifts meanwhile: once no halt stands while a record remains, the next iteration raises the `forbidden_commit` halt again from the records (`triggered_by: _commit_guard`). A record found while a `forbidden_commit` halt stands is merged into that block (its job joins `jobs`, its lines join `commits`) and added to the `halt:<repo>` incident as an event naming the job and its commits, without counting the halt again; a record found under any other halt waits for it. Only `/lazy-runtime.recover` resuming a `forbidden_commit` halt removes records, and only those of the jobs its block lists in `jobs` — the ones the operator saw; the halt and those records go in one state write. Resuming any other halt leaves every record. A failed listing already on record for a job is not recorded again, whatever claim head a later attempt recorded. The hashes reported for a job are kept in its bundle (`reported_commits`): they are never reported again, and a job carrying them never counts as a success — the pump closes it as a logical failure whenever it next touches it (dead scan or claim), without spawning it again.

`daemon_halted` is absent when healthy. `metric_pending` is written by a halt writer that has no metrics (the expert pump runs as a subprocess) and so could not move `daemon_halts_total` itself; the daemon, which owns metrics, counts the halt and removes the mark in one step the first time it observes the block, so each halt is counted exactly once. A writer with metrics counts the halt directly and never sets the mark. A block without the mark — already counted, or written before the mark existed — is never counted on observation. `git_watch` is absent when no `git`-type routines are registered. `failed_items` is absent (or empty) when nothing has ever failed, or once every prior failure has cleared. A legacy `worktree_tasks` block may linger from the retired routine-side worktree path; nothing reads it anymore. `dirty_paths` is empty for git-related halt reasons (the tree is presumed clean at halt time; the halt cause is in the branch/remote state, not the working tree).

**Halt reasons.** Twelve values reach this field. Eleven of them are members of `HaltReason` in `bin/constants.py`, whose docstring calls itself the closed set; `config_violation` is the twelfth and is **not** a member — the daemon writes it as a bare string literal at the routine-error escalation. Read the enum as the vocabulary of everything except that one value, never as the whole field.

- `uncommitted_changes` — routine left the working tree dirty (see § 10). Recovery: dirt-cleanup wizard via `/lazy-runtime.recover`.
- `git_pull_diverged` — pre-tick fetch found that local and origin both have commits the other doesn't, and `remote_sync` is `"pull"`, so the daemon has no publish of its own to replay the local ones with. Under `"pull_push"` the daemon rebases them itself and this reason is never written. Recovery: operator repairs branch state manually, then `/lazy-runtime.recover` clears the halt.
- `git_push_failed` — post-tick push retried `POST_TICK_MAX_PUSH_ATTEMPTS` (3) times and kept failing. Recovery: operator investigates push refusal (auth, branch protection, persistent race), then `/lazy-runtime.recover`.
- `git_remote_unavailable` — a pre- or post-tick git failure whose stderr names an unreachable remote (network, DNS, remote read). Recovery: self-clearing — once the halt is ≥1h old, the hourly doctor tick probes `git ls-remote` and resumes the daemon when the remote answers; `/lazy-runtime.recover` clears it earlier.
- `git_local_failed` — a pre- or post-tick git failure whose stderr named no transport marker (a held `index.lock` past the retry backoff, a bad ref, checkout permissions — or a network failure whose stderr the transport classifier didn't recognise). Recovery: when `triggered_by` is a sync step (`_git_pre` / `_git_post`), the same hourly doctor probe clears it once the remote answers; otherwise, or to clear earlier, operator inspects the checkout and runs `/lazy-runtime.recover`.
- `git_rebase_not_started` — the pre-tick sync or the post-tick publish found diverged histories, and the rebase onto origin did not start or stopped without a content conflict: an untracked file sits where a commit must land, another rebase is already in progress in the checkout, or git could not create a commit (no identity, a failing signer). The same reason is written when a real conflict was met but the discard could not be journalled. `triggered_by` is `_git_pre` or `_git_post`, the step that met it; nothing was discarded, so the local commits stay unpublished, and the cause is in the halt detail. Recovery: never self-clearing — the doctor probe leaves it alone, since a reachable remote says nothing about the file in the way; operator clears the named cause, then `/lazy-runtime.recover` (mode `manual-fix`).
- `suspected_loop` — loop-detection heuristic fired: one identical diff (`git patch-id --stable`) was committed ≥ `loop_detect_threshold` times by the same registered-bot author within the `loop_detect_window` commit window. Commit volume alone never trips it — only a diff that keeps re-landing unchanged, directly or as one leg of an oscillation. The offending patch-id, author, and repeated commit subjects are in the halt detail — the `halt:<repo>` incident and the runtime journal — not in the halt block, which carries no detail field. Recovery: operator investigates the routine's commit pattern and runs `/lazy-runtime.recover` (mode `manual-fix`) once resolved. The rule reads a commit window rather than a live process, so a resume while the repeated commits are still inside `loop_detect_window` re-halts on the very next iteration even after the producer is fixed.
- `inbox_collision` — the startup collision check found another checkout on this host driving the same physical expert inbox. `triggered_by` is `run` (the daemon's startup path, not a routine) and the halt detail names the colliding checkouts. The halt is symmetric and permanent: both checkouts halt, and retiring the other supervisor unit does not release the survivor. A collision created while a daemon is already running is invisible to it until its next start — the newly started daemon is the one that sees it and halts. Recovery: operator gives one checkout an inbox of its own (or retires that checkout), then `/lazy-runtime.recover` (mode `manual-fix`) clears the halt. This is the one reason a clear is not re-checked on the next tick — the collision check runs only at daemon start, so a halt cleared before the inboxes are separated resumes a daemon that duplicates every dispatch without noticing.
- `routine_config_invalid` — a `routines[*]` entry failed `validate_routine_entry` when the daemon read the registry (see § 10), for a reason other than its provider: a provider the routine cannot use leaves out that routine without a halt. `triggered_by` names the offending routine; the schema error text is in the routine's own `routine:<name>` incident. Recovery: operator fixes the settings entry, then `/lazy-runtime.recover` (mode `manual-fix`).
- `config_violation` — a routine tick exited with error text `_classify_routine_error` read as a settings-invariant violation: the text carries `config_violation` or `compute_inputs_failed`, typically raised by a plugin CLI the routine drives. The failed tick already lands as a `routine:<name>` incident; the halt escalates it to class 1 so a routine that will keep failing every tick puts the operator on the same `/lazy-runtime.recover` path as git divergence instead of failing quietly forever. `triggered_by` names the routine and the halt detail — in the `halt:<repo>` incident, not in the halt block — is the error text trimmed to 200 characters. This is the one reason the daemon writes as a bare string literal rather than a `HaltReason` member. Recovery: operator fixes whatever the routine's CLI rejected, then `/lazy-runtime.recover` (mode `manual-fix`) clears the halt.
- `rate_limit` — found only in a state file an earlier core left behind; nothing writes it. A refusal, an outage and a spent or closed window hold one provider's jobs and never halt the daemon (`provider_holds` above; `lazy-core.runtime-schema.md` § 2, `rate_limit_guard`). Self-lifting: `run_iteration` clears the halt and resolves the `halt:<repo>` incident once `now >= resets_at`; a block with no usable `resets_at` is treated as already expired. While halted the loop sleeps `min(max(resets_at − now, polling_interval_sec), 3600)`, waiting in slices of the polling interval and re-reading the block after each, git sync stays alive, and the self-update restart is not skipped. Recovery: none needed; `/lazy-runtime.recover` (mode `manual-fix`) resumes early and also releases every provider.
- `forbidden_commit` — a job whose `config.json` carries `can_commit_in_repo: false` (or no key) ran on the shared checkout and its expert's own identity authored a commit between the job's claim head (`JobArtifact.CLAIM_HEAD`) and `HEAD`; or `git log` could not list that range. The identity is the job config's `git_author`: its email, compared case-insensitively, or — when the block names no email — an empty author email together with its name, since git commits under an empty email but refuses an empty name; a block with no name is not checked, as git refuses every commit under it. Commits under any other identity — the expert's memory-bot identity `memory.<expert>`, an operator committing in the same checkout — are never counted, and neither are commits after the claim head of the first job of the same identity claimed later on the shared checkout: those belong to that later job — unless the barred job's spawn was still running when that later job was claimed (the pump records such barred orphans in the later job's `claim_overlaps`). Then every commit of the identity in the later job's window, up to the time the barred job's spawns were proven gone (its `spawns_gone` marker; no marker means the overlap is still open), is ambiguous and fails closed: it is reported for the barred job, its line naming the later job (`<hash> <subject> (ambiguous with <expert>/<job_id>)`), and the halt is raised. The check runs in three places: after every run of such a job, whatever its exit; when the pump's dead scan reconciles such a job whose claimant died (finalized or buried); and in the daemon before every publish (after a routine that moved `HEAD`, and before the tail publish), over every claimed, unfinished such job whose claimant is gone — the case of a pump killed by its routine timeout or a daemon restart. That sweep marks a found commit's job as failed for good (the pump closes it) and also holds the publish while such a job's spawn may still be running (a process naming the job directory is alive, or `ps` cannot be read), since it could still commit; the first such hold opens a `job_error` incident of severity `warn` and cause `publish_held` naming the job (keyed `held:<expert>/<job_id>`, apart from the job's own incident), resolved with `spawn_gone` once the job's spawns are proven gone or the job is no longer an orphaned claim. The dead scan stops a barred orphan's spawns before it judges, finalizes or buries the job, and leaves the job claimed for a later scan while no spawn can be proven gone. A found commit fails the job (`response.json` becomes a logical error; the run's transcript is kept); a listing that failed leaves the job to its normal classification. Either way the finding is recorded in `forbidden_commits` and the halt block written, with `commits` (`<full hash> <subject>` lines, or one line naming the failed listing) and `claim_head`, through `record_halt` (`metric_pending` as for every pump halt). The incident carries `expert` + `job_id`. A halt block already standing is never overwritten; the record raises this halt once it is cleared. Nothing is reverted or reset. Not checked: a job allowed to commit, a job run in its own `workspace: branch` worktree (its commits land on the job branch), and a job claimed with no claim-head marker. Recovery: never self-clearing; operator inspects the listed commits by hash, keeps or undoes them by hand, then `/lazy-runtime.recover` (mode `manual-fix`), which also empties `forbidden_commits`.

**Unpushed-consume record.** `<repo>/.runtime/consumed-unpushed.log` lists, one `<expert>/<job_id>` per line, every job `consume-job` marked `CONSUMED` since the last successful publish; a sibling `.lock` file serialises appends against the rewrite. A publish that lands (or finds nothing to push) drops the entries it started with; a rebase-conflict discard removes the `CONSUMED` marker of every listed job and empties the record, so a result whose landing commit was thrown away is collected again rather than retired. Without remote push configured the record is emptied on every post-iteration step — nothing can be discarded, so nothing is pending.

**Inbox bookkeeping.** `<repo>/.runtime/lazy-core.inbox.<routine>.json`, one file per `inbox` routine, holds `waiting` — each incomplete folder's absolute path mapped to the unix time it was first seen — `transient` — each item's path mapped to its consecutive spawn failures — and `duplicates` — each entry's name in `_quarantine/duplicates/` mapped to the unix time it was set aside. The routine rewrites it, atomically, on a tick that changed any map; an absent or unparseable file reads as empty, which restarts a folder's wait, every count and every duplicate's retention. What the three maps drive is `lazy-core.routine-types-schema.md` § `inbox`.

**Memory-cleanup bookkeeping.** `<repo>/.runtime/lazy-memory.cleanup.json` holds two maps by expert name. `cleaned` records the last reflect job that succeeded: `notes`, the digest of the notes it left, and `plugins`, the version of each plugin the expert depended on when the job was queued. `protocols` maps each plugin whose protocols the expert's jobs carried to the version it had when first seen. The `memory-cleanup` verb compares both with the present to decide whether an expert's notes need a cleaning. A job that failed records nothing. Writers take the sibling `lazy-memory.cleanup.lock`; an absent or unparseable file reads as empty, which costs one cleaning per expert with notes.

**Incident cause `routine_command_refused`** (kind `routine_error`, key `routine:<name>`): the shared settings name a command no installed plugin declared, so the daemon leaves this routine out and halts nothing. One incident stands however many passes meet it, and it closes on the first pass that no longer refuses the routine. What to do: `lazy-core.routine-commands.md` § 6.

**Incident cause `rights_file_in_commit`** (kind `daemon_error`): a commit in the way of the checkout tracks a file rights are read from. The files are `.claude/lazy.settings.local.json`, `.claude/settings.local.json` and `.runtime/sandbox.settings.json`, in any letter case, or anything tracked in place of their folder. The daemon checks `HEAD`, the branch it switches to, origin's tip and every commit it is about to replay or push. One such commit → the checkout stays where it is, nothing is pulled or pushed, the local file is untouched, the routines go on, and this incident names the commit and the path. It closes on the first clean pass, after the file is taken out of git (`git rm --cached <path>`, commit, push). A job worktree is refused the same start (`worktree_task_error`), `safe-pull` answers `skipped` with `reason: rights_file_tracked`, and the recovery that puts tracked files back refuses too.

**Incident cause `cursor_probe_failed`** (kind `routine_error`, key `routine:<name>`): on a discard, git could not judge whether a `git_watch.<name>.last_seen_sha` is still reachable from the new `HEAD` (a sha the repository cannot resolve counts as unreachable and is rewound; this cause is only the lookup itself failing). The cursor is left as it stands and the tick still completes; the routine's next clean tick resolves the incident. If the incident persists, the routine may be stalled on a sha `HEAD` never reaches — inspect `git_watch.<name>` in `state.json`.

Persistence consequences:
- `last_run` survives daemon restart and laptop sleep — slow routines (e.g. every 6h) are honored across restarts.
- `git_watch.<name>.last_seen_sha` survives daemon restart — `git` routines do not re-dispatch already-handled commits after a reboot. A discard rewinds it to the merge-base with origin when the discarded range held it (`lazy-core.runtime-schema.md` § 2).
- `git_watch.<name>.first_seen_sha` is the `HEAD` the routine recorded on its first run, together with `last_seen_sha`, having read nothing before it. It is written once and stays as the cursor advances. A state migration that renames a routine reads it: when the new name's entry carries the field and the old name's `last_seen_sha` is that commit or its ancestor, the old entry's `last_seen_sha` and `failed_items` replace the new entry's; otherwise the new entry stands. The entry that results never carries `first_seen_sha`. An entry without the field took its place over from another routine, or was written before the field existed.
- The hourly cleanup drops the `git_watch` and `last_run` records of every routine the settings, the local overlay included, no longer register. It keeps an unregistered routine's records in three cases: a registered `git` routine has no `git_watch` entry yet; a registered `git` routine's `first_seen_sha` is the unregistered routine's `last_seen_sha` or a descendant of it; git could not answer that question. It drops nothing while a halt stands or when the settings register no routine at all.
- `git_watch.<name>.failed_items` survives daemon restart — a `command`-shape worker crash across a restart still retries on the next tick rather than being lost with the in-memory tick.
- `daemon_halted` survives daemon restart — a halted daemon stays halted across reboots until the operator runs `/lazy-runtime.recover`.

---

## 10. Working-tree protection and halt invariants

The daemon halts (writes a top-level `daemon_halted` block to state.json and stops scheduling routines) on any of these conditions:

- **Dirty working tree after a routine** — `git status --porcelain` non-empty → `reason: uncommitted_changes`. Why daemon-wide rather than per-routine: the daemon rides the operator's base branch directly, so leftover dirt is operator/routine WIP that the next iteration's routines would read as inconsistent tree state (and commit over). If a single routine left dirt, even routines that operate purely in gitignored paths would see that inconsistent state in the next iteration. Halting everything is the safe default.
- **Pre-tick divergence under `remote_sync: "pull"`** — local and origin branches both have commits the other doesn't → `reason: git_pull_diverged`. The daemon publishes nothing in this mode, so it leaves the local commits to the operator, halts and waits. Under `"pull_push"` the unpushed commits are rebased onto origin and the tick goes on, with the exceptions `lazy-core.runtime-schema.md` § 2 lists.
- **Post-tick push exhausted retries** — the rebase+push retry loop failed `POST_TICK_MAX_PUSH_ATTEMPTS` times → `reason: git_push_failed`. Indicates either persistent operator-side races (rare) or branch-protection / auth refusal.
- **Rebase did not go through without a conflict, pre- or post-tick** — origin moved ahead and git did not start replaying the local commits, or stopped for a reason other than a content conflict (an untracked file in the way, another rebase in progress, a commit git could not create) → `reason: git_rebase_not_started`. Unlike a rebase conflict this is not a discard: the commits stay local, and the halt waits for the operator.
- **Other pre- or post-tick git failure** — an unreachable remote → `reason: git_remote_unavailable`; a purely local failure → `reason: git_local_failed`.
- **A job barred from committing committed** — a no-commit job's expert identity authored a commit on the shared checkout during the job → `reason: forbidden_commit`. Why daemon-wide: the next routine would build on, and the next publish would spread, a commit nobody approved.
- **Malformed registry entry** — an entry under `routines` fails `validate_routine_entry` when the daemon loads the registry, before any scheduling decision reads it → `reason: routine_config_invalid`. The entry is dropped from that iteration's registry and opens a `routine:<name>` incident carrying the schema error verbatim; every further broken entry increments `routine_errors_total{reason="routine_config_invalid"}` under its own routine label, while the halt block keeps the first one's attribution. Why daemon-wide: a schema violation never self-heals — it stands until the operator edits the settings — so skipping it quietly every tick would hide a routine that silently stopped working.

Per-job attribution: when an expert (inside `expert-pump`) is the cause of a dirty-tree halt, the halt block also records `expert` + `job_id`, and `record_halt` opens the `daemon_halt` incident keyed `halt:<repo>`; the halt is counted once — by the daemon when it next observes the block, since the pump's subprocess has no metrics and marks the block `metric_pending` (§ 9) — the same accounting every daemon halt gets. The job's `response.json` is kept exactly as the expert wrote it and `DONE` is touched, so the collector lands the result once the halt lifts. A halt block already standing is never overwritten (its earlier attribution and `halted_since` stay), and a `halt_exempt` job raises no halt at all. Git-related halts carry no expert attribution (the daemon, not a routine, owns remote sync).

A rebase conflict during pre- or post-tick remote sync is **not** a halt — the daemon discards every unpublished commit, whoever authored it (`rebase --abort && reset --hard origin/<base_branch>`), and logs `tick discarded: operator-conflict`. The journal record written just before names the discarded tip and commits and the `git branch` command that restores them (`lazy-core.runtime-schema.md` § 6). The next tick re-runs the routine on top of the operator's commits. Halting on a routine-conflict would block forever for any operator who edits the same files the routine touches.

Recovery for every halt path: `/lazy-runtime.recover`. For `uncommitted_changes` the skill walks the operator through commit / stash / discard / abort. For every other reason the skill prints reason-specific repair guidance and asks the operator to fix the cause externally before confirming resume (mode `manual-fix`). Once the tree is clean, the halt block is atomically cleared. See `plugins/claude/lazycortex-core/skills/lazy-runtime.recover/SKILL.md`.

The check is read-only on the daemon side: neither the daemon nor its routines clean the tree, with one exception. The pump puts away the uncommitted edit of a job that died on the shared checkout, as a patch in the job bundle, and only in the checkout `daemon.run_here` names for this host (`lazy-core.expert-runtime-schema.md`). The operator authors every commit in the recovery path.

**A dirty tree with no halt is reported, not halted.** A tree already dirty when a pass begins raises no halt, yet the pump serves only `halt_exempt` jobs over it. While ordinary jobs wait, every surface names the condition:

- The pump line in the runtime journal carries ` blocked=uncommitted_changes waiting=<jobs> dirty=<JSON list>` when the condition appears and whenever the dirty paths change. A repeat is silent; the marker `.runtime/queue-blocked.json` remembers what was announced.
- `recover halt` prints a JSON object with `halted: false`, `reason`, `dirty_paths` and `waiting_jobs`, its `triggered_by`, `expert` and `job_id` null, instead of `not_halted`.
- `list-jobs` adds `blocked_by` to each `queued` entry that is not `halt_exempt`; a standing halt sets it too, to its own reason.

---

## 15. `external_dirs` — externally-sourced working directories

A repository whose working directories are partly untracked declares them across both settings layers. The split follows what travels: the list is a property of the project and rides along with every clone; the location is a property of the machine.

Tracked `lazy.settings.json`:

```json
{
  "external_dirs": {
    "_version": 1,
    "paths": ["Data", "-Inbox", "-config"]
  }
}
```

Gitignored `lazy.settings.local.json`:

```json
{
  "external_dirs": {
    "root": "~/box/Project",
    "confirmed": ["Data", "-Inbox", "-config"],
    "declined": false
  }
}
```

| Field | Layer | Meaning |
|---|---|---|
| `paths` | tracked | Repo-relative paths sourced from outside the repository. |
| `root` | local | Absolute path the declared paths are linked from on this machine. `~` and `$VAR` expand on read; a relative value is anchored to the repository root, never to the reading process's working directory. A `root` in the tracked file is ignored, because a job can write that file. |
| `confirmed` | local | Names from `paths` that jobs may write, each at `<root>/<name>`. Only `external-dirs confirm <name>…` and the operator write it. A `confirmed` in the tracked file is ignored. A name in `paths` without it is linked but stays closed to jobs. |
| `declined` | local | Records that the operator chose not to configure a source, so install never re-asks. |

Each declared path resolves to `<root>/<path>`. A declared entry that climbs out of the repository (`../…`) is dropped on read: the list is tracked and travels with every clone, while repair creates directories and plants symlinks, so only paths the repository contains are ever acted on.

A path is diagnosed as one of `ok`, `missing`, `dangling`, `wrong_target`, `not_a_symlink`, `source_missing`, or `unconfigured`. Exactly three are repaired by re-linking — `missing`, `dangling`, and `wrong_target`, and the last two only while the source exists. `ok` is already correct and left `unchanged`; `not_a_symlink`, `source_missing`, `unconfigured`, and a `dangling` link whose source is gone are reported to the operator and left untouched. Real content occupying a declared path is never removed. A repair the filesystem refuses is reported like any other unrepairable state, with the reason appended to the observed status, and the remaining paths are still repaired.

Alongside the status, each declared path carries an ignore verdict: `ignored`, `dir_only`, or `absent`. The distinction exists because a repaired slot holds a symlink, which git classifies as a file, while the ordinary `.gitignore` form for a working directory (`Data/`) matches directories only — so a repository whose ignore rules look complete still sees every linked path, its tree is dirty, and the daemon halts on its first tick. `dir_only` names exactly that case and is fixed by adding the anchored slashless line (`/Data`) next to the existing one, never by replacing it; `absent` means no rule covers the name in any form. Install proposes the missing lines after the repair and appends them only with the operator's confirmation, since `.gitignore` is tracked; audit reports the two cases separately and `lazy-core.autocheckup` reports rather than applies.

An absent or empty section is the default and changes no behaviour. Four consequences of a non-empty section:

- A declared directory opens to jobs only once the operator confirms it: a job can write `paths` and the links, so neither grants anything. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> external-dirs --cwd <repo> confirm -- <name>…` records the names in the local overlay and prints each with its target; `<core-cli>` stands for the core plugin's `bin/lazycortex-core` file. It takes names one by one, has no form that takes them all, and refuses inside a job. The sandbox then grants `<root>/<name>` whatever the slot points at (`lazy-core.expert-runtime-schema.md`, *Sandbox*); `sandbox-sync`, `sandbox-audit` and `/lazy-runtime.preflight` report every unconfirmed directory with its target and that command.

- An `inbox` routine whose `inbox_dir` is declared and does not resolve fails its tick with `exit = -1` and the error tag `external_dir_broken: <path>`, which folds into the routine's own `routine:<name>` incident and carries the metric label `reason="external_dir_broken"`. An **undeclared** missing inbox stays a silent idle tick, unchanged.
- `daemon.run_here` is where the second daemon is refused, and it must name both halves of the answer. See *The run-here gate* below.
- `/lazy-core.daemon-setup` refuses to put a supervisor on a checkout whose inbox another daemon on this host already drives, and skips the supervisor and metrics steps entirely rather than installing them and reporting afterwards.

**The inbox-ownership halt is not gated on this section.** Every daemon checks at startup whether another checkout on the host resolves an inbox routine to the same physical directory, including a repository that declares no external directories at all — the collision is reachable through any symlink, not only a declared one. Where it fires the condition is real: two daemons over one inbox import every document twice.

That halt is symmetric and permanent. Both checkouts raise it at their own next start, and removing the stray supervisor unit does not release the survivor — the halt is persisted state, and only a dirty-tree halt auto-clears. Decide which checkout drives the inbox, take the other out of its project's `daemon.run_here`, then run `/lazy-runtime.recover` in the one that should keep going. The check runs once per daemon start, so a collision created while a daemon is already running is seen by the newly started daemon, not by the incumbent.

### The run-here gate

Nothing in this runtime reconciles two daemons driving one project. They duplicate every dispatch, overwrite each other's `last_run` ledger, and commit over each other. `daemon.run_here`, in the **tracked** settings file, is the single answer to which daemon is the real one, and the daemon itself enforces it at startup — not only the install that placed the supervisor, so a leaked or hand-copied unit cannot outlive the answer.

The value maps a hostname to the absolute path of the checkout that machine drives:

```json
"run_here": { "nexus": "~/lazy-runtime/Money" }
```

Both halves are load-bearing, and neither older shape is accepted:

- A boolean cannot say which machine answered it. A project reached from a second machine — a synced path, or an independent clone — reads the same `true` on all of them.
- A bare hostname cannot say which checkout. One machine commonly holds several checkouts of a project, a working copy alongside the one the daemon drives, and a hostname grants a daemon in each.

The key is matched against `hostname -s` lowercased; the value is matched against the checkout the process was started in, with `~` expanded and both sides resolved, so a symlinked path still matches. `{}` names nothing and no machine runs the daemon. The map is tracked rather than local because a gitignored overlay never reaches a machine that cloned the repository independently, which is exactly where a second daemon appears.

A daemon started anywhere the map does not name records a `daemon_error` incident with cause `run_here_denied` (keyed `daemon:<repo>/run_here_denied`, closed by a later start that passes the gate) and exits non-zero. It raises no halt block: `.runtime/` is shared by every machine reaching a synced checkout, and a halt written there by a machine with no claim would stop the daemon that does have one.

Before the map is consulted, a daemon whose resolved checkout path has a component equal to `Dropbox`, starting with `Dropbox`, or ending in ` Dropbox` (which covers `~/Library/CloudStorage/Dropbox…`) records a `daemon_error` incident with cause `dropbox_denied` (keyed `daemon:<repo>/dropbox_denied`, closed by a later start outside Dropbox) and exits non-zero, also without a halt block. Dropbox syncs bytes outside git — CRLF files and partial writes from other machines — so the daemon runs only in a git-only clone such as `~/lazy-runtime/<repo>`.
