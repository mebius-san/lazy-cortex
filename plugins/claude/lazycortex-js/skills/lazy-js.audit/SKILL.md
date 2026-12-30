---
name: lazy-js.audit
description: "Run when the operator asks whether the JavaScript tooling is wired up correctly, or when it silently isn't working — `chk-js` / `tst-js` missing or failing to launch, the check-style hook never firing, the JavaScript rules absent from `.claude/rules/`, a checker tool not in `node_modules`. Read-only; every finding that asks for an action names its own repair route — most of them a re-run of `/lazy-js.install`."
allowed-tools: Bash, Read, Glob, Grep, Agent
user-invocable: true
---
# Audit lazycortex-js

Read-only health check that walks the 20 invariants the JavaScript surface promises to hold: what the plugin ships, and everything `/lazy-js.install` puts in place. The checks are numbered 1–11, 14, 16–22 and 24: a check that does the same job as a `/lazy-python.audit` check carries that check's number, and a check the Python audit has no counterpart for takes a number the Python audit does not use. Numbers 13, 15 and 23 belong to Python checks with no JavaScript counterpart. Check 12 is retired and its number is not reused. What it verified — a domain-groups dictionary once sources carry `Domain(…)` blocks — is checked for every language by the wiki plugin's `/lazy-wiki.audit`. Each check is a separate sub-process call against `bin/js_audit_checks.py`; the skill aggregates the `{severity, message}` payloads into a single report. Findings are surfaced; nothing is mutated, nothing is written and nothing is asked. Every finding that asks for an action ends with its repair route; an INFO that reports a state needing no action carries none.

The run follows the shared audit shape of the core plugin's reference `lazycortex-core:lazy-core.audit-contract` — the file `references/lazy-core.audit-contract.md` inside the installed `lazycortex-core` — severity vocabulary, finding shape, and the read-only boundary come from there.

Every check prints one JSON line, `{"severity": "<word>", "message": "<what is wrong> — <repair route>"}`, and exits 0 whatever the severity: a check that reports `FAIL` is a finding, not a crash. A file of the project a check cannot read — unreadable, not UTF-8 text, not valid JSON — is a finding too: `WARN`, naming the file and the cause, with the route "fix the file by hand". Exit 2 from `js_audit_checks.py check<N>` is a wrong invocation (a missing argument, an unknown check id) and any other non-zero exit is the check itself crashing — inspect its stderr and re-run that check with valid arguments before judging the surface.

`<repo-root>` in every call below is the root of the repository under audit: the path a headless run was given as `repo=<abs>`, otherwise `${CLAUDE_PROJECT_DIR}`.

## Execution discipline (MANDATORY — read before any action)

This skill has 20 ordered steps, one per check, numbered 1–11, 14, 16–22 and 24. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Check 1 — Rules mirror integrity`
   - `Check 2 — References resolve`
   - `Check 3 — Artifacts present`
   - `Check 4 — Wrappers and mirrors deployed`
   - `Check 5 — Project config`
   - `Check 6 — JetBrains inspect.sh available`
   - `Check 7 — Overlay scaffolding headers`
   - `Check 8 — Scaffold registry entry`
   - `Check 9 — CLAUDE.md pointer`
   - `Check 10 — PostToolUse hook manifest`
   - `Check 11 — Modules state`
   - `Check 14 — Job worktrees reach node_modules`
   - `Check 16 — Code-reviewer expert registered`
   - `Check 17 — Agent model tiers`
   - `Check 18 — node_modules gitignored`
   - `Check 19 — js.env_source script exists`
   - `Check 20 — Node requirement stated`
   - `Check 21 — Seeded checker settings present`
   - `Check 22 — Per-user command wrappers`
   - `Check 24 — Overlay links`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND captured an outcome word for it" — `PASS` / `INFO` / `WARN` / `FAIL` for the check steps.
3. **Do not reach the Report block until the ledger shows every prior task `completed`.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report block is a structural verifier.** Its output MUST contain one line per check above with its severity. A missing line is a bug; do not render the report with gaps.

## Check 1 — Rules mirror integrity

Verify every rule file the plugin ships under `${CLAUDE_PLUGIN_ROOT}/rules/` (`lazy-js.style.md`, `lazy-js.docblocks.md`, `lazy-js.tests.md`, `lazy-js.failing-tests.md`) is present and byte-identical in `<repo-root>/.claude/rules/`. Drift means either a manual edit (the mirrors are plugin-managed) or an interrupted install.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check1 <repo-root>)
```

Outcome: `PASS` / `WARN` (a rule is missing from `<repo-root>/.claude/rules/` → run `/lazy-js.install`) / `FAIL` (a mirrored rule differs from the plugin canon → run `/lazy-js.install`, which overwrites the mirror; or the plugin ships no rules at all → update or reinstall the lazycortex-js plugin).

## Check 2 — References resolve

Verify every `${CLAUDE_PLUGIN_ROOT}/references/lazy-js.*.md` path cited from the mirrored rules in `<repo-root>/.claude/rules/` resolves to an existing file under the plugin's `references/`. A broken pointer means a canon file was renamed or removed without updating the rule body.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check2 <repo-root>)
```

Outcome: `PASS` / `WARN` (`<repo-root>/.claude/rules/` does not exist, or the mirrored rules cite no reference at all → run `/lazy-js.install`) / `FAIL` (a mirrored rule cites a reference path that does not exist in the plugin → update or reinstall the lazycortex-js plugin, then run `/lazy-js.install`).

## Check 3 — Artifacts present

Verify the plugin tree at `${CLAUDE_PLUGIN_ROOT}` carries every artifact the plugin is specified to ship — the manifest, the runners and their helpers, the format checker, the vendored parser, the hook script and its manifest, the wrapper and config templates, the scaffold templates, the references, the rules, the agents, the skills and the help command. A missing artifact means the plugin install is incomplete on this machine.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check3 <repo-root>)
```

Outcome: `PASS` / `FAIL` (the plugin tree is incomplete; the message lists what is missing → update or reinstall the lazycortex-js plugin).

## Check 4 — Wrappers and mirrors deployed

Verify `<repo-root>/cli/cfg-js`, `cli/chk-js`, `cli/tst-js` and `cli/prf-js` exist and open with a shebang, and that the three install-managed mirrors beside them exist and equal their shipped source byte for byte: `cli/cortex/lazy_js_locator.py` (the locator the wrappers find the plugin through), `cli/eslint/lazy-js-base.mjs` and `cli/tsconfig/lazy-js-base.json` (the rule sets the project's own config files build on). A missing file means the install never ran or predates it; a differing mirror means the plugin updated since the last install or the copy was hand-edited.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check4 <repo-root>)
```

Outcome: `PASS` (every wrapper deployed and shebang-led, every mirror present and current) / `WARN` (a wrapper is missing or has no shebang, or a mirror is missing or stale → run `/lazy-js.install`).

## Check 5 — Project config

Verify the project's own config carries what the install sets up: `<repo-root>/package.json` has the `lazy-js` settings object and declares every checker tool the plugin ships, under `devDependencies` or `dependencies` as the install accepts it, and `eslint.config.mjs` and `tsconfig.json` exist at the root and reference their mirrored bases (`cli/eslint/lazy-js-base.mjs`, `cli/tsconfig/lazy-js-base.json`). A tool the project pinned at another version than the shipped one is an observation, never a defect: the project's pin stands.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check5 <repo-root>)
```

Outcome: `PASS` (settings, tools and both config references in place) / `INFO` (the only difference is a tool pinned at another version — no action) / `WARN` (the settings object, a tool, a config file or its base reference is missing → run `/lazy-js.install`) / `FAIL` (`package.json` is absent → run `/lazy-js.install`; `package.json` is not a valid JSON object → fix the file by hand, then run `/lazy-js.install`; the plugin's own defaults file is unreadable → update or reinstall the lazycortex-js plugin).

## Check 6 — JetBrains inspect.sh available

Probe for a WebStorm or PyCharm `inspect.sh`, the way `chk-js pch` finds it — a `WEBSTORM_HOME` / `PYCHARM_HOME` setting counts. The check is informational — `chk-js pch` will not run without it, but the rest of the stack (`jscf`, `cmp`, `tsc`, `eslint`, the tests) is unaffected. Absence is `WARN`, never `FAIL`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check6 <repo-root>)
```

Outcome: `PASS` (`inspect.sh` found) / `WARN` (none found, so `chk-js pch` stays skipped while the rest of the stack runs → make a JetBrains IDE's `inspect.sh` available on this host, as the message names; no skill in this plugin installs it).

## Check 7 — Overlay scaffolding headers

Verify each of the four overlay files (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`) under `<repo-root>/docs/guidelines/js/` exists and opens — on its first non-empty line — with the canonical `# Project additions to <topic>` header. The install scaffolds the stubs; a consumer-edited overlay must keep the header so the writer agents recognize the file as an overlay and not as the canon itself.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check7 <repo-root>)
```

Outcome: `PASS` (all four headers correct) / `WARN` (one or two overlay files missing or carrying the wrong header → run `/lazy-js.install`, which scaffolds a missing stub; an edited overlay keeps its body, restore its header by hand) / `FAIL` (three or four missing or wrong → run `/lazy-js.install`).

## Check 8 — Scaffold registry entry

Verify the scaffold registry file `<repo-root>/.claude/scaffold.registry.json`, read through the core plugin's `scaffold list` verb, registers under some key the consumer-local copies of the JavaScript templates the plugin's `templates/js/scaffold.entries.json` names. Absence means the install did not run, or the registry file was hand-edited.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check8 <repo-root>)
```

Outcome: `PASS` (every template registered) / `WARN` (the registry file is missing, or does not register a template the message names → run `/lazy-js.install`; the registry file cannot be read as a registry → fix the file by hand; the core plugin cannot answer → install or enable the lazycortex-core plugin, then run `/lazy-js.install`) / `FAIL` (the plugin's own `scaffold.entries.json` is unreadable → update or reinstall the lazycortex-js plugin).

## Check 9 — CLAUDE.md pointer

Report whether the repository's `CLAUDE.md` (at the root or under `.claude/`) mentions `lazy-js`. Informational only — the install never writes such a pointer, because the plugin rules load from `.claude/rules/` regardless — so a present pointer is `PASS` and an absent one is `INFO`, never `WARN` or `FAIL`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check9 <repo-root>)
```

Outcome: `PASS` (pointer present) / `INFO` (no `CLAUDE.md`, or no `lazy-js` mention in it — no action needed; an operator who wants a pointer adds it by hand).

## Check 10 — PostToolUse hook manifest

Verify the plugin ships a well-formed hook manifest at `${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` — it must parse as a JSON object and declare a `PostToolUse` hook whose command references `lazy-js.check-style.sh`. Claude Code registers the hook from this manifest when the plugin is enabled, so there is no consumer settings write to verify.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check10 <repo-root>)
```

Outcome: `PASS` (manifest present and declaring the hook) / `WARN` (`hooks/hooks.json` is missing from the plugin tree, or has no `PostToolUse` entry for `lazy-js.check-style.sh` → update or reinstall the lazycortex-js plugin) / `FAIL` (`hooks.json` is not a valid JSON object, so none of the plugin's hooks load → update or reinstall the lazycortex-js plugin).

## Check 11 — Modules state

Mirror, read-only, the resolution `chk-js` / `tst-js` apply before every run. A `node` at version 24 or newer must be on `PATH`. The project's `node_modules`, always at the project root, is usable when it carries the checker tool executables (`eslint`, `tsc`) and packages (`eslint`, `@stylistic/eslint-plugin`, `globals`, `typescript`, `@types/node`) and what is installed meets every requirement `package.json` declares — the version ranges of its `dependencies` and `devDependencies`, `engines.node` and a Node version pinned in `.nvmrc` / `.node-version`. The runners use a usable `node_modules` as it is, so the `node_modules/.lazy-js-cfg` stamp does not decide the severity: usable modules whose stamp is missing or older than the current requirements are `INFO`, since the stamp only tells whether `cfg-js --if-stale` would reinstall. A missing `node_modules` is `PASS` while a `package.json` exists, the `bootstrap-fallback` setting is not `false` and `npm` is on `PATH`, because `cfg-js` or the first `chk-js` creates it. `WARN` covers every case in which the runners would stop or would have to install over what is there.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check11 <repo-root>)
```

Outcome: `PASS` (`node_modules` usable with a current stamp, or creatable on the first run) / `INFO` (`node_modules` usable, its stamp missing or out of date — no action) / `WARN` (no usable `node` → install Node.js 24 or newer; `node_modules` lacks a tool, misses a declared requirement or runs under a Node the project does not accept, or is absent while `bootstrap-fallback` is `false` → run `cfg-js` as the message names, from an interactive session or console, since it refuses in protected mode; no `node_modules` and no `package.json` → run `/lazy-js.install`; no `npm` on `PATH` → install npm; `package.json` not a valid JSON object → fix the file by hand, then run `cfg-js`).

## Check 14 — Job worktrees reach node_modules

A daemon job of an expert with `workspace: branch` (the `workspace` key of its entry in the `experts` settings section) runs in a fresh git worktree that holds only tracked files. The project's `node_modules` reaches such a worktree only when its repo-relative path is listed in `daemon.git.worktree_links`, or when `daemon.git.worktree_bootstrap_cmd` builds it there — by naming the path as a shell word of its own, by calling `cfg-js`, or by calling `npm` with an install verb (`ci`, `install`, `i`). With neither, the runners must install the modules inside every such job, or fail where installing is forbidden. The `check14` command below takes these keys from the tracked settings with the local overlay merged on top, as the runtime merges them (objects key by key, lists appended, any other overlay value replaces the tracked one), and `daemon.git.worktree_bootstrap_cmd` from the local overlay alone, because the runtime ignores a tracked one.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check14 <repo-root>)
```

Outcome: `PASS` (no `workspace: branch` expert, or `node_modules` reaches the worktrees) / `WARN` (a `workspace: branch` expert exists and `node_modules` is in neither `worktree_links` nor `worktree_bootstrap_cmd` → re-run `/lazy-js.install`, whose Step 7.7 lists it; a settings file or `package.json` that does not parse → fix the file by hand).

## Check 16 — Code-reviewer expert registered

The `check16` command below verifies that the `experts` settings section (the local overlay merged on top) registers the expert `js.code-reviewer` that install Step 7.6 writes, and that the two install-managed fields of the entry, `agent` and `aspects`, hold what the plugin ships. Every other field of the entry is the operator's and is not judged. Without a whole entry the review phase is not dispatchable from the expert runtime.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check16 <repo-root>)
```

Outcome: `PASS` (entry registered, managed fields current) / `WARN` (no entry, an entry that is no object, or a managed field holding another value → run `/lazy-js.install`; a settings file that cannot be read → fix the file by hand).

## Check 17 — Agent model tiers

Verify every agent of this plugin the repository can dispatch has a model tier in `agent_models`, which install Step 7.5 seeds. The check asks the core plugin's `agent-discover` verb, which knows which agents are dispatchable from this repository and which of them no settings layer gives a tier; only the `lazycortex-js:` agents among its `missing` list are this audit's finding.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check17 <repo-root>)
```

Outcome: `PASS` (every dispatchable agent of the plugin has a tier) / `INFO` (the repository can dispatch no agent of the plugin — it is not enabled here — so no tier is needed) / `WARN` (an agent of the plugin has no tier → run `/lazy-js.install`; the core verb cannot be reached or refuses, with its reason in the message → install or enable the lazycortex-core plugin, then run `/lazy-js.install`).

## Check 18 — node_modules gitignored

Verify `<repo-root>/.gitignore` carries a line of its own that ignores the installed modules, a linked directory included — `node_modules` or `/node_modules`, the spellings install Step 2 accepts before appending its own. A directory-only spelling (`node_modules/`, `/node_modules/`) does not count: it leaves the symbolic link a job worktree receives untracked, and install rewrites it to the slash-less form.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check18 <repo-root>)
```

Outcome: `PASS` (the line is there) / `WARN` (no `.gitignore`, or none of the spellings in it → run `/lazy-js.install`; a `.gitignore` that is not UTF-8 text → fix the file by hand).

## Check 19 — js.env_source script exists

The `check19` command below verifies that the bootstrap script the settings key `js.env_source` names is a file, resolved the way the runners resolve it (a relative path from the directory holding the settings). The runners abort before any checker or test when the key names no file, so this is the one check whose defect stops every run. A key that is absent, null or blank is fine: nothing is sourced.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check19 <repo-root>)
```

Outcome: `PASS` (key not set, or the named script exists) / `WARN` (the settings file cannot be read → fix the file by hand) / `FAIL` (the key names a path that is no file → fix the path or remove the key).

## Check 20 — Node requirement stated

Verify `<repo-root>/package.json` states the Node it needs in `engines.node`, which install Step 4 adds when the project names none. The value is the project's own and is not judged.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check20 <repo-root>)
```

Outcome: `PASS` (a requirement is stated) / `WARN` (no `package.json`, or no `engines.node` in it → run `/lazy-js.install`; a `package.json` that cannot be read as a JSON object → fix the file by hand).

## Check 21 — Seeded checker settings present

The `check21` command below verifies that the `jscf` checker settings carry every key the install seeds from the plugin's `templates/package-defaults.json`. Only the presence of a key is checked: its value is the project's own, and install never changes one. A key that is absent means the format checker runs on its built-in default for it and a later change of the shipped default would reach this project unseen.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check21 <repo-root>)
```

Outcome: `PASS` (every seeded key present) / `WARN` (no `package.json`, no checker settings object, or a seeded key missing → run `/lazy-js.install`; a `package.json` that cannot be read as a JSON object → fix the file by hand) / `FAIL` (the plugin's own defaults file is unreadable or seeds no checker settings → update or reinstall the lazycortex-js plugin).

## Check 22 — Per-user command wrappers

Observe whether `~/.local/bin/cfg-js`, `chk-js`, `tst-js` and `prf-js` — the wrappers install Step 2b deploys — are present, equal the shipped ones and are executable. They sit outside the repository and belong to one user, and the repository's own `cli/` wrappers work without them, so this check never reports above `INFO`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check22 <repo-root>)
```

Outcome: `PASS` (all four current and executable) / `INFO` (one is missing, differs from the shipped wrapper or is not executable — no action needed; `/lazy-js.install` deploys them).

## Check 24 — Overlay links

Verify every `<!-- overrides: <heading> -->` marker in the overlays under `<repo-root>/docs/guidelines/js/` names exactly one heading of the canon file the overlay refines, so a job receives the project's text together with the canon text it changes. The check asks the core plugin's `guidelines-overlay-check` verb; the marker is defined in `lazycortex-core:lazy-core.guidelines-contract`.

Run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/js_audit_checks.py" check24 <repo-root>)
```

Outcome: `PASS` (no stale link) / `WARN` (a marker names a heading the canon lacks or repeats; the message names the overlay, its section, the named text and the canon → correct the marker in the overlay by hand, with the enclosing headings as `A > B` when the heading repeats; the verb could not read an overlay, a canon file or the plugin's manifest → fix the project's file by hand, or update or reinstall the lazycortex-js plugin; the core verb cannot be reached, refuses or is missing from an older core, with its reason in the message → install or enable the lazycortex-core plugin, then run `/lazy-js.install`).

## Report

One line per check, in the canonical order, each in the contract's finding shape:

```
[<SEVERITY>] <path-or-artifact> — <what is wrong>; <repair route>
```

- `<SEVERITY>` is the check's `severity` word.
- `<path-or-artifact>` is the check's title from the canonical list (`Check 4 — Wrappers and mirrors deployed`).
- `<what is wrong>` and `<repair route>` are the two halves of the check's `message`, split at its last ` — `: the text before it says what is wrong, the text after it is the route. A `PASS` line, and an `INFO` message that names no route, carries the message whole and no `;`.

A missing line is a bug, and a route repeated across several lines stays repeated — the report has no trailing section of its own for routes. The closing line is the contract's summary, where `<n>` counts the lines whose severity is not `PASS` and the verdict is the highest severity present, with `INFO` counting as `PASS`:

```
audit: <PASS|WARN|FAIL> (<n> findings)
```

## Failure modes

- **A check prints a usage line and exits 2** — the call lacked the `<repo-root>` argument or named a check outside `check1` … `check24`, or one of the unused `check12`, `check13`, `check15` and `check23` → re-run that check in the form its step gives; the surface has not been judged yet.
- **A check exits with any other non-zero code, or prints no JSON line** — the checks script itself crashed; its stderr carries the traceback → report that check as not run, quoting the stderr, instead of inventing a severity for it; update or reinstall the lazycortex-js plugin when the script is broken or missing.
