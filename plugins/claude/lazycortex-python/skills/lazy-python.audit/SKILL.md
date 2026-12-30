---
name: lazy-python.audit
description: "Run when the operator asks whether the Python tooling is wired up correctly, or when it silently isn't working — `chk-py` / `tst-py` missing or failing to launch, the check-style hook never firing, the python rules absent from `.claude/rules/`, a checker not in the venv. Read-only; every finding that asks for an action names its own repair route — most of them a re-run of `/lazy-python.install`."
allowed-tools: Bash, Read, Glob, Grep, Agent
user-invocable: true
---
# Audit lazycortex-python

Read-only health check that walks the 22 invariants the Python surface promises to hold: what the plugin ships, and everything `/lazy-python.install` puts in place. The checks are numbered 1–11, 13–19 and 21–24: a check that does the same job as a `/lazy-js.audit` check carries that check's number in both audits. Number 20 belongs to a JavaScript check with no Python counterpart. Check 12 is retired and its number is not reused: the domain-groups dictionary it once covered is checked by `/lazy-wiki.audit`. Each check is a separate sub-process call against `bin/audit_checks.py`; the skill aggregates `{severity, message}` payloads into a single report. Findings are surfaced and nothing is mutated. Every finding that asks for an action ends with its repair route; an INFO that reports a state needing no action carries none.

The run follows the shared audit shape in `plugins/claude/lazycortex-core/references/lazy-core.audit-contract.md` — severity vocabulary, finding shape, and the read-only boundary come from there.

Every check prints one JSON line, `{"severity": "<word>", "message": "<what is wrong> — <repair route>"}` (no route on an INFO that reports a state needing no action), its severity one of `PASS`, `INFO`, `WARN` and `FAIL`. A check that reports `FAIL` is a finding, and its exit code stays 0. Every check answers a file of the project it cannot read — unreadable, not UTF-8 text, not valid JSON or TOML — with a finding too: `WARN`, naming the file and the cause, with the route "fix the file by hand". Checks 5 and 13 keep `FAIL` for a `pyproject.toml` that cannot be read, and Check 11 adds `run cfg-py` to the route. A wrapper and a `CLAUDE.md` are read leniently: a byte that is not UTF-8 never hides what the rest of the file says. A non-zero exit from `audit_checks.py check<N>` is the check itself crashing — a missing positional argument, an unknown check id, an internal exception — so inspect its stderr and re-run that check with a valid argument before judging the surface.

## Execution discipline (MANDATORY — read before any action)

This skill has 22 ordered steps, one per check, numbered 1–11, 13–19 and 21–24. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Check 1 — Rules mirror integrity`
   - `Check 2 — References resolve`
   - `Check 3 — Artifacts present`
   - `Check 4 — Wrappers deployed`
   - `Check 5 — Pyproject checker sections`
   - `Check 6 — PyCharm inspect.sh available`
   - `Check 7 — Overlay scaffolding headers`
   - `Check 8 — Scaffold registry entry`
   - `Check 9 — CLAUDE.md pointer (informational)`
   - `Check 10 — PostToolUse hook registration`
   - `Check 11 — Venv bootstrap state`
   - `Check 13 — Protected-access mypy plugin wired`
   - `Check 14 — Job worktrees reach the project venv`
   - `Check 15 — Legacy overlay path`
   - `Check 16 — Code-reviewer expert registered`
   - `Check 17 — Agent model tiers`
   - `Check 18 — .venv gitignored`
   - `Check 19 — python.env_source script exists`
   - `Check 21 — Seeded checker settings present`
   - `Check 22 — Per-user command wrappers`
   - `Check 23 — Venv bytecode prefix file`
   - `Check 24 — Overlay links`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND captured an outcome word for it" — `PASS` / `INFO` / `WARN` / `FAIL` for the check steps.
3. **Do not reach the Report block until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report block is a structural verifier.** Its output MUST contain one line per check above with its severity. A missing line is a bug; do not render the report with gaps.

## Check 1: Rules mirror integrity

Verify the four plugin rule files (`lazy-python.style.md`, `lazy-python.docstrings.md`, `lazy-python.tests.md`, `lazy-python.failing-tests.md`) are present and byte-identical in `<consumer>/.claude/rules/` versus `${CLAUDE_PLUGIN_ROOT}/rules/`. Drift means either a manual edit (forbidden — mirrors are plugin-managed) or an interrupted install; both lift with a re-run of `/lazy-python.install`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check1 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (a rule is missing from `<consumer>/.claude/rules/` → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts)) / `FAIL` (a rule was hand-edited away from the plugin canon → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts), an intentional clobber of the mirror).

## Check 2: References resolve

Verify every `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.*.md` path cited from the mirrored consumer rules resolves to an existing file under the plugin's `references/`. A broken pointer means the canon was renamed or removed without updating the rule body.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check2 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `WARN` (no mirrored rules under `<consumer>/.claude/rules/` to scan → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts)) / `FAIL` (a mirrored rule cites a `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.*.md` path that no longer exists → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts) when the mirror is stale; when the canon itself is gone from the plugin tree, update or reinstall the lazycortex-python plugin, then run `/lazy-python.install`).

## Check 3: Artifacts present

Verify the plugin tree at `${CLAUDE_PLUGIN_ROOT}` carries every required artifact — manifest + overview, 4 rules, 6 references, the binaries (the plugin locator among them), the PostToolUse hook script + its `hooks.json` manifest, the check-style skill, every agent under `agents/`, and the 7 templates. Missing artifact means the plugin install is incomplete on this machine.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check3 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` / `FAIL` (the plugin tree at `${CLAUDE_PLUGIN_ROOT}` is incomplete on this machine → update or reinstall the lazycortex-python plugin, which restores it).

## Check 4: Wrappers deployed

Verify `<consumer>/cli/cfg-py`, `<consumer>/cli/chk-py`, `<consumer>/cli/tst-py` and `<consumer>/cli/prf-py` exist, open with a shebang, and contain no unsubstituted `{{CHK_BIN_PATH}}` / `{{TST_BIN_PATH}}` placeholders, and that `<consumer>/cli/cortex/lazy_python_locator.py` — the locator the wrappers and the mypy shim find the plugin through — exists and equals the shipped `${CLAUDE_PLUGIN_ROOT}/bin/python_locator.py` byte for byte. Missing wrappers or a missing locator mean install Phase 2 never ran or predates the locator; a differing locator means the plugin updated since the last install or the copy was hand-edited; unsubstituted placeholders mean the install completed with a corrupted template.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check4 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (all four wrappers deployed and substituted, the locator present and current) / `WARN` (one or more wrappers missing from `<consumer>/cli/`, or `cli/cortex/lazy_python_locator.py` missing or stale → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts)) / `FAIL` (a `{{CHK_BIN_PATH}}` / `{{TST_BIN_PATH}}` placeholder is still in the wrapper — the install was interrupted → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts)).

## Check 5: Pyproject checker sections

Verify `<consumer>/pyproject.toml` carries the six always-on checker sections (`[tool.pcf]`, `[tool.toi]`, `[tool.pytest]`, `[tool.mypy]`, `[tool.pylint]`, `[tool.ruff]`). Install merges these from `pyproject-defaults.toml`; absence usually means the install never ran on this repo. `[tool.pch]` is NOT required — install adds it only when PyCharm is present on the machine, so its absence is never a finding here.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check5 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (all six always-on sections present) / `WARN` (1-2 sections missing from `<consumer>/pyproject.toml` → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts), which merges them from `pyproject-defaults.toml`) / `FAIL` (3+ sections missing, or `pyproject.toml` itself absent → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts); `pyproject.toml` that cannot be read or is not valid TOML, or a `tool` that is not a table → fix the file by hand, then run `/lazy-python.install`).

## Check 6: PyCharm inspect.sh available

Probe for the PyCharm `inspect.sh` launcher the way `chk-py pch` finds it — `PYCHARM_HOME` counts, then the PyCharm app bundles; an `inspect.sh` that is only on `$PATH` does not. The check is informational — `pch.py` won't run without it, but the rest of the stack (`pcf`, `toi`, `mypy`, `pylint`, `pytest`) is unaffected. Absence is `WARN`, never `FAIL`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check6 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (`inspect.sh` found) / `WARN` (no launcher found, so `pch.py` stays skipped while the rest of the stack runs → install PyCharm or set `PYCHARM_HOME` on this host; no skill in this plugin installs it).

## Check 7: Overlay scaffolding headers

Verify each of the four overlay files (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`) under `<consumer>/docs/guidelines/python/` opens with the canonical `# Project additions to <topic>` header. Install Phase 5 scaffolds the stubs; consumer-edited overlays must preserve the header so writer agents recognize the file as an overlay (not as the canon itself).

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check7 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (all four headers correct) / `WARN` (1-2 overlay files under `<consumer>/docs/guidelines/python/` missing or carrying the wrong header → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts), whose Phase 5 scaffolds the stubs; a consumer-edited overlay keeps its body, restore the header by hand) / `FAIL` (3+ missing or wrong → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts)).

## Check 8: Scaffold registry entry

Verify the scaffold registry file `<consumer>/.claude/scaffold.registry.json`, read through the core plugin's `scaffold list` verb, registers the consumer-local template `.claude/templates/python/python-template.py` under some key. Absence means `/lazy-python.install` did not run, or the registry file was hand-edited.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check8 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (entry present) / `WARN` (the registry file is missing, carries no `python-template.py` entry, or names it by another path than the consumer-local one → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts); the registry file cannot be read as a registry → fix the file by hand; the core plugin cannot answer → install or enable the lazycortex-core plugin, then re-run `/lazy-python.install`).

## Check 9: CLAUDE.md pointer (informational)

Report whether `<consumer>/CLAUDE.md` carries a `lazy-python` pointer. This is **informational only** — install never writes such a pointer (the plugin rules load from `.claude/rules/` regardless), so a present pointer is `PASS` and an absent one is `INFO`, never a `WARN`/`FAIL`. An operator may add one by hand if they want it surfaced in their CLAUDE.md.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check9 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (pointer present) / `INFO` (`<consumer>/CLAUDE.md` absent, or carries no `lazy-python` mention — nothing to act on; install never writes the pointer, and an operator who wants one adds it by hand).

## Check 10: PostToolUse hook manifest

Verify the plugin ships a well-formed PostToolUse hook manifest at `${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` — it must parse as JSON and declare at least one `hooks.PostToolUse[].hooks[].command` entry referencing `lazy-python.check-style.sh`. The Claude Code engine auto-registers this hook when the plugin is enabled, so there is no consumer `settings.json` write to verify. Missing manifest or no matching entry is `WARN`; malformed JSON is `FAIL` (the engine cannot load the plugin's hooks until it is fixed).

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check10 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (manifest present + declares the hook) / `WARN` (`${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` missing, or no PostToolUse entry references `lazy-python.check-style.sh` → update or reinstall the lazycortex-python plugin, which restores the shipped manifest) / `FAIL` (`hooks.json` is invalid JSON or not a JSON object, so the engine loads none of the plugin's hooks → update or reinstall the lazycortex-python plugin).

## Check 11: Venv bootstrap state

Mirror the venv resolution of `_ensure_venv.sh`, read-only. A venv is "complete" only when all four bins (`mypy`, `pylint`, `pytest`, `ruff`) are executable AND the two pytest plugins (`pytest_clarity`, `pytest_sugar`) import in the venv's interpreter — the same contract `_venv_has_tools` enforces. A `$VIRTUAL_ENV` venv is judged on completeness alone. Otherwise the target venv — `[tool.lazy-python].venv` from pyproject, else `<consumer>/.venv` — must also be fresh: its `.lazy-python-cfg` stamp matches the digest of the current `pyproject.toml` requirement inputs (`requires-python`, dependencies, extras, dependency groups, `.python-version`, the tool list). A missing target venv is `PASS` while `uv` is present and `bootstrap-fallback != false` (`cfg-py` or the first `chk-py` creates it). `WARN` covers every recoverable degradation — a found venv missing tools or plugins, a stale or stamp-less venv, no venv plus `bootstrap-fallback = false`, or no `uv` on PATH.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check11 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (venv complete and fresh, or creatable on first run) / `WARN` (recoverable degradation — a found venv missing tools or pytest plugins, a stale venv, no venv plus `bootstrap-fallback = false`, or no `uv` on `$PATH` → run `cfg-py` from an interactive session or console (it refuses in protected mode, `LAZYCORTEX_PROTECTED`), after installing `uv` when it is missing; a `$VIRTUAL_ENV` venv missing tools → install the checker tools into it, or deactivate it; a `pyproject.toml` that cannot be read or is not valid TOML → fix the file by hand, then run `cfg-py`).

## Check 13: protected-access mypy plugin wired

Verify `<consumer>/pyproject.toml` lists `cli/mypy/protected_access.py` under `[tool.mypy]` `plugins`, that the shim file exists at that path, and that its text equals the shipped `${CLAUDE_PLUGIN_ROOT}/templates/mypy-protected-access-shim.py` byte for byte. Install merges the `plugins` entry from `pyproject-defaults.toml` and deploys the shim verbatim; a missing entry or file means the install never ran or predates the plugin, and a differing shim means the plugin updated since the last install or the shim was hand-edited. `plugins` written as one comma-separated string counts as listing each of its entries, as mypy reads it; install extends only a list, so a string without the entry, or a `tool` / `tool.mypy` that is not a table, is a `WARN` whose route is the manual edit it names. A `pyproject.toml` that is absent or not valid TOML is `FAIL`, as in Check 5.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check13 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (plugin listed, shim present and current) / `WARN` (`[tool.mypy]` `plugins` omits `cli/mypy/protected_access.py`, the shim file is missing, or the shim is stale against the template → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts); a string-form `plugins` without the entry, or a non-table `tool` / `tool.mypy` → make the edit the message names by hand) / `FAIL` (`pyproject.toml` absent → re-run `/lazy-python.install` (idempotent; it overwrites the mirror artifacts); `pyproject.toml` that cannot be read or is not valid TOML → fix the file by hand, then run `/lazy-python.install`).

## Check 14: Job worktrees reach the project venv

A daemon job of an expert with `workspace: branch` (the `workspace` key of its entry in the `experts` settings section) runs in a fresh git worktree that holds only tracked files. A project venv inside the checkout — `[tool.lazy-python].venv`, else `<consumer>/.venv` — reaches such a worktree only when its repo-relative path is listed in `daemon.git.worktree_links` or `daemon.git.worktree_bootstrap_cmd` names it as a shell word of its own (its relative or absolute path, normalised; a longer word such as `.venv-tools` does not count, and neither does the word right after `-m`, which is a Python module name: `python -m venv venv` names the venv `venv`, `python -m venv .other` does not); with neither, `chk-py` / `tst-py` break inside the job. The `check14` command below takes these keys from the tracked settings with the local overlay merged on top, as the runtime merges them (objects key by key, lists appended, any other overlay value replaces the tracked one), and `daemon.git.worktree_bootstrap_cmd` from the local overlay alone, because the runtime ignores a tracked one. A venv at an absolute path outside the checkout needs neither: each worktree's own `pyproject.toml` points at it. A relative venv path that climbs out of the checkout is out of reach: each worktree resolves it against its own root, and `worktree_links` carries no path outside the repository.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check14 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (no `workspace: branch` expert, a venv at an absolute path outside the checkout, or a venv the worktrees reach) / `WARN` (a `workspace: branch` expert exists, the venv lies inside the checkout, and its path is in neither `worktree_links` nor `worktree_bootstrap_cmd` → re-run `/lazy-python.install`, whose Step 7.7 lists it; a `workspace: branch` expert exists and the venv is a relative path outside the checkout → make `[tool.lazy-python].venv` an absolute path; a settings file or `pyproject.toml` that cannot be read or does not parse → fix the file by hand).

## Check 15: Legacy overlay path

Report every topic (`coding`, `documenting`, `testing`, `checking`) whose overlay still sits at the legacy `<consumer>/docs/guidelines/<topic>_guidelines.md`, beside or instead of `<consumer>/docs/guidelines/python/<topic>_guidelines.md`. No reader sees the legacy path: the writer agents, the rules, Check 7 and the `chk-py review` overlay layer read only `docs/guidelines/python/`. A legacy overlay with the new path absent or holding only the install stub, and a legacy overlay that is itself only the stub, are settled by the lazycortex-python migration step. A pair where both files carry real content stays for the operator, who keeps one file at the new path.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check15 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (no overlay at the legacy path) / `WARN` (a legacy overlay the migration can settle → run `/lazy-core.migrate`; both files of a topic carry real content → settle the pair by hand, merging what matters into `docs/guidelines/python/<topic>_guidelines.md` and deleting the legacy file; a legacy path that is not a regular file → fix the path by hand).

## Check 16: Code-reviewer expert registered

The `check16` command below verifies that the `experts` settings section (the local overlay merged on top) registers the expert `python.code-reviewer` that install Step 7.6 writes, and that the two install-managed fields of the entry, `agent` and `aspects`, hold what the plugin ships. Every other field of the entry is the operator's and is not judged. Without a whole entry the review phase is not dispatchable from the expert runtime.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check16 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (entry registered, managed fields current) / `WARN` (no entry, an entry that is no object, or a managed field holding another value → run `/lazy-python.install`; a settings file that cannot be read → fix the file by hand).

## Check 17: Agent model tiers

Verify every agent of this plugin the repository can dispatch has a model tier in `agent_models`, which install Step 7.5 seeds. The check asks the core plugin's `agent-discover` verb, which knows which agents are dispatchable from this repository and which of them no settings layer gives a tier; only the `lazycortex-python:` agents among its `missing` list are this audit's finding.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check17 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (every dispatchable agent of the plugin has a tier) / `INFO` (the repository can dispatch no agent of the plugin — it is not enabled here — so no tier is needed) / `WARN` (an agent of the plugin has no tier → run `/lazy-python.install`; the core verb cannot be reached or refuses, with its reason in the message → install or enable the lazycortex-core plugin, then run `/lazy-python.install`).

## Check 18: .venv gitignored

Verify `<consumer>/.gitignore` carries a line of its own that ignores the project venv — one of the spellings install Step 2 accepts before appending its own, `.venv` or `/.venv`. A directory-only `.venv/` or `/.venv/` does not count: a job worktree gets the venv as a symbolic link, which a directory-only pattern does not ignore, and install rewrites such a line.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check18 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (the line is there) / `WARN` (no `.gitignore`, or none of the spellings in it → run `/lazy-python.install`; a `.gitignore` that is not UTF-8 text → fix the file by hand).

## Check 19: python.env_source script exists

The `check19` command below verifies that the bootstrap script the settings key `python.env_source` names is a file, resolved the way the runners resolve it (a relative path from the directory holding the settings). The runners abort before any checker or test when the key names no file, so this is the one check whose defect stops every run. A key that is absent, null or blank is fine: nothing is sourced.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check19 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (key not set, or the named script exists) / `WARN` (the settings file cannot be read → fix the file by hand) / `FAIL` (the key names a path that is no file → fix the path or remove the key).

## Check 21: Seeded checker settings present

Verify every checker section install Step 4 merges into `<consumer>/pyproject.toml` carries every key it seeds from the plugin's `templates/pyproject-defaults.toml` — the keys directly under each `[tool.<section>]`, not its nested tables. Only the presence of a key is checked: its value is the project's own, and install never changes one. A key that is absent means the checker runs on its built-in default for it and a later change of the shipped default would reach this project unseen. Check 5 judges only whether six of the sections exist; this check also covers `[tool.protected_access]`, `[tool.lazy-python]` and every key inside the sections.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check21 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (every seeded key present) / `WARN` (no `pyproject.toml`, a checker section missing, or a seeded key missing → run `/lazy-python.install`; a `pyproject.toml` that is not valid TOML, or a `tool` or checker section that is not a table → fix the file by hand) / `FAIL` (the plugin's own defaults file is unreadable or lacks a checker section → update or reinstall the lazycortex-python plugin).

## Check 22: Per-user command wrappers

Observe whether `~/.local/bin/cfg-py`, `chk-py`, `tst-py` and `prf-py` — the wrappers install Step 2b deploys — are present, equal the shipped ones and are executable. They sit outside the repository and belong to one user, and the repository's own `cli/` wrappers work without them, so this check never reports above `INFO`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check22 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (all four current and executable) / `INFO` (one is missing, differs from the shipped wrapper or is not executable — no action needed; `/lazy-python.install` deploys them).

## Check 23: Venv bytecode prefix file

Verify that every `site-packages` directory of the project venv — `[tool.lazy-python].venv`, else `<consumer>/.venv` — carries the `.pth` file install Step 7.9 and `cfg-py` write, with the shipped content. Without it, a run of the venv's interpreter with `-I`, or from an environment without `PYTHONPYCACHEPREFIX`, writes bytecode next to the code, and the `pyc` phase of `chk-py` fails on it.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check23 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (the file is in place, or no venv exists yet — `cfg-py` writes it when it creates one) / `WARN` (the file is missing or differs from the shipped one → run `/lazy-python.install`; a `pyproject.toml` that cannot be read → fix the file by hand).

## Check 24: Overlay links

Verify every `<!-- overrides: <heading> -->` marker in the overlays under `<consumer>/docs/guidelines/python/` names exactly one heading of the canon file the overlay refines, so a job receives the project's text together with the canon text it changes. The check asks the core plugin's `guidelines-overlay-check` verb; the marker is defined in `lazycortex-core:lazy-core.guidelines-contract`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/audit_checks.py" check24 ${CLAUDE_PROJECT_DIR})
```

Outcome: `PASS` (no stale link) / `WARN` (a marker names a heading the canon lacks or repeats; the message names the overlay, its section, the named text and the canon → correct the marker in the overlay by hand, with the enclosing headings as `A > B` when the heading repeats; the verb could not read an overlay, a canon file or the plugin's manifest → fix the project's file by hand, or update or reinstall the lazycortex-python plugin; the core verb cannot be reached, refuses or is missing from an older core, with its reason in the message → install or enable the lazycortex-core plugin, then run `/lazy-python.install`).

## Report

One line per check in the canonical list, with its severity and the repair route that check's own outcome names — the contract's `[<SEVERITY>] <path-or-artifact> — <what is wrong>; <repair route>` shape, laid out as the fixed-width table below so twenty-two checks read as one block. A missing line is a bug, and a route repeated across several lines stays repeated — there is no trailing recommendations section. The closing line is the contract's summary, its verdict the highest severity present with `INFO` counting as `PASS`.

```
Check  1 — Rules mirror integrity         [<sev>] <message> | <route>
Check  2 — References resolve             [<sev>] <message> | <route>
Check  3 — Artifacts present              [<sev>] <message> | <route>
Check  4 — Wrappers deployed              [<sev>] <message> | <route>
Check  5 — Pyproject checker sections     [<sev>] <message> | <route>
Check  6 — PyCharm inspect.sh available   [<sev>] <message> | <route>
Check  7 — Overlay scaffolding headers    [<sev>] <message> | <route>
Check  8 — Scaffold registry entry        [<sev>] <message> | <route>
Check  9 — CLAUDE.md pointer (info)       [<sev>] <message> | <route>
Check 10 — PostToolUse hook registration  [<sev>] <message> | <route>
Check 11 — Venv bootstrap state           [<sev>] <message> | <route>
Check 13 — Protected-access mypy plugin   [<sev>] <message> | <route>
Check 14 — Worktrees reach the venv       [<sev>] <message> | <route>
Check 15 — Legacy overlay path            [<sev>] <message> | <route>
Check 16 — Code-reviewer expert           [<sev>] <message> | <route>
Check 17 — Agent model tiers              [<sev>] <message> | <route>
Check 18 — .venv gitignored               [<sev>] <message> | <route>
Check 19 — python.env_source script       [<sev>] <message> | <route>
Check 21 — Seeded checker settings        [<sev>] <message> | <route>
Check 22 — Per-user command wrappers      [<sev>] <message> | <route>
Check 23 — Venv bytecode prefix file      [<sev>] <message> | <route>
Check 24 — Overlay links                  [<sev>] <message> | <route>

audit: <PASS|WARN|FAIL> (<n> findings)   pass=<n> info=<n> warn=<n> fail=<n>
```
