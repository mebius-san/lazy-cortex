---
name: lazy-review.start
description: "Use when a markdown document is NOT yet in the review loop and the operator wants it to be — 'put this under review', 'start the review on X', or resuming a document `/lazy-review.stop` parked. A fresh review opens at the writing round; use `/lazy-review.submit` instead when the content is already written and only needs reviewing."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date *), Agent
execution-discipline-waiver: "thin dispatcher — work lives in bin/start.py (open_review + atomic git add/commit), this SKILL.md is a single subprocess call with no decision logic"
---
# lazy-review.start

A single, idempotent operation that opens a document for review. The bin script sets `review_active: true` unconditionally and seeds the rest **absent-only** (`review_round: 1`, `review_approved: false`, `review_phase: main`, an empty `review_main_done`, and the `review_marker_style` pin read from settings) — which is what makes re-entry after `/lazy-review.stop` a resume: `stop` flips `review_active` alone, so every other key is still standing and survives untouched, clears a `review_result` left by a prior finalize, inserts the Waiting banner, and produces ONE operator commit under the caller's git identity (no `Doc-Review-*` trailer — the dispatcher's next tick sees a human commit and starts the chain).

`# Review log` is seeded here: the bin script appends the empty section at the end of the body, tagged `#protected/review/log` on its first content line, with an explainer line as an HTML comment (`<!-- ... -->`, in the vault's language) right under the tag. On a document that already carries the log, only its explainer is refreshed. A `# History` left by an earlier review stays above the log; on a document whose review began before the log existed, that section becomes the log. The coordinator never creates the section; its lines land there through `commit-doc` — there is no historian job.

Re-running on an already-opted-in document is a no-op (no commit, exit 0).

## Steps

1. **Resolve the file** — argument is the markdown path.
2. **Apply + commit** — `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/start.py" <file> [--expert <name>]`. The bin script does the frontmatter edit + banner insertion + `git add` + `git commit` in one subprocess, leaving the working tree clean.

## Report

`opted in: <file>` (or `already opted-in: <file>` on the idempotent re-run).

`split first: <file>` means that no review was opened: the document has outgrown its size limit, so the spec catalog first divides it into parts and then opens this same review itself. The command is not repeated. A `--no-commit` run answers the same way.
