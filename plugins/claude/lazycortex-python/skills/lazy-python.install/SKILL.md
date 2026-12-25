---
name: lazy-python.install
description: "Run when the operator asks to set up Python tooling in a repo, after a lazycortex-python update, when `chk-py` / `tst-py` aren't on hand in a repo that should have them, or when `/lazy-python.audit` reports missing rules, wrappers, pyproject checker sections, or overlay guidelines."
allowed-tools: Bash, Read, Edit, Write, Glob, Grep, AskUserQuestion, Agent
user-invocable: true
---
# Install lazycortex-python

Idempotent and quiet install (plus a log write). Mirrors the four plugin rules into `.claude/rules/`, deploys the `cfg-py` / `chk-py` / `tst-py` / `prf-py` wrappers, the plugin locator they run and the mypy plugin shim (`cli/mypy/`) into `cli/`, bootstraps the checker sections of `pyproject.toml` (including `[tool.pch]` when PyCharm is present), scaffolds project-overlay guideline stubs, syncs the scaffold template, records `python.env_source` when the repo ships an env-bootstrap script, lists a project venv kept inside the checkout in `daemon.git.worktree_links` so isolated job worktrees reach it, brings the project venv — and the venv of the checkout this host's daemon runs in — up to date, and drops a `.pth` file into the project venv that keeps its bytecode out of the working tree. Every file it writes follows the File-sync policy below — plugin-owned mirrors are refreshed from the shipped source without asking; consumer-owned config gains what it lacks and asks nothing. It asks the user almost nothing: install scope and `pch` enablement are derived, and it never touches `CLAUDE.md`; the sole extra prompt is disambiguating multiple `env_source` candidates in Step 7. The Python ≥ 3.12 floor is owned by `/lazy-core.install` and not re-probed here. Safe to re-run after every plugin update.

The PostToolUse check-style hook auto-registers from the plugin's `hooks/hooks.json` when the plugin is enabled — no install step writes to the consumer's settings.json.

## Execution discipline (MANDATORY — read before any action)

This skill has 13 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Mirror plugin rules into .claude/rules/`
   - `Step 2 — Deploy cfg-py, chk-py, tst-py, prf-py and the mypy shim into cli/ and ensure .venv gitignored`
   - `Step 2b — Install ~/.local/bin/cfg-py, chk-py, tst-py and prf-py`
   - `Step 3 — Detect PyCharm inspect.sh prerequisite`
   - `Step 4 — Bootstrap pyproject.toml checker sections (pch gated on PyCharm presence)`
   - `Step 5 — Scaffold project overlay guidelines under docs/guidelines/python/`
   - `Step 6 — Sync scaffold templates via scaffold sync-plugin`
   - `Step 7 — Record python.env_source when a project env script is present`
   - `Step 7.5 — Seed agent-model tiers`
   - `Step 7.6 — Register the code-reviewer expert`
   - `Step 7.7 — Carry the project venv into job worktrees`
   - `Step 7.8 — Bring the project venv up to date`
   - `Step 7.9 — Point the project venv's bytecode at the cache`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`installed`, `unchanged`, `merged`, `refreshed`, `already-present`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Decisions are remembered, never re-asked

This skill is **idempotent and quiet on re-run**. Every choice it makes is read first and honoured silently — the user is asked again only when nothing is on record yet.

- **Plugin enabled = full functionality.** An enabled plugin installs its whole surface. There is no per-file "install this?" prompt and no per-artifact opt-in — wanting the plugin means wanting its rules, wrappers, checker stack, overlays, and template.
- **Install scope is not asked.** lazycortex-python is per-repo tooling — the rule mirror, wrappers, checker stack, and overlays all land under `<repo-root>` regardless of where the plugin is enabled, so there is no user-vs-project branch to resolve here. (Scope detection for plugins that DO branch their target lives in `lazy-core.install` Step 1, keyed on enablement rather than the install record's `scope`.)
- **This skill asks the user almost nothing.** It does not touch `CLAUDE.md` (the plugin rules load from `.claude/rules/` regardless, so a pointer would be redundant). Everything is derived: install scope (above), and `pch` (PyCharm offline inspections) follows `inspect.sh` presence — Step 3 probes for PyCharm, Step 4 deploys `[tool.pch]` when it is found and omits it otherwise, with no prompt and no persisted flag. Only one `AskUserQuestion` can ever fire: in Step 7, the disambiguation prompt when **more than one** `python.env_source` candidate script is present. Zero or one candidate is handled silently; a recorded value is never re-asked.

The Python ≥ 3.12 floor is owned by `/lazy-core.install` (its single Step 0 probe). This skill MUST NOT re-probe the floor — there is no Python-version question here.

## File-sync policy (applies to every file this skill writes)

Two classes of file, two policies. Which applies follows from who owns the bytes, never from how large the diff is.

**Install-managed mirrors** — the four plugin rules, the `cfg-py` / `chk-py` / `tst-py` / `prf-py` wrappers, and the scaffold template: files copied or rendered verbatim out of the plugin. The plugin owns them end to end; a consumer who wants different content authors **their own** rule file (or registers a `_local` scaffold entry), so a target that differs from the shipped source is a stale copy by construction. Absent → copy (`installed`); byte-identical → nothing (`unchanged`); different → overwrite from the source (`refreshed`). No diff preview, no merge, no question. A no-longer-shipped rule (orphan) is left in place silently (`kept-orphan`) — this skill never deletes consumer files. The verdict comes from a byte comparison plus a post-write re-check, never from reading the two files and judging.

**Consumer-owned config** — `pyproject.toml`, the `docs/guidelines/python/*.md` overlays, `.gitignore`, `lazy.settings.json`: files the consumer routinely edits, where this skill only contributes what is missing. Add what is missing (always silent), leave what is there byte-for-byte, and ask nothing. A value the consumer set always stands, also where it differs from the shipped one:

- A checker sub-key the consumer set to another value than the shipped one → the consumer's value stands; nothing is asked and nothing is changed.
- A file or a section that cannot be completed without guessing at its layout (a `pyproject.toml` that is not valid TOML, a `tool` key that is not a table, a `plugins` value that is not a list) → nothing is written there; Step 4 reports it `manual-edit` and names the edit in `manual_edits` for the operator to make.
- An existing overlay file → never compared and never written, whatever it holds.

## Step 1: Mirror plugin rules into `.claude/rules/`

**Resolve the project root (`<repo-root>`) first**, by run kind — every phase, `<core-cli>` and every verb below use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` or use `${CLAUDE_PROJECT_DIR}` — a dispatched agent's Bash cwd and project dir are the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `Bash(git rev-parse --show-toplevel)`.
3. Not in a git repo: fall back to the absolute path `Bash(pwd)` prints — but warn the user.

Every call of `install_phases.py` takes `<repo-root>` as an absolute path. Outside a git repository each such call carries `--outside-git` after the path; the script refuses with exit 2, and writes nothing, a path that is relative, does not exist, sits outside git without that flag, or is a subdirectory of a checkout rather than its root. `phase6` takes `<settings-root>` instead, which may be any directory inside the checkout.

Then resolve `<settings-root>`, the directory whose `.claude/lazy.settings.json` the runners read the `python` section from — the nearest one from the start upward within its checkout, the checkout's root when none is nearer: a headless run takes `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/python_locator.py" settings-root --start <repo-root>)`, an interactive run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/python_locator.py" settings-root)`. Only Step 7 uses it; the sections the daemon reads (`experts`, `agent_models`, `daemon`) stay at `<repo-root>`.

Mirror every rule file shipped under `${CLAUDE_PLUGIN_ROOT}/rules/` into `<consumer>/.claude/rules/`. References, checkers, skills, agents, hooks, and templates stay in the plugin and are read by absolute path from `${CLAUDE_PLUGIN_ROOT}/...` — only rules ship into the consumer's session-loaded set.

The rules are install-managed mirrors, so the **File-sync policy** applies: absent → copy, identical → nothing, different → overwrite. Consumers are not meant to hand-edit the mirrored files (`/lazy-python.audit` check 1 flags drift), and a mirror that drifted is a stale copy, not a customisation.

`phase1` is the whole step — it enumerates the shipped rules itself, byte-compares each against its target, overwrites the stale ones, and re-reads every write to confirm it landed. Run it unconditionally; there is nothing here to judge and nothing to hand-merge:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase1 <repo-root>)
```

It prints a JSON receipt mapping each rule to its state and exits non-zero when any write failed to verify. A plugin tree that carries no rule is a broken install: nothing is written, the receipt carries `"rules": {}` and an `error` naming the directory searched, and the phase exits 1 — relay the `error` verbatim and stop. Quote the receipt in the report — an `already-current` claim with no receipt behind it is a reporting defect.

Outcome per rule: `installed` (absent → copied) / `unchanged` (byte-identical) / `refreshed` (stale → overwritten) / `failed` (write did not verify); `rules-missing` when the receipt carries an `error`.

## Step 2: Deploy cfg-py, chk-py, tst-py, prf-py and the mypy shim into `cli/` and ensure `.venv` gitignored

Copy `${CLAUDE_PLUGIN_ROOT}/templates/cfg-wrapper.sh`, `chk-wrapper.sh`, `tst-wrapper.sh` and `prf-wrapper.sh` verbatim to `<consumer>/cli/cfg-py`, `<consumer>/cli/chk-py`, `<consumer>/cli/tst-py` and `<consumer>/cli/prf-py`, and `${CLAUDE_PLUGIN_ROOT}/templates/mypy-protected-access-shim.py` verbatim to `<consumer>/cli/mypy/protected_access.py` — an install-managed mirror that the consumer's `pyproject.toml` references by that relative path — and `${CLAUDE_PLUGIN_ROOT}/bin/python_locator.py` verbatim to `<consumer>/cli/cortex/lazy_python_locator.py`. **Substitute nothing.** The templates are path-agnostic by design: the wrappers and the shim resolve the active plugin install at exec time through that locator — the exported plugin directories, then the install recorded for this repository or the whole user, never another project's, and never the checkout's own `plugins/claude/` tree unless an export names it — so the wrapper keeps working after the next `/plugin update`, and a miss stops the run with the locator's error naming every place searched. Baking an absolute path — which necessarily carries a plugin version — into the consumer's tracked `cli/` pins them to a directory that the next update deletes. Then ensure the consumer's `.gitignore` contains a `.venv` line — the project venv `cfg-py` configures (and `chk-py` / `tst-py` configure automatically when it is missing or stale) defaults to `<consumer>/.venv` in the repo root, so it must be ignored. The line carries no trailing slash: a pattern ending in one matches directories only, and in a daemon job worktree the venv arrives as a symbolic link, which `.venv/` would leave untracked. The phase reads `<consumer>/.gitignore` (creating it if absent) and appends `.venv` only when no `.venv` / `/.venv` line is present; a directory-only `.venv/` or `/.venv/` line loses its trailing slash where it stands, and every other byte of the file stays — idempotent.

After this step `bash ./cli/cfg-py`, `bash ./cli/chk-py`, `bash ./cli/tst-py` and `bash ./cli/prf-py` work from the repo root; the wrappers carry no exec bit on purpose (see `lazy-core.skill-writing § 12`).

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase2 <repo-root>)
```

The six files are install-managed mirrors of plugin sources, not consumer-authored. `phase2` writes a file only when it is absent or its bytes differ from the shipped source, so a re-run over current copies touches nothing and a stale copy is replaced. The `.gitignore` edit is consumer-owned config and idempotent: the `.venv` line is added only when absent, and a directory-only spelling is repaired in place.

The phase prints one JSON receipt: `wrappers` maps each of the six target names to `installed`, `unchanged`, `refreshed` or `failed`, and `gitignore` is `ensured` when `.venv` was appended or a directory-only line was repaired, `already-present` when a slash-less line was already there, `failed` when that write did not land. A written file is read back; one that does not hold the intended bytes is `failed`, and the phase exits 1.

Outcome: `wrappers: <N> installed, <M> refreshed, <K> unchanged + gitignore-<ensured|already-present|failed>`, the counts taken from the receipt; `failed: <names>` when any copy is `failed`.

## Step 2b: Install `~/.local/bin/cfg-py`, `chk-py`, `tst-py` and `prf-py`

Deploys the human-facing wrappers — the only files this plugin ever marks executable, since they live outside every vault and no mode-blind git client can strip the bit on them. Each walks up from the caller's `$PWD` to the nearest `<repo>/cli/chk-py` (or `cfg-py` / `tst-py` / `prf-py`) and runs it through `bash`, so typing `cfg-py` / `chk-py` / `tst-py` / `prf-py` works from anywhere under a repo that has run Step 2, once `~/.local/bin` is on `$PATH`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase2b <repo-root>)
```

Quote the printed receipt in the report. Then check `command -v chk-py` — if it fails, `~/.local/bin` is not on the operator's `$PATH`; report **path-warning** and note that they need to add it themselves (this skill never edits shell rc files).

Outcome: the receipt's per-wrapper state (`installed` / `unchanged` / `refreshed` / `failed`), plus `path-warning` when `command -v chk-py` fails after install. A wrapper is `failed` when its write did not land or its exec bit could not be set, and the phase exits 1.

## Step 3: Detect PyCharm inspect.sh prerequisite

`pch` (PyCharm offline inspections) spins up a headless PyCharm via `inspect.sh` and is meaningless without it. Probe for `inspect.sh` **first**, so the pch decision in Step 4 is gated on PyCharm actually being present — the pch question is NEVER raised on a machine that has no PyCharm. This step emits status only; it installs and modifies nothing, and never prompts.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase4 <repo-root>)
```

Hold the result as `<pycharm_present>`: `pch-ready` → `True` (`inspect.sh` located); `pch-missing-inspect-sh` → `False` (no PyCharm on this machine).

Outcome: `pch-ready` or `pch-missing-inspect-sh`.

## Step 4: Bootstrap pyproject.toml checker sections (pch gated on PyCharm presence)

Merges checker sections from `${CLAUDE_PLUGIN_ROOT}/templates/pyproject-defaults.toml` into the consumer's `pyproject.toml` under the **File-sync policy**'s consumer-owned-config half: missing sections are appended and missing sub-keys added (silent); every value the consumer already set stays as it is (consumer wins), and nothing is asked. A repo with no `pyproject.toml` gets one whose `[project]` `name` is derived from the repo directory's name; an existing file is never renamed.

The always-on sections (`pcf`, `toi`, `pytest`, `mypy`, `protected_access`, `pylint`, `ruff`, `lazy-python`) deploy unconditionally. The `pch` section is **fully derived from `<pycharm_present>`** (Step 3) — no question, no persisted flag. An enabled plugin installs its whole surface, so when PyCharm is here, pch is part of it:

- **`<pycharm_present>` is `True`** (`inspect.sh` found) → deploy `[tool.pch]` too. State `+pch-enabled`.
- **`<pycharm_present>` is `False`** (no PyCharm on this machine) → leave `[tool.pch]` out; pch is meaningless without PyCharm, and the next run re-derives if PyCharm is installed later. State `+pch-skipped-no-pycharm`.

Run phase3, setting `LAZY_PYTHON_ENABLE_PCH` only when `<pycharm_present>` is `True`:

```
# PyCharm present — also deploy [tool.pch]:
Bash(LAZY_PYTHON_ENABLE_PCH=1 "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase3 <repo-root>)
# no PyCharm on this machine — leave pch out:
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase3 <repo-root>)
```

A `[tool.mypy]` `plugins` list the consumer already has gains `cli/mypy/protected_access.py` after the consumer's own entries. phase3 writes no edit it cannot make safely — a section without a header line of its own, a `plugins` value that is not a list, or an edit that would not parse back to the intended TOML — and names it in the receipt instead. A `pyproject.toml` that does not parse as TOML, or whose `tool` key is not a table, is left untouched: every section and `plugins` come back `manual-edit` with one `manual_edits` note.

phase3 prints one JSON receipt: `{"phase": "phase3", "sections": {<section>: <state>}, "plugins": <state>, "manual_edits": [<what to change by hand>, …]}`. A section's state is `installed` (the whole section appended), `extended` (its missing sub-keys added), `unchanged`, `manual-edit`, or `failed` (the write did not land); `plugins` — the consumer's existing `[tool.mypy]` `plugins` list — is `extended`, `unchanged`, `manual-edit`, or `failed`. Exit 1 means the write did not land and the file is as it was; an edit left to the operator does not fail the phase. Quote the receipt in the report, and relay every `manual_edits` entry to the operator verbatim in the Report; never apply it yourself.

Outcome: `pyproject-bootstrapped` when at least one section is `installed` or `extended`, or `plugins` is `extended`; `pyproject-already-complete` when every item is `unchanged`; `pyproject-manual-edit` when nothing is `installed` or `extended` and at least one item is `manual-edit` (the file was left untouched); `pyproject-failed` on exit 1 — suffixed `+pch-enabled` (PyCharm present) / `+pch-skipped-no-pycharm` (no PyCharm here), and `+manual-edit` when `manual_edits` is not empty.

## Step 5: Scaffold project overlay guidelines under `docs/guidelines/python/`

Creates stub overlay files (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`) under `<consumer>/docs/guidelines/python/`, all under the **File-sync policy**'s consumer-owned-config half: absent → write silently; present → left untouched silently (the consumer's file is authoritative — case "kept-local"). A stub vs a consumer-edited file is never a conflict, so this step never asks. The domain-groups dictionary `domain-groups.md` is NOT seeded here — it is a language-neutral project registry owned by the wiki plugin's domain tooling; `/lazy-wiki.knowledge-sweep` builds it once `wiki.domains` is configured.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase5 <repo-root>)
```

phase5 prints one JSON receipt: `{"phase": "phase5", "overlays": {<file>: <state>}}`, the state `installed` (stub written), `unchanged` (the file already existed and was left alone) or `failed` (the write did not land; exit 1). Quote it in the report.

Outcome: `overlay-created-N` (where `N` is the count of `installed` overlays) when at least one was scaffolded; `overlay-already-present` when every overlay is `unchanged`; `overlay-failed` on exit 1.

## Step 6: Sync scaffold templates via scaffold sync-plugin

The `scaffold sync-plugin` verb copies this plugin's authoring templates into the consumer and registers them in the scaffold registry, asking nothing. The step is here so `lazy-core.scaffold` matches new `*.py` files against the consumer-local copies of the Python templates (`python-template.py` for regular files, `init-template.py` for `**/__init__.py`).

Resolve this plugin's own `<installPath>` (what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-python --cwd <repo-root>` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-python/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records — never `installed_plugins.json` read by hand; `<core-cli>` is the core plugin's `bin/lazycortex-core` file: when this repo authors the plugin itself (`plugins/claude/lazycortex-core/.claude-plugin/plugin.json` exists) that is `<repo-root>/plugins/claude/lazycortex-core/bin/lazycortex-core`; otherwise `Read` `$HOME/.claude/plugins/installed_plugins.json` and take `<installPath>/bin/lazycortex-core` from the highest-`version` `lazycortex-core@lazycortex` record this repo may use — `scope: user`, or `scope: project` / `local` whose `projectPath` is this repo's main checkout (the first `worktree` line of `git worktree list --porcelain`); another project's record is never used, even a newer one, and the cache `~/.claude/plugins/cache/` is never walked). Every verb runs through the interpreter because the file carries no exec bit.) and the detected `<scope>` (`project` / `user`), then run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold sync-plugin --plugin lazycortex-python --install-path <installPath> --scope <scope> --cwd <repo-root>)
```

The verb prints one JSON line: its `templates` array carries one copy state per template (`installed` / `unchanged` / `refreshed` / `protected` / `failed`) and its `status` is the registry outcome (`registered` / `unchanged` / `created-and-registered` / `none` / `collision` / `error`). Exit 3 means a template write did not verify — the `failed` array names it.

Outcome: one line per `templates` entry (`<group>/<file>: <state>`), then the `status` value. The step succeeded only when that `status` came back from the verb; never report the sync without its reply.

## Step 7: Record python.env_source when a project env script is present

This step writes the key `python.env_source` to `<settings-root>/.claude/lazy.settings.json` when the repo ships a recognised bootstrap script, and never overwrites a value already on record. The key holds a path relative to `<settings-root>` and names a shell script that `chk-py` / `tst-py` source after the venv is active — so a repo that bootstraps its environment (secret paths, provider credentials) from its own wrapper keeps working under the plugin runners.

Run phase6:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase6 <settings-root>)
```

The phase reads the current value and probes the candidate scripts (`cli/env`, `.env.sh`, `scripts/env.sh`), then emits one outcome:

- `env-source-already-set` — a value is on record → nothing written (never overwritten).
- `env-source-no-candidate` — no bootstrap script found → nothing written.
- `env-source-recorded: <path>` — exactly one candidate found (or a disambiguated choice supplied) → recorded silently.
- `env-source-failed: <reason>` (exit 1) — the settings file cannot be read or the write did not land; the file is as it was. Relay the reason verbatim.
- `env-source-multiple: <a>,<b>[,…]` — several candidates found → the phase wrote nothing. Ask which to record:

  ```
  Context (print before asking):
  - Where: /lazy-python.install · Step 7 — Record python.env_source when a project env script is present; target <settings-root>/.claude/lazy.settings.json
  - Found: python.env_source not on record; phase6 found <N> candidate bootstrap scripts: <a>, <b>[, …]
  - Why asking: chk-py / tst-py source exactly one script after the venv activates, and nothing distinguishes the candidates
  - Answers: `<candidate>` — recorded as python.env_source now, sourced by every chk-py / tst-py run, never re-asked; `skip` — nothing written, outcome env-source-skipped-per-user-choice, asked again on the next run while several candidates remain
  AskUserQuestion: header "env_source", question "Which script should chk-py / tst-py source as python.env_source in <settings-root>/.claude/lazy.settings.json?", one option per candidate plus `skip`, each with the description above.
  ```

  On a chosen candidate, re-run phase6 with it so the value is recorded:

  ```
  Bash(LAZY_PYTHON_ENV_SOURCE=<chosen> "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase6 <settings-root>)
  ```

  On `skip`, write nothing.

The zero- and single-candidate paths are silent; the only prompt this step can raise is the multiple-candidate disambiguation.

Outcome: `env-source-already-set` / `env-source-no-candidate` / `env-source-recorded:<path>` / `env-source-skipped-per-user-choice` / `env-source-failed`.

## Step 7.5: Seed agent-model tiers

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group with every `lazycortex-python:` subagent the core tier table lists. The step is here so the expert runtime and interactive dispatch resolve a model for this plugin's agents; scope is `project` because lazycortex-python is per-repo tooling (see "Decisions are remembered" above). `<core-cli>` is the file Step 6 resolved.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-python --scope project --cwd <repo-root>)
```

The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Fold the `entries` lines into the Report; on a refusal relay its `message` and write no seed lines. `no-entries` is reported plainly (a maintainer must extend `default-tiers.json`), not an abort.

Outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Step 7.6: Register the code-reviewer expert

Register `lazy-python.code-reviewer` as an expert in `<consumer>/.claude/lazy.settings.json` so the review phase is dispatchable from the expert runtime as well as from `chk-py review`.

The entry never overwrites a value the operator set, and it completes the install-managed fields an older run left out — `agent` and `aspects` point at artifacts this plugin ships, so a stale or missing pointer is the plugin's to correct, per the File-sync policy's install-managed-value rule. A key merely being present is not proof the entry is whole: an entry that is `{}`, or one whose `agent` names an agent this plugin no longer ships, resolves to nothing at dispatch time.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase7 <repo-root>)
```

Outcome: `expert-registered: python.code-reviewer` (added), `expert-refreshed: python.code-reviewer` (install-managed field completed or corrected), `expert-already-registered` (entry whole, left untouched), or `expert-failed: <reason>` (exit 1 — the settings file cannot be read or the write did not land, and the file is as it was; relay the reason verbatim).

## Step 7.7: Carry the project venv into job worktrees

A daemon job of an expert with `workspace: branch` runs in a fresh git worktree that holds only tracked files, so a gitignored venv inside the checkout is missing there and `chk-py` / `tst-py` break inside the job. The core setting `daemon.git.worktree_links` lists the repo-relative paths every job worktree carries from the checkout as links. This step lists the project venv there when it lies inside the checkout; a venv at an absolute path outside the checkout needs nothing, because each worktree's own `pyproject.toml` already points at it. A relative venv path that climbs out of the checkout (`../venvs/proj`) is out of reach: each worktree resolves it against its own root, and `worktree_links` carries no path outside the repository.

Run the venv reader's `worktree-link` command, which resolves the venv by the runners' own rule (`[tool.lazy-python].venv` from `pyproject.toml`, `~` expanded, a relative value resolved against `<repo-root>`, else `<repo-root>/.venv`):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/venv_spec.py" worktree-link <repo-root>)
```

It prints one line:

- `worktree-link: <rel>` — the venv lies inside the checkout at `<rel>`. Add it through the core verb, with the `<core-cli>` Step 6 resolved:

  ```
  Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> worktree-links-add <rel> --cwd <repo-root>)
  ```

  The verb prints one JSON line whose `status` is `added` (the path joined the list), `present` (already listed, file untouched) or `error` (exit 1, with a `message`, nothing written). Relay an `error` message verbatim.
- `worktree-link-none: <reason>` — the venv lies at an absolute path outside the checkout; nothing is written.
- `worktree-link-unreachable: <reason>` — the venv is a relative path outside the checkout; nothing is written. Report it as `[WARN]` with the fix the line names: make `[tool.lazy-python].venv` in `<repo-root>/pyproject.toml` an absolute path.
- `worktree-link-failed: <reason>` (exit 1) — `pyproject.toml` does not parse; nothing is written. Relay the reason verbatim.

Outcome: `worktree-link-added: <rel>` / `worktree-link-already-present: <rel>` / `worktree-link-not-needed` / `worktree-link-unreachable` (`[WARN]`, fix: an absolute `[tool.lazy-python].venv`) / `worktree-link-failed`.

## Step 7.8: Bring the project venv up to date

A daemon job never sets up or repairs its environment: inside a job the runners fail on a missing or stale venv and the job stops. So every install run brings the venv up to date here. Freshness follows the runners' own rule — the checker tools are present and the venv's `.lazy-python-cfg` stamp matches the current requirement inputs of `pyproject.toml`; a fresh venv is left untouched, a missing or stale one is created or updated with `cfg-py`'s logic and stamped. The phase then reads the repository's `daemon.run_here` gate through the core `daemon-run-here` verb: when this host's daemon runs in another checkout whose venv is a different path, that venv is brought up to date the same way.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install_phases.py" phase8 <repo-root>)
```

It prints one JSON receipt: `project` carries `root`, `venv`, `state` (`fresh` / `configured` / `failed`) and `detail`; `daemon` carries `gate`, `checkout`, `venv`, `state` (`fresh` / `configured` / `failed`, or `shared` — the same venv as the project's, `missing` — the gate names a checkout not on disk, `same` — the daemon runs in this checkout, `none` — no daemon checkout on this host) and `detail`. Exit 1 means a refresh failed or the daemon checkout could not be determined; relay every non-empty `detail` verbatim, and never report the step as done on exit 1.

Outcome: `venv-fresh` / `venv-configured` / `venv-refresh-failed` for the project, then `daemon-venv-<state>` for the daemon checkout (`daemon-venv-missing` and `daemon-venv-failed` are `[WARN]` with the `detail`).

## Step 7.9: Point the project venv's bytecode at the cache

Python writes bytecode into `__pycache__/` next to the code unless a bytecode prefix is set, and a call with `-I` ignores `PYTHONPYCACHEPREFIX`. A `.pth` file in the venv's `site-packages` sets the prefix at every start of the venv's interpreter, whatever the environment: when no prefix is set yet, it becomes `${XDG_CACHE_HOME:-$HOME/.cache}/python-bytecode`. A prefix already set is kept. `cfg-py` writes the same file whenever it configures the venv; this step brings it into a venv configured before.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-python" venv-bytecode --cwd <repo-root>)
```

It prints one JSON object, `{"venv": <path>, "state": <state>}`; exit 2 means the project's `pyproject.toml` could not be read, and its stderr names the cause.

Outcome: `pth-installed` / `pth-unchanged` / `pth-refreshed`, `pth-no-venv` (no venv yet; `cfg-py` writes the file when it creates one), or `pth-failed` on exit 2 (`[WARN]` with the stderr line).

## Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

## Failure modes

- **An install-phase call exits 2 naming the path it was given** — `<repo-root>` was relative, missing, a subdirectory of a checkout, or outside git without `--outside-git` → resolve `<repo-root>` again as Step 1 says and re-run; nothing was written.
- **`/lazy-python.install` aborts at Step 1 with an `error` saying the plugin carries no rule file** — `${CLAUDE_PLUGIN_ROOT}` is unset or points at a path with no `rules/lazy-python.*.md` files → ensure the plugin is installed and enabled (`/plugin update lazycortex-python@lazycortex`), then re-run.
- **Step 4 reports `pyproject-failed`** — the `pyproject.toml` write did not land (a read-only file or directory) → make it writable and re-run; the file was left as it was.
- **Step 1: target rule file is read-only** — consumer's `.claude/rules/lazy-python.*.md` is write-protected → unlock the file and re-run; the mirror always overwrites.
- **Step 2: wrapper template missing** — `${CLAUDE_PLUGIN_ROOT}/templates/{cfg,chk,tst,prf}-wrapper.sh` absent from the plugin cache → run `/plugin update lazycortex-python@lazycortex` to restore templates, then re-run.
- **Step 7.7 reports `worktree-link-failed`** — `<repo-root>/pyproject.toml` is not valid TOML, so the venv location is unknown → fix the file and re-run.
- **Step 7.8 reports `venv-refresh-failed`** — `cfg-py` could not create or update the venv (no `uv` on `PATH`, a package that does not install, or protected mode); the `detail` carries its output → fix what it names, then re-run `/lazy-python.install` or `cfg-py`.
- **Step 7.8 reports `daemon-venv-missing`** — `daemon.run_here` names a checkout on this host that is not on disk → clone the daemon checkout there, or point the gate at the right path with `daemon-run-here set --on` from that checkout.
- **Step 7.7: `worktree-links-add` answers `error`** — `daemon.git.worktree_links` in `.claude/lazy.settings.json` is not a list, or `daemon.git` is not an object → make it a list of repo-relative paths by hand, then re-run.
