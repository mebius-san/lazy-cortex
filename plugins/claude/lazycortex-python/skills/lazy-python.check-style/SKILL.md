---
name: lazy-python.check-style
description: "Use when the user asks to review, check, or clean up Python code they just changed — 'check my style', 'review these files against our guidelines', 'is this ready to commit'. Run it after a batch of edits and before committing: it pairs guideline inspection with the full `chk-py` + `tst-py` gate."
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Agent
user-invocable: true
---
# Python check-style — seven-step review

Deep style + docstring review for modified Python files in the current change set. Invoke after a meaningful edit batch and before committing — the run pairs manual inspection (categories the automated checkers cannot see) with the full `chk-py` + `tst-py` gate, and ends with a re-verify pass. Reads canonical guidelines from `${CLAUDE_PLUGIN_ROOT}/references/` and the project overlay from `${CLAUDE_PROJECT_DIR}/docs/guidelines/python/` on every run — neither is cached across invocations.

## Execution discipline (MANDATORY — read before any action)

This skill has 6 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Read guidelines`
   - `Step 2 — Identify modified files`
   - `Step 3 — Manual review`
   - `Step 4 — Automated checks`
   - `Step 5 — Fix remaining issues`
   - `Step 6 — Re-verify`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a one-word outcome for it". A no-op step counts only if it emits an explicit outcome (`manual-clean`, `chk-clean`, `no-fixes-needed`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Read guidelines

Read the canonical guidelines from the plugin (always — never skip on the assumption they are loaded):

- `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.coding-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.documenting-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.comment-guidelines.md`

Then read the project overlay if it exists (overlay overrides canon on conflict):

- `${CLAUDE_PROJECT_DIR}/docs/guidelines/python/coding_guidelines.md`
- `${CLAUDE_PROJECT_DIR}/docs/guidelines/python/documenting_guidelines.md`

Then read the project's `${CLAUDE_PROJECT_DIR}/CLAUDE.md` `## Style` section if present — this is the third overlay layer for project-wide notes that don't belong to a single topic.

Why all three layers every run: dispatched skills do not inherit the main session's loaded rules, and the canon is too long to inline into this body. Re-reading is mandatory; do not skip even when "the rules feel familiar".

Outcome: `guidelines-loaded`.

## Step 2 — Identify modified files

- The user passed explicit file paths: use those and skip the listing.
- Otherwise run the plugin's own listing, which prints the changed, staged and untracked Python files git does not ignore, one path per line, relative to the repository root:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-python" changed-files)
```

- The listing is empty: emit `no-files-changed` and go to the Report — there is nothing to review.
- The listing exits non-zero: relay its one-line message and go to the Report with `listing-failed`.

Outcome: `<N>-files-identified`, `no-files-changed` or `listing-failed`.

## Step 3 — Manual review

For each modified file, walk every category below. The categories cover rules the automated checkers (Step 4) cannot fully verify; the canon for each lives in `lazy-python.coding-guidelines.md`, `lazy-python.documenting-guidelines.md`, and `lazy-python.comment-guidelines.md`.

- **Docstring quality** — opening `"""` and closing `"""` each on their own line; `Summary` / `Scope` describe external behaviour only (no implementation details, no algorithm narration, no private-internal references); `TODO:` / `TMP:` / `DBG:` / `ref:` / `opt:` / `guard:` / `limit:` / `Decision:` / `Domain(...)` markers preserved verbatim.
- **Contract consistency** — public method / property signatures match the docstring's `Args:` / `Returns:` / `Raises:` sections; type hints accurately reflect declared behaviour; no drift between what the docstring promises and what the signature accepts.
- **Guard clauses** — every guard `if` (early-return for invalid state) has a `# guard:` comment on the preceding line.
- **Method organization** — public-before-private inside each class; classmethods before instance methods; properties grouped per the canon ordering.
- **Naming** — `snake_case` for functions, methods, and variables; `_private` prefix for non-public attributes; full words (no abbreviations like `cfg`, `tmp_v`, single-letter loop vars outside short comprehensions).
- **Structural rules** — 2-space indentation; line length within the limit `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-python" config-get pcf --key max_line_length)` prints, comment lines included; no `typing.cast()`; no bare `Any` in annotations (waiver required to exempt); `__init__` parameters with defaults are keyword-only (after `*`).
- **Marker clauses** — every `# opt:` names the assumption outside the marked lines that keeps the optimization correct (a cache, memo, or precomputed table without one is an issue; `pcf` catches only the `functools` decorators); every `# limit:` names the ceiling and the upgrade path past it, and sits on code that is finished as written (unfinished work is `TODO:`); every `# Decision:` records a real fork per the canon's three tests; every `Contract:`, `Domain(…):`, and `opt:` block in changed code has a test derived from it, and every `opt:` in a file whose contracts, domain blocks, or function bodies changed still holds against the change. `pcf` proves the clause is non-empty; judging what it says is this pass. A `Domain(unfiled):` block is a parked marker rather than a violation — route it to `/lazy-wiki.knowledge-sweep`, which grows the domain-groups dictionary, reports every group it settles for the operator to overrule, and refiles what accumulated.
- **Comment preservation** — the special markers (`TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(...)`) are untouched anywhere they appeared before the edit. Removing or rewording any of them is an issue regardless of whether the surrounding code looks cleaner without them.

Track every violation found, by file and line. The manual pass is mandatory — do not assume Step 4 will catch these; the checkers are tuned for syntactic / type-level issues, not semantic ones.

Outcome: `<N>-issues-found-manually` or `manual-clean`.

## Step 4 — Automated checks

Run the canonical aggregator. Path: `<repo>/cli/chk-py` (wrapper installed by `/lazy-python.install`).

- **Per file**: `chk-py all <file>.py -q` for each modified file.
- **Per dir**: if more than three modified files share a directory, run `chk-py all <dir>/ -q` instead of looping per file — the aggregator deduplicates cross-file checks and is faster on a module-wide refactor.
- **Whole project**: after the per-file/per-dir sweep is clean, run `chk-py all -q` to catch cross-file regressions (broken imports, removed public APIs, dangling type references).

Always pass `-q` — without it, desktop notifications fire and per-file output overflows the context window.

Aggregate every violation reported by `pcf` / `toi` / `cmp` / `mypy` / `ruff` / `pylint`. Never run `chk-py pch` here: JetBrains IDE inspections run only by hand, at the operator's request. Group them by file for the fix pass.

Outcome: `<N>-violations-from-chk` or `chk-clean`.

## Step 5 — Fix remaining issues

For each issue identified in Step 3 or Step 4, apply a minimal targeted fix via `Edit`. One fix per violation; do not bundle unrelated changes (e.g. do not reorganise the file's imports while fixing a docstring line-length issue — the next checker pass will surface the import change as noise).

**Test-edit guard**: a proposed fix that would modify a file under `tests/**` follows § 2 of the `lazy-python.failing-tests` rule. A strengthening, or a change that leaves behaviour identical, is applied. A weakening is applied only on a ground that rule names, and the Report names the ground beside the fix. A weakening with no ground, or any change to what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts, STOPS and asks the user via `AskUserQuestion` before editing, naming the specific test file — silently doctoring a test to keep things green hides the regression the test was meant to catch. One question per test file:

```
Context (print before asking):
- Where: /lazy-python.check-style · Step 5 — Fix remaining issues; target <test file path>
- Found: <issue from Step 3 or 4, with file:line>; the proposed fix would change <the assertion / fixture / expected value it touches>
- Why asking: the fix weakens <test file path> with no ground, or touches a marked test; a test edit can turn a real regression green, and bending the code to an outdated test hides a change made on purpose; the `lazy-python.failing-tests` rule reserves that call for the user
- Answers: `edit-test` — the fix is applied to <test file path> now, this run only, never persisted; `keep-test` — the test stays untouched, the code is fixed only where it broke a contract still in force, the issue stays in the Step 6 remaining list otherwise
AskUserQuestion: header "Test edit", question "The fix for <issue> would modify <test file path>. Edit the test, or keep it and fix the code instead?", options `edit-test` / `keep-test` with those descriptions.
```

If no issues were found in Steps 3 and 4, skip the fix loop and emit `no-fixes-needed`.

Outcome: `<N>-issues-fixed` or `no-fixes-needed`.

## Step 6 — Re-verify

Confirm the fixes landed cleanly:

- **Per file / per dir**: re-run `chk-py all <file>.py -q` for each fixed file, or `chk-py all <dir>/ -q` for a multi-file refactor.
- **Whole project**: re-run `chk-py all -q`.
- **Tests**: run `tst-py <module> -q` for each module the edits touched. Pass the bare module name (e.g. `core`, `billing`), not a path and not `.py`.

If any check still reports violations, do not loop back to Step 5 silently — escalate to the user with the remaining issue list and ask how to proceed.

Outcome: `verified-clean` or `<N>-issues-remain`.

## Report

One line per task in the canonical list above, each with its outcome word. A missing line is a bug.

## Failure modes

- **Step 2 reports `listing-failed`** — the directory is not a git repository, or `git` is not on `PATH` → pass the files explicitly.
- **Step 3 manual review finds issues but Step 4 `chk-py` reports clean** — the checkers do not enforce every canon rule (semantic docstring quality, contract consistency, comment preservation are out of their scope). The manual pass is mandatory; do not interpret a clean `chk-py` as evidence the file is review-complete.
- **Step 5 fix would weaken a test with no ground, or change a test marked `DO NOT RELAX` / `INSTANT FAIL`** — STOP and ask the user via `AskUserQuestion` naming the specific test file. Never silently retune a test to keep the suite green, and never bend correct code to satisfy a test that encodes an outdated contract; without a ground, which side is wrong is the user's call.
- **Step 6 re-verify still reports violations after Step 5 fixes landed** — escalate to the user with the remaining issue list rather than looping silently. A persistent violation after a targeted fix usually means the issue spans more than one file or the canon rule was misread; surfacing it is correct behaviour.
