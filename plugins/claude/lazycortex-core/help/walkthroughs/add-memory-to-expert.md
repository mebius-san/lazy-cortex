---
chapter_type: walkthrough
summary: "Give an existing expert memory, let its jobs record notes, run the first reflect pass, and verify the durable notes in .memory/."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How memory grows over time"
  request: "Sequence diagram: the user runs mark-persona on an expert, then dispatches jobs; during a job the expert may call lazy-memory.write. The user runs reflect, which only queues a kind=reflect job naming the existing memory notes and any recent run logs under .logs/claude/<expert>/ (ordinary expert jobs write no run log by themselves). The daemon runs that job; the expert itself reads those sources and calls lazy-memory.write, which writes .memory/<expert>/<slug>.md and commits it under the memory. prefixed bot identity. The user then collects the job result."
  kind_hint: sequence
source_skills:
  - lazy-memory.mark-persona
  - lazy-memory.reflect
  - lazy-memory.write
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: fd30c881a95963aa0fda23045bbfc566ddb4959a82415a0f8dc7be11f3196495
code_sha: 96f4ccc4fcbfd27704a443f82f8f331a85499f85fec373fe65916c08f1188b2e
---
# Add long-term memory to an existing expert

Your experts already run jobs, but each job starts from nothing. This walkthrough turns one of them into a persona-marked expert — one that consults its accumulated notes before primary work, writes new notes as a side-effect of jobs, and consolidates what it has learned into durable `.memory/<expert>/*.md` entries via reflect passes. Three skills do the work: `/lazy-memory.mark-persona` opts the expert in, `/lazy-memory.reflect` dispatches the consolidation job, and `/lazy-memory.write` (invoked by the expert itself during its jobs) writes and commits each note atomically.

## Outcome

After this walkthrough your expert:

- carries `lazycortex-core:lazy-memory.persona-aspect` in its `aspects[]` — meaning every future job obliges it to check `.memory/<expert>/` before primary work.
- has at least one `.memory/<expert>/<slug>.md` note with valid frontmatter and the expert's first consolidated learnings.
- has a populated `.memory/<expert>/.tags/` index and matching entries in the global `.memory/.tags/` aggregator.
- is ready for a weekly reflect routine that keeps memory growing automatically.

## What you need

- `lazy-core.install` has run in this repo (`.experts/` and `.memory/` exist).
- At least one expert is registered in `.claude/lazy.settings.json[experts]`. `/lazy-core.install` registers every expert your enabled plugins ship.
- Something runs the queued jobs: the runtime daemon (set up with `/lazy-core.daemon-setup`), or `/lazy-runtime.tick` run by hand in a checkout with no daemon. If the daemon halted, run `/lazy-runtime.recover` first.
- You know the expert's registered name — the key under `experts` in `.claude/lazy.settings.json`.

## The journey

### Step 1 — Opt the expert into the memory subsystem

Run `/lazy-memory.mark-persona <expert>`, substituting the expert's registered name.

The skill appends `lazycortex-core:lazy-memory.persona-aspect` to the expert's `aspects[]` in `lazy.settings.json`. The outcome line shows the resulting aspects list. Running it a second time is a no-op (`already-marked`) — it is safe to re-run.

The skill does not commit the settings change. Commit `.claude/lazy.settings.json` yourself. If your daemon runs in a separate checkout, push the commit so the change reaches it.

**Verification gate:** `aspects_after` should list the persona aspect, next to any aspects the expert already had:

```
expert:        <your-expert>
aspects_after: lazycortex-core:lazy-memory.persona-aspect
```

If the skill reports `<expert> is not registered in lazy.settings.json[experts]`, verify the name matches a key under `experts` in `.claude/lazy.settings.json`, then re-run. For an expert that a plugin ships, enable the plugin and run `/lazy-core.install`, which registers it.

### Step 2 — Give the expert real jobs

A marked expert can record a note during any job, not only during a reflect pass. Dispatch a few representative jobs:

```
/lazy-expert.dispatch-job expert_name=<expert> payload='{"kind": "...", "role": "...", "request": "..."}'
```

A note is about how the expert does its own work, never about your project. Three things make the expert write one:

1. You tell it how to behave, for example "stop hedging your recommendations".
2. It sees the same pattern in its own work across runs.
3. It resolves a non-obvious mistake in its craft.

Project facts and the content of reviewed documents belong in your specs, docs or wiki. A "remember this" about the project does not create a memory note.

Expert jobs do not write run logs by themselves. A run log appears under `.logs/claude/<expert>/` only when the expert's agent declares `logging: true` and the agent's file name equals the expert's name. An empty or missing folder is therefore normal.

**Verification gate:** run `/lazy-expert.list-jobs status=done` and confirm that your jobs have finished. To see whether any notes already landed:

```
ls .memory/<expert>/
```

### Step 3 — Dispatch the first reflect pass

Run `/lazy-memory.reflect <expert>`.

The skill confirms the expert carries `lazycortex-core:lazy-memory.persona-aspect`, then dispatches a `kind=reflect` job. The job names every existing memory note as `source[]`, plus any run logs from `.logs/claude/<expert>/` changed in the last 30 days. The expert reads this material, applies its persona-aspect obligations, identifies patterns worth retaining, and calls `/lazy-memory.write` once per note.

Expect short notes, not summaries of past jobs. Each note is one rule or fact that the expert's next job needs, with its reason in one sentence. The limits are listed under Step 5.

A reflect job that succeeds also counts as a cleaning of that expert's notes, so the weekly cleanup (see "After you're done") queues nothing for it until its notes or a plugin it works by change again.

Use `--days <N>` to widen the look-back window for run logs, if the expert has any:

```
/lazy-memory.reflect <expert> --days 60
```

The skill prints the dispatched job's details:

```
expert:    <your-expert>
job_id:    <uuid>
queue_path: .experts/.jobs/<expert>/<job-id>/
```

The dispatch goes through even when the expert has no recent run logs and no existing memory notes yet — the reflect job itself then reports `outcome=empty` at collection time (Step 4) instead of the skill refusing up front. If you expected patterns to be found and the job comes back empty, give the expert more representative jobs first (Step 2) and re-run `/lazy-memory.reflect`.

If the skill reports `<expert> is not marked persona`, run `/lazy-memory.mark-persona <expert>` (Step 1) and re-try. An expert whose agent declares `aspects: false` takes no aspects, so it is refused this way even after marking. It cannot keep memory.

If the skill reports `<expert>` is unknown (not found in `lazy.settings.json[experts]`), verify the expert name. `/lazy-core.install` registers the experts your enabled plugins ship.

If the expert's configuration refuses the dispatch, you get an error and no job is queued.

### Step 4 — Collect the reflect job's result

Wait for the daemon to drain the reflect job (without a daemon, run `/lazy-runtime.tick`), then collect it:

```
/lazy-expert.collect-job expert_name=<expert> job_id=<job_id>
```

Expected `status` values:

| Status | Meaning |
|---|---|
| `pending` | The daemon has not yet picked it up — wait a moment and retry. |
| `done`, `outcome=edited` | The expert wrote at least one note. `result[]` lists the new `.memory/<expert>/<slug>.md` paths. |
| `done`, `outcome=empty` | Nothing was worth consolidating yet. Give the expert more jobs covering the kind of work you want it to remember and re-run `/lazy-memory.reflect`. |
| `deferred` | The expert left the work undone on purpose and touched nothing. Re-run `/lazy-memory.reflect` later. |
| `failed` | Something went wrong — check `response.error` (or `response.message`) in the collect output. |
| `dead` | The runtime killed the job as stuck. The collect output prints the forensic record from the job directory (`dead.json`); fix the cause it names, then dispatch the reflect pass again. |
| `cancelled` | The job was cancelled and has no result to collect. Dispatch a new reflect pass if you still want one. |
| `missing` | The job directory does not exist — it was never created or has been removed. Verify the `job_id` and expert name from Step 3. |

### Step 5 — Verify the memory tree

Once the reflect job reports `outcome=edited`, inspect what the expert wrote:

```
ls .memory/<expert>/
ls .memory/<expert>/.tags/
ls .memory/.tags/
```

Expected state:

- One or more `<slug>.md` files under `.memory/<expert>/` — each with valid frontmatter (`title`, `tags`, `type`, `summary`) and the expert's consolidated learnings as the body. The `type` field is one of `persona`, `rule`, `example`, `warning`, or `fact`; every tag names one topic as `memory/<topic>`, with no further `/` (e.g. `memory/auth`, `memory/patterns`).
- One `<topic>.md` per tag the expert used, under `.memory/<expert>/.tags/`, listing the notes tagged with that topic.
- Matching entries in the global `.memory/.tags/` aggregator, pointing at the per-expert tag file.

`/lazy-memory.write` holds every note to these limits. It refuses a write that breaks one, names the cause, and changes no file:

- **Size.** The whole note file, frontmatter included, is at most 1024 bytes (`note-too-long`).
- **Count.** An expert keeps at most 17 notes (`memory-full`). To add another, the expert removes a note that matters less with `--drop <slug>`, or merges two into the new one and drops both, in the same call.
- **Language.** Title, summary and text are written in English, and a foreign word the note has to name goes in backticks (`note-not-english`).
- **Name.** Every note has a slug of its own that says what it is about. A title that yields none needs `--slug` (`slug-missing`).

The expert answers a refusal in the same run by shortening, merging, dropping or translating, then writing again. A write that is still refused does not change the outcome of its job; the expert names the refusal in its response, so look there if a note you expected is missing.

Notes land already committed: `/lazy-memory.write` commits each note atomically before returning, so the `.memory/` tree is in a clean git state as soon as the reflect job finishes. The commit is authored by the expert's own commit identity with a `memory.` prefix, or `memory.<expert>` when it has none. The commit always follows the expert the note was written for, even when a child agent records it from inside another expert's session. You do not need to commit these files yourself.

If a tag is missing the `memory/` prefix, `/lazy-memory.write` would have rejected the note with `frontmatter-invalid: tag must be prefixed memory/` — so any note that landed successfully has valid tags. If `/lazy-memory.write` reports `consolidate-target-missing: <path>`, the note still writes successfully — this is a non-fatal warning telling you a path passed via `--consolidate` no longer exists; it can be safely ignored or removed from the consolidate list on the next call.

If a note is rewritten under its own `--slug` with byte-identical content, `/lazy-memory.write` reports `written-no-commit` — the file on disk is unchanged and no new commit is created. This is safe; no action is needed. Without `--slug`, a title that is already taken creates a second note with a `-2` suffix.

If a commit attempt failed mid-job (`commit-failed: git add -N returned …` or `commit-failed: git commit returned …`), the note and its tag files stay changed in the worktree, unstaged, and nothing of the write is left in the index. This usually means a pre-commit hook rejected the change or another session held the git lock. Resolve the cause, then re-run `/lazy-memory.write` with the same body and `--slug <the note's name>`, or commit those paths yourself with an explicit pathspec.

To check for broader memory-hygiene issues (missing required fields, malformed frontmatter) across the whole tree:

```
/lazy-core.audit
```

`lazy-core.audit` reports memory-hygiene findings under its "Memory hygiene" section.

### Step 6 (optional) — Schedule periodic reflection

To have the daemon consolidate memory automatically without manual triggers, register a weekly routine named `lazy-memory.reflect-all` with an interval of 604800 seconds, and give it core's `memory-reflect-all` verb as its command:

```
/lazy-routine.register name=lazy-memory.reflect-all interval_sec=604800
```

The registration skill asks for the type (`subprocess`) and for the command if you do not pass them. The program is `lazycortex-core` and its only argument is `memory-reflect-all`. The routine fires every 7 days, dispatching one reflect job per persona-marked expert across the repo and skipping experts that are not persona-marked. Use `/lazy-routine.unregister lazy-memory.reflect-all` to remove it.

Core does not declare this command for shared use, so the skill writes it to `.claude/lazy.settings.local.json`, which git does not copy. Register it in the checkout the daemon runs in.

This routine is separate from the built-in weekly cleanup. The cleanup checks the notes that already exist and never mines run logs for new ones.

## After you're done

The expert now consults its memory notes at the start of every job. As it handles more work, the memory grows — either via notes the expert writes inline during regular jobs or via periodic reflect passes you trigger manually or via the routine above.

When the expert writes a note via `/lazy-memory.write`, tag files in `.memory/<expert>/.tags/` and `.memory/.tags/` update atomically; you do not need to rebuild the index unless you hand-edit notes outside the skill (in which case run `/lazy-memory.index`, which rebuilds the tag files of every expert). When a reflect pass folds run logs into notes, the expert can pass those log paths via `--consolidate` on the write call — the skill drops them after a successful write so the `.logs/` tree stays trim.

The memory is also kept small and current without any call from you. The `lazy-memory.cleanup` routine runs every Monday at 05:00, and `/lazy-core.install` registers it once at least one expert is registered. It rebuilds the tag index and queues a cleaning job for a persona expert in three cases: its notes were never cleaned, a note changed since the last successful cleaning, or a plugin it works by is now at another version. In that job the expert drops notes that are wrong, outdated, already said by its instructions or out of scope, merges duplicates, and brings the rest into the current form.

The same routine removes the whole memory of a registered expert that is no longer marked persona. The notes stay in git history, and a folder holding uncommitted changes is left in place and reported as an error. Commit any note changes you want to keep in history before you turn an expert's memory off.

To extend memory to another expert, start again at Step 1 with the new expert's name.

## How memory grows over time

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant daemon as Daemon
  participant expert as Expert
  participant memoryWrite as lazy-memory.write
  participant memoryNotes as .memory/{expert}/
  participant runLogs as .logs/claude/{expert}/

  user->>expert: mark-persona
  user->>daemon: dispatch jobs
  daemon->>expert: run expert job
  opt expert records a memory note during the job
    expert->>memoryWrite: call lazy-memory.write
  end
  user->>daemon: reflect queues a kind=reflect job naming memory notes and run logs
  Note over user,daemon: reflect only queues the job, and ordinary expert jobs write no run log by themselves
  daemon->>expert: run kind=reflect job
  expert->>memoryNotes: read existing memory notes
  expert->>runLogs: read any recent run logs
  expert->>memoryWrite: call lazy-memory.write
  memoryWrite->>memoryNotes: write {slug}.md
  memoryWrite->>memoryNotes: commit under the memory. prefixed bot identity
  user->>daemon: collect job result
  daemon-->>user: job result
```
