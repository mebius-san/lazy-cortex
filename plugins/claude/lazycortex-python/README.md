# lazycortex-python

Python coding discipline as a plugin: shared rules + reference guidelines + chk/tst checkers + PostToolUse hook + docstring-writer/test-writer agents + canonical file template. Installs once per repo via /lazy-python.install.

## Why this plugin

Python codebases drift fast. Style conventions vary per author. Docstrings rot or never get written. Tests grow ad-hoc with no shared shape. And the same checker stack gets copy-pasted into every new repo with subtle drift each time.

`lazycortex-python` is the opinionated Python-coding discipline layer for projects that already use `lazycortex-core`. It ships shared rules that constrain how Claude writes Python, reference guidelines the writer agents consult, `chk` / `tst` checker scripts that gate every change, a PostToolUse hook that wires the `pcf` format check into the edit loop, and dedicated docstring-writer and test-writer agents so the writers know the project's exact shape rather than guessing per file.

## Who it's for

- **Python projects using Claude Code** that want a consistent style and test shape without re-deriving it per repo.
- **Maintainers** who are tired of reviewing Claude-authored Python that ignores the project's conventions.
- **Teams adopting test-first discipline** who want every code change gated by a fast checker run before the commit.
- **Plugin authors** who ship Python and want the same writer/checker contract their consumers will see.

## Blocks

- **install-and-audit** — Bootstrap and verify the lazycortex-python plugin in your project. `/lazy-python.install` is a quiet install that drops rule mirrors, plants `cfg-py`/`chk-py`/`tst-py`/`prf-py` wrappers (and ensures `.venv` is gitignored), edits `pyproject.toml` defaults (adding `[tool.pch]` automatically when PyCharm is present), scaffolds `docs/guidelines/python/*.md` overlay stubs, and syncs `python-template.py` into `.claude/templates/python/` and registers it in `.claude/scaffold.registry.json` via the `scaffold sync-plugin` verb. It asks almost nothing (only which env script to record when it finds several) and never touches your CLAUDE.md (the plugin rules load from `.claude/rules/` regardless). The project venv (`[tool.lazy-python].venv`, else `.venv` in the repo root) is configured from `pyproject.toml` by `cfg-py` — interpreter from `requires-python`, every dependency, extra and dependency group, plus the checker tools — and automatically by the first `chk-py` / `tst-py` that finds it missing or unusable. The PostToolUse check-style hook is NOT an install step — it auto-registers from the plugin's `hooks/hooks.json` manifest when the plugin is enabled. `/lazy-python.audit` is the read-only audit counterpart. Members: lazy-python.install, lazy-python.audit.
- **discipline** — Four path-scoped rules constraining how Claude writes Python, plus the six reference guidelines the writer agents and `chk-py review` consult. Rules are path-scoped: style + docstrings load on `**/*.py`, tests load on `tests/**/*.py`. Members: lazy-python.style, lazy-python.docstrings, lazy-python.tests, lazy-python.failing-tests, lazy-python.coding-guidelines, lazy-python.documenting-guidelines, lazy-python.comment-guidelines, lazy-python.testing-guidelines, lazy-python.checking-guidelines, lazy-python.guidelines-index.
- **checkers** — `chk-py` (style + type), `tst-py` (pytest) and `prf-py` (profiler) wrappers installed into `cli/` per repo from the shipped `chk` / `tst` / `prf` runners, layered over the three shipped binaries (`pcf` the Python Code Format checker, `toi` the type-only-import analyzer, `pch` PyCharm inspect) plus `cfg-py`, the project-venv configurator, and a shared venv resolver. `chk-py all` runs the canonical seven-step gate `pcf → toi → cmp → mypy → ruff → pylint → pyc` (`cmp` = py_compile syntax check, `rf` = ruff, `pyc` = stray `__pycache__` check). The guideline review is a separate phase that runs on its own cadence and is deliberately NOT part of `all`: one dispatch carries the entire guideline canon, so its cost is fixed per run rather than per file, and it belongs at the end of a unit of work rather than inside the edit loop. `chk-py review` resolves the scope (current diff plus untracked, explicit paths, or `--base <ref>` for a unit of work that landed intermediate commits), collects every applicable guideline layer, writes a manifest, and names the `lazy-python.code-reviewer` agent to run against it — it calls no model itself unless `CHK_REVIEW=headless` is set, which runs that agent through the `claude` CLI, and it exits 2 while the review is pending, so a CI job that runs it fails while the review is pending. Findings render back through `chk-py review --render <findings.json>`, which does exit non-zero on a FAIL; an unchanged scope reuses its previous verdict. `pch` is a separate, slower manual subcommand (`chk-py pch <file>`, needs PyCharm's `inspect.sh`) and is NOT in the `all` gate. The resolver uses an activated `$VIRTUAL_ENV` carrying the checker tools as is; otherwise it verifies the project venv (`[tool.lazy-python].venv`, else `<repo>/.venv`): usable means it carries the tools (`mypy`/`pylint`/`pytest`/`ruff` + the `pytest-clarity`/`pytest-sugar`/`pytest-xdist` plugins) and meets every requirement the project declares (only a venv that cannot check itself is judged by its stamp against the current `pyproject.toml` requirement inputs) — an edit to an unrelated section such as `[tool.ruff]` keeps it usable. A missing or unusable venv is configured the way `cfg-py` does it: recreated when its interpreter no longer satisfies `requires-python`, otherwise updated in place (install ensures `.venv` is gitignored). In protected mode (`LAZYCORTEX_PROTECTED=1`) nothing installs: `cfg-py` refuses and `chk-py` / `tst-py` fail on a missing or unusable venv, telling to run `cfg-py` from an interactive session or console; `[tool.lazy-python] bootstrap-fallback = false` turns the automatic configure off the same way. The mypy step also loads the `protected-access` mypy plugin (`mypy_protected_access.py`), which flags an access to a `_member` from a class outside the owner's hierarchy; install deploys its wrapper into `cli/mypy/protected_access.py` from the shim template. `prf-py <script>` profiles a program under `cProfile` at low priority and prints the costliest functions by cumulative time. Callable from the terminal, from skills, and from the PostToolUse hook. Members: cfg, chk, tst, prf, pcf.py, toi.py, pch.py, review.py, _ensure_venv.sh, _cfg_venv.sh, venv_spec.py, mypy_protected_access.py, mypy-protected-access-shim.py.
- **agents** — Manual-invoke skill that runs `chk-py` and reports findings, plus six dispatched agents that consult canon references + the project overlay before acting: four writers (docstrings, tests, `Domain(…)` blocks, `Contract:` blocks), a reviewer and a bug hunter; the sweep that backfills knowledge markers across a codebase that adopted the discipline late is `/lazy-wiki.knowledge-sweep`. `lazy-python.code-reviewer` is the review phase's agent — it reads the manifest `chk-py review` builds, walks the guideline clauses no AST check can prove (whether each block's purpose comment says anything, logical-block boundaries, naming semantics, the project's own overlay), and writes findings as JSON. It never edits the code under review. `lazy-python.bug-hunter` is a task of its own, apart from the review: it invents inputs and scenarios for the code in scope, writes tests for them, and fixes what a red test proves. Members: lazy-python.check-style, lazy-python.docstring-writer, lazy-python.test-writer, lazy-python.domain-writer, lazy-python.contract-writer, lazy-python.code-reviewer, lazy-python.bug-hunter.
- **hook** — PostToolUse hook fired on every `Edit` / `Write` of a `.py` file. Auto-registers from the plugin's `hooks/hooks.json` manifest when the plugin is enabled (no consumer settings.json write; no install step). Runs `pcf.py` against the touched file — honoring the `[tool.pcf] exclude` list in `pyproject.toml`, so excluded paths are a no-op — and returns any violations as `additionalContext` so the next turn sees them inline. Members: lazy-python.check-style.sh, hooks.json.
- **scaffold** — Canonical Python file skeletons. `/lazy-python.install` Step 6 runs core's `scaffold sync-plugin` verb, which copies both templates into `.claude/templates/python/` and registers the consumer-local paths in `.claude/scaffold.registry.json`, so any new `.py` file Claude composes starts from a template rather than from memory: `python-template.py` for regular `**/*.py` files (the template opens a class-defining file without a module docstring and leaves the slot open for a file that defines none; the canon permits one in any module) and `init-template.py` for `**/__init__.py` (package docstring per the canon's `__init__.py` File Patterns; the more specific glob wins). Members: python/python-template.py, python/init-template.py, python/scaffold.entries.json.
- **overlay** — Per-repo overlay convention: `docs/guidelines/python/<topic>_guidelines.md` files (scaffolded as stubs by `/lazy-python.install` Phase 5) hold project-specific additions to the canon. Writer agents read canon first, then overlay; overlay rules override on conflict. Documentation-only — no shipped files.

## Walkthroughs

- **install-and-first-check** — Bootstrap the plugin in a clean repo and confirm the checker stack is wired up. Path: `/lazy-python.install` (13-step wizard drops rule mirrors, plants `cfg-py` / `chk-py` / `tst-py` / `prf-py` wrappers, gitignores `.venv`, scaffolds overlay stubs; the PostToolUse hook auto-registers from the plugin manifest) → `cfg-py` configures the project venv from `pyproject.toml` (or the first `chk-py all -q` does it automatically) and verifies the resolver works → confirm zero violations on a clean tree.
- **add-project-overlay** — Layer project-specific style on top of the canon guidelines so the writer agents honor it. Path: edit `<repo>/docs/guidelines/python/documenting_guidelines.md` (overlay stub created by `/lazy-python.install` Phase 5) → next `lazy-python.docstring-writer` dispatch reads canon first, then the overlay → verify the project-specific delta shows up in the generated docstring.
- **write-tests-for-new-class** — Generate a test file that walks the full Paranoid-Testing shape rather than ad-hoc cases. Path: dispatch `lazy-python.test-writer` against a new class → it walks the nine Paranoid-Testing categories from `lazy-python.testing-guidelines` → `tst-py <module> -q` runs the resulting suite.
- **migrate-existing-repo** — Adopt the plugin in a repo with pre-existing Python that drifted from the canon. Path: `cd` into the repo → `/lazy-python.install` (wizard edits `pyproject.toml` defaults and scaffolds the `docs/guidelines/python/` overlay) → `chk-py all -q` flags existing violations, stopping at the first failing step → fix iteratively in chunks, committing as you go.

## Requirements

- **lazycortex-core** — installed and enabled (this plugin layers on its rules + runtime).
- **Python 3** — the checkers and hook scripts are Python.
- **mypy** / **pylint** / **pytest** / **ruff** (+ **pytest-clarity** / **pytest-sugar** / **pytest-xdist**) — installed into the project venv by `cfg-py`, or automatically by the first `chk-py` / `tst-py` that finds it missing or unusable (used alongside the plugin-shipped `pcf` / `toi` / `pch` checkers), together with the project's own `pyproject.toml` requirements. Needs `uv`. An activated `$VIRTUAL_ENV` carrying the tools is used as is; install gitignores `.venv`.

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

## Skills

| Skill | Description |
|---|---|
| `lazy-python.audit` | Run when the operator asks whether the Python tooling is wired up correctly, or when it silently isn't working — `chk-py` / `tst-py` missing or failing to launch, the check-style hook never firing, the python rules absent from `.claude/rules/`, a checker not in the venv. Read-only; every finding that asks for an action names its own repair route — most of them a re-run of `/lazy-python.install`. |
| `lazy-python.check-style` | Use when the user asks to review, check, or clean up Python code they just changed — 'check my style', 'review these files against our guidelines', 'is this ready to commit'. Run it after a batch of edits and before committing: it pairs guideline inspection with the full `chk-py` + `tst-py` gate. |
| `lazy-python.install` | Run when the operator asks to set up Python tooling in a repo, after a lazycortex-python update, when `chk-py` / `tst-py` aren't on hand in a repo that should have them, or when `/lazy-python.audit` reports missing rules, wrappers, pyproject checker sections, or overlay guidelines. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [add-project-overlay](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-python/help/walkthroughs/add-project-overlay.md) — Register a documentation-guideline clause in the project overlay, then confirm lazy-python.docstring-writer honors it in the generated docstring.
- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-python/help/walkthroughs/install-and-first-check.md) — Install lazycortex-python, let the install bring the project venv up to date, then run chk-py all -q and tst-py -q to prove the checker stack is clean.
- [migrate-existing-repo](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-python/help/walkthroughs/migrate-existing-repo.md) — Adopt lazycortex-python in a repo with existing Python: inventory violations, fix them in chunks, then backfill knowledge markers.
- [write-tests-for-new-class](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-python/help/walkthroughs/write-tests-for-new-class.md) — Dispatch lazy-python.test-writer against a new class and get a test file that covers all nine Paranoid-Testing categories, verified by tst-py.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-python/help/troubleshooting.md) — Symptoms, causes, and fixes for lazycortex-python install, audit, style checks, the guideline-review gate, and writer agents.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-python/help/faq.md) — Answers to common questions about installing, running, and customising lazycortex-python across style, docstrings, knowledge markers, tests, and the checker stack.

## Agents

| Agent | Description |
|---|---|
| `lazy-python.bug-hunter` | Use when the operator asks for a free bug hunt over Python code as a task of its own — 'hunt for bugs in src/billing', 'try to break the parser'. Invents inputs and scenarios, writes tests for them, and fixes what a red test proves. Never part of the guideline review: that is `lazy-python.code-reviewer`. |
| `lazy-python.code-reviewer` | Use when new or changed Python needs judging against the `lazy-python.*` guidelines and the project overlay — 'review src/billing/invoice.py against our guidelines'. Dispatched when `chk-py review` prints a manifest, or directly with a file list. Reports findings only and never edits; `/lazy-python.check-style` is the full check-and-clean-up pass. |
| `lazy-python.contract-writer` | Use when a caller-visible promise of a public or protected method, class or attribute needs a `Contract:` block — 'formalize the deep-copy guarantee on snapshot', 'make this override obligation a contract', a new guarantee or a reworded one; never for a private helper. Pick it over domain-writer when the knowledge is a promise to callers, not a domain rule. |
| `lazy-python.docstring-writer` | Use when classes, methods or properties in Python need docstrings added or fixed under the `lazy-python.*` documentation conventions — 'write docstrings for this class'. |
| `lazy-python.domain-writer` | Use when domain knowledge in code needs a `Domain(…):` block — 'document the late-fee rule next to its calculation', a mechanic, formula or rule, or an existing block after the mechanic changed — or when parked `Domain(unfiled):` blocks must be refiled (dispatch with `refile=true`). Pick it over contract-writer when the knowledge is a domain rule, not a promise to callers. |
| `lazy-python.test-writer` | Use when a Python class or module needs unit tests written under the `lazy-python.*` testing conventions — 'write tests for Parser'. Writes test files only and never modifies production code. |

## Commands

| Command | Description |
|---|---|
| `lazy-python.help` | Run when the operator asks what lazycortex-python enforces, how Python is checked in this repo, which verb runs the checkers, or where domain and contract markers come from. |

## Rules

| Rule | Description |
|---|---|
| `lazy-python.docstrings.md` | Python docstring discipline — use the lazy-python.docstring-writer agent. Triggers on **/*.py. |
| `lazy-python.failing-tests.md` | What to do when a test fails — judge which side is wrong before touching either, never bend correct code to an outdated test, strengthen a unit test freely, weaken one only on a named ground, and never exclude a test from the run or relax a marked test without the user's explicit yes. |
| `lazy-python.style.md` | Python style critical reminders + Verification Order. Triggers on **/*.py. |
| `lazy-python.tests.md` | Python test placement, naming, and writing discipline — use the lazy-python.test-writer agent. Triggers on tests/**/*.py. |

## Hooks

| Hook | Trigger | Description |
|---|---|---|
| `lazy-python.check-style` | `Edit\|Write` | PostToolUse hook for lazy-python. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-python@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-python:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-python.audit
/lazy-python.check-style
/lazy-python.install
```
