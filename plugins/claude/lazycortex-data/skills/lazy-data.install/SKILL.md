---
name: lazy-data.install
description: "Run when the operator asks to set up data-file checking (YAML, JSON, TOML) in a repo, after a lazycortex-data update, when `chk-data` isn't on hand in a repo that should have it, or when `/lazy-data.audit` reports a missing rule, wrapper, overlay stub, scaffold entry, yamllint or reviewer expert."
allowed-tools: Bash, Read, Glob, Grep, Agent
user-invocable: true
---
# Install lazycortex-data

Idempotent and quiet install. Mirrors the plugin rules into `.claude/rules/`, deploys the `chk-data` wrapper and the plugin locator it runs into `cli/`, installs the `~/.local/bin/chk-data` launcher, scaffolds the overlay guideline stubs, syncs the file templates, installs the pinned yamllint, seeds the model tiers of the plugin's agents, registers the reviewer expert and completes the `[data.dcf]` table of `project.toml`. It asks the operator nothing and never touches `CLAUDE.md`. Safe to re-run after every plugin update.

## Execution discipline (MANDATORY — read before any action)

This skill has 9 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Mirror the plugin rules into .claude/rules/`
   - `Step 2 — Deploy chk-data and the locator into cli/`
   - `Step 3 — Install ~/.local/bin/chk-data`
   - `Step 4 — Scaffold overlay guidelines under docs/guidelines/data/`
   - `Step 5 — Sync scaffold templates via scaffold sync-plugin`
   - `Step 6 — Install the pinned yamllint`
   - `Step 7 — Seed agent-model tiers`
   - `Step 8 — Register the code-reviewer expert`
   - `Step 9 — Bootstrap the [data.dcf] table of project.toml`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`installed`, `unchanged`, `refreshed`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## File-sync policy (applies to every file this skill writes)

- **Install-managed mirrors** — the rules, the `cli/` wrapper, the locator copy, the home launcher and the scaffold templates. The plugin owns them: absent → copy (`installed`); byte-identical → nothing (`unchanged`); different → overwrite from the shipped source (`refreshed`). No diff preview, no question. Each verdict comes from a byte comparison and a read-back of the write, printed in the phase's receipt.
- **Consumer-owned files** — the overlay stubs, `project.toml` and `.claude/lazy.settings.json`. An overlay that is absent is written; one that is present is left byte-for-byte, whatever it holds. In the settings file this skill adds the reviewer expert entry and keeps its `agent` and `aspects` fields current; every other field, entry and section is the operator's and stays as recorded. In `project.toml`, a file other plugins and tools share, this skill adds only the keys of `[data.dcf]` that are missing; a value already there, every other table and every comment stay byte-for-byte, and a file it cannot complete without guessing at its layout is left untouched and reported `manual-edit`.

## Step 1: Mirror the plugin rules into `.claude/rules/`

Resolve `<repo-root>` first; every step uses it:

- The invoking prompt carries `repo=<abs>`: `<repo-root>` is that path.
- Otherwise: `<repo-root>` is what `Bash(git rev-parse --show-toplevel)` prints.
- Outside a git repository: the absolute path `Bash(pwd)` prints, with a warning in the Report.

Every call of `data_install_phases.py` takes `<repo-root>` as an absolute path. Outside a git repository each such call carries `--outside-git` after the path; the script refuses with exit 2, and writes nothing, a path that is relative, does not exist, sits outside git without that flag, or is a subdirectory of a checkout rather than its root.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase1 <repo-root>)
```

It mirrors every rule the plugin ships (`lazy-data.style.md`, `lazy-data.comments.md`), prints one JSON receipt (`phase` `phase1`, `rules` mapping each rule to its state) and exits non-zero when a write did not verify. Quote the receipt in the Report.

Outcome per rule: `installed` / `unchanged` / `refreshed` / `failed`.

## Step 2: Deploy `chk-data` and the locator into `cli/`

Copies `${CLAUDE_PLUGIN_ROOT}/templates/chk-wrapper.sh` to `<repo-root>/cli/chk-data` and `${CLAUDE_PLUGIN_ROOT}/bin/data_locator.py` to `<repo-root>/cli/cortex/lazy_data_locator.py`, verbatim. The wrapper finds the active plugin install at run time through that locator, so it keeps working after a plugin update. It carries no exec bit: the runner is invoked as `bash ./cli/chk-data`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase2 <repo-root>)
```

Outcome: `wrappers: <N> installed, <M> refreshed, <K> unchanged`, the counts taken from the receipt; `failed: <names>` when any copy is `failed`.

## Step 3: Install `~/.local/bin/chk-data`

Deploys the launcher a person types: it walks up from the current directory to the nearest `cli/chk-data` and runs it through `bash`. It is the only file this plugin marks executable, because it lives outside every repository.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase2b <repo-root>)
```

Then run `Bash(command -v chk-data)`. A failure means `~/.local/bin` is not on the operator's `PATH`: report `path-warning`; this skill never edits shell startup files.

Outcome: the receipt's state (`installed` / `unchanged` / `refreshed`), plus `path-warning` when the probe fails.

## Step 4: Scaffold overlay guidelines under `docs/guidelines/data/`

Writes the stubs `yaml_guidelines.md`, `json_guidelines.md` and `toml_guidelines.md` under `<repo-root>/docs/guidelines/data/` where they are absent. An existing file is the consumer's and stays untouched.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase5 <repo-root>)
```

Outcome: `overlay-created-<N>` when at least one stub was written; `overlay-already-present` when every file existed.

## Step 5: Sync scaffold templates via scaffold sync-plugin

The core `scaffold sync-plugin` verb copies this plugin's file templates into the consumer and registers them, so a new data file starts from the canon's skeleton: `yaml-template.yaml` for a `.yaml` or `.yml` file, `json-template.json` for JSON, `jsonc-template.jsonc` for JSONC, `json5-template.json5` for JSON5, `jsonl-template.jsonl` for JSON Lines, `toml-template.toml` for TOML.

Resolve `<core-cli>`, the core plugin's `bin/lazycortex-core` file: when `<repo-root>/plugins/claude/lazycortex-core/.claude-plugin/plugin.json` exists, it is `<repo-root>/plugins/claude/lazycortex-core/bin/lazycortex-core`; otherwise `Read` `$HOME/.claude/plugins/installed_plugins.json` and take `<installPath>/bin/lazycortex-core` from the highest-version `lazycortex-core@lazycortex` record this repo may use — `scope: user`, or `scope: project` / `local` whose `projectPath` is this repo's main checkout. Another project's record is never used, and the plugin cache is never walked. Every verb runs through the interpreter because the file carries no exec bit.

Resolve `<installPath>` of this plugin: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-data --cwd <repo-root>)`.

Resolve `<scope>`, the place the plugin is enabled in, which is derived and never asked: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-data@lazycortex --cwd <repo-root>)` prints `project` or `user`. When it prints `not-installed` — a checkout that runs the plugin from its sources — `<scope>` is `project`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold sync-plugin --plugin lazycortex-data --install-path <installPath> --scope <scope> --cwd <repo-root>)
```

The verb prints one JSON line: its `templates` array carries one copy state per template (`installed` / `unchanged` / `refreshed` / `protected` / `failed`) and its `status` is the registry outcome (`registered` / `unchanged` / `created-and-registered` / `none` / `collision` / `error`). Exit 3 means a template write did not verify.

Outcome: one line per `templates` entry (`<group>/<file>: <state>`), then the `status` value. The step succeeded only when that `status` came back from the verb.

## Step 6: Install the pinned yamllint

The `yml` phase of `chk-data` needs yamllint at the version the plugin pins. This step makes that version a program on `PATH`, so a check run does not fetch it.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase8 <repo-root>)
```

The phase looks for a `yamllint` on `PATH` at the pinned version. When there is none and `uv` is on `PATH`, it runs `uv tool install` for the pinned version, which places `yamllint` in the user's tool directory. In protected mode (`LAZYCORTEX_PROTECTED` set to anything but empty or `0`) it installs nothing and only reports. The receipt's `version` is the pinned version and its `state` is one of:

- `path` — a `yamllint` at the pinned version was already on `PATH`.
- `installed` — the phase installed it and it is on `PATH` now.
- `uvx` — no pinned `yamllint` is on `PATH`, and `chk-data` will run it through `uvx`, which fetches it on demand. After an install attempt this means the user's tool directory is not on `PATH`, or the install failed; the phase relays what `uv` printed.
- `missing` — neither a pinned `yamllint` nor `uvx` is reachable.

Outcome: `yamllint-on-path` / `yamllint-installed` / `yamllint-via-uvx` (`[INFO]`: put the directory `uv tool dir --bin` prints on `PATH`, then re-run) / `yamllint-missing` (`[WARN]`: install `uv`, then re-run; the `dcf` phase works without yamllint).

## Step 7: Seed agent-model tiers

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group with every `lazycortex-data:` subagent the core tier table lists. The step is here so the expert runtime and interactive dispatch resolve a model for this plugin's agents; scope is `project` because the rules, the wrapper and the expert entry of lazycortex-data all land in the repository. `<core-cli>` is the file Step 5 resolved.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-data --scope project --cwd <repo-root>)
```

The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Fold the `entries` lines into the Report; on a refusal relay its `message` and write no seed lines. `no-entries` is reported plainly (a maintainer must extend `default-tiers.json`), not an abort.

Outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Step 8: Register the code-reviewer expert

Registers `lazy-data.code-reviewer` as the expert `data.code-reviewer` in `<repo-root>/.claude/lazy.settings.json`, so the review phase is dispatchable from the expert runtime as well as from `chk-data review`.

The entry never overwrites a value the operator set, and the phase completes the install-managed fields an older run left out: `agent` and `aspects` point at artifacts this plugin ships, so a stale or missing pointer is the plugin's to correct. A settings file that does not parse, or whose `experts` section is not an object, is left byte-for-byte and reported.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase7 <repo-root>)
```

The phase prints one outcome line: `expert-registered: data.code-reviewer` (the entry was added), `expert-refreshed: data.code-reviewer` (an install-managed field was completed or corrected), `expert-already-registered` (the entry was whole, left untouched) or `expert-failed` (the settings file could not be read or written; exit 1).

Outcome: `expert-registered: data.code-reviewer` / `expert-refreshed: data.code-reviewer` / `expert-already-registered` / `expert-failed`.

## Step 9: Bootstrap the `[data.dcf]` table of `project.toml`

`chk-data` reads its settings from the `[data.dcf]` table of the nearest `project.toml`. This step creates `<repo-root>/project.toml` when it is absent and adds every key of `${CLAUDE_PLUGIN_ROOT}/templates/project-defaults.toml` that the table lacks, with the shipped value.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/data_install_phases.py" phase3 <repo-root>)
```

The receipt (`phase` `phase3`) maps `sections` → `data.dcf` to `installed` (the table was added, the file created for it when absent), `extended` (the table gained the keys it lacked), `unchanged` (every key was there), `manual-edit` (the file is not valid TOML, or holds `data` or `data.dcf` in a form a key cannot be added to; nothing was written and `manual_edits` names the edit) or `failed` (the write did not land; exit 1).

Outcome: `project-bootstrapped` when the table is `installed` or `extended`; `project-already-complete` when it is `unchanged`; `project-manual-edit` (relay each `manual_edits` note) / `project-failed`.

## Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

## Failure modes

- **An install-phase call exits 2 naming the path it was given** — `<repo-root>` was relative, missing, a subdirectory of a checkout, or outside git without `--outside-git` → resolve `<repo-root>` again as Step 1 says and re-run; nothing was written.
- **`/lazy-data.install` stops in Step 1 with a missing file under `rules/`** — `${CLAUDE_PLUGIN_ROOT}` points at an incomplete plugin tree → run `/plugin update lazycortex-data@lazycortex`, then re-run.
- **Step 2 reports `failed`** — `<repo-root>/cli/` or a file in it is not writable → fix the permissions and re-run.
- **Step 3 reports `path-warning`** — `~/.local/bin` is not on `PATH` → add it to the shell profile; `bash ./cli/chk-data` works meanwhile.
- **Step 5 exits 3** — a template under `.claude/templates/data/` is write-protected → unlock it and re-run.
- **Step 6 reports `yamllint-via-uvx` after an install attempt** — the directory `uv` installs tools into is not on `PATH` → add the directory `uv tool dir --bin` prints to the shell profile and re-run; `chk-data` works through `uvx` meanwhile.
- **Step 6 reports `yamllint-missing`** — neither a pinned `yamllint` nor `uv` is on `PATH` → install `uv`, then re-run.
- **Step 7 answers `no-entries`** — the core tier table lists no `lazycortex-data:` agent yet → update `lazycortex-core`, then re-run.
- **Step 8 reports `expert-failed`** — `.claude/lazy.settings.json` is not valid JSON, or its `experts` section is not an object → repair the file by hand and re-run.
- **Step 9 reports `project-manual-edit`** — `project.toml` does not parse, or defines `data` or `data.dcf` as an inline table or a value → make the edit the note names by hand and re-run.
