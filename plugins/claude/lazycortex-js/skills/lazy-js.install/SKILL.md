---
name: lazy-js.install
description: "Run when the operator asks to set up JavaScript tooling in a repo, after a lazycortex-js update, when `chk-js` / `tst-js` aren't on hand in a repo that should have them, or when `/lazy-js.audit` reports missing rules, wrappers, project config, or overlay guidelines."
allowed-tools: Bash, Read, Edit, Write, Glob, Grep, AskUserQuestion, Agent
dirty-tree-waiver: "writes rule mirrors, cli/ wrappers, project config, overlay stubs and lazy.settings.json entries into the consumer's tree — the operator reviews what install wrote and commits it"
user-invocable: true
---
# Install lazycortex-js

Idempotent and quiet install. Mirrors the four plugin rules into `.claude/rules/`, deploys the `cfg-js` / `chk-js` / `tst-js` / `prf-js` wrappers, the plugin locator they run and the shared ESLint and TypeScript base configs into `cli/`, creates or completes `package.json` (checker tools, Node requirement, the `lazy-js` settings — including `pch` when a JetBrains IDE is present) and creates `eslint.config.mjs` and `tsconfig.json` when the project has none, scaffolds project-overlay guideline stubs, syncs the scaffold templates, records `js.env_source` when the repo ships an env-bootstrap script, lists `node_modules` in `daemon.git.worktree_links` so isolated job worktrees reach it, and brings the project's `node_modules` — and that of the checkout this host's daemon runs in — up to date. Every file it writes follows the File-sync policy below — plugin-owned mirrors are refreshed from the shipped source without asking; consumer-owned config gains what it lacks and keeps every value it carries. It asks the user almost nothing: install scope and `pch` enablement are derived, and it never touches `CLAUDE.md`; the only prompt is disambiguating multiple `env_source` candidates in Step 7. The Python interpreter the tooling runs under is resolved by `/lazy-core.install` and not re-probed here. Safe to re-run after every plugin update.

The PostToolUse check-style hook auto-registers from the plugin's `hooks/hooks.json` when the plugin is enabled — no install step writes to the consumer's settings.json.

## Execution discipline (MANDATORY — read before any action)

This skill has 12 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Mirror plugin rules into .claude/rules/`
   - `Step 2 — Deploy cfg-js, chk-js, tst-js, prf-js and the base configs into cli/ and ensure node_modules gitignored`
   - `Step 2b — Install ~/.local/bin/cfg-js, chk-js, tst-js and prf-js`
   - `Step 3 — Detect JetBrains inspect.sh prerequisite`
   - `Step 4 — Bootstrap package.json and the project config files (pch gated on inspect.sh presence)`
   - `Step 5 — Scaffold project overlay guidelines under docs/guidelines/js/`
   - `Step 6 — Sync scaffold templates via scaffold sync-plugin`
   - `Step 7 — Record js.env_source when a project env script is present`
   - `Step 7.5 — Seed agent-model tiers`
   - `Step 7.6 — Register the code-reviewer expert`
   - `Step 7.7 — Carry node_modules into job worktrees`
   - `Step 7.8 — Bring node_modules up to date`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`installed`, `unchanged`, `merged`, `refreshed`, `already-present`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Decisions are remembered, never re-asked

This skill is **idempotent and quiet on re-run**. Every choice it makes is read first and honoured silently — the user is asked again only when nothing is on record yet.

- **Plugin enabled = full functionality.** An enabled plugin installs its whole surface. There is no per-file "install this?" prompt and no per-artifact opt-in — wanting the plugin means wanting its rules, wrappers, checker stack, overlays, and templates.
- **Install scope is not asked.** lazycortex-js is per-repo tooling — the rule mirror, wrappers, checker stack, and overlays all land under `<repo-root>` regardless of where the plugin is enabled, so there is no user-vs-project branch to resolve here.
- **This skill asks the user almost nothing.** It does not touch `CLAUDE.md` (the plugin rules load from `.claude/rules/` regardless, so a pointer would be redundant). Everything is derived: install scope (above), and `pch` (JetBrains offline inspections) follows `inspect.sh` presence — Step 3 probes for it, Step 4 writes the `pch` settings when it is found and omits them otherwise, with no prompt and no persisted flag. Only one `AskUserQuestion` can ever fire: in Step 7, the disambiguation prompt when **more than one** `js.env_source` candidate script is present. Zero or one candidate is handled silently; a recorded value is never re-asked.

The Python interpreter floor is owned by `/lazy-core.install`. This skill MUST NOT re-probe it. Node and npm are checked by the runners themselves, which abort with one line naming the missing tool.

## File-sync policy (applies to every file this skill writes)

Two classes of file, two policies. Which applies follows from who owns the bytes, never from how large the diff is.

**Install-managed mirrors** — the four plugin rules, the `cfg-js` / `chk-js` / `tst-js` / `prf-js` wrappers, `cli/cortex/lazy_js_locator.py`, the base configs `cli/eslint/lazy-js-base.mjs` and `cli/tsconfig/lazy-js-base.json`, and the scaffold templates: files copied verbatim out of the plugin. The plugin owns them end to end; a consumer who wants different content authors **their own** rule file, adds rules after the base in their own `eslint.config.mjs` / `tsconfig.json`, or registers a `_local` scaffold entry, so a target that differs from the shipped source is a stale copy by construction. Absent → copy (`installed`); byte-identical → nothing (`unchanged`); different → overwrite from the source (`refreshed`). No diff preview, no merge, no question. A no-longer-shipped rule (orphan) is left in place silently — this skill never deletes consumer files. The verdict comes from a byte comparison plus a post-write re-check, never from reading the two files and judging.

**Consumer-owned config** — `package.json`, `eslint.config.mjs`, `tsconfig.json`, the `docs/guidelines/js/*.md` overlays, `.gitignore`, `lazy.settings.json`: files the consumer routinely edits, where this skill only contributes what is missing. Add what is missing (always silent), leave what is there byte-for-byte, and ask nothing. A value the consumer set always stands, also where it differs from the shipped one:

- A checker tool the consumer pinned at another version than the shipped one → the pin stands; Step 4 reports it `kept-local` with both versions.
- A file or a section that cannot be completed without guessing at its layout (a `package.json` that is not a JSON object, a key that holds a value of another shape) → nothing is written there; Step 4 reports it `manual-edit` and names the edit in `manual_edits` for the operator to make.
- An existing `eslint.config.mjs`, `tsconfig.json` or overlay file → never compared and never written, whatever it holds.

## Step 1 — Mirror plugin rules into .claude/rules/

**Resolve the project root (`<repo-root>`) first**, by run kind — every phase, `<core-cli>` and every verb below use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` or use `${CLAUDE_PROJECT_DIR}` — a dispatched agent's Bash cwd and project dir are the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `Bash(git rev-parse --show-toplevel)`.
3. Not in a git repo: fall back to the absolute path `Bash(pwd)` prints — but warn the user.

Every call of `js_install_phases.py` takes `<repo-root>` as an absolute path. Outside a git repository each such call carries `--outside-git` after the path; the script refuses with exit 2, and writes nothing, a path that is relative, does not exist, sits outside git without that flag, or is a subdirectory of a checkout rather than its root. `phase6` takes `<settings-root>` instead, which may be any directory inside the checkout.

Then resolve `<settings-root>`, the directory whose `.claude/lazy.settings.json` the runners read the `js` section from — the nearest one from the start upward within its checkout, the checkout's root when none is nearer: a headless run takes `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_locator.py" settings-root --start <repo-root>)`, an interactive run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_locator.py" settings-root)`. Only Step 7 uses it; the sections the daemon reads (`experts`, `agent_models`, `daemon`) stay at `<repo-root>`.

Mirror every rule file shipped under `${CLAUDE_PLUGIN_ROOT}/rules/` into `<consumer>/.claude/rules/`. References, checkers, skills, agents, hooks, and templates stay in the plugin and are read from `${CLAUDE_PLUGIN_ROOT}/...` — only rules ship into the consumer's session-loaded set.

The rules are install-managed mirrors, so the **File-sync policy** applies: absent → copy, identical → nothing, different → overwrite. Consumers are not meant to hand-edit the mirrored files (`/lazy-js.audit` check 1 flags drift), and a mirror that drifted is a stale copy, not a customisation.

`phase1` is the whole step — it enumerates the shipped rules itself, byte-compares each against its target, overwrites the stale ones, and re-reads every write to confirm it landed. Run it unconditionally; there is nothing here to judge and nothing to hand-merge:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase1 <repo-root>)
```

It prints a JSON receipt whose `rules` maps each rule to its state and exits non-zero when any write failed to verify. A plugin tree that carries no rule to mirror is a broken install, never an empty one: the receipt then has an empty `rules` and an `error` naming the directory searched, and the phase exits 1 — stop the run there (see Failure modes). Quote the receipt in the report — an `already-current` claim with no receipt behind it is a reporting defect.

Outcome per rule: `installed` (absent → copied) / `unchanged` (byte-identical) / `refreshed` (stale → overwritten) / `failed` (write did not verify).

## Step 2 — Deploy cfg-js, chk-js, tst-js, prf-js and the base configs into cli/ and ensure node_modules gitignored

Seven files are copied verbatim into `<consumer>/cli/`: the wrapper templates `cfg-wrapper.sh`, `chk-wrapper.sh`, `tst-wrapper.sh` and `prf-wrapper.sh` as `cli/cfg-js`, `cli/chk-js`, `cli/tst-js` and `cli/prf-js`; `${CLAUDE_PLUGIN_ROOT}/bin/js_locator.py` as `cli/cortex/lazy_js_locator.py`; and the shipped rule sets `templates/eslint-base.config.mjs` and `templates/tsconfig-base.json` as `cli/eslint/lazy-js-base.mjs` and `cli/tsconfig/lazy-js-base.json` — the files the consumer's own `eslint.config.mjs` and `tsconfig.json` build on by that relative path. **Substitute nothing.** The templates are path-agnostic by design: the wrappers resolve the active plugin install at exec time through that locator — the exported plugin directories, then the install recorded for this repository or the whole user, never another project's — so a wrapper keeps working after the next `/plugin update`, and a miss stops the run with the locator's error naming every place searched. Baking an absolute path — which necessarily carries a plugin version — into the consumer's tracked `cli/` pins it to a directory that the next update deletes. Then the phase ensures the consumer's `.gitignore` ignores `node_modules`: it reads `<consumer>/.gitignore` (creating it if absent) and appends `node_modules` — no trailing slash, so a `node_modules` that is a symbolic link, as in a daemon job worktree, is ignored too — only when no line already spells it (`node_modules`, `/node_modules`). A line an earlier install wrote as `node_modules/` (or `/node_modules/`) ignores a directory only: the phase drops its trailing slash where it stands and changes nothing else in the file. Idempotent.

After this step `bash ./cli/cfg-js`, `bash ./cli/chk-js`, `bash ./cli/tst-js` and `bash ./cli/prf-js` work from the repo root; the wrappers carry no exec bit on purpose (see `lazy-core.skill-writing § 12`).

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase2 <repo-root>)
```

The seven files are install-managed mirrors of plugin sources, not consumer-authored. `phase2` writes a file only when it is absent or its bytes differ from the shipped source, so a re-run over current copies touches nothing and a stale copy is replaced. The `.gitignore` append is consumer-owned config and idempotent.

The phase prints one JSON receipt: `wrappers` maps each of the seven target names to `installed`, `unchanged`, `refreshed` or `failed`, and `gitignore` is `ensured` when the line was appended or a directory-only line was rewritten, `already-present` when the file already ignored the modules, or `failed`. A written copy is read back; one that does not hold the shipped bytes is `failed`, and the phase exits 1.

Outcome: `wrappers: <N> installed, <M> refreshed, <K> unchanged + gitignore-<ensured|already-present>`, the counts taken from the receipt; `failed: <names>` when any copy, or the ignore line, is `failed`.

## Step 2b — Install ~/.local/bin/cfg-js, chk-js, tst-js and prf-js

Deploys the human-facing wrappers — the only files this plugin ever marks executable, since they live outside every vault and no mode-blind git client can strip the bit on them. Each finds the nearest repo `cli/` wrapper of the same name from the caller's directory and runs it through `bash`, so typing `cfg-js` / `chk-js` / `tst-js` / `prf-js` works from anywhere under a repo that has run Step 2, once `~/.local/bin` is on `$PATH`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase2b <repo-root>)
```

Quote the printed receipt in the report. Then check `command -v chk-js` — if it fails, `~/.local/bin` is not on the operator's `$PATH`; report **path-warning** and note that they need to add it themselves (this skill never edits shell rc files).

Outcome: the receipt's per-wrapper state (`installed` / `unchanged` / `refreshed` / `failed`), plus `path-warning` when `command -v chk-js` fails after install.

## Step 3 — Detect JetBrains inspect.sh prerequisite

`pch` (JetBrains offline inspections, `chk-js pch`) runs a headless IDE through `inspect.sh` and is meaningless without it. Probe for `inspect.sh` **first**, so the `pch` decision in Step 4 is gated on the IDE actually being present. The probe is the one `chk-js pch` and `/lazy-js.audit` check 6 use: a `WEBSTORM_HOME` / `PYCHARM_HOME` that holds the launcher, else a WebStorm or PyCharm installed in the applications folders. This step emits status only; it installs and modifies nothing, and never prompts.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase4 <repo-root>)
```

It prints one line that starts with `pch-ready` or `pch-missing-inspect-sh`. Hold the result as `<inspect_present>`: `pch-ready` → `True` (the line names the `inspect.sh` found); `pch-missing-inspect-sh` → `False`.

Outcome: `pch-ready` or `pch-missing-inspect-sh`.

## Step 4 — Bootstrap package.json and the project config files (pch gated on inspect.sh presence)

Completes the consumer's `package.json` from `${CLAUDE_PLUGIN_ROOT}/templates/package-defaults.json` under the **File-sync policy**'s consumer-owned-config half. A repo without `package.json` gets a complete one (`name`, `"private": true`, `"type": "module"`, the checker tools as `devDependencies`, the Node requirement, the `lazy-js` settings). An existing one gains only what it lacks — a checker tool `devDependencies` does not list, the Node requirement when `engines` names none, a key the `lazy-js` settings object or its `jscf` object does not carry — and no value already there is changed. The same phase creates `eslint.config.mjs` and `tsconfig.json` at the root from the shipped templates `eslint-project.mjs.template` and `tsconfig-project.json` when the project has none, and never touches one it has.

The `pch` settings are **fully derived from `<inspect_present>`** (Step 3) — no question, no persisted flag:

- **`<inspect_present>` is `True`** → write the `pch` settings too. State `+pch-enabled`.
- **`<inspect_present>` is `False`** → leave them out; the next run re-derives if an IDE is installed later. State `+pch-skipped-no-inspect-sh`.

Run phase3, setting `LAZY_JS_ENABLE_PCH` only when `<inspect_present>` is `True`:

```
Bash(LAZY_JS_ENABLE_PCH=1 "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase3 <repo-root>)
```

and without the variable otherwise:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase3 <repo-root>)
```

phase3 writes no edit it cannot make safely and names it in the receipt instead. A `package.json` that is not valid JSON, or whose top level is not an object, is left untouched and no config file is created: every item comes back `manual-edit` or `skipped`, with one `manual_edits` note naming the cause.

phase3 prints one JSON receipt: `package` — the file as a whole (`installed`, `extended`, `unchanged`, `manual-edit` or `failed`); `devDependencies` — each checker tool as `installed`, `unchanged`, `kept-local` or `manual-edit`; `kept_local` — for each `kept-local` tool its `local` and `shipped` versions; `engines` — the Node requirement's outcome; `settings` — each `lazy-js` key as `installed`, `extended`, `unchanged` or `manual-edit`; `files` — `eslint.config.mjs` and `tsconfig.json` as `installed`, `unchanged`, `skipped` or `failed`; `type` — the module type the file declares, or null; and `manual_edits`. Exit 1 means a write did not land. Quote the receipt in the report, and relay every `manual_edits` entry to the operator verbatim in the Report; never apply it yourself.

A `kept-local` tool is a checker tool the consumer pinned — in `devDependencies` or `dependencies` — at another version than the shipped one. The pin stands: nothing is asked and nothing is changed. Report each one with its `local` and `shipped` versions from `kept_local`, so the operator sees the difference.

When `type` is not `module`, report it as a note: the canon's sources are ES modules, and the phase never changes a declared module type.

Outcome: `package-bootstrapped` when `package` is `installed` or `extended`, or a config file is `installed`; `package-already-complete` when every item is `unchanged`; `package-manual-edit` when `package` is `manual-edit`; `package-failed` on exit 1 — suffixed `+pch-enabled` / `+pch-skipped-no-inspect-sh`, `+kept-local` when a tool stayed at the consumer's version, and `+manual-edit` when `manual_edits` is not empty.

## Step 5 — Scaffold project overlay guidelines under docs/guidelines/js/

Creates stub overlay files (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`) under `<consumer>/docs/guidelines/js/`, all under the **File-sync policy**'s consumer-owned-config half: absent → write silently; present → left untouched silently (the consumer's file is authoritative). This step never asks. The domain-groups dictionary `domain-groups.md` is NOT seeded here — it is a language-neutral project registry owned by the wiki plugin's domain tooling; the wiki plugin's `/lazy-wiki.knowledge-sweep` builds it when the repo adopts markers before a dictionary exists.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase5 <repo-root>)
```

phase5 prints one JSON receipt: `{"phase": "phase5", "overlays": {<file>: <state>}}`, the state `installed` (stub written), `unchanged` (the file already existed and was left alone) or `failed` (the write did not land; exit 1). Quote it in the report.

Outcome: `overlay-created-N` (where `N` is the count of `installed` overlays) when at least one was scaffolded; `overlay-already-present` when every overlay is `unchanged`; `overlay-failed` on exit 1.

## Step 6 — Sync scaffold templates via scaffold sync-plugin

The `scaffold sync-plugin` verb copies this plugin's authoring templates into the consumer and registers them in the scaffold registry, asking nothing. The step is here so `lazy-core.scaffold` matches new JavaScript files against the consumer-local copies of the templates (`js/js-template.js` for a source file, `js/test-template.test.js.template` for a test file, `js/index-template.js` for a directory's `index.js`, whose glob `**/index.js` outranks the general one by its wildcard-free segment). No template answers a `.cjs` file: a CommonJS file exists only where a tool forces one and has no canon module structure to start from.

Resolve `<core-cli>`, the core plugin's `bin/lazycortex-core` file: when this repo authors the plugin itself (`plugins/claude/lazycortex-core/.claude-plugin/plugin.json` exists) that is `<repo-root>/plugins/claude/lazycortex-core/bin/lazycortex-core`; otherwise `Read` `$HOME/.claude/plugins/installed_plugins.json` and take `<installPath>/bin/lazycortex-core` from the highest-`version` `lazycortex-core@lazycortex` record this repo may use — `scope: user`, or `scope: project` / `local` whose `projectPath` is this repo's main checkout (the first `worktree` line of `git worktree list --porcelain`); another project's record is never used, even a newer one, and the plugin cache is never walked. Every verb runs through the interpreter because the file carries no exec bit. Then resolve this plugin's own `<installPath>` — what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-js --cwd <repo-root>` prints. The scope is always `project`: this plugin installs per repository, so the scaffold registry and the template copies land under `<repo-root>/.claude/` wherever the plugin is enabled, which is also where `/lazy-js.audit` check 8 reads the registry. Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold sync-plugin --plugin lazycortex-js --install-path <installPath> --scope project --cwd <repo-root>)
```

The verb prints one JSON line: its `templates` array carries one copy state per template (`installed` / `unchanged` / `refreshed` / `protected` / `failed`) and its `status` is the registry outcome (`registered` / `unchanged` / `created-and-registered` / `none` / `collision` / `error`). Exit 3 means a template write did not verify — the `failed` array names it.

Outcome: one line per `templates` entry (`<group>/<file>: <state>`), then the `status` value. The step succeeded only when that `status` came back from the verb; never report the sync without its reply.

## Step 7 — Record js.env_source when a project env script is present

This step writes the key `js.env_source` to `<settings-root>/.claude/lazy.settings.json` when the repo ships a recognised bootstrap script, and never overwrites a value already on record. The key holds a path relative to `<settings-root>` and names a shell script that `chk-js` / `tst-js` source before a checker runs — so a repo that bootstraps its environment (secret paths, provider credentials) from its own wrapper keeps working under the plugin runners.

Run phase6:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase6 <settings-root>)
```

The phase reads the current value and probes the candidate scripts (`cli/env`, `.env.sh`, `scripts/env.sh`), then emits one outcome:

- `env-source-already-set` — a value is on record → nothing written (never overwritten).
- `env-source-no-candidate` — no bootstrap script found → nothing written.
- `env-source-recorded: <path>` — exactly one candidate found (or a disambiguated choice supplied) → recorded silently.
- `env-source-failed: <reason>` (exit 1) — the settings file cannot be read or the write did not land; relay the reason verbatim.
- `env-source-multiple: <a>,<b>[,…]` — several candidates found → the phase wrote nothing. Ask which to record:

  ```
  Context (print before asking):
  - Where: /lazy-js.install · Step 7 — Record js.env_source when a project env script is present; target <settings-root>/.claude/lazy.settings.json
  - Found: js.env_source not on record; phase6 found <N> candidate bootstrap scripts: <a>, <b>[, …]
  - Why asking: chk-js / tst-js source exactly one script before a checker runs, and nothing distinguishes the candidates
  - Answers: `<candidate>` — recorded as js.env_source now, sourced by every chk-js / tst-js run, never re-asked; `skip` — nothing written, outcome env-source-skipped-per-user-choice, asked again on the next run while several candidates remain
  AskUserQuestion: header "env_source", question "Which script should chk-js / tst-js source as js.env_source in <settings-root>/.claude/lazy.settings.json?", one option per candidate plus `skip`, each with the description above.
  ```

  On a chosen candidate, re-run phase6 with it so the value is recorded:

  ```
  Bash(LAZY_JS_ENV_SOURCE=<chosen> "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase6 <settings-root>)
  ```

  On `skip`, write nothing.

The zero- and single-candidate paths are silent; the only prompt this step can raise is the multiple-candidate disambiguation.

Outcome: `env-source-already-set` / `env-source-no-candidate` / `env-source-recorded:<path>` / `env-source-skipped-per-user-choice` / `env-source-failed`.

## Step 7.5 — Seed agent-model tiers

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group with every `lazycortex-js:` subagent the core tier table lists. The step is here so the expert runtime and interactive dispatch resolve a model for this plugin's agents; scope is `project` because lazycortex-js is per-repo tooling (see "Decisions are remembered" above). `<core-cli>` is the file Step 6 resolved.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-js --scope project --cwd <repo-root>)
```

The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Fold the `entries` lines into the Report; on a refusal relay its `message` and write no seed lines. `no-entries` is reported plainly (the core tier table lists no agent of this plugin), not an abort.

Outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Step 7.6 — Register the code-reviewer expert

Register `lazy-js.code-reviewer` as the expert `js.code-reviewer` in `<consumer>/.claude/lazy.settings.json` so the review phase is dispatchable from the expert runtime as well as from `chk-js review`.

The entry never overwrites a value the operator set, and it completes the install-managed fields an older run left out — `agent` and `aspects` point at artifacts this plugin ships, so a stale or missing pointer is the plugin's to correct. A key merely being present is not proof the entry is whole: an entry that is `{}`, or one whose `agent` names an agent this plugin no longer ships, resolves to nothing at dispatch time.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase7 <repo-root>)
```

Outcome: `expert-registered: js.code-reviewer` (added), `expert-refreshed: js.code-reviewer` (install-managed field completed or corrected), `expert-already-registered` (entry whole, left untouched), or `expert-failed: <reason>` (exit 1 — the settings file cannot be read or the write did not land; relay the reason verbatim).

## Step 7.7 — Carry node_modules into job worktrees

A daemon job of an expert with `workspace: branch` runs in a fresh git worktree that holds only tracked files, so the gitignored `node_modules` at the checkout root is missing there and `chk-js` / `tst-js` break inside the job. The core setting `daemon.git.worktree_links` lists the repo-relative paths every job worktree carries from the checkout as links. This step lists `node_modules` there.

Run the modules reader's `worktree-link` command:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/modules_spec.py" worktree-link <repo-root>)
```

It prints one line:

- `worktree-link: <rel>` — the project-relative path of `node_modules`. Add it through the core verb, with the `<core-cli>` Step 6 resolved:

  ```
  Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> worktree-links-add <rel> --cwd <repo-root>)
  ```

  The verb prints one JSON line whose `status` is `added` (the path joined the list), `present` (already listed, file untouched) or `error` (exit 1, with a `message`, nothing written). Relay an `error` message verbatim.
- `worktree-link-failed: <reason>` (exit 1) — `package.json` does not parse; nothing is written. Relay the reason verbatim.

The line has exactly these two forms: `node_modules` always sits at the project root, so there is no case of a path outside the checkout.

Outcome: `worktree-link-added: <rel>` / `worktree-link-already-present: <rel>` / `worktree-link-failed`.

## Step 7.8 — Bring node_modules up to date

A daemon job never sets up or repairs its environment: inside a job the runners fail on a missing or unusable `node_modules` and the job stops. So every install run brings it up to date here, by the stricter rule of `cfg-js --if-stale`: `node_modules` is fresh when the checker tools are present and the `node_modules/.lazy-js-cfg` stamp matches the current requirement inputs (the dependency fields of `package.json`, the lock file, the Node version files, the tool list); a fresh `node_modules` is left untouched, a missing or stale one is installed with `cfg-js`'s logic and stamped. The runners themselves never read the stamp — they use any `node_modules` that meets the declared requirements — so a stale stamp alone never stops a job. The phase then reads the repository's `daemon.run_here` gate through the core `daemon-run-here` verb: when this host's daemon runs in another checkout, that checkout's `node_modules` is brought up to date the same way.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_install_phases.py" phase8 <repo-root>)
```

It prints one JSON receipt: `project` carries `root`, `modules`, `state` (`fresh` / `configured` / `failed`) and `detail`; `daemon` carries `gate`, `checkout`, `modules`, `state` (`fresh` / `configured` / `failed`, or `shared` — the same `node_modules` as the project's, `missing` — the gate names a checkout not on disk, `same` — the daemon runs in this checkout, `none` — no daemon checkout on this host) and `detail`. Exit 1 means a refresh failed or the daemon checkout could not be determined; relay every non-empty `detail` verbatim, and never report the step as done on exit 1.

Outcome: `modules-fresh` / `modules-configured` / `modules-refresh-failed` for the project, then `daemon-modules-<state>` for the daemon checkout (`daemon-modules-missing` and `daemon-modules-failed` are `[WARN]` with the `detail`).

## Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

## Failure modes

- **An install-phase call exits 2 naming the path it was given** — `<repo-root>` was relative, missing, a subdirectory of a checkout, or outside git without `--outside-git` → resolve `<repo-root>` again as Step 1 says and re-run; nothing was written.
- **`/lazy-js.install` aborts in Step 1: plugin source not found** — `phase1` exits 1 with an `error` in its receipt because the plugin tree it runs from has no `rules/` directory or no rule file in it (`${CLAUDE_PLUGIN_ROOT}` points at an incomplete tree) → update or reinstall the plugin, `/plugin update lazycortex-js@lazycortex`, then re-run.
- **Step 1: target rule file is read-only** — consumer's `.claude/rules/lazy-js.*.md` is write-protected → unlock the file and re-run; the mirror always overwrites.
- **Step 2: a template is missing** — a wrapper or base-config template is absent from the installed plugin → run `/plugin update lazycortex-js@lazycortex` to restore it, then re-run.
- **Step 4 reports `package-manual-edit`** — `package.json` is not valid JSON, its top level is not an object, or an addition could not be placed without guessing at the file's layout → make the edits the `manual_edits` notes name, then re-run.
- **Step 7.7 reports `worktree-link-failed`** — `<repo-root>/package.json` is not valid JSON → fix the file and re-run.
- **Step 7.7: `worktree-links-add` answers `error`** — `daemon.git.worktree_links` in `.claude/lazy.settings.json` is not a list, or `daemon.git` is not an object → make it a list of repo-relative paths by hand, then re-run.
- **Step 7.8 reports `modules-refresh-failed`** — `cfg-js` could not install `node_modules` (no `node` or `npm` on `PATH`, a Node older than the project's `engines` asks for, a package that does not install, or protected mode); the `detail` carries its output → fix what it names, then re-run `/lazy-js.install` or `cfg-js`.
- **Step 7.8 reports `daemon-modules-missing`** — `daemon.run_here` names a checkout on this host that is not on disk → clone the daemon checkout there, or point the gate at the right path with `daemon-run-here set --on` from that checkout.
