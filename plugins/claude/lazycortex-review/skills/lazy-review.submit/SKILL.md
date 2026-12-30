---
name: lazy-review.submit
description: "Use when a document is NOT yet in the review loop, its content is already written, and the operator wants it reviewed rather than drafted — 'submit this for review', 'I've made the edits, get it reviewed'. Use `/lazy-review.start` instead when the experts should write the document first."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date *), Agent
execution-discipline-waiver: "thin dispatcher — work lives in bin/submit.py (open_submit + atomic git add/commit), this SKILL.md is a single subprocess call with no decision logic"
---
# lazy-review.submit

A single, idempotent operation that opens a document for review without running the opening main-writer round. The bin script applies the same bootstrap as `start` (`review_active: true`, `review_round: 1` seeded when absent, `review_approved` reset to `false`, Waiting banner), additionally pre-seeds `review_main_done` so the main-pending set is empty on the first tick, and produces ONE commit under the review bot identity (`lazy-review@bot.invalid`) — or, when the running job sets its own author identity (an expert job submitting a draft), under that identity — carrying a `Doc-Review-Phase: initial` trailer. The document lands directly on the operator's Ready banner, unless it carries an open command or belongs to a report class (see below).

Submit enters a new review cycle: `review_approved` is reset to `false` whatever a stopped cycle left behind. A document that carries a `[!todo]` command callout with a non-empty body when it is submitted is not leapfrogged — the command is the opening round's input, so the document enters in the writer state (`review_phase: main`, empty `review_main_done`, round not advanced, `Waiting: writer` banner) and the coordinator's entry wake carries the command out. A document of a report class (`report: true`) is not leapfrogged either: it enters the same writer state, its banner reads "Waiting for the implementer's answer" with no decision box, any verdict recorded before (a stopped cycle's included) is cleared, and the entry wake dispatches the implementer to read the report and record its verdict; the two decision boxes appear only once that verdict is recorded. The operator is never shown the Ready banner while a writer round is owed.

`--expert <name>` (optional) writes a `review_expert` per-document override of the class `experts.main` list, honoured by the dispatcher.

Re-running on an already-opted-in document is a no-op (no commit, exit 0).

## Steps

1. **Resolve the file** — argument is the markdown path.
2. **Apply + commit** — `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/submit.py" <file> [--expert <name>]`. The bin script does the frontmatter edit + skip-seed + banner insertion + `git add` + `git commit` in one subprocess, leaving the working tree clean.

## Report

`submitted: <file>` (or `already opted-in: <file>` on the idempotent re-run).

`split first: <file>` means that no review was opened: the document has outgrown its size limit, so the spec catalog first divides it into parts and then opens this same review itself. The command is not repeated. A `--no-commit` run answers the same way.
