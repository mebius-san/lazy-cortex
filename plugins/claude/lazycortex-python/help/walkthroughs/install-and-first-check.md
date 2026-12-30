---
chapter_type: walkthrough
summary: "Install lazycortex-python, let the install bring the project venv up to date, then run chk-py all -q and tst-py -q to prove the checker stack is clean."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Install-and-first-check flow"
  request: "Sequence diagram: user runs /lazy-python.install (quiet install wizard, detail out of scope here); the install creates or updates the project-local .venv from pyproject.toml with mypy/pylint/pytest/ruff plus pytest-clarity/pytest-sugar/pytest-xdist → user runs cli/chk-py all -q from a terminal → the shared venv resolver probes $VIRTUAL_ENV, then the target venv ([tool.lazy-python] venv or <repo>/.venv), finds it usable (checker tools present and every declared requirement met) and activates it (it would configure only a missing or unusable one itself, unless protected mode or bootstrap-fallback = false forbids it) → the seven-step gate runs in order: pcf, toi, cmp, mypy, rf (ruff), pylint, pyc (stray-bytecode check, always whole-project, last), each reporting clean on the still-untouched repo (the guideline-review phase is deliberately NOT part of this run — it has its own cadence) → user runs cli/tst-py -q to confirm the same venv's pytest works → pytest completes with no failures."
  kind_hint: sequence
source_skills:
  - lazy-python.install
  - cfg
  - chk
  - tst
  - pcf.py
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 51c39b8db464212c08e6cd6c016e68980a56736b8b51e816b375637b8c04e699
code_sha: 9eec0fd5a475f596813df25839d3e0ba5f0ca8de23e0775645d957ea9e65353a
---
# Bootstrap the plugin in a clean repo and confirm the checker stack is wired up

This walkthrough is for anyone enabling `lazycortex-python` in a repo for the first time and wanting proof — not just an install report — that the checker stack actually works: the project-local venv is ready, and the aggregator wrappers run clean end to end.

## Outcome

After this walkthrough you have:

- The plugin installed — the four rule mirrors in `.claude/rules/` (style, docstrings, tests, and failing-tests, which tells Claude to judge a failing test before touching either side and never to edit or exclude a test without your explicit yes), `cli/cfg-py` / `cli/chk-py` / `cli/tst-py` / `cli/prf-py` wrappers plus the plugin locator they run (`cli/cortex/lazy_python_locator.py`) and the mypy plugin shim at `cli/mypy/protected_access.py` (no exec bit required — the wrappers launch through `bash`), matching human-facing `~/.local/bin/cfg-py` / `chk-py` / `tst-py` / `prf-py` copies, bootstrapped `pyproject.toml` sections, and overlay stubs under `docs/guidelines/python/` all in place (see the **install-and-audit** block article for the full wizard).
- A project-local `.venv` at the repo root (or at the path your `pyproject.toml` names under `[tool.lazy-python] venv`), configured from your `pyproject.toml`: an interpreter that satisfies `requires-python` (or `.python-version`), your project dependencies, extras and dependency groups, plus the checker tools `mypy`, `pylint`, `pytest`, `ruff`, `pytest-clarity`, `pytest-sugar`, and `pytest-xdist`. The install brings it up to date near the end of its run; later `chk-py` or `tst-py` configure it automatically when it is missing or unusable, and `cfg-py` configures it on demand.
- A completed `chk-py all -q` run reporting all seven deterministic steps clean — `pcf`, `toi`, `cmp`, `mypy`, `rf` (ruff), `pylint`, `pyc` — and a completed `tst-py -q` run confirming the same venv's pytest works.
- Confidence that the venv resolver and the seven-step gate are correctly wired before you start relying on them for real edits.

## What you need

- `lazycortex-core` installed and enabled in Claude Code (this plugin layers on its runtime).
- `lazycortex-python@lazycortex` installed and enabled — `enabledPlugins` in your `~/.claude/settings.json`.
- Python 3.12+ reachable on `$PATH`, and `uv` on `$PATH` so the project venv can be created or updated (`brew install uv` on macOS).
- A terminal at the repo root — the wrappers run standalone once deployed, no Claude Code session required.

## The journey

### Step 1 — Install the plugin

```
/lazy-python.install
```

This is a quiet, nearly prompt-free install. Plugin-owned files (rule mirrors, wrappers, the scaffold template) are refreshed from the plugin without asking, and your own config (`pyproject.toml`, overlay guidelines, `.gitignore`, `lazy.settings.json`) only gains what it lacks — a value you already set always stands, and nothing is asked about it. The one prompt it can ever raise is when your repo ships more than one recognised environment-bootstrap script: you pick once which one `python.env_source` should record, or skip. The full step-by-step breakdown — rule mirroring, wrapper and mypy-shim deployment, the `~/.local/bin/cfg-py` / `chk-py` / `tst-py` / `prf-py` human-facing copies, the PyCharm `pch` probe, `pyproject.toml` bootstrapping, overlay scaffolding under `docs/guidelines/python/`, scaffold-template sync, `env_source` detection, agent-model-tier and code-reviewer-expert registration, the step that lists an in-checkout project venv among the links every isolated job worktree carries, the step that brings the project venv up to date, and the last step, which points the venv's bytecode at a cache directory so `__pycache__/` folders stay out of your working tree — is covered in the **install-and-audit** block article, not here. If your repo kept overlay guidelines at the older `docs/guidelines/<topic>_guidelines.md` location, `/lazy-core.setup` runs the plugin's migration that moves them into `docs/guidelines/python/`; the install itself never moves them.

**Verification gate**: the install ends with a one-line-per-step report. Confirm every line shows an outcome word (`installed`, `unchanged`, `refreshed`, a wrapper line ending in `gitignore-ensured` or `gitignore-already-present`, `pyproject-bootstrapped + pch-skipped-no-pycharm`, etc.) with no `ERROR`. Once that report is clean, `cli/cfg-py`, `cli/chk-py`, `cli/tst-py` and `cli/prf-py` (a profiling runner this walkthrough does not use) exist at the repo root — run through `bash`, no exec bit needed, so a mode-blind sync client can never break them — and `~/.local/bin/cfg-py` / `chk-py` / `tst-py` / `prf-py` are installed alongside them, so a bare `cfg-py` / `chk-py` / `tst-py` / `prf-py` works from anywhere under the repo once `~/.local/bin` is on your `$PATH` (the install report calls out a `path-warning` if it isn't). The install also makes sure a bare `.venv` line (no trailing slash) is in your `.gitignore`, so the project venv never lands in a commit; the slash is left off on purpose, because in an isolated job worktree the venv arrives as a symbolic link, which a directory-only `.venv/` pattern would not ignore. A directory-only `.venv/` line you already have loses its slash in place; the rest of the file is untouched. The worktree step reports one of `worktree-link-added`, `worktree-link-already-present`, `worktree-link-not-needed` (the venv lives at an absolute path outside the checkout), `worktree-link-unreachable` (a relative `[tool.lazy-python] venv` that climbs out of the checkout; the fix is an absolute path there) or `worktree-link-failed` (`pyproject.toml` does not parse; fix it and re-run). The link matters once expert jobs run in isolated git worktrees: a gitignored `.venv` is not in a fresh worktree, so without the link `chk-py` and `tst-py` would break inside the job. The venv step comes next and reports `venv-fresh` (already up to date), `venv-configured` (created or updated now) or `venv-refresh-failed` (for example no `uv` on `$PATH`; the report carries the tool's output, so fix what it names and re-run the install or `cfg-py`), followed by a `daemon-venv-<state>` line for the checkout this host's daemon runs in. The last line is the bytecode step: `pth-installed`, `pth-unchanged` or `pth-refreshed` means the venv now sends its bytecode to `${XDG_CACHE_HOME:-$HOME/.cache}/python-bytecode` (a prefix you already set is kept), and `pth-no-venv` means there was no venv yet, in which case `cfg-py` writes the same file when it creates one. A `pth-failed` line is a warning that carries the reason; the project's `pyproject.toml` could not be read. If the `pyproject.toml` step could not make a safe edit on its own (for example, a section without a header line of its own), the report ends that line with `+manual-edit` and prints what to change by hand — apply it yourself, because the install never forces such an edit.

### Step 2 — Run the seven-step gate and let it build the venv

From a plain terminal at the repo root:

```
bash ./cli/chk-py all -q
```

`chk-py` is the rendered wrapper around the plugin's shared `chk` aggregator, launched through `bash` — the tracked copy carries no exec bit on purpose, so it keeps working even after a git client that resets file modes to `100644`. If `~/.local/bin` is on your `$PATH` (Step 1's install put the human-facing copy there), the same run is just `chk-py all -q` typed from anywhere under the repo. `all` runs seven deterministic checks in order — `pcf` (code format; pytest test files are exempt from its assert and magic-literal checks by default, and a `# waiver:` comment is honoured), `toi` (type-only imports), `cmp` (`py_compile` syntax check), `mypy`, `rf` (ruff), `pylint`, and `pyc` (stray-bytecode check) — against `.` by default, skipping any file your `.gitignore` excludes (so the project `.venv/` and other ignored output never show up as findings). The last step, `pyc`, always covers the whole project, ignores any path you pass, and fails when it finds a `__pycache__` directory in the project tree; a project can switch it off with `stray-pycache-check = false` under `[tool.lazy-python]`. The checker sections the install ships also leave a `trials/` directory out of every check, because it holds release scenarios rather than your code; a project installed earlier gets the same entry from a migration step that `/lazy-core.setup` runs. The shipped sections likewise keep the `specs/` catalog in the project root, with its mockups and data samples, out of the format, type and lint checks, while a deeper directory named `specs` is still checked. A checker list your `pyproject.toml` already had is left as it was by the install; `/lazy-core.setup` runs a migration step that adds the catalog to it (the directory `spec.vault_root` names, else `specs`), and names any list you have to extend by hand. Run from a subdirectory, the wrapper still resolves the repo root, so the venv is never created in the wrong folder. Before the first check runs, the shared venv resolver looks for a usable venv in this order: an already-activated `$VIRTUAL_ENV` that carries the checker tools (used as is — nothing is installed into it; one that lacks a tool is passed over with a one-line note naming it), then the target venv — the `[tool.lazy-python] venv` path from `pyproject.toml` when set, otherwise `<repo>/.venv`. The target venv is usable when it carries the checker tools and meets every requirement your project declares, its Python requirement included; a venv that holds more than the project asks for is still usable. Only a venv that cannot check its own requirements (its Python has no `packaging`) is judged by its configuration stamp against `pyproject.toml` instead. After a clean install the venv is ready, so the resolver simply activates it and the first check starts at once. If the venv is missing or unusable, the resolver configures it from `pyproject.toml`: `uv` picks an interpreter that satisfies `requires-python` / `.python-version`, then installs your project dependencies, every extra and dependency group, and the checker tools `mypy`, `pylint`, `pytest`, `ruff`, `pytest-clarity`, `pytest-sugar`, and `pytest-xdist` — recreating the venv if its interpreter no longer satisfies the project's Python requirement, otherwise updating it in place.

The automatic configure has two opt-outs. In protected mode (`LAZYCORTEX_PROTECTED` set) nothing is installed: a missing or unusable venv stops the run with a message naming the cause and asking you to run `/lazy-python.install` or `cfg-py` from an interactive session. With `bootstrap-fallback = false` under `[tool.lazy-python]` a missing or unusable venv also stops the run, and the message points you at `cfg-py`. Outside protected mode, `bash ./cli/cfg-py` creates or updates the venv on request, without running any check; in protected mode it refuses to run. `bash ./cli/cfg-py --if-stale` leaves a fresh venv (checker tools present and configuration stamp matching `pyproject.toml`) untouched and prints `fresh`, otherwise configures it and prints `configured`.

The guideline-review phase (`chk-py review`) is deliberately **not** part of this run. It used to be a step of `all`, but it now runs on its own cadence — recommended at the end of a logical unit of work, mandatory at the end of a full cycle of planned work — so its fixed per-dispatch cost (the whole guideline canon, every time) is paid once per unit of work rather than once per `chk-py all` invocation. It is pure stdlib and skips the venv entirely, so it also works from pre-commit and CI. See "After you're done" below for how to run it.

**Verification gate**: expect the run to start immediately, because the install already built the venv; only if the venv had to be configured here does the first run take longer (venv creation plus installing your project's dependencies and the checker tools), and every later run reuses it. The output prints `>>> [N/7] <step> - ...` for each step it reaches; a step that fails stops the run, and a `chk all: FAILED at <step>` line names the steps that did not run. On a clean tree you should see all seven report success with no `ERROR`, no `py_compile errors detected`, and no violation lines. Read the `pcf` step by its closing summary line (`Success: no issues found in <N> source files` or `Found <M> issues in <K> of <N> source files`), not by the exit status: `pcf` exits 0 whatever it finds, so its findings never turn `chk-py` red on their own, yet each one is still work to fix (or to waive where its check allows). If any check reports findings, those are real issues against your existing code, not an install problem — work through them (or point `bash ./cli/chk-py all -q <path>` at a single known-clean file first to confirm the plumbing) before treating the checker stack as verified.

### Step 3 — Confirm the shared venv also serves pytest

```
bash ./cli/tst-py -q
```

`tst-py` uses the same venv resolver as `chk-py`, so it activates the venv the previous step reused (and would configure it the same way if it were missing or unusable), then runs `pytest -q` across everything under `tests/` (a bare `tst-py` and `tst-py all` are the same whole-suite run; `tst-py <module>` scopes to `tests/<module>/`). It also loads a small dedup plugin so a test collected twice through re-export shims runs only once, and a CPU-yield plugin that lowers the test run's priority so the machine stays responsive. Because `pytest` (plus the `pytest-clarity`, `pytest-sugar` and `pytest-xdist` plugins) is already in the project venv, this step should activate instantly with no new installs. Same as Step 2, a bare `tst-py -q` works instead once `~/.local/bin` is on your `$PATH`.

Two environment variables change the run, and neither is needed for this first check. Setting `LAZYCORTEX_TST_PASSTHROUGH_PY` to anything but empty or `0` switches `tst-py` to passthrough mode, meant for a project's own test runner that calls it: every argument goes to pytest as given, with no module check, no `-q` handling and no dedup plugin, so the caller owns what runs. Setting `LAZYCORTEX_TOOL_PYTEST` to the path of a pytest executable skips the venv resolver and runs that pytest instead; a path that names no file is refused. If your repo records a bootstrap script as `python.env_source` (the install does this when it finds exactly one of `cli/env`, `.env.sh` or `scripts/env.sh`), both `chk-py` and `tst-py` source it after the venv is active.

**Verification gate**: on a repo with no `tests/` directory yet, `tst-py` refuses up front with `tst: no tests/ directory at or above <dir>` instead of running pytest — that is expected on a fresh repo and not a venv problem; add your first test under `tests/` and re-run. `tst-py <module>` with no `tests/<module>/` directory is refused too: that message says the directory does not exist and lists the modules that do. On a repo with existing tests, confirm the run completes with `0 failed` (whatever the passed/skipped counts happen to be). Either outcome confirms the venv resolver and the pytest wiring both work. If a test does fail on a repo with existing tests, the failing-tests rule installed in Step 1 applies: the failure is judged first, and no test is edited or excluded from the run without your explicit yes. A hard error here (e.g. `pytest: command not found`) means the project venv didn't build correctly; run `bash ./cli/cfg-py` to rebuild it and re-run `bash ./cli/chk-py all -q` to diagnose before moving on.

## After you're done

`bash ./cli/chk-py all -q` (or bare `chk-py all -q` once `~/.local/bin` is on `$PATH`) is the routine gate to run before committing any real edit — it stays fast because it never touches the guideline-review phase. `bash ./cli/tst-py -q` (or `tst-py <module> -q` to scope to one `tests/<module>/` directory) is the routine test pass once you have tests to run.

`chk-py review` is the separate guideline-review pass — run it at the end of a logical piece of work, and mandatorily at the end of a full cycle of planned work. It resolves its scope from the working-tree diff plus any untracked `.py` files (or `chk-py review --base <ref>` to widen the scope to everything since a given commit, so a unit of work with intermediate commits gets reviewed as a whole rather than just its tail), builds a manifest of every applicable guideline layer, and prints a dispatch directive naming the `lazy-python.code-reviewer` agent — by default it calls no LLM itself, so it also works unattended from pre-commit and CI. A manifested-but-undecided review exits `2` (`PENDING`): dispatch the named agent against the printed manifest and render its findings with `chk-py review --render <findings.json>` to close it.

The project venv persists at the repo root and is reused by every future `chk-py` / `tst-py` run — they reconfigure it only when it is missing or unusable, for example after you add a dependency or raise the Python requirement to something the venv does not meet. A re-run of `/lazy-python.install` refreshes it when its configuration stamp no longer matches `pyproject.toml`, and `bash ./cli/cfg-py` reconfigures it on demand. If you ever suspect the install itself has drifted (missing wrapper, stale rule mirror, broken venv resolution) rather than the checker findings themselves, `/lazy-python.audit` — covered in the install-and-audit block article — is the read-only diagnostic to reach for before re-running install. Among its checks, one warns when an isolated job worktree would run without the venv link; the repair is a re-run of `/lazy-python.install`, which records the link.

## Install-and-first-check flow

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant installWizard as /lazy-python.install
  participant chkPy as cli/chk-py
  participant venvResolver as Shared venv resolver
  participant targetVenv as Target venv
  participant tstPy as cli/tst-py

  user->>installWizard: run /lazy-python.install
  installWizard->>targetVenv: create or update project-local .venv from pyproject.toml
  Note over installWizard,targetVenv: mypy, pylint, pytest, ruff plus pytest-clarity, pytest-sugar, pytest-xdist
  user->>chkPy: cli/chk-py all -q from a terminal
  chkPy->>venvResolver: resolve the venv
  venvResolver->>targetVenv: probe $VIRTUAL_ENV, then [tool.lazy-python] venv or repo/.venv
  targetVenv-->>venvResolver: usable, checker tools present and every declared requirement met
  Note over venvResolver,targetVenv: configures only a missing or unusable venv itself, unless protected mode or bootstrap-fallback = false forbids it
  venvResolver-->>chkPy: activated venv
  chkPy->>chkPy: run pcf, toi, cmp, mypy, rf (ruff), pylint
  chkPy->>chkPy: run pyc last (stray-bytecode check, always whole-project)
  chkPy-->>user: all seven steps report clean on the still-untouched repo
  Note over user,chkPy: guideline-review phase is deliberately not part of this run, it has its own cadence
  user->>tstPy: cli/tst-py -q
  tstPy->>targetVenv: run pytest from the same venv
  targetVenv-->>tstPy: no failures
  tstPy-->>user: pytest completes with no failures
```
