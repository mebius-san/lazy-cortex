---
name: lazy-data.check-style
description: "Use when the user asks to review, check, or clean up YAML, JSON, JSONC, JSON5, JSONL or TOML files they just changed — 'check my config', 'review these data files against our guidelines', 'is this file ready to commit'. Run it after a batch of data edits and before committing: it pairs a read of the files against the canon with the `chk-data` gate and the guideline review."
allowed-tools: Bash, Read, Edit, Glob, Grep, AskUserQuestion, Agent
user-invocable: true
---
# Data check-style — seven-step review

Style review for the YAML, JSON, JSONC, JSON5, JSONL and TOML files of the current change set. The run pairs a manual pass over what no checker can prove with the `chk-data` gate and the guideline review by the `lazy-data.code-reviewer` agent, and ends with a re-verify. It reads the canon from `${CLAUDE_PLUGIN_ROOT}/references/` and the project overlay from `${CLAUDE_PROJECT_DIR}/docs/guidelines/data/` on every run.

## Execution discipline (MANDATORY — read before any action)

This skill has 7 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Read guidelines`
   - `Step 2 — Identify modified files`
   - `Step 3 — Manual review`
   - `Step 4 — Automated checks`
   - `Step 5 — Guideline review`
   - `Step 6 — Fix remaining issues`
   - `Step 7 — Re-verify`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a one-word outcome for it". A no-op step counts only if it emits an explicit outcome (`manual-clean`, `chk-clean`, `no-fixes-needed`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Read guidelines

Read the canon from the plugin, every run:

- `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.yaml-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.json-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.toml-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.comment-guidelines.md`
- `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.checking-guidelines.md` — its "What the review judges" list holds the rules Step 3 walks

Then read the project overlays that exist; an overlay overrides the canon on conflict:

- `${CLAUDE_PROJECT_DIR}/docs/guidelines/data/yaml_guidelines.md`
- `${CLAUDE_PROJECT_DIR}/docs/guidelines/data/json_guidelines.md`
- `${CLAUDE_PROJECT_DIR}/docs/guidelines/data/toml_guidelines.md`

Outcome: `guidelines-loaded`.

## Step 2 — Identify modified files

- The user passed explicit paths: use those and run no enumeration.
- Otherwise run the plugin's own listing — the default scope of `chk-data review` — which prints the files changed against `HEAD` and the untracked ones git does not ignore that carry one of the extensions the plugin declares, leaving out the templates install deploys, one path per line, relative to the repository root:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-data" changed-files)
```

- The listing is empty: emit `no-files-changed` and go to the Report.
- The listing exits non-zero: relay its one-line message and go to the Report with `listing-failed`.

Outcome: `<N>-files-identified`, `no-files-changed` or `listing-failed`.

## Step 3 — Manual review

Read each file and walk the categories the checker cannot judge:

- **One way** — two files that do the same job are written the same way.
- **Nothing empty** — no key, table or entry that carries nothing: empty, unused, or kept "for later".
- **Names** — a key names what its value is, not how one consumer uses it; the keys of one kind in one file share one casing style.
- **No duplication** — one value is not written in two places of one file, or in two files one consumer reads; a repeat the format itself needs stays.
- **No compatibility leftovers** — a renamed key is renamed everywhere, and no alias of the old name stays.
- **Purpose comments** — each one says what its block is for in the file, and does not restate the keys.
- **Waivers** — each `waiver:` gives a reason that makes the data right as written, not a reason the fix was skipped.
- **Knowledge blocks** — a `Contract:` records a promise other code builds on; a `Domain(…):` block describes the product and names no key, table or file.
- **Marker preservation** — every marker comment present before the edit is still there, unchanged. JSON and JSONL files carry no comments and so no markers.

Record each violation with its file and line.

Outcome: `<N>-issues-found-manually` or `manual-clean`.

## Step 4 — Automated checks

Run the canonical aggregator. Path: `<repo>/cli/chk-data` (wrapper installed by `/lazy-data.install`).

- **Per file**: `chk-data all <file> -q` for each modified file.
- **Per dir**: if more than three modified files share a directory, run `chk-data all <dir>/ -q` instead of looping per file.
- **Whole project**: after the per-file/per-dir sweep is clean, run `chk-data all -q` from the project root.

Always pass `-q` in every automated run.

Aggregate every finding reported by `dcf` / `yml`. Group them by file for the fix pass. A `chk all: FAILED at <phase> — not run: <phases>` line on standard error means the phases it names did not run: their findings are still unknown, so fix what stopped the run and run it again before judging the file clean.

Outcome: `<N>-findings-from-chk` or `chk-clean`.

## Step 5 — Guideline review

The review phase judges the rules that depend on meaning. It is not part of `chk-data all`.

1. Run `chk-data review <file> ...` with the files of Step 2. Exit 0 with nothing to dispatch means the scope is empty or was already reviewed unchanged: emit `review-clean` or the outcome the printed findings give.
2. Exit 2 means a review is pending: the command printed the path of the manifest it wrote, the path the findings are expected at, and the agent to dispatch. Dispatch `lazy-data.code-reviewer` through the `Agent` tool with the manifest path as its input. The agent reads the manifest, judges each file and writes the findings JSON; it never edits the files.
3. Render the findings: `chk-data review --render <findings.json>`. Each line carries the path, the line, the severity in lower case (`fail`, `warn`, `info`), the check and the message; the command exits 1 when a `FAIL` is among them.
4. Every finding the rule of the session or the job calls to fix is carried to Step 6 with its file and line; the others are counted per file for the Report.
5. The agent cannot be dispatched in this context: ask the operator what to do with the scope; a pending review is never passed over.

```
Context (print before asking):
- Where: /lazy-data.check-style · Step 5 — Guideline review; target the manifest path the review command printed
- Found: `chk-data review` exited 2 for <N> files and the reviewer agent could not be dispatched here: <reason>
- Why asking: the review is mandatory before the work is reported complete, and only the operator can release a scope from it
- Answers: `dispatch-later` — the manifest stays, the Report says `review-pending` and names the manifest path, the review is still owed; `skip-review` — the scope is reported `review-skipped-per-user-choice`, nothing is recorded, the next run asks again
AskUserQuestion: header "Data review", question "The guideline review of <N> data files (<manifest path>) cannot be dispatched here. What should happen with it?", options `dispatch-later` / `skip-review` with those descriptions.
```

Outcome: `review-clean`, `<N>-review-fails`, `review-pending` or `review-skipped-per-user-choice`.

## Step 6 — Fix remaining issues

Apply one targeted `Edit` per issue from Step 3, per finding from Step 4 and per `FAIL` from Step 5.

- A finding is fixed in the data file. A waiver is written only when the data is right as written, and the reason says why.
- A check is never switched off or narrowed: no key of `[data.dcf]` in `project.toml` is added or changed here.
- A missing `Domain(…):` or `Contract:` block is written by dispatching `lazy-data.domain-writer` or `lazy-data.contract-writer`, never by hand.
- Nothing to fix: emit `no-fixes-needed`.

Outcome: `<N>-issues-fixed` or `no-fixes-needed`.

## Step 7 — Re-verify

Confirm the fixes landed cleanly:

- **Per file / per dir**: re-run `chk-data all <file> -q` for each fixed file, or `chk-data all <dir>/ -q` for a multi-file change.
- **Whole project**: re-run `chk-data all -q`.

When Step 6 fixed findings of the review, run Step 5 again on the same files: the review runs as many rounds as the rule of the session or the job calls for. Findings that remain are listed in the Report with their file and line; the fix loop is not re-entered silently.

Outcome: `verified-clean` or `<N>-issues-remain`.

## Report

One line per task in the canonical list above, each with its outcome word. A missing line is a bug. Below the list, one line per file that still carries review findings: `<file>: <N> WARN, <M> INFO`, followed by the question to the operator whether those are to be fixed too; none is fixed before the operator answers.

## Failure modes

- **`<repo>/cli/chk-data` does not exist** — the wrapper was never deployed in this project → run `/lazy-data.install`.
- **The `yml` phase stops with a line naming the pinned yamllint version** — no `yamllint` at that version on `PATH` and no `uvx` → run `/lazy-data.install`, which installs it when `uv` is present.
- **Step 2 reports `listing-failed`** — the directory is not a git repository, or `git` is not on `PATH` → pass the files explicitly.
- **Step 3 finds issues and Step 4 reports clean** — the checker proves form, not meaning; the manual findings stand and are fixed in Step 6.
- **Step 5 ends `review-pending`** — the reviewer agent could not be dispatched → dispatch `lazy-data.code-reviewer` with the manifest path from a session that can, then render its findings.
