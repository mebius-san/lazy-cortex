---
chapter_type: walkthrough
summary: "Opt an existing expert into the memory subsystem, dispatch jobs to accumulate runs, run the first reflect pass, and verify the expert's first durable notes land in .memory/."
last_regen: 2026-12-25
diagram_spec:
  anchor: "How memory grows over time"
  request: "Sequence diagram showing user invoking mark-persona, then dispatching jobs (accumulating run logs), then invoking reflect which reads run logs + existing memory notes and calls lazy-memory.write to produce .memory/<expert>/<slug>.md, committing atomically under the memory-bot identity."
  kind_hint: sequence
source_skills:
  - lazy-memory.mark-persona
  - lazy-memory.reflect
  - lazy-memory.write
source_sha: 015d8403f1e31751008539a30ba74ba01e4cac43
surface_sha: fd30c881a95963aa0fda23045bbfc566ddb4959a82415a0f8dc7be11f3196495
---
# Add long-term memory to an existing expert

Your experts already run jobs and leave run logs under `.logs/claude/<expert>/`. This walkthrough turns one of them into a persona-marked expert — one that consults its accumulated notes before primary work, writes new notes as a side-effect of jobs, and consolidates older runs into durable `.memory/<expert>/*.md` entries via reflect passes. Three skills do the work: `/lazy-memory.mark-persona` opts the expert in, `/lazy-memory.reflect` dispatches the consolidation job, and `/lazy-memory.write` (invoked by the expert itself during a reflect job) writes and commits each note atomically.

## Outcome

After this walkthrough your expert:

- carries `lazycortex-core:lazy-memory.persona-aspect` in its `aspects[]` — meaning every future job brief prepends a read of `.memory/<expert>/` before primary work.
- has at least one `.memory/<expert>/<slug>.md` note with valid frontmatter and the expert's first consolidated learnings.
- has a populated `.memory/<expert>/.tags/` index and matching entries in the global `.memory/.tags/` aggregator.
- is ready for a weekly reflect routine that keeps memory growing automatically.

## What you need

- `lazy-core.install` has run in this repo (`.experts/` and `.memory/` exist).
- At least one expert is registered in `.claude/lazy.settings.json[experts]` and has run at least a few jobs so run logs exist under `.logs/claude/<expert>/`.
- The runtime daemon is running (`./run.sh`). If it halted, run `/lazy-runtime.recover` first.
- You know the expert's registered name — the key under `experts` in `.claude/lazy.settings.json`.

## The journey

### Step 1 — Opt the expert into the memory subsystem

Run `/lazy-memory.mark-persona <expert>`, substituting the expert's registered name.

The skill appends `lazycortex-core:lazy-memory.persona-aspect` to the expert's `aspects[]` in `lazy.settings.json`. The outcome line shows the resulting aspects list. Running it a second time is a no-op (`already-marked`) — it is safe to re-run.

**Verification gate:** the outcome line should read:

```
expert:        <your-expert>
aspects_after: lazycortex-core:lazy-memory.persona-aspect
```

If the skill reports `<expert> is not registered in lazy.settings.json[experts]`, verify the name matches a key under `experts` in `.claude/lazy.settings.json`, then re-run. If the expert has never been registered at all, run `/lazy-core.install` and step through the expert wizard first.

### Step 2 — Dispatch real jobs to accumulate run logs

The reflect pass consolidates what the expert has actually done, so it needs material to work with. Dispatch a handful of representative jobs:

```
/lazy-expert.dispatch-job expert_name=<expert> payload='{"kind": "...", "role": "...", "request": "..."}'
```

Each job the daemon completes leaves a `.logs/claude/<expert>/<timestamp>.md` run log. Run `/lazy-expert.list-jobs status=done` to confirm the daemon has drained them before proceeding. Aim for at least two or three completed jobs so the reflect pass has patterns to identify.

If the expert already has a history of completed jobs in `.logs/claude/<expert>/`, you can skip fresh dispatches and proceed directly to Step 3 — the reflect skill looks back 30 days by default.

**Verification gate:** confirm run logs exist:

```
ls .logs/claude/<expert>/
```

One `.md` file per completed job should be present.

### Step 3 — Dispatch the first reflect pass

Run `/lazy-memory.reflect <expert>`.

The skill confirms the expert carries `lazycortex-core:lazy-memory.persona-aspect`, then dispatches a `kind=reflect` job. The job payload includes recent run logs (default: 30 days back) and every existing memory note as `source[]`. The expert receives this source context, applies its persona-aspect obligations, identifies patterns worth retaining, and calls `/lazy-memory.write` once per note.

Expect short notes, not summaries of past jobs. Each note is one rule or fact that the expert's next job needs, with its reason in one sentence. The limits are listed under Step 5.

A reflect job that succeeds also counts as a cleaning of that expert's notes, so the weekly cleanup (see "After you're done") queues nothing for it until its notes or a plugin it works by change again.

Use `--days <N>` to widen the look-back window if you want the expert to consolidate older runs:

```
/lazy-memory.reflect <expert> --days 60
```

The skill prints the dispatched job's details:

```
expert:    <your-expert>
job_id:    <uuid>
queue_path: .experts/.jobs/<expert>/<job-id>/
```

The dispatch always goes through, even when the expert has no recent run logs and no existing memory notes yet — the reflect job itself then reports `outcome=empty` at collection time (Step 4) instead of the skill refusing up front. If you expected patterns to be found and the job comes back empty, dispatch more representative jobs first (Step 2) and re-run `/lazy-memory.reflect`.

If the skill reports `<expert> is not marked persona`, run `/lazy-memory.mark-persona <expert>` (Step 1) and re-try.

If the skill reports `<expert>` is unknown (not found in `lazy.settings.json[experts]`), verify the expert name or register the expert via `/lazy-core.install` first.

If the expert's configuration refuses the dispatch, you get an error and no job is queued.

### Step 4 — Collect the reflect job's result

Wait for the daemon to drain the reflect job, then collect it:

```
/lazy-expert.collect-job expert_name=<expert> job_id=<job_id>
```

Expected `status` values:

| Status | Meaning |
|---|---|
| `pending` | The daemon has not yet picked it up — wait a moment and retry. |
| `done`, `outcome=edited` | The expert wrote at least one note. `result[]` lists the new `.memory/<expert>/<slug>.md` paths. |
| `done`, `outcome=empty` | Nothing was worth consolidating yet. Dispatch more jobs covering the kind of work you want the expert to remember and re-run `/lazy-memory.reflect`. |
| `deferred` | The expert left the work undone on purpose and touched nothing. Re-run `/lazy-memory.reflect` later. |
| `failed` | Something went wrong — check `response.error` (or `response.message`) in the collect output and the run log at `.logs/claude/<expert>/<timestamp>.md`. |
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

Notes land already committed: `/lazy-memory.write` commits each note atomically under the `memory.<expert>` identity before returning, so the `.memory/` tree is in a clean git state as soon as the reflect job finishes. The commit always follows the expert the note was written for, even when a child agent records it from inside another expert's session. You do not need to commit these files yourself.

If a tag is missing the `memory/` prefix, `/lazy-memory.write` would have rejected the note with `frontmatter-invalid: tag must be prefixed memory/` — so any note that landed successfully has valid tags. If `/lazy-memory.write` reports `consolidate-target-missing: <path>`, the note still writes successfully — this is a non-fatal warning telling you a path passed via `--consolidate` no longer exists; it can be safely ignored or removed from the consolidate list on the next call.

If the expert wrote a note whose content was byte-identical to an existing note (for example because re-running a reflect over the same source logs), `/lazy-memory.write` reports `written-no-commit` — the file on disk is unchanged and no new commit is created. This is safe and idempotent; no action is needed.

If a commit attempt failed mid-job (`commit-failed: git add -N returned …` or `commit-failed: git commit returned …`), the note and its tag files stay changed in the worktree, unstaged, and nothing of the write is left in the index. This usually means a pre-commit hook rejected the change or another session held the git lock. Resolve the cause, then re-run `/lazy-memory.write` with the same body — the write is idempotent when the note content is unchanged — or commit those paths yourself with an explicit pathspec.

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

The registration skill asks for the command if you do not pass it. The routine fires every 7 days, dispatching one reflect job per persona-marked expert across the repo and skipping experts that are not persona-marked. Use `/lazy-routine.unregister name=lazy-memory.reflect-all` to remove it.

This routine is separate from the built-in weekly cleanup. The cleanup checks the notes that already exist and never mines run logs for new ones.

## After you're done

The expert now reads its memory notes at the start of every job. As it handles more work, the memory grows — either via notes the expert writes inline during regular jobs or via periodic reflect passes you trigger manually or via the routine above.

When the expert writes a note via `/lazy-memory.write`, tag files in `.memory/<expert>/.tags/` and `.memory/.tags/` update atomically; you do not need to rebuild the index unless you hand-edit notes outside the skill (in which case run `/lazy-memory.index <expert>` to repair the tag files). When a reflect pass consolidates run logs you no longer need, pass the log paths via `--consolidate` on the write call — the skill drops them after a successful write so the `.logs/` tree stays trim.

The memory is also kept small and current without any call from you. The `lazy-memory.cleanup` routine runs every Monday at 05:00, and `/lazy-core.install` registers it once at least one expert is registered. It rebuilds the tag index and queues a cleaning job for a persona expert in three cases: its notes were never cleaned, a note changed since the last successful cleaning, or a plugin it works by is now at another version. In that job the expert drops notes that are wrong, outdated, already said by its instructions or out of scope, merges duplicates, and brings the rest into the current form.

The same routine removes the whole memory of a registered expert that is no longer marked persona. The notes stay in git history, and a folder holding uncommitted changes is left in place and reported as an error. Commit any note changes you want to keep in history before you turn an expert's memory off.

To extend memory to another expert, start again at Step 1 with the new expert's name.

## How memory grows over time

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant markPersona as mark-persona
  participant jobDispatcher as Job Dispatcher
  participant runLogs as Run Logs
  participant reflect as reflect
  participant memoryNotes as Memory Notes
  participant lazyMemory as lazy-memory.write
  participant memoryStore as .memory/<expert>/<slug>.md
  participant git as Git (memory-bot)

  user->>markPersona: invoke mark-persona <expert>
  markPersona-->>user: persona activated

  loop each dispatched job
    user->>jobDispatcher: dispatch job
    jobDispatcher->>runLogs: append run log entry
    runLogs-->>jobDispatcher: entry written
    jobDispatcher-->>user: job complete
  end

  Note over runLogs: run logs accumulated

  user->>reflect: invoke reflect <expert>
  reflect->>runLogs: read accumulated run logs
  runLogs-->>reflect: run log entries
  reflect->>memoryNotes: read existing memory notes
  memoryNotes-->>reflect: current notes
  reflect->>lazyMemory: call lazy-memory.write with logs + notes
  lazyMemory->>memoryStore: write .memory/<expert>/<slug>.md
  memoryStore-->>lazyMemory: file written
  lazyMemory-->>reflect: write confirmed
  reflect->>git: git commit --author memory-bot (atomic)
  git-->>reflect: commit SHA
  reflect-->>user: reflection committed
```
