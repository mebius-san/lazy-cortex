---
name: lazy-html.audit
description: "Run when the operator asks whether markup checking is wired up correctly, or when it silently isn't working — `chk-html` missing or failing to launch, a `lazy-html.*` rule absent from `.claude/rules/`, djLint not found, the edit hook or the reviewer expert not firing. Read-only; every finding names its own repair route, most of them a re-run of `/lazy-html.install`."
allowed-tools: Bash, Read, Glob, Grep, Agent
user-invocable: true
---
# Audit lazycortex-html

Read-only health check of the ten invariants the markup surface promises. Each check is one call of `bin/html_audit_checks.py`, which prints a `{severity, message}` payload; the skill gathers the payloads into one report. Nothing is changed, and every finding carries its own repair route.

The run follows the shared audit shape of the core plugin's `references/lazy-core.audit-contract.md` — the severity vocabulary (`PASS`, `INFO`, `WARN`, `FAIL`), the finding shape and the read-only boundary come from there.

A check that reports `FAIL` is a finding, and its exit code stays 0. A file a check cannot read is such a `FAIL`, naming the file and its route. A non-zero exit of `html_audit_checks.py` is a wrong command line or the check itself crashing: inspect its stderr and re-run that check before judging the surface.

## Execution discipline (MANDATORY — read before any action)

This skill has 10 ordered steps, one per check. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Check 1 — Rule mirror integrity`
   - `Check 2 — References resolve`
   - `Check 3 — Artifacts present`
   - `Check 4 — Wrappers deployed`
   - `Check 5 — Overlay stub headers`
   - `Check 6 — Scaffold registry entries`
   - `Check 7 — djLint installed`
   - `Check 8 — Checker settings valid`
   - `Check 9 — Edit hook manifest`
   - `Check 10 — Reviewer expert registered`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND captured a severity for it".
3. **Do not reach the Report block until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report block is a structural verifier.** Its output MUST contain one line per check above with its severity. A missing line is a bug; do not render the report with gaps.

## Check 1: Rule mirror integrity

Every rule under `${CLAUDE_PLUGIN_ROOT}/rules/` (`lazy-html.style.md`, `lazy-html.comments.md`) is present and byte-identical in `<consumer>/.claude/rules/`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" rules ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (a rule is missing from the mirror → re-run `/lazy-html.install`) / `FAIL` (a mirrored rule differs from the shipped one → re-run `/lazy-html.install`, which overwrites the mirror).

## Check 2: References resolve

Every `lazy-html.*.md` file the mirrored rules name, with or without a directory in front of the name, is a reference or a rule the plugin ships.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" references ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (no mirrored rule to scan → re-run `/lazy-html.install`) / `FAIL` (a rule names a file the plugin does not ship → re-run `/lazy-html.install` when the mirror is stale; otherwise report a plugin defect; a mirrored rule cannot be read as UTF-8 text → re-run `/lazy-html.install`, which overwrites the mirror).

## Check 3: Artifacts present

The plugin tree at `${CLAUDE_PLUGIN_ROOT}` carries every artifact the surface needs: manifest and overview, the rules, the references, the agents, the hook, the checker, review and provider files under `bin/`, the wrapper templates and the file templates.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" artifacts ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `FAIL` (the plugin tree is incomplete on this machine → `/plugin update lazycortex-html@lazycortex`).

## Check 4: Wrappers deployed

`<consumer>/cli/chk-html` exists, opens with a shebang and equals the shipped wrapper; `<consumer>/cli/lazy_html_locator.py` equals the shipped `bin/html_locator.py`; and the launcher `~/.local/bin/chk-html` equals the shipped launcher, byte for byte.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" wrappers ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (the wrapper, the locator or the launcher is missing or stale → re-run `/lazy-html.install`).

## Check 5: Overlay stub headers

Each overlay under `<consumer>/docs/guidelines/html/` (`markup_guidelines.md`, `css_guidelines.md`) opens with its `# Project additions to <topic>` header, so a reader recognises it as an overlay and not as the canon.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" overlays ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (an overlay is missing → re-run `/lazy-html.install`, which scaffolds the stub; an overlay carries another header → restore the header by hand, the body stays) / `FAIL` (an overlay cannot be read as UTF-8 text → fix the file by hand; it holds the operator's own additions).

## Check 6: Scaffold registry entries

The registry block of `<consumer>/.claude/rules/lazy-core.scaffold.md` carries the `lazycortex-html` key, every template path the plugin's `templates/html/scaffold.entries.json` declares stands under that key, and each template file exists under `<consumer>/.claude/templates/html/`. An entry under another plugin's key does not count.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" scaffold ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (the scaffold rule, the key, a template entry or a template file is missing → re-run `/lazy-html.install`) / `FAIL` (the scaffold rule cannot be read as UTF-8 text → fix the file by hand, it holds the operator's own entries; the plugin's `scaffold.entries.json` cannot be read or does not hold `templates` as an object → `/plugin update lazycortex-html@lazycortex`).

## Check 7: djLint installed

A `djlint` at the pinned version is on `PATH`, so the `djl` phase of `chk-html` runs without fetching it.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" djlint ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `INFO` (no pinned `djlint` on `PATH`; the phase runs it through `uvx`, which fetches it on demand → re-run `/lazy-html.install`, which installs it, and put the directory `uv tool dir --bin` prints on `PATH`) / `WARN` (neither a pinned `djlint` nor `uvx` is reachable, so the `djl` phase stops while `hcf` still runs → install `uv`, then re-run `/lazy-html.install`).

## Check 8: Checker settings valid

The `html` section of `<consumer>/.claude/lazy.settings.json` reads the way `chk-html` reads it: `exclude` and `allowed_languages` are lists of strings, every language is a known one, `max_line_length` is a positive integer. A missing file, section or key is valid and means the default.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" settings ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `FAIL` (the message names the key at fault; `chk-html` exits 2 on every run until it is repaired → correct that key in `.claude/lazy.settings.json` by hand).

## Check 9: Edit hook manifest

`${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` parses as JSON and declares a `PostToolUse` entry whose command runs `lazy-html.check-style.sh`. Claude Code registers the hook from that manifest when the plugin is enabled, so there is nothing in the consumer to verify.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" hook ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (the manifest is missing or names no such entry → `/plugin update lazycortex-html@lazycortex`) / `FAIL` (the manifest is not valid JSON, so none of the plugin's hooks load → `/plugin update lazycortex-html@lazycortex`).

## Check 10: Reviewer expert registered

`<consumer>/.claude/lazy.settings.json` registers the expert `html.code-reviewer`, and its `agent` field names an agent this plugin ships.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/html_audit_checks.py" expert ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (the entry is not registered, or the settings file cannot be read → re-run `/lazy-html.install`; a settings file that does not parse is repaired by hand first) / `FAIL` (the entry points at an agent the plugin does not ship, so a dispatch resolves to nothing → re-run `/lazy-html.install`, which corrects the pointer).

## Report

One line per check in the canonical list, with its severity, its message and the repair route that check's outcome names, in the contract's `[<SEVERITY>] <path-or-artifact> — <what is wrong>; <repair route>` shape, laid out as the table below. A missing line is a bug. The closing line is the contract's summary; its verdict is the highest severity present, with `INFO` counted as `PASS`.

```
Check 1 — Rule mirror integrity         [<sev>] <message> | <route>
Check 2 — References resolve            [<sev>] <message> | <route>
Check 3 — Artifacts present             [<sev>] <message> | <route>
Check 4 — Wrappers deployed             [<sev>] <message> | <route>
Check 5 — Overlay stub headers          [<sev>] <message> | <route>
Check 6 — Scaffold registry entries     [<sev>] <message> | <route>
Check 7 — djLint installed              [<sev>] <message> | <route>
Check 8 — Checker settings valid        [<sev>] <message> | <route>
Check 9 — Edit hook manifest            [<sev>] <message> | <route>
Check 10 — Reviewer expert registered   [<sev>] <message> | <route>

audit: <PASS|WARN|FAIL> (<n> findings)   pass=<n> info=<n> warn=<n> fail=<n>
```
