---
chapter_type: walkthrough
summary: "Add a named expert role and dispatch your first async job — keep working while the daemon runs it, then collect the result."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the pieces fit"
  request: "Sequence diagram showing a user dispatching a job via /lazy-expert.dispatch-job, the daemon picking it up from the .experts/.jobs/ queue, the expert agent writing response.json, the daemon (runner) then writing the DONE marker, and the user collecting the result via /lazy-expert.collect-job. Nodes: User, Claude session, .experts/.jobs/ queue, daemon (runner), expert agent."
  kind_hint: sequence
source_skills:
  - lazy-core.install
  - lazy-expert.dispatch-job
  - lazy-expert.list-jobs
  - lazy-expert.collect-job
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: fd71f00e6486b1d0651f447b290a47dd4c7a7c095cdfbd1f09a5fe836dd8cb94
code_sha: ddc5f0c3e24779ebdb2ed27a8c53654356a9be6a1544282f7275e447845d65d6
---
# Add a named expert and dispatch your first async job

Think of experts as named coworkers on your async team. You hand one a task, it works in the background, and you carry on with something else. When the queue is drained you pick up the result. This walkthrough takes you through the full loop — bootstrap the expert registration via `/lazy-core.install`, dispatch a first job to a named expert role, watch its status while it runs, and collect the finished result.

## Outcome

After this walkthrough you have:

- At least one dispatched job with a collected result you can read.
- A working mental model of the queue's status values, so you know when to check back — including the difference between a job that failed and one the expert deliberately postponed.

## What you need

- `lazycortex-core` installed and restarted in Claude Code.
- Python 3.12 or newer on the machine. `/lazy-core.install` checks this first: if nothing qualifies it stops with install instructions for your platform, and if only a non-default command (for example `python`) qualifies it records that choice for the project and asks you to restart Claude Code and re-run it.
- A git repo to run async jobs in (the runtime is always per-repo). If you run `/lazy-core.install` outside a repo, it asks once whether to initialise git there; declining skips the runtime setup for that run.
- A way to drain the queue — either the background daemon (a supervisor unit, or the `.claude/bin/lazy.runtime.sh` shim started manually) or manual ticks via `/lazy-runtime.tick`. Neither is on by default; see Step 1 below. `/lazy-core.install` never sets up the daemon — that is `/lazy-core.daemon-setup`. If you go the background-daemon route, the checkout the daemon runs from must be a plain git clone outside Dropbox — the daemon refuses to start otherwise (details in Step 1).

## The journey

### Step 1 — Bootstrap the expert runtime

Run `/lazy-core.install` in the repo you want the async team to work in. Alongside the rest of its bootstrap, the install skill:

- Registers every expert candidate it finds — any agent carrying `expert_protocol:` frontmatter, whether it ships in an installed plugin, sits in your user-level `~/.claude/agents/`, or lives in this repository's own `.claude/agents/`, is registered automatically in `lazy.settings.json[experts]`, no per-candidate prompt. Each entry's key is the agent's name with a leading `lazy-` stripped (agent `lazy-runtime.doctor` becomes expert `runtime.doctor`; a name without that prefix is used as is), and its `agent` field points the runtime at the agent in the form its scope needs — `<plugin>:<agent name>` for a plugin agent, `user:<agent name>` for a user-level one, and the bare agent name for one your repository owns. Each entry also gets a bot identity as its git author, so expert commits are never mistaken for yours. A candidate whose protocol cannot be resolved is skipped and named in the install report. Re-running install is safe: an entry that already exists keeps every field you set, and only a missing or outdated install-managed field (`agent`, `git_author`) is corrected. Registration happens whether or not a background daemon runs anywhere — experts are dispatch-routing config used by interactive flows too. The `.experts/` job-queue directory is runtime scratch and stays out of git; if `/lazy-expert.dispatch-job` ever reports that `.experts/` is not initialised, re-run `/lazy-core.install`.
- Also registers two built-in experts that ship with core, `runtime.doctor` and `core.autocheckup`, and seeds their model tiers. They are what the runtime's own maintenance routines dispatch; you can leave them alone. Both entries are allowed to commit in the repository, because their whole job is committing cleanups; an explicit `false` you set on either one is kept. Install also seeds the model tiers of core's own agents, the runtime doctor included, into the project's `agent_models` so the expert runtime can resolve a model for them.
- Registers the built-in routines — the queue-draining `lazy-expert.pump`, `lazy-runtime.doctor`, `lazy-core.index-guard`, a daily `lazy-core.runtime-gc` cleanup, a weekly `lazy-core.autocheckup`, and a weekly `lazy-memory.cleanup` — in `lazy.settings.json[routines]`, again unconditionally. The memory cleanup runs every Monday at 05:00: it removes the memory of a registered expert that keeps none, rebuilds the tag index, and queues a cleaning job for each expert whose notes changed or whose plugins were updated since its last cleaning. Re-running install fills in default keys an older registration lacked. The daemon is never required for the queue itself to exist.
- Restores externally-sourced working directories when the repo declares any (directories it does not carry in git). It reads what is already on record and only asks once, on a fresh checkout with nothing recorded: link them from a source root you name, or leave them. If git can see the freshly linked directories, it offers to append the missing `.gitignore` lines — decline and the tree stays dirty, so a daemon on this checkout halts on its first tick.
- Installs the `lazy-claude` wrapper into `~/.local/bin/` for any other daemon on the host that wants the shared subscription rate-limit guard. It is host-wide and needs no action from you here.
- Seeds `lazy.settings.json[daemon]` with `enabled: false` as the default and never asks about it. Install does not set up the background daemon: it never creates a supervisor unit from scratch and does not ask `daemon.run_here`. Both belong to `/lazy-core.daemon-setup`, which you run only if you decide the project should get a daemon (see below). The one exception is a project whose daemon is already enabled and runs from another checkout on this host: install then brings that checkout current — it refreshes its sandbox file and expert permissions, and re-renders its supervisor unit only when the unit changed. It never writes a tracked file there. If the daemon runs on a different machine, install tells you to run `/lazy-core.setup` there instead. Install also removes, without asking, a supervisor unit it finds for a checkout the project does not name as its daemon driver, since a leftover unit keeps a duplicate daemon alive. When the daemon starts at boot, removing or changing its unit needs you: install prints the command to run in a terminal and never runs it itself.
- On a project whose daemon is enabled and runs from a checkout on this host, puts the live session launcher in place and asks once whether test jobs may start live Claude sessions outside the job sandbox. The answer is kept and not asked again. With no daemon, which is the default, this step does nothing.
- Derives the `daemon.git` block from the checkout, never asking: `base_branch` is the current branch, and `remote_sync` is `pull_push` when the checkout has an `origin` remote. A checkout with no `origin` never pushes, and a detached `HEAD` leaves the block unseeded until you re-run install on a branch. An existing block, hand-tuned or not, is left as it is.
- Does **not** seed `daemon.token_env`. Whenever the daemon process actually runs — the supervisor or the manual shim, never `/lazy-runtime.tick` — it refuses to start under the machine's ambient login and instead requires an explicit token, named by this key. Setting it is on you; see the queue-draining bullet below.
- Pins LF line endings for the whole checkout, unconditionally: writes `* text=auto eol=lf` as the first rule in `<repo>/.gitattributes`, so git checks out text files with LF on every machine regardless of OS or `core.autocrlf`. This matters most for the daemon checkout below — a checkout synced between machines by something other than git (Dropbox, for example) is exactly how CRLF or half-written files creep in.
- Configures the expert-spawn sandbox in `.runtime/sandbox.settings.json`, so every expert job — whether a daemon or a manual `/lazy-runtime.tick` spawns it — runs confined to the repo. The sandbox applies only to expert spawns, never to your interactive session. The file is rebuilt from its sources on every run, so it is not an editing surface; the on/off switches (`sandbox.enabled`, `sandbox.allowUnsandboxedCommands`) are read only from the local overlay `.claude/lazy.settings.local.json` and default to confinement on and unsandboxed retries off. If the overlay turns confinement off, install reports a warning rather than overriding it. Install also adds the permission block that dispatched experts need to `.claude/settings.local.json`, appending only what is missing.
- Seeds the `git` section of the project's `lazy.settings.json` with the git-guard's `enabled`, `pathspec_enabled`, and `mutex_enabled` flags — defaults that match the guard's current behavior, written down so you (or the expert's dispatched work) can tune them later without reading the hook source.
- Seeds the base session spend limit, `models.max_budget_usd`, at 27, and prints one `models: <state>` line in its report. `added` means the key was absent and is now seeded; `unchanged` means it already carried the shipped default; `refreshed` means an untouched seed followed a moved shipped default; `kept-local` means your own number or an edited seed was left alone. `models: error <message>` means the `models` section of the project's `lazy.settings.json` is not an object, so nothing was written to it — repair that section and re-run `/lazy-core.install`.

Confirm two things are in place before dispatching:

- **The expert you want to dispatch to is registered.** Check `lazy.settings.json[experts]`. The two built-in maintenance experts (`runtime.doctor`, `core.autocheckup`) are always there after install, so a key besides `_version` does not mean your own expert exists. If the one you need is missing, install the plugin that ships it and run its install skill (`/lazy-core.setup` runs every enabled plugin's), or re-run `/lazy-core.install` after adding your own agent with `expert_protocol:` frontmatter.
- **Decide how the queue gets drained.** With `daemon.enabled` left at its default `false`, nothing drains the queue automatically — run `/lazy-runtime.tick` by hand whenever you want queued jobs picked up; it runs the due routines in the same priority order as the daemon would, and needs no token of its own. One tick runs at most one queued job; `/lazy-runtime.tick --drain` repeats until the queue is empty or something stops it. A tick is refused while a daemon is running on the same checkout. If you'd rather have it run continuously, three things need to be true before the daemon process will actually start:
  - **`daemon.token_env` is set.** The daemon refuses to run under the machine's ambient login — it requires an explicit OAuth token, named by `daemon.token_env` (a string naming an environment variable, e.g. `"CLAUDE_TOKEN_MYPROJECT"`), resolved from either the real environment or a matching line in `~/.claude/.env`. The daemon reads this key only from the gitignored local overlay `.claude/lazy.settings.local.json` of the checkout it runs from; a value in the tracked `lazy.settings.json` is ignored, because the daemon runs outside the sandbox and a job could otherwise rewrite it. `/lazy-core.install` does not seed this key — set it yourself in that overlay before the daemon's first start. Left absent, blank, or naming a variable that resolves nowhere, the daemon process exits immediately with an explicit error naming what's missing.
  - **`daemon.enabled: true` and `daemon.run_here` name this checkout.** Run `/lazy-core.daemon-setup` — it sets `daemon.enabled`, asks the `run_here` question (which machine and checkout drive the daemon), and installs the supervisor unit (launchd on macOS, systemd on Linux) once you confirm.
  - **The checkout is a plain git clone outside Dropbox.** Dropbox syncs bytes outside git and can bring CRLF or half-written files in from another machine, so the daemon refuses to start in any checkout whose resolved path has a component equal to `Dropbox`, starting with `Dropbox` (`Dropbox (Personal)`, `~/Library/CloudStorage/Dropbox…`), or ending in ` Dropbox` (`Acme Dropbox`). Instead of starting it prints a one-line refusal and records a `daemon_error` incident with cause `dropbox_denied`. Point `daemon.run_here` at a git-only clone outside Dropbox, e.g. `~/lazy-runtime/<repo>`, and run `/lazy-core.daemon-setup` from that clone.

  Or, outside Claude Code, start the shim directly once all three are set:

```
.claude/bin/lazy.runtime.sh
```

The shim resolves the runner from the plugin cache and starts it — the same token gate and Dropbox check apply here too. The daemon logs to stdout; it wakes on each polling cycle, drains any queued jobs, and runs registered routines. Leave it running in a `tmux` or `screen` pane — you do not need to restart it for each job.

**Verification gate**: `lazy.settings.json[experts]` contains the expert you plan to dispatch to, and either you know to run `/lazy-runtime.tick` by hand, or — for a background daemon — `daemon.token_env` is set and resolves, the checkout is outside Dropbox, and the daemon prints its startup message and enters its polling loop instead of exiting on a missing-token or Dropbox refusal.

### (Optional) Aspects, arguments, and provider

Three additional fields can be set on a registered expert in `lazy.settings.json[experts][<expert>]`, and all three flow through to every dispatched job's `config.json`:

- `aspects[]` — adds behavior layers. The most commonly used aspect is `lazycortex-core:lazy-memory.persona-aspect` (long-term memory). Run `/lazy-memory.mark-persona <expert>` to opt in; the skill writes the aspects array for you — do not edit it by hand.
- `arguments{}` — pinned named values rendered into every job's prompt for this expert. These are static values that should follow the expert across all dispatches (e.g. a preferred code style, a target language, a review rubric). For one-off overrides, pass extra fields in the job `payload` instead.
- `provider` — points this expert's dispatched jobs at a non-Anthropic endpoint registered in the provider registry, instead of the Anthropic default. Register the provider first by running `/lazy-core.providers add` (install does not ask about providers) — then set this field to the provider's name.

### Step 2 — Dispatch a job

Run `/lazy-expert.dispatch-job` and supply the required inputs:

- `expert_name` — a key in `lazy.settings.json[experts]` (e.g. `designer`).
- `payload` — a dict with three required fields:
  - `kind` — the protocol kind string defined by the expert's contract (e.g. `doc-review`).
  - `role` — a role label for this job (often matches the expert name or describes the task type).
  - `request` — the human-readable task description (e.g. `Review docs/api.md for clarity and completeness`).

Optional inputs:

- `protocols` — a JSON array of protocol references (e.g. `["lazycortex-core:lazy-core.expert-protocols-contract"]`). Defaults to `[]` when omitted. Pass this when the expert's agent requires an explicit protocol reference written into `config.json` alongside the request. An entry is a reference string, which the expert is told about by name, or `{"ref": "<reference>", "embed": true}`, whose text is put into the expert's prompt at claim.

- `inherit_protocols` — `true` or `false`. When the job is dispatched from a routine or another job, `true` (also the behavior when you omit it) gives it that dispatcher's protocols first, then the ones in `protocols`; `false` gives it only the `protocols` you pass. A non-boolean value, `null` included, is refused and no job is queued.

- `source` and `context` — lists of `{"path": "<repo-relative path>"}` objects naming repository files the expert should read. These are manifests, not content: nothing is copied, at dispatch or at claim. The expert reads each file in place, from its working directory, as the file stands when it reads it. When the pump claims the job it checks that every entry is a string, exists, and lies inside the work tree; an entry that fails the check fails the job, so re-dispatch with the current path. A path that a commit removed is the exception: a removed `source` path cancels the job, and a removed `context` path is left out while the job runs. An entry may also carry a `description`, and these marks:
  - `embed: true` — the file's text is put into the expert's prompt at claim; without it the prompt only names the path.
  - `optional: true` — a path missing at claim is left out and the job still runs; without it a missing path fails the job, unless a commit removed it.
- `source_inline` and `context_inline` — filename-to-text maps, for content that exists in no file. These are written at dispatch into the job's `source/` and `context/` folders, which hold inline content only. A value is either the text itself, or `{"text": "<text>", "embed": true}` to have the text put into the expert's prompt at claim; any other shape is refused.
- `dedup_key` — a string, or a non-empty list of strings, that holds the job against a second dispatch of the same work. When a job with the same key is already queued, dispatch reports its `job_id` with `status: already-queued` instead of queuing a duplicate.
- `result` — a list of `{"path": "result/<filename>"}` objects; each creates an empty placeholder file for the expert to fill.
- `can_commit_in_repo` — `true` or `false`, overriding the expert's commit default for this one job.
- `parallel` — an object `{"paths": [...], "keys": [...]}` that declares the job may run beside another one and names what it will change: paths and masks from the repository root, and free names for anything else. It does not affect the launch yet: the job waits its turn like any other. A malformed object, or a path that is absolute or leaves the repository, is refused.

The payload may also carry `guidelines`, a list of files the expert's work must obey. Dispatch cuts them into pieces for the expert. A file that cannot be cut is named in a warning under the job id; the job is still queued, and the expert reads that file whole.

Example:

```
/lazy-expert.dispatch-job expert_name=designer payload={"kind":"doc-review","role":"designer","request":"Review docs/api.md for clarity and completeness"}
```

The skill validates the payload against the protocol contract, writes the job directory under `.experts/.jobs/<expert_name>/<job_id>/` with a `request.json`, a `READY` marker, and a `config.json` capturing the expert's full configuration (agent ref, protocols, aspects, arguments, git author). It then prints:

```
job_id:     <job_id>
queue_path: .experts/.jobs/designer/<job_id>
```

Note the `job_id` — you need it to collect the result.

If dispatch stops early, the message says why: a payload missing `kind`, `role` or `request` is named field by field; `.experts/` not initialised means re-run `/lazy-core.install`; an expert name absent from `lazy.settings.json[experts]` is reported as not registered (check for a typo, or re-run install); and a `source`, `context` or `result` entry written as a bare string instead of a `{"path": ...}` object is refused. A job that later fails at claim with "declared path ... does not exist" had a `source` or `context` file disappear in between with no commit that removed it — re-dispatch with the current path.

**Verification gate**: the `queue_path` directory exists and contains `request.json`, `config.json`, and a `READY` marker.

### Step 3 — Check the queue while you wait

The queue is served by the `lazy-expert.pump` routine, one job at a time — by the daemon's polling cycles if you have one running, or each time you run `/lazy-runtime.tick`. The queue lives in `.experts/`, which git ignores, so a job is seen only by the checkout you dispatched it in. If your daemon runs from another clone, a job dispatched here waits until you tick this checkout.

The pump serves ordinary jobs only from a clean working tree, so commit or stash your own changes first. While it runs you can check progress at any time with `/lazy-expert.list-jobs`:

```
/lazy-expert.list-jobs
```

To narrow to a specific expert or status:

```
/lazy-expert.list-jobs expert=designer
/lazy-expert.list-jobs status=queued
/lazy-expert.list-jobs status=active
/lazy-expert.list-jobs status=done
/lazy-expert.list-jobs status=deferred
/lazy-expert.list-jobs status=failed
/lazy-expert.list-jobs status=dead
/lazy-expert.list-jobs status=cancelled
```

A `deferred` job answers neither the `done` nor the `failed` filter, so ask for `deferred` explicitly to see postponed work. Any other status value is refused. The output, oldest job first, is a table with `expert`, `job_id`, `status`, and `age_sec` columns. Status values:

| Status | Meaning |
|--------|---------|
| `queued` | `READY` marker written; the pump has not yet picked this job up |
| `active` | The pump is running the expert agent for this job right now |
| `cancelled` | Job was cancelled via `/lazy-expert.cancel-job`, or at claim because a commit removed a required `source` path — its bundle stays on disk for forensics |
| `dead` | A `DEAD` marker was written — job stalled or was interrupted |
| `done` | Expert finished and its response reports an explicit, non-error, non-deferred outcome |
| `deferred` | Expert finished but reported the reserved `deferred` outcome — it deliberately postponed the work and left its inputs untouched. Appears in an unfiltered listing; it is neither `done` nor `failed`. |
| `failed` | Expert finished but its response reports an error outcome — or omits an outcome entirely, is empty, or fails to parse. A finished job is only `done` when it explicitly says so; anything else counts as `failed` |

A job can also stay `queued` because its expert has no agent yet — for example, the agent's file is not there. It waits without spending an attempt, the jobs behind it still run, and an incident records the reason; it runs once the agent is found. An expert entry that has no `agent` field at all is different: its job fails.

The `age_sec` column counts seconds since the job finished or was marked dead, or, before that, since it was queued — useful for spotting jobs that have been sitting a long time.

When a queued job is not being served because the runtime is halted or the working tree is dirty, the listing says `The queue is not being served:` with the reason. Run `/lazy-runtime.recover`. A job can also wait because its provider's usage window is closed or spent, or the provider did not answer; `/lazy-core.providers list` shows which one is held. A job dispatched with `parallel` gets an extra line naming the paths and keys it declared.

You can dispatch additional jobs, continue working on the codebase, or run other skills — the queue drains in the background (daemon) or on your next `/lazy-runtime.tick`.

### Step 4 — Collect the result

Once `/lazy-expert.list-jobs` shows `status=done` for your job, run:

```
/lazy-expert.collect-job expert_name=designer job_id=<job_id>
```

The skill prints:

```
status: done
result files (Read these to retrieve output):
  - .experts/.jobs/designer/<job_id>/result/<file>
```

Open the listed result files to read the expert's output. If status comes back as `pending`, the job has not been drained yet — wait a cycle (or run `/lazy-runtime.tick`) and re-run `/lazy-expert.collect-job`.

If status comes back as `failed`, the skill prints the error message from `response.json` when the expert set one. A response that never explicitly reported a finished outcome — missing, empty, or unreadable — has no error field to show; inspect `.experts/.jobs/designer/<job_id>/response.json` directly to see what the expert actually wrote.

If status comes back as `deferred`, the expert deliberately postponed the work rather than finishing or failing it, and left every input untouched — this is not a failure, and there is no result file to read. Check `response.json` for the reason, then re-dispatch a fresh `/lazy-expert.dispatch-job` for the same task when you're ready to retry; a job you dispatched directly has no automatic retry.

If status is `missing`, the `job_id` or `expert_name` is wrong — verify against the output from Step 2.

If status comes back as `dead`, the pump killed the job as stuck; it has no response and no result file. The skill prints the job's `dead.json` forensic record — when it was queued and claimed, the claimant PID, any partial output files, and the likely cause. Re-dispatch the job, and run `/lazy-runtime.recover` first if the daemon is halted.

If status comes back as `cancelled`, the job was stopped with `/lazy-expert.cancel-job`, or a commit removed one of its required `source` files before the job was claimed. In the second case, dispatch again with the current paths if the work is still needed. Cancellation outranks every other marker, so even a job that also finished reports `cancelled`, with no result to collect.

## After you're done

- **Dispatch more jobs any time** — the queue keeps accepting work. Any job you send with `/lazy-expert.dispatch-job` goes into the queue and is picked up on the next drain, whether that's the daemon's next polling cycle or your next `/lazy-runtime.tick`.
- **Check the full queue** — `/lazy-expert.list-jobs` shows all jobs across all experts. Pass `status=done` to review completed work, `status=failed` to find errors, or `status=cancelled` to review jobs you stopped.
- **Register more experts** — install a plugin that ships an `expert_protocol:`-tagged agent, or add such an agent to your user-level or repository `.claude/agents/` folder, then re-run `/lazy-core.install`; the new candidate registers automatically.
- **Cancel a job you no longer need** — run `/lazy-expert.cancel-job expert_name=designer job_id=<job_id>` for any job that is still queued or in progress. Cancellation stops the running executor immediately and marks the bundle `CANCELLED`; nothing is deleted, so the job stays visible in `/lazy-expert.list-jobs` for forensics.
- **Add memory to an expert** — run `/lazy-memory.mark-persona <expert>` to opt an expert into the long-term memory subsystem. After a few dispatches accumulate run logs, run `/lazy-memory.reflect <expert>` to have the expert write its first memory notes under `.memory/<expert>/`. From then on the weekly `lazy-memory.cleanup` routine checks those notes on its own. See the *add-memory-to-expert* walkthrough for the full flow.
- **Register plugin routines** — if a plugin also needs periodic background work, run `/lazy-routine.register` to add it to the daemon's rotation alongside `lazy-expert.pump`.
- **No daemon running?** — that's the default; nothing is wrong. Run `/lazy-runtime.tick` by hand whenever you want the queue drained — same routines, same order as the daemon, no token required. To get continuous draining instead, run `/lazy-core.daemon-setup`, which enables the daemon, set `daemon.token_env` in the local overlay to name an environment variable holding an OAuth token (seeded in `~/.claude/.env` or the real environment — the daemon refuses to start without it), and run `/lazy-core.daemon-setup` from a plain git clone outside Dropbox so `daemon.run_here` names it, or start the shim directly with `.claude/bin/lazy.runtime.sh`. If a daemon you did start halted on a dirty working tree, run `/lazy-runtime.recover` first. If it instead exits immediately saying it refuses to start inside a Dropbox folder, re-clone the project with git to a path outside Dropbox, point `daemon.run_here` at the clone, and re-run `/lazy-core.daemon-setup` from there.

## How the pieces fit

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant claudeSession as Claude session
  participant jobsQueue as .experts/.jobs/ queue
  participant daemonRunner as daemon (runner)
  participant expertAgent as expert agent

  user->>claudeSession: /lazy-expert.dispatch-job
  claudeSession->>jobsQueue: queue the job
  claudeSession-->>user: job dispatched
  daemonRunner->>jobsQueue: pick up the job
  jobsQueue-->>daemonRunner: queued job
  daemonRunner->>expertAgent: run the job
  expertAgent->>jobsQueue: write response.json
  expertAgent-->>daemonRunner: agent run finished
  daemonRunner->>jobsQueue: write DONE marker
  user->>claudeSession: /lazy-expert.collect-job
  claudeSession->>jobsQueue: check DONE marker and read response.json
  jobsQueue-->>claudeSession: response.json
  claudeSession-->>user: job result
```
