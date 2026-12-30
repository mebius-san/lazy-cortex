---
chapter_type: block
summary: "Dispatch jobs to named expert workers, keep the main session free, and collect results — including deferred and fail-closed outcomes."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the pieces fit together"
  request: "Flow diagram showing a user dispatching a job via dispatch-job, the runtime daemon draining the queue, and the user collecting results via collect-job. Include list-jobs and cancel-job as optional side paths. Use boxes for the four skills and a distinct shape for the daemon process."
source_skills:
  - lazy-expert.dispatch-job
  - lazy-expert.collect-job
  - lazy-expert.cancel-job
  - lazy-expert.list-jobs
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: d5cc4f60e910c41ab4d45773cf98969caaa47c0f48aca38dcdbb5a329c1f75d4
code_sha: 21a5e10ee8e6a5a27466caa532457f16e1630c67b5ac892e5c5aaf9fee5e71a4
---
# Expert workers — dispatch, keep working, collect later

The experts block lets you hand a long-running task to a named specialist worker and come back for the result when it is ready. You run `/lazy-expert.dispatch-job`, receive a `job_id` and `queue_path` in seconds, and carry on with whatever else you are doing. The runtime daemon — a background process whose supervisor unit `/lazy-core.daemon-setup` installs for the project — drains the queue on its own: it picks up a queued job, spawns the configured expert agent, waits for it to finish, and records the result. Without a daemon you can drain the queue by hand with `/lazy-runtime.tick`. When you want the output, you run `/lazy-expert.collect-job` with the `job_id`. The main session is never blocked waiting for expert work.

Each expert is a named role defined in `lazy.settings.json[experts]` at install time. The role names the agent it runs on, and that agent brings its own instructions and tools, so a `designer` expert and a `reviewer` expert behave differently even though the same daemon runs both. The daemon runs one job at a time per repo, which means no two experts ever contend over the working tree or git state.

Collection is **fail-closed**: an expert's response is only ever read as a success when its `response.json` explicitly says so. A response that is missing, malformed, or simply omits the `outcome` field is reported as `failed`, not `done` — the runtime never infers success from silence. A third outcome, `deferred`, exists for work an expert deliberately postponed: it leaves every input untouched, and the job itself does not run again. Both `/lazy-expert.collect-job` and `/lazy-expert.list-jobs` surface `deferred` as its own status, distinct from both `done` and `failed`. In the list, a deferred job answers neither the `done` nor the `failed` filter; ask for `status=deferred` explicitly to see postponed work.

## When you'd use this

- You want to run a lengthy review, doc-generation, or analysis task without holding the main session open the whole time.
- You have multiple jobs in flight and want a status snapshot before deciding which result to retrieve first.
- You dispatched a job but your requirements changed — you want to cancel it, whether it is still queued or already running.
- You need to filter the queue by expert name or status to locate a specific job.
- The runtime marked a job `dead` (the process running it died without leaving a response) and you need to identify which job it was before re-dispatching.
- You want to check whether a job is still `queued`, already `active`, or has reached a terminal status (`done`, `deferred`, `failed`, `dead`, or `cancelled`) without attempting to collect it yet.

## What's in this block

**`/lazy-expert.dispatch-job`** is the entry point into the async team. You supply the expert name, the job payload (kind, role, and request are required), and an optional list of protocol refs. Input files are named by path: `source` and `context` are lists of `{"path": "<repo-relative path>"}` objects (each may carry a `description`) that nothing copies, neither at dispatch nor when the runtime claims the job. The job only records the paths; the expert reads each file in place, from its working directory, as the file stands when it reads it. At claim the runtime merely checks that every entry exists and lies inside the work tree. A bare string in place of an object is refused. By default the expert's prompt names each path and the expert opens it; three optional marks on an entry change that. `embed: true` puts the file's text into the expert's prompt when the runtime claims the job. `optional: true` lets the job run when the path is missing at claim, instead of failing or cancelling it. A missing required path that a commit removed is treated by its list even without the mark: a removed `source` file cancels the job, and a removed `context` file is left out while the job runs. `command: [...]` makes a computed entry: its `path` is `source/<filename>` or `context/<filename>`, and the runtime writes the command's output there at claim and embeds it (a computed entry carries neither `embed` nor `optional`). A protocol in the `protocols` list can likewise be passed as `{"ref": "<reference>", "embed": true}` so its text goes into the prompt rather than being delivered by name. Content that exists in no file can be passed inline (`source_inline`, `context_inline`) as plain text, which the expert opens by filename in the job's `source/` or `context/` folder, or as `{"text": "<text>", "embed": true}`, which also puts the text into the prompt at claim; any other value shape is refused. `result` lists `{"path": "result/<filename>"}` objects naming placeholder files the expert fills in. You can also set `can_commit_in_repo` (true or false) to override, for this one job, whether the expert may commit in the repository; `false` tells the expert not to commit, and when you leave it out the expert's own default applies. A value that is not a boolean is refused. You can also set `inherit_protocols` (true or false) to decide whether the job receives the protocols of the routine or job that dispatches it: when you leave it out or pass `true`, the job gets the dispatcher's protocols followed by the ones you listed; `false` gives the job only the protocols you listed. A value that is not a boolean, `null` included, is refused and no job is queued. The payload may also carry `guidelines`, a list of repo-relative or absolute paths to files the expert's work must obey. They are cut into pieces in the job directory, and the list of pieces goes into the expert's prompt. A file that cannot be cut does not stop the dispatch: it comes back as a warning, and the expert reads that file whole. An optional `parallel` object, `{"paths": [...], "keys": [...]}`, records what the job is going to change and marks it as allowed to run beside another one. `paths` are paths and masks from the repository root, and `keys` are free names for anything besides files. The mark does not affect the launch yet: a marked job waits its turn like any other. A malformed object, an absolute path, or a path that leaves the repository is refused. The skill validates the payload, checks `.experts/` exists, checks the expert is registered in `lazy.settings.json[experts]`, writes the job directory under `.experts/.jobs/<expert_name>/`, and returns `{job_id, queue_path}` immediately. From that point the main session is free. The optional `dedup_key` is a string or a non-empty list of strings that the job holds against a second dispatch of the same work. Dispatching the same job again under the same dedup key does not queue a duplicate — you get back the already-queued job's `job_id` (`status: "already-queued"`) instead.

**`/lazy-expert.list-jobs`** gives you a live snapshot of every job in the queue, sorted oldest-first by age. Each row shows expert, job_id, status, and age. The statuses map directly to what the daemon writes to disk: `queued` (READY marker present, no PID — waiting to be picked up, or held for one of the reasons described below), `active` (READY + PID — daemon is running it now), `cancelled` (a CANCELLED marker was written — outranks every other marker), `dead` (DEAD marker present — the job's process died without leaving a response, or its dispatch never completed), `done` (DONE marker + a response whose outcome reports finished work — neither `error` nor `deferred`), `deferred` (DONE marker + a response whose outcome is the reserved `deferred` token: the work was postponed on purpose and its input left untouched), and `failed` (DONE marker + a response whose outcome is `error`, or a response missing/malformed/without an `outcome` field). Pass `expert=<name>` or `status=<value>` — one of `queued`, `active`, `cancelled`, `dead`, `done`, `deferred`, `failed` — to narrow the listing; any other value is rejected. A queued row also tells you when the queue is not being served, because the daemon is halted or the working tree has uncommitted changes; the skill then points you to `/lazy-runtime.recover`. A job dispatched with a `parallel` object is listed with what it declared it changes. Use this before collecting to confirm a job has finished, or to locate a `job_id` you have lost track of.

**`/lazy-expert.collect-job`** retrieves the result for a specific job. You supply the expert name and job_id; the skill returns `{status, response}`. When status is `done` it lists the result file paths from `response.json` so you can read them directly. When status is `pending` the daemon has not finished yet — run the skill again later. When status is `deferred` the expert postponed the work on purpose and left its input untouched; nothing was consumed. That job will not run again, so dispatch the work again once the reason for postponing it is gone. When status is `failed` it prints the error from `response.json` — this covers both an explicit `outcome: error` and a response that skipped the `outcome` field entirely. When status is `dead` the job's process died without leaving a response; there is no response to read, and the skill prints the forensic record from `dead.json` in the job directory (when the job was queued and claimed, the claimant PID, partial output files, and the likely cause). When status is `cancelled` the job was cancelled, by you or by the runtime because a commit removed one of its `source` files, and has no result to collect; cancellation wins over every other marker, so a job that also carries a DONE or DEAD marker still reports `cancelled`. When status is `missing` the job directory does not exist — verify the job_id and expert_name, or re-dispatch.

**`/lazy-expert.cancel-job`** stops a job without losing the record. For a job that is still queued or already running, it confirms, then stops the executor (SIGTERM, a grace period, then SIGKILL if needed) and marks the bundle `CANCELLED`. For a job that already finished, it still asks first, but the underlying operation leaves a finished bundle untouched and reports it as already finished, so the result stands and its dedup key is not released. A job that is already cancelled is simply reported as such. Cancelling never deletes anything: the job directory — request, response, transcript — stays on disk for forensics (it ages out later under the normal cleanup window), and for a live job the dedup key is released so a fresh dispatch with the same key starts a clean job.

## How it fits together

You start every interaction with `/lazy-expert.dispatch-job`. The skill validates inputs, checks that `.experts/` is bootstrapped, and hands the job to the runtime daemon's queue. Because dispatch returns in seconds with a `job_id`, you can dispatch several jobs in a row. Each goes to its expert's queue, and the daemon runs them one at a time. If you dispatch the same job twice under the same `dedup_key`, the second call returns the first call's `job_id` rather than queuing duplicate work.

The order across all experts is set by priority first. An expert entry may carry `priority`, where a lower number is served first and the value is 100 when you set none. The order is strict: a job of a higher-number expert waits for as long as a lower-number expert has a job ready. Among experts of equal priority, the oldest queued job runs first. The value is read at each turn, so a change also reaches jobs that are already queued.

While jobs run, `/lazy-expert.list-jobs` is your view into the pipeline. Check it at any point — immediately after dispatching to confirm the job is `queued`, or later to see whether the daemon has moved it to `active` and then to a terminal status. Narrow to one expert with `expert=<name>` when you have several workers configured, or filter to `status=active` if you want to know whether the daemon is currently busy. Note that `/lazy-expert.collect-job` reports `pending` for any job the daemon has not yet finished (whether `queued` or `active`); use `list-jobs status=active` to distinguish the two.

A job can also stay `queued` because its expert has no agent to run on: the expert's agent cannot be found, for example because the plugin that ships it is not installed, and the current settings offer no working one. Such a job is not failed. It spends no attempt, keeps its dedup key, and lets the next job in the queue run. The reason is written to `hold.json` in the job directory, and one incident with cause `agent_unavailable` is opened in the error ledger. Once the agent is available, the runtime closes the incident and runs the job on the expert's current settings; you do not need to dispatch it again. An expert listed in the settings with no `agent` at all is different: its job fails with `config.json: missing agent`.

A job also stays `queued` while its provider is held, for example because the usage limit you set for that provider is reached, or after the provider refused requests or had an outage. It spends no attempt, and jobs on other providers keep running. `/lazy-core.providers` shows how much of each provider is spent. A halted daemon or a working tree with uncommitted changes holds ordinary jobs too, and `/lazy-expert.list-jobs` names that reason.

When you see a job reach a terminal status in the list (`done`, `deferred`, `failed`, `dead`, or `cancelled`), run `/lazy-expert.collect-job` to retrieve the output or the explanation. If the result status is `pending`, the daemon is still working — call again in a moment. If it comes back `deferred`, the expert chose not to act and left its input exactly where it was; nothing needs cleanup on your side. If it comes back `dead`, read the `dead.json` record it prints to see why the job was killed. If it comes back `failed`, read the error and check `transcript.jsonl` in the job directory for the full subprocess output — remember that `failed` also covers a response that simply forgot to report an `outcome`, so a blank-looking error can mean the expert's response was malformed rather than that it hit a real failure.

`/lazy-expert.cancel-job` fits in whenever you change your mind — the requirements shifted, a source file moved, or you noticed the wrong expert was targeted. It works even on a job the daemon is actively running: it stops the executor, marks the bundle cancelled, and releases the dedup key so you can dispatch a fresh job with the same identity right away. Nothing is deleted, so the original request and any partial response stay available if you need to see what happened. The skill asks for confirmation in every non-trivial case so you do not cancel by accident.

## Common adjustments

- **Add file references to the dispatch payload.** Pass `source` for files the expert should read as primary input, `context` for background material, and `result` for files where the expert should write its output. `source` and `context` entries are `{"path": "<repo-relative path>"}` objects, never file content, and each `result` entry is `{"path": "result/<filename>"}`; use `source_inline` / `context_inline` only for text that no file holds. A bare string entry is refused with an error saying entries must be `{"path": "<string>"}` objects — rewrite each entry as an object and dispatch again. Nothing is copied into the job directory: the expert reads each named file in place, so it sees the file as it stands when it reads it, and the job's `source/` and `context/` folders hold inline content only. If a commit deletes or renames a required `source` file before the runtime claims the job, the job is cancelled with no error and no new incident; dispatch again with the new path if the work is still needed. If a commit removes a `context` file, the job runs without it. A required path that is missing with no commit that removed it, or one that lies outside the work tree, fails the job with a `logical` error (for a missing path, "declared path ... does not exist at claim time") — re-dispatch with the path the file has now. A job queued by an older version, before inputs were read in place, also fails at claim; dispatch it again.
- **Put a file's text straight into the expert's prompt.** Add `embed: true` to a `source` or `context` entry, or pass an inline value as `{"text": "<text>", "embed": true}`. Add `optional: true` to an entry whose file may legitimately be absent at claim, so the job runs without it instead of failing. For output computed at claim time, give an entry a `command` list and a `path` of `source/<filename>` or `context/<filename>`; do not combine `command` with `embed` or `optional`.
- **Forbid commits for a single job.** Pass `can_commit_in_repo: false` in the dispatch to stop the expert from committing during that job, whatever its configured default. Pass `true` to allow commits for one job when the expert's default forbids them. The value must be a boolean; anything else is refused at dispatch.
- **Stop a job inheriting the dispatcher's protocols.** By default a job receives the protocols of the routine or job that dispatched it, then the protocols you pass. Pass `inherit_protocols: false` in the dispatch to give the job only the protocols you listed. The value must be a boolean; anything else, `null` included, is refused at dispatch and no job is queued.
- **Verify the expert name before dispatching.** If you mistype the expert key, `/lazy-expert.dispatch-job` aborts with "`<expert_name>` is not registered in `lazy.settings.json[experts]`." Correct the name, or register the expert through the `/lazy-core.install` expert wizard. `/lazy-expert.list-jobs` shows only experts that currently have jobs in the queue, so it is not a full registry listing.
- **Run `/lazy-core.install` if dispatch says `.experts/` is not initialised.** The skill refuses to queue a job until that directory layout exists.
- **Filter the job list by expert.** `/lazy-expert.list-jobs expert=<name>` is the fastest way to check the queue for one worker when you have several experts configured.
- **Filter by status.** Pass `status=queued` to see jobs waiting to be picked up, `status=active` to confirm the daemon is currently working, `status=cancelled` to review jobs you stopped or the runtime cancelled over a removed source file, `status=dead` to surface jobs whose process died without a response, or `status=failed` to find jobs with error or malformed outcomes, or `status=deferred` to list work an expert postponed. A deferred job answers neither the `done` nor the `failed` filter.
- **Re-dispatch a failed job.** If `/lazy-expert.collect-job` returns `status: failed`, read the error from `response.json` and check `transcript.jsonl` in the same job directory for the full expert subprocess output. Fix the underlying issue (e.g. a missing source file) and dispatch a new job. A finished job can still hold its `dedup_key` until its result is consumed or the job is cleaned up, and cancelling does not release it. If the new dispatch answers `already-queued` with the failed job's `job_id`, dispatch under a different key.
- **Dispatch a deferred job again when you want the work done.** A `status: deferred` job left its input untouched on purpose — it is not stuck and it is not an error. It does not run again by itself. Once the condition the expert was waiting on has changed, dispatch the work again; if the call answers `already-queued` with the deferred job's `job_id`, use a different `dedup_key`.
- **Don't worry about accidental double-dispatch.** Re-sending a job under the same `dedup_key` does not create a second job — you get the original `job_id` back with `status: "already-queued"`. A dispatch without a `dedup_key` is never deduplicated. To force a fresh run of identical work while the first job is still queued or running, cancel it first (releases the dedup key), then dispatch again.
- **Give an expert persistent aspects or fixed arguments.** Each expert in `lazy.settings.json[experts]` can carry an `aspects[]` list of behavior layers (for example, `lazycortex-core:lazy-memory.persona-aspect` to give an expert private long-term memory) and an `arguments` dict of named values that are injected into every job automatically. To modify them, run `/lazy-core.install` to re-run the expert wizard, or run `/lazy-memory.mark-persona <expert>` to opt into the memory aspect specifically.
- **Add or reconfigure expert roles.** Each expert's prompt and tools are set in `lazy.settings.json[experts]`. Run `/lazy-core.install` to re-run the expert wizard and update that file.

## See also

- [runtime](runtime.md) — the per-repo serial daemon that drives the expert queue; start here if the daemon is not running or the working tree is halted.
- [memory](memory.md) — per-expert long-term memory; opt an expert in with `/lazy-memory.mark-persona` and let it grow over runs.
- [setup-expert](walkthroughs/setup-expert.md) — end-to-end walkthrough: add a named expert, dispatch your first job, list the queue, and collect the result.
- [add-memory-to-expert](walkthroughs/add-memory-to-expert.md) — opt an existing expert into the memory subsystem and run the first reflect pass.

## How the pieces fit together

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  userDispatchesJob[User dispatches job]
  dispatchJob[dispatch-job]
  jobQueued[Job queued]
  runtimeDaemon([Runtime daemon drains queue])
  jobCompleted[Job completed]
  collectJob[collect-job]
  resultsDelivered[Results delivered]
  listJobs[list-jobs]
  jobListShown[Job list shown]
  cancelJob[cancel-job]
  jobCancelled[Job cancelled]

  userDispatchesJob -->|runs dispatch-job| dispatchJob
  dispatchJob -->|queues job| jobQueued
  jobQueued -->|drained by| runtimeDaemon
  runtimeDaemon -->|completes| jobCompleted
  jobCompleted -->|fetched via collect-job| collectJob
  collectJob -->|returns| resultsDelivered
  jobQueued -->|optionally checked via list-jobs| listJobs
  listJobs -->|shows| jobListShown
  jobQueued -->|optionally stopped via cancel-job| cancelJob
  cancelJob -->|cancels| jobCancelled

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class userDispatchesJob entry
  class dispatchJob action
  class jobQueued action
  class runtimeDaemon action
  class jobCompleted action
  class collectJob action
  class resultsDelivered success
  class listJobs action
  class jobListShown success
  class cancelJob action
  class jobCancelled success
```
