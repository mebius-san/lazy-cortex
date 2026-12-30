# lazycortex-js

JavaScript coding discipline as a plugin: rules, reference guidelines, check and test runners, and the JavaScript language provider for other lazycortex plugins.

## Why this plugin

JavaScript written without a build step has nothing between the editor and the browser: no compiler to reject a wrong type, no formatter everyone agrees on, and a different lint setup in every repo. Style drifts per author, documentation blocks rot or never get written, and the same checker stack gets copy-pasted into each new project with small differences each time.

`lazycortex-js` is the JavaScript-coding discipline layer for projects that already use `lazycortex-core`. It carries one coding style — the same one `lazycortex-python` ships for Python, in its JavaScript form — into plain JavaScript: browser ES modules and Node, no TypeScript sources, no bundler. It ships shared rules that constrain how Claude writes JavaScript, reference guidelines the writer agents consult, `chk-js` / `tst-js` runners that gate every change (types are written in documentation blocks and checked by `tsc` over the plain sources), a PostToolUse hook that wires the format check into the edit loop, and dedicated writer and reviewer agents. It also makes JavaScript a language the other lazycortex plugins can read knowledge blocks from.

## Who it's for

- **JavaScript projects using Claude Code** that want a consistent style, typed-by-documentation code and one test shape without re-deriving them per repo.
- **Projects that ship JavaScript without a build step** — a static site, a browser tool, a Node script set — and still want type checking and a lint gate.
- **Maintainers** who are tired of reviewing Claude-authored JavaScript that ignores the project's conventions.
- **Teams already on `lazycortex-python`** who want the same rules, markers and review flow in their JavaScript.

## Blocks

- **install-and-audit** — Bootstrap and verify the lazycortex-js plugin in your project. `/lazy-js.install` is a quiet install that mirrors the plugin rules into `.claude/rules/`, plants the `cfg-js` / `chk-js` / `tst-js` / `prf-js` wrappers and the shared ESLint and TypeScript base configs under `cli/`, creates or completes `package.json` without changing a value you set, creates `eslint.config.mjs` and `tsconfig.json` when absent, gitignores `node_modules`, scaffolds `docs/guidelines/js/*.md` overlay stubs, syncs the file templates into `.claude/templates/js/`, registers the `js.code-reviewer` expert, and brings `node_modules` up to date. It never touches your CLAUDE.md. The PostToolUse check-style hook is NOT an install step — it auto-registers from the plugin's `hooks/hooks.json` manifest when the plugin is enabled. `/lazy-js.audit` is the read-only counterpart: twenty checks over what the plugin ships and what the install puts in place, each finding that asks for an action with its own repair route. Members: lazy-js.install, lazy-js.audit.
- **discipline** — Path-scoped rules constraining how Claude writes JavaScript, plus the reference guidelines the writer agents and the runners consult: coding style and naming, documentation blocks, comments and knowledge markers, tests, and the check pipeline. Members: lazy-js.style, lazy-js.docblocks, lazy-js.tests, lazy-js.failing-tests, lazy-js.coding-guidelines, lazy-js.documenting-guidelines, lazy-js.comment-guidelines, lazy-js.testing-guidelines, lazy-js.checking-guidelines, lazy-js.guidelines-index.
- **checkers** — `chk-js` (format, syntax, types, lint), `tst-js` (`node:test`) and `prf-js` (profiler) runner wrappers installed into `cli/` per repo, plus `cfg-js`, which installs the project's `node_modules`. `chk-js all` runs the four-step gate `jscf → cmp → tsc → eslint`: `jscf` is the plugin's own JavaScript code-format checker (blank lines, separators, comments and markers, naming, magic literals, line length), `cmp` is a `node --check` syntax pass, `tsc` type-checks the plain JavaScript through its documentation blocks, and `eslint` applies the shipped rule set. The guideline review is a further step that runs on its own cadence and is deliberately NOT part of `all`: `chk-js review` resolves the scope (current diff plus untracked, explicit paths, or `--base <ref>`), writes a manifest and names the `lazy-js.code-reviewer` agent to run against it; it calls no model itself unless `CHK_REVIEW=headless` is set, which runs that agent through the `claude` CLI, and it exits 2 while the review is pending, and findings render back through `chk-js review --render <findings.json>`. `chk-js pch <file>` runs JetBrains offline inspections and is skipped unless the project enables it. `tst-js [<module>]` runs the `*.test.js` files under `tests/` with a quiet, stable summary. `prf-js <script>` profiles a program under `node --cpu-prof` at low priority and prints the costliest functions by total time. The `tsc`, `eslint` and `pch` phases of `chk-js` verify `node_modules` before every run (the other phases, `tst-js` and `prf-js` never look at it): usable means it carries the checker tools and what is installed meets every requirement `package.json` declares; a missing or unusable one is installed the way `cfg-js` does it (unless `"bootstrap-fallback"` is `false`), and a usable one is used as it is. The stamp `cfg-js` records decides one thing only — whether `cfg-js --if-stale` reinstalls. In protected mode (`LAZYCORTEX_PROTECTED=1`) nothing installs and those phases fail on a missing or unusable `node_modules`, telling to run `cfg-js` from an interactive session. Members: cfg, chk, tst, prf, prf-summary.mjs, jscf.cjs, js_review.py, js_pch.py, modules_spec.py, modules_check.py.
- **agents** — A manual-invoke review skill plus six dispatched agents that consult the canon references and the project overlay before acting: four writers (documentation blocks, tests, `Domain(…)` blocks, `Contract:` blocks), a reviewer and a bug hunter. The two knowledge-block writers are the ones the wiki plugin's `/lazy-wiki.knowledge-sweep` dispatches for JavaScript files when it backfills markers across a codebase that adopted the discipline late. `lazy-js.code-reviewer` is the review phase's agent — it reads the manifest `chk-js review` builds, walks the guideline clauses no syntax check can prove, and writes findings; it never edits the code under review. `lazy-js.bug-hunter` is a task of its own, apart from the review: it invents inputs and scenarios for the code in scope, writes tests for them, and fixes what a red test proves. Members: lazy-js.check-style, lazy-js.docblock-writer, lazy-js.test-writer, lazy-js.domain-writer, lazy-js.contract-writer, lazy-js.code-reviewer, lazy-js.bug-hunter.
- **hook** — PostToolUse hook fired on every `Edit` or `Write` of a JavaScript file, unless a daemon's hook allow-list leaves it out. Auto-registers from the plugin's `hooks/hooks.json` manifest when the plugin is enabled (no consumer settings write; no install step). Runs the `jscf` format checker against the touched file — honoring the project's `exclude` list — and returns any violations as `additionalContext` so the next turn sees them inline. Members: lazy-js.check-style.sh, hooks.json.
- **scaffold** — Canonical JavaScript file skeletons. `/lazy-js.install` copies the templates into `.claude/templates/js/` and registers them in `.claude/scaffold.registry.json`, so any new JavaScript file Claude composes starts from a template rather than from memory: one template for a regular source file, one for a `*.test.js` test file and one for a directory's `index.js` (the more specific glob wins). No template answers a `.cjs` file: a CommonJS file exists only where a tool forces one and has no canon module structure. Members: js/js-template.js, js/test-template.test.js.template, js/index-template.js, js/scaffold.entries.json.
- **overlay** — Per-repo overlay convention: `docs/guidelines/js/<topic>_guidelines.md` files (scaffolded as stubs by `/lazy-js.install`) hold project-specific additions to the canon. Writer agents read canon first, then overlay; overlay rules override on conflict. Documentation-only — no shipped files.
- **language-provider** — JavaScript as a language other lazycortex plugins can read. The plugin declares the `.js`, `.mjs` and `.cjs` extensions and answers the core `knowledge-blocks` request for them, so tooling that collects `Domain(…)` and `Contract:` comment blocks — the wiki plugin's domain documents among it — finds each block, the symbol it sits in and a digest of the code that owns it. A `.js` file that uses syntax outside standard ECMAScript — decorators, JSX, type annotations — cannot be parsed: its blocks are still found, but without a symbol and with a digest of the whole file. Nothing to invoke: enabling the plugin is what makes JavaScript sources visible to that tooling. Members: lazycortex-js, js_blocks.py, js-blocks-parse.cjs.

## Walkthroughs

- **install-and-first-check** — Bootstrap the plugin in a clean repo and confirm the checker stack is wired up. Path: `/lazy-js.install` (mirrors the rules, plants the wrappers, completes the project config, installs `node_modules`) → `chk-js all -q` → `tst-js -q` → edit a JavaScript file → `/lazy-js.check-style` reviews the change against the guidelines and re-runs the gate → confirm zero violations.
- **add-project-overlay** — Layer project-specific style on top of the canon guidelines so the writer agents honor it. Path: edit `docs/guidelines/js/documenting_guidelines.md` (overlay stub created by `/lazy-js.install`) → next `lazy-js.docblock-writer` dispatch reads canon first, then the overlay → verify the project-specific delta shows up in the generated documentation block.
- **write-tests-for-new-class** — Generate a test file that follows the testing guidelines rather than ad-hoc cases. Path: dispatch `lazy-js.test-writer` against a new class → it walks the test categories of `lazy-js.testing-guidelines` → `tst-js <module> -q` runs the resulting suite.
- **migrate-existing-repo** — Adopt the plugin in a repo with pre-existing JavaScript that drifted from the canon. Path: `/lazy-js.install` → `chk-js all -q` flags the existing violations, stopping at the first phase that fails → fix iteratively in chunks, committing as you go → `/lazy-wiki.knowledge-sweep` (lazycortex-wiki) backfills `Domain(…)` and `Contract:` markers.

## Requirements

- **lazycortex-core** — installed and enabled (this plugin layers on its rules + runtime).
- **Node 24 or newer, with npm** — the runners, the format checker and the tests run on Node; `cfg-js` installs through npm.
- **Python 3.12 or newer** — the install, audit and review tooling is Python, as in every lazycortex plugin; `/lazy-core.install` resolves the interpreter.
- **A `package.json` at the project root** — `/lazy-js.install` creates one when absent and otherwise adds only what is missing.
- **eslint**, **@stylistic/eslint-plugin**, **globals**, **typescript**, **@types/node** — recorded as `devDependencies` by the install and placed in `node_modules` by `cfg-js`, or automatically by the first `chk-js` type check or lint that finds it missing or unusable. Install gitignores `node_modules`.

## Differences from lazycortex-python

The two plugins carry one discipline, and among the things the Python plugin has, these are absent here on purpose:

- **No audit check for a protected-access checker plugin.** Python needs a mypy plugin to report access to a `_protected` member from outside its class hierarchy. In JavaScript `tsc` reports it itself, through the `@protected` tag of the member's documentation block, and a `#private` member is enforced by the language, so nothing has to be wired or audited.
- **No audit check for a legacy overlay path, and no `adopt-overlays` or `overlay-refs` verb.** The Python plugin moved its project overlays from an older location and ships a check and two verbs to carry existing projects over. The JavaScript overlays were created under `docs/guidelines/js/` from the first version, so there is no older location to find, adopt or re-point.

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

## Skills

| Skill | Description |
|---|---|
| `lazy-js.audit` | Run when the operator asks whether the JavaScript tooling is wired up correctly, or when it silently isn't working — `chk-js` / `tst-js` missing or failing to launch, the check-style hook never firing, the JavaScript rules absent from `.claude/rules/`, a checker tool not in `node_modules`. Read-only; every finding that asks for an action names its own repair route — most of them a re-run of `/lazy-js.install`. |
| `lazy-js.check-style` | Use when the user asks to review, check, or clean up JavaScript code they just changed — 'check my style', 'review these files against our guidelines', 'is this ready to commit'. Run it after a batch of edits and before committing: it pairs guideline inspection with the full `chk-js` + `tst-js` gate. |
| `lazy-js.install` | Run when the operator asks to set up JavaScript tooling in a repo, after a lazycortex-js update, when `chk-js` / `tst-js` aren't on hand in a repo that should have them, or when `/lazy-js.audit` reports missing rules, wrappers, project config, or overlay guidelines. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [add-project-overlay](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/add-project-overlay.md) — Layer your project's own documentation-block rules on top of the shipped canon and confirm the writer agent honors them.
- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/install-and-first-check.md) — Install the JavaScript tooling in a clean repo, prove the checker stack is wired up, then review your first edit against the guidelines.
- [migrate-existing-repo](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/migrate-existing-repo.md) — Adopt the JavaScript discipline in a repo whose code already drifted - install, surface every violation, fix in chunks, then backfill Domain and Contract markers.
- [write-tests-for-new-class](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/write-tests-for-new-class.md) — Have lazy-js.test-writer produce a test file for a new class from the testing guidelines, then verify it with chk-js and tst-js.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/troubleshooting.md) — Symptoms, causes and fixes for the lazycortex-js install, audit and check-style flows.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/faq.md) — Short answers to common questions about setting up, checking and documenting JavaScript with lazycortex-js.

## Agents

| Agent | Description |
|---|---|
| `lazy-js.bug-hunter` | Use when the operator asks for a free bug hunt over JavaScript code as a task of its own — 'hunt for bugs in src/billing', 'try to break the parser'. Invents inputs and scenarios, writes tests for them, and fixes what a red test proves. Never part of the guideline review: that is `lazy-js.code-reviewer`. |
| `lazy-js.code-reviewer` | Use when new or changed JavaScript needs judging against the `lazy-js.*` guidelines and the project overlay — 'review src/billing/invoice.js against our guidelines'. Dispatched when `chk-js review` prints a manifest, or directly with a file list. Reports findings only and never edits; `/lazy-js.check-style` is the full check-and-clean-up pass. |
| `lazy-js.contract-writer` | Use when a caller-visible promise of a public or protected JavaScript method, accessor, class or exported function needs a `Contract:` block — 'formalize the deep-copy guarantee on snapshot', 'make this override obligation a contract', a new guarantee or a reworded one; never for a `#private` helper. Pick it over domain-writer when the knowledge is a promise to callers, not a domain rule. |
| `lazy-js.docblock-writer` | Use when classes, functions, methods, accessors, fields or type definitions in JavaScript need JSDoc documentation blocks added or fixed under the `lazy-js.*` documentation conventions — 'write doc blocks for this class'. |
| `lazy-js.domain-writer` | Use when domain knowledge in JavaScript code needs a `Domain(…):` block — 'document the late-fee rule next to its calculation', a mechanic, formula or rule, or an existing block after the mechanic changed — or when parked `Domain(unfiled):` blocks must be refiled (dispatch with `refile=true`). Pick it over contract-writer when the knowledge is a domain rule, not a promise to callers. |
| `lazy-js.test-writer` | Use when a JavaScript class or module needs unit tests written under the `lazy-js.*` testing conventions — 'write tests for Parser'. Writes test files only and never modifies production code. |

## Commands

| Command | Description |
|---|---|
| `lazy-js.help` | Run when the operator asks what lazycortex-js enforces, how JavaScript is checked in this repo, which verb runs the checkers, or where domain and contract markers come from. |

## Rules

| Rule | Description |
|---|---|
| `lazy-js.docblocks.md` | JavaScript documentation-block discipline — use the lazy-js.docblock-writer agent. Triggers on **/*.js, **/*.mjs, **/*.cjs. |
| `lazy-js.failing-tests.md` | What to do when a JavaScript test fails — judge which side is wrong before touching either, never bend correct code to an outdated test, strengthen a unit test freely, weaken one only on a named ground, and never exclude a test from the run or relax a marked test without the user's explicit yes. |
| `lazy-js.style.md` | JavaScript style critical reminders + Verification Order. Triggers on **/*.js, **/*.mjs, **/*.cjs. |
| `lazy-js.tests.md` | JavaScript test placement, naming, and writing discipline — use the lazy-js.test-writer agent. Triggers on tests/**/*.test.js, tests/**/*.test.mjs and tests/**/*.test.cjs. |

## Hooks

| Hook | Trigger | Description |
|---|---|---|
| `lazy-js.check-style` | `Edit\|Write` | PostToolUse hook for lazy-js. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-js@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-js:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-js.audit
/lazy-js.check-style
/lazy-js.install
```
