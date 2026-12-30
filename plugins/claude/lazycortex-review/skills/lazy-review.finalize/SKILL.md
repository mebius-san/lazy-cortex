---
name: lazy-review.finalize
description: "Use when a document is already approved but still looks like a review artefact — banner, approve checkbox, edit markers, system callouts — and the operator wants it closed out by hand: 'finalize this', 'clean up the review markup', or the automatic finalize never fired. Not for an unapproved doc — that is `/lazy-review.stop`."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date *), Agent
execution-discipline-waiver: "thin dispatcher — work lives in bin/finalize.py (finalize_text + atomic git commit), this SKILL.md is a single subprocess call with no decision logic"
---
# lazy-review.finalize

The finalize-commit is the audit-trail terminator: after it, the document looks like an ordinary markdown file again, with `review_result: approved` — the one `review_*` key the strip leaves standing — and a `# History` of what was turned down or taken out, when the review recorded any. `# Review log` goes with the rest of the markup; for a document split into parts the history lies in `history.md` beside it and rides the same commit.

Normally the dispatcher fires this branch automatically once every final writer has confirmed; this skill is the operator's hand-crank for the rare case where they want to close out a doc manually.

## Steps

1. **Resolve the file** — argument is the markdown path.
2. **Apply + commit** — `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/finalize.py" <file>`. The bin script resolves the edit-marker style from the document's own `review_marker_style` frontmatter pin, falling back to the project's `review.edit_marker_style` setting (default `simple`) when the pin is absent or names an unsupported style, folds the markup via `bin/edit_markup.py:strip_markers`, strips review-loop scaffolding, sets `review_active: false`, and commits with the `Doc-Review-Phase: finalize` trailer under the bot identity. For `diff` style, folding resolves cross-fence `+`/`-` cancellation as one pass over the whole document: each `-` line cancels the first surviving `+` (or `!`) emission from an earlier fence whose content matches byte-for-byte (context `  ` lines are never cancellable), matching is one-shot per `-` line, and a `-` with no matching prior `+` is dropped from its own fence without cancelling anything.

## Report

`finalized: <file> (sha=<short-sha>)` (or `already finalized: <file>` when the file is already in finalized shape).

## Failure modes

- **`refused: unfolded operator callouts remain in <file> (line N: decision-candidate, …)`** (exit 3) — the body still carries a `[!decision-candidate]` callout, ticked or not, or a `[!todo]` command callout with a non-empty body, with or without a leftover `#review/command` tag. Nothing is written. A ticked candidate is the main writer's unfolded round: reopen the main round so the writer folds it (`lazy-review.coordination-playbook.md` § 3 Finalize); an unticked one is the operator's turn. Never delete the callout by hand to get past the refusal.
