---
chapter_type: block
summary: "Per-expert memory tracked in git: consult notes before work, write new ones as a job side-effect, consolidate via reflect passes."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the four skills compose"
  request: "Flow diagram showing the four memory skills and how they compose: mark-persona opts an expert in (writes lazy.settings.json experts entry); write is the only blessed note writer (writes .memory/<expert>/ notes, regenerates .tags/); reflect dispatches a kind=reflect job that feeds run logs and existing notes to the expert, which then calls write; index rebuilds .tags/ from note frontmatter as a recovery path. Show .memory/<expert>/ and .memory/.tags/ as shared state that write maintains and reflect reads."
source_skills:
  - lazy-memory.write
  - lazy-memory.index
  - lazy-memory.reflect
  - lazy-memory.mark-persona
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: b12cf86ac7eb7e772448cf5cce041a5334f4e20dff5fda6322d7ea5ee43ddd2b
code_sha: 099186a8a8460b937a614c9f342d5e2dae17cfdb87ba932bef7a1cfff0a3f3be
---
# Expert memory — notes that survive runs

Most experts are stateless: each dispatch starts from a clean context, and patterns discovered in one job vanish before the next. The memory block changes that. An expert opted into the memory subsystem carries a private notebook at `.memory/<expert>/` that travels with the repo in git. Before every job the expert consults its notebook. During a job it may add to it as a side-effect of ordinary work. On a dedicated reflect pass it reviews recent run logs, finds patterns worth keeping, and consolidates them into durable notes. Any teammate can discover what an expert knows by reading the shared global tag index.

Four skills make this possible: one to opt an expert in, one to write notes atomically, one to trigger consolidation, and one to recover if the tag index drifts. The memory is also kept small on purpose: every note is short, each expert has a limited number of them, and a weekly routine checks that the existing ones are still right.

## What's in this block

**`lazy-memory.mark-persona`** is the gate. Until an expert carries the persona aspect, `/lazy-memory.write` and `/lazy-memory.reflect` refuse it. The skill reads the expert's current entry in `lazy.settings.json`, appends `lazycortex-core:lazy-memory.persona-aspect` to its `aspects[]`, and saves. From the next dispatch onward the expert's runtime context includes the aspect's obligations — consult `.memory/<self>/.tags/*.md` before primary work, write notes only through `/lazy-memory.write`, handle `kind=reflect` jobs when dispatched. The skill is idempotent: re-running on an already-marked expert reports the current state and stops. It refuses a name that is not a registered expert, and it reports the expert's full aspect list after the change. One kind of expert cannot have a memory: when the agent behind it declares `aspects: false`, the persona aspect is left out of its jobs even though the entry lists it.

**`lazy-memory.write`** is the only path for creating or updating notes. It validates the note's frontmatter — `title`, `tags` (every entry prefixed `memory/`), `type` (one of `persona | rule | example | warning | fact`), `summary` — and holds the note to its form (see "What a note may hold" below), picks a non-colliding slug from the title, writes the file under `.memory/<expert>/`, regenerates the local `.memory/<expert>/.tags/<topic>.md` and global `.memory/.tags/<topic>.md` tag files for every topic the note touches, then commits the entire change set atomically under a `memory.<expert>` bot identity. The caller — whether the expert itself during a job or the operator running a manual reflect — never needs to commit memory paths. The skill owns that git visibility completely. When an expert runs inside a daemon-driven job, the commit identity comes from that job's git author; on the operator-driven path it falls back to the expert's configured git author. The same fallback applies when a child agent writes its own memory inside another expert's session: if the job's author names a different registered expert (whether registered in the tracked settings or in the local settings overlay), the commit follows the expert the write was invoked for. The `memory.` prefix is always applied. Writing a byte-identical note again under the same `--slug` is a harmless no-op that reports no commit. If the commit step fails (for example a pre-commit hook rejects the change, or another session holds the git lock), the note and its tag files stay changed in the worktree, unstaged, and nothing is left in the index. Fix the cause and run the write again with `--slug` set to the name of the note file already on disk; without it, a title-derived name gets a number and you end up with a second note. If the failed call also dropped notes, leave `--drop` out of the retry, because those files are already gone, and commit their deletions yourself. Optionally, `--drop <slug>` removes older notes of the same expert, and a `--consolidate` list of paths under `.logs/` or `.memory/` is deleted, both atomically with the write, so superseded material disappears in the same commit that creates the new note. A call with `--drop` and no note text only removes notes.

**`lazy-memory.reflect`** converts accumulated experience into durable knowledge. It dispatches a `kind=reflect` job to one persona-marked expert, bundling recent run logs (last 30 days by default) and every current note under `.memory/<expert>/` as the job's source. The daemon picks up the job and the expert reads the material, identifies patterns worth retaining, and calls `/lazy-memory.write` one or more times with consolidated insights. The skill first confirms the expert is persona-marked and gathers the log and note list itself, so you pass only the expert name (and optionally `--days`). An expert whose agent declares `aspects: false` is refused as not persona. If the expert's configuration refuses the dispatch, you get an error and no job is queued. The job returns `outcome=edited` when notes changed, or `outcome=empty` when nothing new emerged. You collect the job with `/lazy-expert.collect-job` and the new notes are already committed. A reflect job that succeeds also counts as a cleaning of that expert's notes (see "The weekly cleanup" below).

**`lazy-memory.index`** is the recovery tool. Under normal operation you will never need it — `/lazy-memory.write` keeps the tag tree in sync atomically. When a note has been hand-edited or moved outside the subsystem, the tag files can drift from the actual frontmatter — an audit may report a note carrying a `memory/<topic>` tag that its tag file does not list, or a global tag file pointing at a missing local one; `/lazy-core.slim-context` may offer this skill for the same reason. Running `/lazy-memory.index` walks every expert under `.memory/`, recomputes the topic set from live frontmatter, regenerates both the local and global `.tags/` trees, and removes stale tag files that no longer have a backing note. It does not commit, so the rebuilt files and your own note edits stay in the worktree for you to commit. It finishes by reporting how many experts, notes, and tags it processed. If the `.memory/` directory is absent entirely (the subsystem was never initialized), the skill reports that state rather than failing; run `/lazy-core.install` to bootstrap the directory.

### What a note may hold

A note is one rule or fact that the expert's next job needs, with its reason in one sentence. It never retells a job, a document or a review round. `/lazy-memory.write` enforces the following and refuses a write that breaks any of it, naming the cause and changing no file:

- **Size.** The whole note file, frontmatter included, is at most 1024 bytes (`note-too-long`).
- **Count.** An expert keeps at most 17 notes (`memory-full`). Adding one more means dropping a note that matters less, or merging two into the new one, in the same call. Replacing an existing note, removing notes, or a change that leaves fewer notes than before is never refused for the count.
- **Language.** Title, summary and text are written in English. A foreign word the note has to name goes in backticks (`note-not-english`).
- **Name.** Every note has a slug of its own that says what it is about. A title that yields none needs `--slug` (`slug-missing`).
- **Tags.** Each tag names one topic, `memory/<topic>`, with no further `/`.

The expert answers a refusal in the same run by shortening, merging, dropping or translating, then writing again. A write that is still refused does not change the outcome of its job; the expert names the refusal in its response.

## How they work together

**Start with opt-in.** Run `/lazy-memory.mark-persona <expert>`. The skill modifies `lazy.settings.json` to attach the persona aspect — from this point on the expert is memory-capable. You run this once per expert; it is safe to re-run on an expert that is already opted in.

**Let notes accumulate naturally.** As the expert runs ordinary jobs it calls `/lazy-memory.write` whenever it identifies something worth keeping about itself — a reviewing technique it wants to keep consistent, a persona adjustment you gave it (e.g. "stop dressing recommendations as questions"), a recurring mistake in its own craft that it now checks for. Memory is scoped to the expert, not the project: facts about your codebase, schemas, or domain data belong in specs, the wiki, or source — never in an expert's notebook. You do not need to prompt the expert to write notes; the persona aspect includes that obligation in the expert's runtime context. Each write lands a committed note and updated tag files without any extra git step from you.

**Discover what peers know.** Every write regenerates two tag files: the expert-local `.memory/<expert>/.tags/<topic>.md` pointing to that expert's notes on the topic, and the global `.memory/.tags/<topic>.md` aggregating pointers across every expert that has notes there. When one expert wants to know what a peer has learned about a subject, it reads the global tag file to find who has relevant notes, reads the peer's local tag file, which lists one line per note with its path, type and title, then reads the notes it needs. No expert can write to a peer's notebook — the write skill enforces single-expert ownership.

**Consolidate with reflect.** After a burst of work the notebook may be sparse relative to the experience the expert logged. Run `/lazy-memory.reflect <expert>`. The skill dispatches a `kind=reflect` job with the last 30 days of run logs and all current notes as input. The expert reads the full picture, finds themes that recur across runs but are not yet in a note, and writes consolidated notes — optionally with `--consolidate` to drop the run logs whose content has been absorbed. When you collect the job, the new notes are already in git.

**Recover with index.** If you need to hand-edit a note's frontmatter (to fix a tag prefix or rename a topic), do so and then run `/lazy-memory.index` immediately afterward. The skill rebuilds the full tag tree from current frontmatter so the index matches reality again. For all other note management — creating, updating, merging — route through `/lazy-memory.write`.

**The weekly cleanup keeps existing notes honest.** The `lazy-memory.cleanup` routine runs every Monday at 05:00; `/lazy-core.install` registers it once at least one expert is registered. The daemon runs it, or `/lazy-runtime.tick` on a checkout without a daemon; you never call it directly. It does three things:

- It removes the whole memory of a registered expert that is no longer marked persona, or whose agent declares `aspects: false`. The notes stay in git history. A folder holding anything uncommitted is left in place and reported as an error, and a folder whose name matches no registered expert is only reported.
- It rebuilds the tag index and commits what changed.
- It queues a cleaning job for each persona expert whose notes have a reason for one: they were never cleaned, a note changed since the last successful cleaning, or a plugin the expert works by is now at another version. Without such a reason no model runs.

In a cleaning job the expert checks every note and drops those that are wrong, outdated, already said by its instructions or out of scope, merges duplicates, and brings the rest into the current form. A note that passes is left untouched. The cleaning reads the notes alone; run logs are read only by the reflect pass you start with `/lazy-memory.reflect`.

## Common adjustments

- **Reflect window.** Pass `--days <N>` to `/lazy-memory.reflect` to widen or narrow the log window — a longer window after a period of inactivity, a shorter one for a high-frequency expert running many jobs per day. The default is 30 days.

- **Periodic reflect.** Register a subprocess routine via `/lazy-routine.register` that dispatches a reflect job for every persona-marked expert on a cycle. The daemon drains the queue and notes accumulate automatically without manual invocation. The built-in weekly cleanup does not replace this: it judges existing notes and does not mine run logs for new ones.

- **Consolidating log files in the same commit.** Pass `--consolidate <path>…` to `/lazy-memory.write` when a note supersedes specific log entries. The skill deletes those paths atomically with the note write; only paths under `.logs/` or `.memory/` are accepted — paths outside that scope reject the entire operation.

- **One topic per tag.** Tags follow `memory/<topic>` with a single level — `memory/oauth`, `memory/release-process`, and so on. Keep tag names consistent across an expert's notes so the index stays meaningful and cross-expert discovery surfaces the right files.

- **Updating a note's tags.** Edit the note's `tags:` frontmatter by hand, then run `/lazy-memory.index` to reconcile the tag tree. If you want to keep the atomic-commit guarantee, re-run `/lazy-memory.write` with the same `--slug` override instead — the writer regenerates `.tags/` and the now-orphaned entry disappears from both the local and global tag files.

- **Slug overrides.** By default `/lazy-memory.write` derives a slug from the note title and appends a counter to avoid collisions. Pass `--slug <name>` to pin the file name — useful when you want a reflect pass to overwrite a specific existing note rather than create a new one. A new name is lowercase letters and digits joined by dashes.

- **Reflect with nothing to consolidate.** If an expert has no recent run logs and no notes yet, `/lazy-memory.reflect` still dispatches but the job has nothing to fold in. Skip it until the expert has run some jobs.

- **A stale `--consolidate` path.** If a path passed to `--consolidate` no longer exists, `/lazy-memory.write` warns and still writes the note. Check the path, or drop it from the list. A folder is refused (`consolidate-not-a-file`), so pass each file in it separately.

- **A full memory.** On `memory-full` the message lists the expert's notes. Drop the one that matters least with `--drop <slug>`, or merge two into the new note and drop both, in the same call. `drop-missing` means the expert has no note by that slug; `drop-conflict` means the call drops the very note it writes, so to replace a note pass only `--slug`.

- **Turning memory off removes it.** If a registered expert stops being marked persona, or its agent starts declaring `aspects: false`, the next weekly cleanup deletes its notes. Commit any note changes you want to keep in history before then.

- **Unknown or unmarked expert.** Both `/lazy-memory.write` and `/lazy-memory.reflect` refuse an expert that is not marked persona; run `/lazy-memory.mark-persona <expert>` and retry. `/lazy-memory.mark-persona` itself stops if the expert is not registered at all — check the name, or register the expert via `/lazy-core.install` first.

- **Reindex fails with an import error.** If `/lazy-memory.index` stops because a helper module of `lazycortex-core` is missing, the plugin install is incomplete. Reinstall `lazycortex-core` via `/plugin update` and re-run the skill.

## Where this fits

- [experts](experts.md) — dispatch jobs to named expert workers; the memory subsystem attaches to the same expert entries the experts block configures. Opt an expert into memory after setting it up via the experts block.
- [runtime](runtime.md) — register a periodic routine that triggers reflect passes automatically between jobs, keeping notebooks current without manual intervention.
- [add-memory-to-expert](walkthroughs/add-memory-to-expert.md) — end-to-end walkthrough: opt an existing expert into memory, dispatch jobs to accumulate run logs, then run the first reflect pass and verify the first durable notes land in `.memory/`.

## How the four skills compose

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  markPersonaSkill[mark-persona opts expert in]
  expertsSettingsEntry[(lazy.settings.json experts entry)]
  reflectSkill[reflect dispatches reflect job]
  runLogs[(Run logs)]
  expertReflectJob[Expert processes reflect job]
  writeSkill[write - blessed note writer]
  expertMemoryNotes[(.memory/expert notes)]
  memoryTags[(.memory/.tags/)]
  indexSkill[index rebuilds .tags/ from frontmatter]

  markPersonaSkill -->|writes| expertsSettingsEntry
  reflectSkill -->|dispatches kind reflect job| expertReflectJob
  runLogs -->|feeds run logs| expertReflectJob
  expertMemoryNotes -->|feeds existing notes| expertReflectJob
  expertReflectJob -->|calls| writeSkill
  writeSkill -->|writes notes| expertMemoryNotes
  writeSkill -->|regenerates| memoryTags
  expertMemoryNotes -->|reads frontmatter| indexSkill
  indexSkill -->|rebuilds tags| memoryTags

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class markPersonaSkill entry
  class reflectSkill entry
  class indexSkill entry
  class expertReflectJob action
  class writeSkill action
  class expertsSettingsEntry success
  class runLogs success
  class expertMemoryNotes success
  class memoryTags success
```
