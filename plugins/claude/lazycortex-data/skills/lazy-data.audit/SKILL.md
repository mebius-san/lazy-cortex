---
name: lazy-data.audit
description: "Run when the operator asks whether YAML, JSON and TOML checking is wired up correctly, or when it silently isn't working — `chk-data` missing or failing to launch, a `lazy-data.*` rule absent from `.claude/rules/`, yamllint not found, the edit hook not declared, or the reviewer expert not firing. Read-only; a finding names its repair route, most often a re-run of `/lazy-data.install`."
allowed-tools: Bash, Read, Glob, Grep, Agent
user-invocable: true
---
# Audit lazycortex-data

Read-only health check of the fourteen invariants the data surface promises. A check shared with the other language plugins carries the number it has in all of them, so the numbers have gaps. Each check is one call of `bin/data_audit_checks.py`, which prints a `{severity, message}` payload; the skill gathers the payloads into one report. Nothing is changed. Every finding that asks for an action ends with its repair route; an INFO that reports a state needing no action carries none.

The run follows the shared audit shape of the core plugin's `references/lazy-core.audit-contract.md` — the severity vocabulary (`PASS`, `INFO`, `WARN`, `FAIL`), the finding shape and the read-only boundary come from there.

A check that reports `FAIL` is a finding, and its exit code stays 0. A file a check cannot read is a finding too, naming the file and its route, at the severity its check's outcome gives. A non-zero exit of `data_audit_checks.py` is a wrong command line or the check itself crashing: inspect its stderr and re-run that check before judging the surface.

## Execution discipline (MANDATORY — read before any action)

This skill has 14 ordered steps, one per check. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Check 1 — Rule mirror integrity`
   - `Check 2 — References resolve`
   - `Check 3 — Artifacts present`
   - `Check 4 — Wrappers deployed`
   - `Check 7 — Overlay stub headers`
   - `Check 8 — Scaffold registry entries`
   - `Check 10 — Edit hook manifest`
   - `Check 12 — yamllint installed`
   - `Check 16 — Code-reviewer expert registered`
   - `Check 17 — Agent model tiers`
   - `Check 21 — Seeded checker settings present`
   - `Check 22 — Per-user command wrappers`
   - `Check 23 — Checker settings valid`
   - `Check 24 — Overlay links`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND captured a severity for it".
3. **Do not reach the Report block until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report block is a structural verifier.** Its output MUST contain one line per check above with its severity. A missing line is a bug; do not render the report with gaps.

## Check 1: Rule mirror integrity

Every rule under `${CLAUDE_PLUGIN_ROOT}/rules/` (`lazy-data.style.md`, `lazy-data.comments.md`) is present and byte-identical in `<consumer>/.claude/rules/`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check1 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (a rule is missing from the mirror → re-run `/lazy-data.install`) / `FAIL` (a mirrored rule differs from the shipped one → re-run `/lazy-data.install`, which overwrites the mirror).

## Check 2: References resolve

Every `lazy-data.*.md` file the mirrored rules name, with or without a directory in front of the name, is a reference or a rule the plugin ships.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check2 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (no mirrored rule to scan → re-run `/lazy-data.install`) / `FAIL` (a rule names a file the plugin does not ship → re-run `/lazy-data.install` when the mirror is stale, otherwise update or reinstall the lazycortex-data plugin; a mirrored rule cannot be read as UTF-8 text → re-run `/lazy-data.install`, which overwrites the mirror).

## Check 3: Artifacts present

The plugin tree at `${CLAUDE_PLUGIN_ROOT}` carries every artifact the surface needs: manifest and overview, the rules, the references, the agents, the hook, the checker, review and provider files under `bin/`, the wrapper templates and the file templates.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check3 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `FAIL` (the plugin tree is incomplete on this machine → update or reinstall the lazycortex-data plugin).

## Check 4: Wrappers deployed

Verify `<consumer>/cli/chk-data` exists, opens with a shebang, and contains no unsubstituted `{{CHK_BIN_PATH}}`-style placeholder, and that `<consumer>/cli/cortex/lazy_data_locator.py` — the locator the wrapper finds the plugin through — exists and equals the shipped `${CLAUDE_PLUGIN_ROOT}/bin/data_locator.py` byte for byte. A missing wrapper or locator means install Phase 2 never ran; a differing locator means the plugin updated since the last install or the copy was hand-edited; an unsubstituted placeholder means the install completed with a corrupted template.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check4 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (the wrapper deployed and substituted, the locator present and current) / `WARN` (the wrapper missing from `<consumer>/cli/` or opening with no shebang, or `cli/cortex/lazy_data_locator.py` missing or stale → re-run `/lazy-data.install`) / `FAIL` (a placeholder is still in the wrapper — the install was interrupted → re-run `/lazy-data.install`).

## Check 7: Overlay stub headers

Each overlay under `<consumer>/docs/guidelines/data/` (`yaml_guidelines.md`, `json_guidelines.md`, `toml_guidelines.md`) opens with its `# Project additions to <topic> guidelines` header, the topic the lower-case word its file name starts with (`yaml`, `json`, `toml`), so a reader recognises it as an overlay and not as the canon.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check7 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (fewer than three quarters of the overlays are bad: an overlay is missing → re-run `/lazy-data.install`, which scaffolds the stub; an overlay carries another header → restore the header by hand, the body stays) / `FAIL` (at least three quarters of the overlays — all three — are missing or carry another header, with the same routes; or an overlay cannot be read as UTF-8 text → fix the file by hand; it holds the operator's own additions).

## Check 8: Scaffold registry entries

The scaffold registry file `<consumer>/.claude/scaffold.registry.json`, read through the core plugin's `scaffold list` verb, carries the `lazycortex-data` key, every template path the plugin's `templates/data/scaffold.entries.json` declares stands under that key, and each template file exists under `<consumer>/.claude/templates/data/`. An entry under another plugin's key does not count.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check8 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (the registry file, the key, a template entry or a template file is missing → re-run `/lazy-data.install`; the core plugin cannot answer → install or enable the lazycortex-core plugin, then re-run `/lazy-data.install`) / `FAIL` (the registry file cannot be read as a registry → fix the file by hand, it holds the operator's own entries; the plugin's `scaffold.entries.json` cannot be read or does not hold `templates` as an object → update or reinstall the lazycortex-data plugin).

## Check 10: Edit hook manifest

`${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` parses as JSON and declares a `PostToolUse` entry whose command runs `lazy-data.check-style.sh`. Claude Code registers the hook from that manifest when the plugin is enabled, so there is nothing in the consumer to verify.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check10 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (the manifest is missing or names no such entry → update or reinstall the lazycortex-data plugin) / `FAIL` (the manifest is not valid JSON, so none of the plugin's hooks load → update or reinstall the lazycortex-data plugin).

## Check 12: yamllint installed

A `yamllint` at the pinned version is on `PATH`, so the `yml` phase of `chk-data` runs without fetching it.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check12 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `INFO` (no pinned `yamllint` on `PATH`; the phase runs it through `uvx`, which fetches it on demand → re-run `/lazy-data.install`, which installs it, and put the directory `uv tool dir --bin` prints on `PATH`) / `WARN` (neither a pinned `yamllint` nor `uvx` is reachable, so the `yml` phase stops while `dcf` still runs → install `uv`, then re-run `/lazy-data.install`).

## Check 16: Code-reviewer expert registered

Verify with the `check16` verb below that the merged project settings (the local overlay on top of the tracked layer) register under `experts` the expert `data.code-reviewer` that install Step 8 writes, and that the two install-managed fields of the entry, `agent` and `aspects`, hold what the plugin ships. Every other field of the entry is the operator's and is not judged. Without a whole entry the review phase is not dispatchable from the expert runtime.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check16 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (entry registered, managed fields current) / `WARN` (no entry, an entry that is no object, or a managed field holding another value → run `/lazy-data.install`; a settings file that cannot be read → fix the file by hand).

## Check 17: Agent model tiers

Verify every agent of this plugin the repository can dispatch has a model tier in `agent_models`, which install Step 7 seeds. The check asks the core plugin's `agent-discover` verb, which knows which agents are dispatchable from this repository and which of them no settings layer gives a tier; only the `lazycortex-data:` agents among its `missing` list are this audit's finding.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check17 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (every dispatchable agent of the plugin has a tier) / `INFO` (the repository can dispatch no agent of the plugin — it is not enabled here — so no tier is needed) / `WARN` (an agent of the plugin has no tier → run `/lazy-data.install`; the core verb cannot be reached or refuses, with its reason in the message → install or enable the lazycortex-core plugin, then run `/lazy-data.install`).

## Check 21: Seeded checker settings present

Verify with the `check21` verb below that the `[data.dcf]` checker settings table at the consumer root carries every key the install seeds from the plugin's `templates/project-defaults.toml`. Only the presence of a key is checked: its value is the project's own, and install never changes one. A key that is absent means the checker runs on its built-in default for it and a later change of the shipped default would reach this project unseen.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check21 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (every seeded key present) / `WARN` (no `project.toml`, no `[data.dcf]` table, or a seeded key missing → run `/lazy-data.install`; a `project.toml` that cannot be read as TOML → fix the file by hand) / `FAIL` (the plugin's own defaults file is unreadable or seeds no checker settings → update or reinstall the lazycortex-data plugin).

## Check 22: Per-user command wrappers

Observe whether `~/.local/bin/chk-data` — the wrapper install Step 3 deploys — is present, equals the shipped one and is executable. It sits outside the repository and belongs to one user, and the repository's own `cli/` wrapper works without it, so this check never reports above `INFO`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check22 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (current and executable) / `INFO` (missing, different from the shipped wrapper or not executable — no action needed; `/lazy-data.install` deploys it).

## Check 23: Checker settings valid

The `check23` verb below loads the `dcf` checker settings table at the consumer root the way `chk-data` loads it and verifies every key: `exclude`, `include`, `allowed_languages` and `spec_link_paths` are lists of strings, every language is a known one, `max_line_length` is a positive integer. A missing file, table or key is valid and means the default. Both phases of `chk-data` read this one table; `exclude` narrows the files they read, which are every YAML, JSON and TOML file of the checkout except those programs write: files inside a directory whose name starts with a dot (`.claude-plugin` and `.github` are read), inside `node_modules` or `vendor`, and files named `package-lock.json` or `.obsidian.manifest.json`. `include` brings such files back, `exclude` wins where both match, and nothing brings back `.git` or a file git ignores. A file named on the command line is read even when `exclude` matches it, never when that rule skips it and `include` does not name it.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check23 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `FAIL` (`chk-data` exits 2 on every run until it is repaired: a key holds a value the checker refuses, and the message names it → correct that key in `project.toml` by hand; `project.toml` cannot be read as TOML → fix the file by hand).

## Check 24: Overlay links

Verify every `<!-- overrides: <heading> -->` marker in the overlays under `<consumer>/docs/guidelines/data/` names exactly one heading of the canon file the overlay refines, so a job receives the project's text together with the canon text it changes. The check asks the core plugin's `guidelines-overlay-check` verb; the marker is defined in `lazycortex-core:lazy-core.guidelines-contract`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_audit_checks.py" check24 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (no stale link) / `WARN` (a marker names a heading the canon lacks or repeats; the message names the overlay, its section, the named text and the canon → correct the marker in the overlay by hand, with the enclosing headings as `A > B` when the heading repeats; the verb could not read an overlay, a canon file or the plugin's manifest → fix the project's file by hand, or update or reinstall the lazycortex-data plugin; the core verb cannot be reached, refuses or is missing from an older core, with its reason in the message → install or enable the lazycortex-core plugin, then run `/lazy-data.install`).

## Report

One line per check in the canonical list, with its severity, its message and the repair route that check's outcome names, in the contract's `[<SEVERITY>] <path-or-artifact> — <what is wrong>; <repair route>` shape, laid out as the table below. A missing line is a bug. The closing line is the contract's summary; its verdict is the highest severity present, with `INFO` counted as `PASS`.

```
Check 1 — Rule mirror integrity              [<sev>] <message> | <route>
Check 2 — References resolve                 [<sev>] <message> | <route>
Check 3 — Artifacts present                  [<sev>] <message> | <route>
Check 4 — Wrappers deployed                  [<sev>] <message> | <route>
Check 7 — Overlay stub headers               [<sev>] <message> | <route>
Check 8 — Scaffold registry entries          [<sev>] <message> | <route>
Check 10 — Edit hook manifest                [<sev>] <message> | <route>
Check 12 — yamllint installed                [<sev>] <message> | <route>
Check 16 — Code-reviewer expert registered   [<sev>] <message> | <route>
Check 17 — Agent model tiers                 [<sev>] <message> | <route>
Check 21 — Seeded checker settings present   [<sev>] <message> | <route>
Check 22 — Per-user command wrappers         [<sev>] <message> | <route>
Check 23 — Checker settings valid            [<sev>] <message> | <route>
Check 24 — Overlay links                     [<sev>] <message> | <route>

audit: <PASS|WARN|FAIL> (<n> findings)   pass=<n> info=<n> warn=<n> fail=<n>
```
