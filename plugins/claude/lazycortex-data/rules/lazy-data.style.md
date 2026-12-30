---
description: Data-file style critical reminders + Verification Order for YAML, JSON, JSONC, JSON5, JSON Lines and TOML. Triggers on data files.
paths:
  - "**/*.yaml"
  - "**/*.yml"
  - "**/*.json"
  - "**/*.webmanifest"
  - "**/*.jsonc"
  - "**/*.json5"
  - "**/*.jsonl"
  - "**/*.toml"
---
# Data style (LLM-read)

Critical reminders for any YAML, JSON, JSONC, JSON5, JSON Lines or TOML file. Read the canon before a non-trivial change: `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.yaml-guidelines.md`, `lazy-data.json-guidelines.md` and `lazy-data.toml-guidelines.md` beside it. Project deltas live in `${CLAUDE_PROJECT_DIR}/docs/guidelines/data/yaml_guidelines.md`, `json_guidelines.md` and `toml_guidelines.md` (overlays — read after the canon, override on conflict). Comments — syntax per format, purpose comments, markers, waivers, `Contract:` and `Domain(…):` blocks — have their own reminders in the sibling rule `lazy-data.comments.md`.

## Top-violated rules

- **2-space indentation, no tab, lines within `max_line_length`** — the limit `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key max_line_length` prints. In YAML a sequence is indented under its key.
- **A `.json` file is strict JSON**: no comment, no trailing comma, no `NaN` / `Infinity`. A file that needs comments is `.jsonc` or `.json5`.
- **A JSON Lines file holds one value per line** and no blank line.
- **JSON objects over several lines: one member per line**, no space before the colon, exactly one after it — in one-line objects too.
- **A short array of primitives stays on one line** when it fits the limit.
- **No trailing comma** in JSONC and JSON5. No repeated key in one object.
- **TOML: one space each side of `=`**, a blank line above every table header but the first.
- **YAML truth values are `true` and `false` only**; no octal numbers; no space inside flow braces and brackets.
- **One blank line between blocks**, never two, never at the file start, never before a closing bracket; no trailing whitespace; exactly one newline at the end.
- **A file that does not parse gets only the `parse` finding** — fix it first, then the rest shows.
- **No key that carries nothing, no value written twice, no alias of a renamed key**; a key names what its value is.
- **A waiver comment is the only exemption**, never `yamllint disable`; its placement and reach are in `lazy-data.comments.md`.
- **The whole project is left clean**: a finding in any file, opened by the change or not, older than the change or not, keeps the work open until it is fixed or waived with a real reason where its check allows a waiver. Outside a data file that code writes, a finding stays only on the operator's direct order, never on the decision of whoever does the work. A finding in a data file that code writes may stay unfixed: a hand fix is useless there, because the code rewrites the file. The work names that file and the code that writes it.

## Verification Order

The moment of the work decides the scope of each run. Step 1, the local check, runs after every task and every fix. Step 2, the whole-project check, runs when the implementation is complete, after each cycle of review and fixes, and before any commit. Step 3 is the guideline review and runs on its own cadence — see § Guideline-review cadence. Step 4 is the final gate: it runs once, at the very end.

| Moment | Check |
|---|---|
| After every task or fix | local (step 1) |
| Implementation complete; after a cycle of review and fixes | whole project (step 2) |
| Before any commit | whole project (step 2) |
| Final gate (step 4) | whole project |

**Project-runner precedence.** The project may declare its own runner: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get data --key check_cmd --scope merged` prints it, `null` when none is declared. A declared runner replaces `chk-data` at every step below. A project rule or a `docs/guidelines/data/*.md` overlay declaring its own runner has the same effect; only the command differs, never the order. `<core-cli>` and `<data-cli>` are the `bin/lazycortex-core` and `bin/lazycortex-data` files under the roots `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_data_locator.py root <plugin>` prints for `lazycortex-core` and `lazycortex-data`.

1. **`chk-data all <file> -q`** — the local check: both phases on the files edited, after every task and every fix. For a change of more than three files in the same directory run `chk-data all <dir>/ -q` instead. This is the inner loop — fix every finding before moving on, including the ones that were already there before the edit: a changed file leaves the loop clean as a whole, not clean only on its new lines.
2. **`chk-data all -q`** — the whole-project check, run from the project root: when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task or fix. No further work until clean.
3. **`chk-data review`** — guideline review of the change by the `lazy-data.code-reviewer` agent. Covers what `dcf` and `yml` cannot prove: whether a purpose comment states a purpose, whether a key carries anything and says what its value is, overlay conformance — the rules the canon marks "judged in review". The command prints a manifest and a dispatch directive and **exits 2 while the review is pending**. **You** dispatch the agent it names, then render its findings with `chk-data review --render <findings.json>`. A `FAIL` finding blocks the commit exactly as a checker finding does. Skipping this step because "the checkers are green" is a violation: the checkers do not cover these rules, and it is **not** part of `chk-data all`.
4. **Final gate** — once, when the whole work is finished: `chk-data all -q` with no path, from the project root. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. Never after a single task, a single fix, or one review round, and never as a pre-commit step. Read the full output; a filtered view (`head`, `grep`, `tail`) hides findings. Green means exit 0 and a `Success` summary line from every phase, or findings left only in data files that code writes, each named with the code that writes it — `dcf` reports its findings in the summary line, never in the exit status; anything red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.

Invoke the runner as `bash ./cli/chk-data`. Full semantics, every check and the config keys: `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.checking-guidelines.md`.

## Guideline-review cadence

One review dispatch carries the entire guideline canon regardless of how many files it judges — cost is fixed per run, not per file, and per-file runs prove less because each sees only its own file. Batch the scope; do not run the phase per edit.

- **Recommended** — run `chk-data review` at the end of a logical piece of work, and after a subagent cycle that produced substantial data files. "Substantial" is the author's call; a one-line fix does not earn its own dispatch, a new configuration file does.
- **MANDATORY** — run it at the end of a full cycle of planned work: the last step of a plan, before reporting the plan complete. A plan whose final step did not run the review is not finished, and saying so in a summary is not a substitute for running it.
- **Scope the diff to the work, not to the last commit.** The default scope is the working tree against `HEAD`, so a unit of work with intermediate commits would only get its tail reviewed. Pass `chk-data review --base <ref>` naming the commit the work started from (for a branch, its merge-base with the integration branch) so the whole unit is reviewed at once.

## Hard prohibitions

- **Never run `yamllint` directly** — `chk-data` applies the canon's rule set and the waiver mechanism; a direct run reports a different set and reads the project's own yamllint configuration.
- **Never disable or relax a check without explicit user approval given in this conversation for that exact change** — `exclude`, `include`, `allowed_languages`, `max_line_length`, `spec_link_paths` in `[data.dcf]` of `project.toml`, a yamllint config file, a tool directive. Fix the data; when the check is wrong, propose a narrow waiver and ask.
- **Name only the project's runner when telling the user how to run checks** — `chk-data` or the runner `data.check_cmd` declares. No alternative suggestions (`or run yamllint directly`), no `optional` variants, no environment-setup lines beside it.
- **Always pass `-q` to `chk-data`.**
- **Never leave a pending review undecided.** `chk-data review` exiting `2` means a scope has been manifested and nobody has reviewed it. Close it one of two ways: dispatch `lazy-data.code-reviewer` with the manifest and render its findings, or — when you cannot dispatch it in the current context, for any reason including a standing prohibition on invoking agents — ask the operator via `AskUserQuestion` what to do with this scope. Moving on and mentioning the pending review in a summary is the violation, not the fix.
- **The review runs as many rounds as the rule of the session or the job calls for.**
