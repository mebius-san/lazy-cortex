---
name: lazy-memory.write
description: "Invoked by a persona-marked expert whenever it records or updates a memory note (per `lazy-memory.persona-aspect`), and by the operator when merging notes by hand — the only blessed writer of `.memory/`. Direct `Write` / `Edit` under `.memory/` silently desyncs the tag index; this skill writes the note, regenerates the touched `.tags/` files, and commits atomically under the memory-bot identity."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date -u *), Bash(test *), Bash(git *), Write, Agent
---
# Memory write

Write one memory note for an expert. Validates the note, picks a non-colliding slug, regenerates touched `.tags/` files (local + global), optionally removes older notes (`--drop`) and `--consolidate` log paths, and lands the change as a single atomic git commit under the memory-bot identity derived from the expert (`memory.<expert>` / `memory.<expert>@bot.invalid`). The caller and the expert that invoked the skill do NOT commit memory paths themselves — the subsystem owns its own git visibility.

## Execution discipline (MANDATORY — read before any action)

This skill has 3 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Validate inputs`
   - `Step 2 — Write note via worker`
   - `Step 3 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it".
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above.

## Step 1 — Validate inputs

Required inputs from the caller:
- `expert` (string) — the expert name; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get experts --key '<expert>/aspects')` must print a list that carries `lazycortex-core:lazy-memory.persona-aspect` (`null` for an expert that is not registered or has no `aspects[]`). If not persona-marked, abort with: "`<expert>` is not marked persona; run `/lazy-memory.mark-persona <expert>` first."
- `body` (markdown string with frontmatter) — the note text; must declare `title`, `tags` (every entry prefixed `memory/`), `type` (one of `persona | rule | example | warning | fact`), `summary`. The body is empty when the call only removes notes with `drop`.

The worker holds the note to its form and refuses anything else before it changes a file. A note is one rule or fact with its reason in one sentence, never the retelling of a job:
- the whole file, frontmatter included, is at most 1024 bytes;
- `title`, `summary` and the text are in English; a foreign word stands in backticks;
- each tag names one topic, `memory/<topic>`, without a further `/`;
- the title, or `slug`, gives the note a name of its own;
- the expert holds at most 17 notes after the call.

Optional inputs:
- `slug` (string) — override the auto-derived slug; the slug of an existing note replaces that note.
- `drop` (list of slugs) — the expert's own notes to remove in the same commit.
- `consolidate` (list of paths) — files to delete after a successful write. Every path MUST be under `.logs/` or `.memory/`; out-of-scope paths reject the entire op.

Outcome: `validated` or `aborted`.

## Step 2 — Write note via worker

Shell out to the worker:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/write.py" <expert> [--slug <slug>] [--drop <slug>]... [--consolidate <path>]... <<'EOF'
<body>
EOF
)
```

The quotes around `EOF` keep the shell from running what the body holds in backticks.

Capture stdout — on success the worker prints `<note_path>\t<commit_sha>` (or `<note_path>\tno-commit` when the write was a byte-identical no-op). A call that only removed notes prints `-` in place of the path. On failure stderr carries a `WriteError` line of the form `frontmatter-invalid: …` / `note-too-long: …` / `memory-full: …` / `note-not-english: …` / `slug-missing: …` / `drop-missing: …` / `drop-conflict: …` / `consolidate-out-of-scope: …` / `consolidate-not-a-file: …` / `consolidate-io-error: …` / `commit-failed: …`.

The worker derives its commit identity from `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL` (set by the expert-pump when spawned inside a daemon-driven expert), falling back to the expert's `git_author` setting (`experts.<expert>.git_author`) when those env vars are empty (operator-driven `/lazy-memory.reflect` path) or name another registered expert — registered in the tracked file or in the `lazy.settings.local.json` overlay — (a child agent writing its own memory inside another expert's session), so the commit always follows the expert the skill was invoked for. The `memory.` prefix is always applied to both name and email local-part.

Outcome: `written` (stdout has a path + sha), `written-no-commit` (sha = `no-commit`, idempotent re-run), or `error:<category>` (stderr has a WriteError).

On `note-too-long`, `memory-full`, `note-not-english` or `slug-missing` the caller changes the note as the message says and runs this step again in the same run. A refusal that remains is reported in Step 3 and never fails the caller's own work.

## Step 3 — Report

One line per task. Print to the caller:

```
note_path:   <path>
touched_tags: <comma-list of topic names whose .tags/ files were regenerated>
dropped:      <comma-list of removed notes, or none>
consolidated: <count of consolidated paths>
refused:      <the WriteError line, only when the write was refused>
```

## Failure modes

- **"`<expert>` is not marked persona"** — the expert entry's `aspects[]` does not contain `lazycortex-core:lazy-memory.persona-aspect` → run `/lazy-memory.mark-persona <expert>` to opt the expert in.
- **"frontmatter-invalid: missing required field: summary"** (or `title` / `tags` / `type`) → add the missing field to the note's frontmatter.
- **"frontmatter-invalid: tag must be prefixed `memory/`"** → every tag entry must read `memory/<topic>` (e.g. `memory/auth`).
- **"note-too-long: <N> bytes …"** → shorten the note to the rule and its reason, and write again in the same run.
- **"memory-full: …"** → the message lists the notes the expert has. Remove one that matters less with `--drop <slug>`, or merge two into the new note and drop both, in the same call.
- **"note-not-english: …"** → write title, summary and text in English; put a quoted foreign word in backticks.
- **"slug-missing: …"** → pass `--slug <words-joined-by-dashes>`, naming what the note is about.
- **"drop-missing: <slug>"** → the expert has no such note; take the slug from its tag index.
- **"drop-conflict: <slug>"** → the call removes the note it writes; to replace a note pass only `--slug`.
- **"consolidate-out-of-scope: <path>"** → `--consolidate` only accepts paths under `.logs/` or `.memory/`. Move the file or remove it from the consolidate list.
- **"consolidate-not-a-file: <path>"** → the path is a folder; pass each file in it as its own `--consolidate`.
- **"consolidate-target-missing: <path>"** → a non-fatal warning; the note still writes. Verify the path was correct or remove it from the consolidate list.
- **"commit-failed: git add -N returned …" / "commit-failed: git commit returned …"** → the note and its tag files stay changed in the worktree, unstaged; nothing of the write is left in the index. Usually means a pre-commit hook rejected the change or git was busy with another session's lock. Resolve the underlying cause and re-run the write (idempotent if the note body is unchanged) or commit those paths by hand with an explicit pathspec.
