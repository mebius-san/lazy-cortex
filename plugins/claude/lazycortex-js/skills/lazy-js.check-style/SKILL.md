---
name: lazy-js.check-style
description: "Use when the user asks to review, check, or clean up JavaScript code they just changed — 'check my style', 'review these files against our guidelines', 'is this ready to commit'. Run it after a batch of edits and before committing: it pairs guideline inspection with the full `chk-js` + `tst-js` gate."
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, AskUserQuestion, Agent
dirty-tree-waiver: "fixes style issues in files of the change set under review — the session that ran the review commits the fixes together with the code they belong to"
user-invocable: true
---
# JavaScript check-style — six-step review

Deep style + documentation-block review for modified JavaScript files in the current change set. Invoke after a meaningful edit batch and before committing — the run pairs manual inspection (categories the automated checkers cannot see) with the full `chk-js` + `tst-js` gate, and ends with a re-verify pass. Reads canonical guidelines from `${CLAUDE_PLUGIN_ROOT}/references/` and the project overlay from `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/` on every run — neither is cached across invocations.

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

- `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.coding-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.documenting-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.comment-guidelines.md`

Then read the project overlay if it exists (overlay overrides canon on conflict):

- `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/coding_guidelines.md`
- `${CLAUDE_PROJECT_DIR}/docs/guidelines/js/documenting_guidelines.md`

Then read the project's `${CLAUDE_PROJECT_DIR}/CLAUDE.md` `## Style` section if present — this is the third overlay layer for project-wide notes that don't belong to a single topic.

Why all three layers every run: dispatched skills do not inherit the main session's loaded rules, and the canon is too long to inline into this body. Re-reading is mandatory; do not skip even when "the rules feel familiar".

Outcome: `guidelines-loaded`.

## Step 2 — Identify modified files

- The user passed explicit file paths: use those and run no listing.
- Otherwise run the plugin's own listing — the default scope of `chk-js review` — which prints the `.js`, `.mjs` and `.cjs` files changed against `HEAD`, staged or not, and the untracked ones git does not ignore, leaving out the files install deploys, one path per line, relative to the repository root:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-js" changed-files)
```

- The listing exits non-zero: relay its one-line message, emit outcome `listing-failed`, mark Steps 3 through 6 skipped with that same outcome, and go to the Report.
- The set is empty: emit outcome `no-files-changed`, mark Steps 3 through 6 skipped with that same outcome, and go to the Report — there is nothing to review.

Outcome: `<N>-files-identified`, `no-files-changed` or `listing-failed`.

## Step 3 — Manual review

For each modified file, walk every category below. The categories cover rules the automated checkers (Step 4) cannot fully verify; the canon for each lives in `lazy-js.coding-guidelines.md`, `lazy-js.documenting-guidelines.md`, and `lazy-js.comment-guidelines.md`.

- **Documentation-block quality** — every class, method, function, getter and setter carries a `/** … */` block in the shape the documenting canon prescribes; the summary and scope describe external behaviour only (no implementation details, no algorithm narration, no private-internal references); `TODO:` / `TMP:` / `DBG:` / `ref:` / `opt:` / `guard:` / `limit:` / `Decision:` / `Domain(...)` markers preserved verbatim.
- **Contract consistency** — the block's `@param` / `@returns` / `@throws` tags match the signature and the body; the declared types reflect what the code accepts and returns; no drift between what the block promises and what the signature accepts.
- **Guard clauses** — every guard `if` (protecting the code below from an invalid, missing or degenerate input or state) has a `// guard:` comment on the preceding line, and no `// guard:` sits on an `if` that carries the regular work.
- **Purpose comments** — every block that follows a blank line inside a body opens with a comment that states a purpose rather than restating the code.
- **Method organization** — class-level constants and field declarations first, then the constructor, private and protected helpers, accessors, public methods, and interface implementations last, per the canon ordering.
- **Naming** — camelCase for functions, methods, variables and fields; PascalCase for classes, type definitions and enums; UPPER_SNAKE_CASE for constants and enum members; `#name` for private members and `_name` only for protected ones; the canon's verb prefixes, the `Async` suffix, and sibling members that differ by one word.
- **Structural rules** — 2-space indentation; line length within the limit `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-js" config-get jscf --key max_line_length)` prints; padded brackets and braces; no type cast without a waiver; no `any`, bare `object` or bare `Function` in a type (waiver required to exempt); defaulted parameters passed through the options object; named exports only; no module-level mutable state and no import-time side effects.
- **Marker clauses** — every `// opt:` names the assumption outside the marked lines that keeps the optimization correct (a cache, memo, or precomputed table without one is an issue); every `// limit:` names the ceiling and the upgrade path past it, and sits on code that is finished as written (unfinished work is `TODO:`); every `// Decision:` records a real fork per the canon's three tests; every `Contract:`, `Domain(…):`, and `opt:` block in changed code has a test derived from it, and every `opt:` in a file whose contracts, domain blocks, or function bodies changed still holds against the change. `jscf` proves the clause is non-empty; judging what it says is this pass. A `Domain(unfiled):` block is a parked marker rather than a violation — route it to `/lazy-wiki.knowledge-sweep`, which grows the domain-groups dictionary and refiles what accumulated.
- **Comment preservation** — the special markers (`TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(...)`) are untouched anywhere they appeared before the edit. Removing or rewording any of them is an issue regardless of whether the surrounding code looks cleaner without them.

Track every violation found, by file and line. The manual pass is mandatory — do not assume Step 4 will catch these; the checkers are tuned for syntactic / type-level issues, not semantic ones.

Outcome: `<N>-issues-found-manually` or `manual-clean`.

## Step 4 — Automated checks

Run the canonical aggregator. Path: `<repo>/cli/chk-js` (wrapper installed by `/lazy-js.install`), run as `bash ./cli/chk-js`. When `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get js --key check_cmd --scope merged)` prints a command and not `null`, that command replaces `chk-js` here and in Step 6 (`<core-cli>` is the core plugin's `bin/lazycortex-core` file, `<printed root>/bin/lazycortex-core` for the root that `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_locator.py" root lazycortex-core)` prints).

- **Per file**: `chk-js all <file> -q` for each modified file.
- **Per dir**: if more than three modified files share a directory, run `chk-js all <dir>/ -q` instead of going file by file — one call walks the directory, and the `tsc` phase checks the whole project on every call whatever path is given, so file-by-file runs only repeat it.
- **Whole project**: after the per-file/per-dir sweep is clean, run `chk-js all -q` to catch cross-file regressions (broken imports, removed exports, dangling type references).

`-q` is accepted and changes nothing: `chk-js` prints the same output with and without it.

Aggregate every violation reported by `jscf` / `cmp` / `tsc` / `eslint`. `jscf` prints each finding as a `<path>:<line>: note: [<check>] <message>` line and still exits 0, so read the output, not only the exit code. Group the violations by file for the fix pass.

Outcome: `<N>-violations-from-chk` or `chk-clean`.

## Step 5 — Fix remaining issues

For each issue identified in Step 3 or Step 4, apply a minimal targeted fix via `Edit`. One fix per violation; do not bundle unrelated changes (e.g. do not reorganise the file's imports while fixing a documentation-block line-length issue — the next checker pass will surface the import change as noise).

**Test-edit guard**: a proposed fix that would modify a file under `tests/**` follows § 2 of the `lazy-js.failing-tests` rule. A strengthening, or a change that leaves behaviour identical, is applied. A weakening is applied only on a ground that rule names, and the Report names the ground beside the fix. A weakening with no ground, or any change to what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts, STOPS and asks the user via `AskUserQuestion` before editing, naming the specific test file — silently doctoring a test to keep things green hides the regression the test was meant to catch. One question per test file:

```
Context (print before asking):
- Where: /lazy-js.check-style · Step 5 — Fix remaining issues; target <test file path>
- Found: <issue from Step 3 or 4, with file:line>; the proposed fix would change <the assertion / fixture / expected value it touches>
- Why asking: the fix weakens <test file path> with no ground, or touches a marked test; a test edit can turn a real regression green, and bending the code to an outdated test hides a change made on purpose; the `lazy-js.failing-tests` rule reserves that call for the user
- Answers: `edit-test` — the fix is applied to <test file path> now, this run only, never persisted; `keep-test` — the test stays untouched, the code is fixed only where it broke a contract still in force, the issue stays in the Step 6 remaining list otherwise
AskUserQuestion: header "Test edit", question "The fix for <issue> would modify <test file path>. Edit the test, or keep it and fix the code instead?", options `edit-test` / `keep-test` with those descriptions.
```

If no issues were found in Steps 3 and 4, skip the fix loop and emit `no-fixes-needed`.

Outcome: `<N>-issues-fixed` or `no-fixes-needed`.

## Step 6 — Re-verify

Confirm the fixes landed cleanly:

- **Per file / per dir**: re-run `chk-js all <file> -q` for each fixed file, or `chk-js all <dir>/ -q` for a multi-file refactor.
- **Whole project**: re-run `chk-js all -q`.
- **Tests**: run `tst-js <module> -q` for each module the edits touched. Pass the bare module name — the directory under `tests/` that holds the module's `*.test.js` files — not a path and not a file name. When the `settings-get` call of Step 4 with `--key test_cmd` prints a command and not `null`, that command replaces `tst-js`.

If any check still reports violations, do not loop back to Step 5 silently and ask nothing: end the step with `<N>-issues-remain` and list every remaining issue in the Report, with its file and line and the checker that reported it. The user decides what happens next after reading the report.

Outcome: `verified-clean` or `<N>-issues-remain`.

## Report

One line per task in the canonical list above, each with its outcome word. A missing line is a bug.

## Failure modes

- **Step 3 manual review finds issues but Step 4 `chk-js` reports clean** — the checkers do not enforce every canon rule (documentation-block quality, contract consistency, comment preservation are out of their scope). The manual pass is mandatory; do not interpret a clean `chk-js` as evidence the file is review-complete.
- **Step 2 ends with `listing-failed` and a `changed-files:` message** — `git` is not on `PATH`, the directory is not a git repository, or a git listing failed → fix what the message names, or pass the files to review explicitly.
- **Step 4 cannot run: `cli/chk-js` is missing** — the repo never ran the install, or the wrappers were removed → run `/lazy-js.install`, then re-run this skill.
- **Step 5 fix would weaken a test with no ground, or change a test marked `DO NOT RELAX` / `INSTANT FAIL`** — STOP and ask the user via `AskUserQuestion` naming the specific test file. Never silently retune a test to keep the suite green, and never bend correct code to satisfy a test that encodes an outdated contract; without a ground, which side is wrong is the user's call.
- **Step 6 re-verify still reports violations after Step 5 fixes landed** — the run ends with `<N>-issues-remain` and the remaining issue list in the Report, rather than looping silently. A persistent violation after a targeted fix usually means the issue spans more than one file or the canon rule was misread; surfacing it is correct behaviour.
