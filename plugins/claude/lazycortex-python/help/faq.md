---
chapter_type: faq
summary: "Answers to common questions about installing, running, and customising lazycortex-python across style, docstrings, knowledge markers, tests, and the checker stack."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-python.install
  - lazy-python.audit
  - lazy-python.check-style
  - lazy-python.docstring-writer
  - lazy-python.test-writer
  - lazy-python.code-reviewer
  - lazy-python.bug-hunter
  - lazy-python.domain-writer
  - lazy-python.contract-writer
  - chk
  - tst
  - pcf.py
  - toi.py
  - pch.py
  - review.py
  - lazy-python.coding-guidelines
  - lazy-python.checking-guidelines
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 04c992c5f5bca457ec5e6e26de9156538fa958d6d9ad19335472cee718f1fd37
code_sha: 46fb0afcc37c3d177bc5a08ffba58098c29b926bb264de5bbd2f77e9eb94c398
---
# Frequently asked questions

## Do I need to re-run `/lazy-python.install` after a plugin update?

It depends on what you want to pick up. The `cfg-py`, `chk-py`, `tst-py` and `prf-py` wrappers self-resolve the active plugin at exec time — they locate the current plugin source each time they run, so they keep working correctly across a `/plugin update` without a re-install. Any new canon rules, updated checker configuration, or new overlay stubs that came with the update do require a re-run of `/lazy-python.install`, because those artifacts land in your project tree only when the install phases run.

A practical rule: re-run `/lazy-python.install` after any plugin update where the release notes mention changes to rules, `pyproject.toml` defaults, or the wrapper scripts themselves. The install is idempotent — it refreshes the plugin-owned mirrors (rules, wrappers, the locator copy, the mypy shim), writes the bytecode `.pth` file into the project venv (Step 7.9) and adds missing sections and keys to files you own; your existing project additions are left untouched. It also brings the project venv up to date when it is missing or stale (Step 7.8), so a re-run is the quickest way to repair an environment a daemon job could not use.

If the update moved files your repo already carries — for example the overlay folder change described in the overlay question below — the move is a migration step that `/lazy-core.setup` runs after the install chain, not something the install does.

---

## The PostToolUse hook is not firing after install. How do I enable it?

The hook auto-registers from the plugin's `hooks/hooks.json` manifest when the plugin is enabled — no step in `/lazy-python.install` writes to your `settings.json`. If the hook is not firing, check that `lazycortex-python@lazycortex` appears in `enabledPlugins` in your `~/.claude/settings.json`, then restart Claude Code. The hook takes effect on the next `.py` edit once the session is live.

---

## `/lazy-python.audit` reports Check 1 as FAIL (drift). What does that mean?

One or more of the mirrored rule files under `.claude/rules/lazy-python.*.md` has drifted from the plugin canon — either a manual edit was made to a file that is plugin-managed, or the install was interrupted. Re-run `/lazy-python.install` to restore them. The install intentionally overwrites the mirror; any changes you wanted to make to those rules belong in your project overlay under `docs/guidelines/python/`, not in the mirrored files themselves.

---

## `/lazy-python.audit` warns about PyCharm inspect.sh (Check 6). Is that a problem?

Not for most of the checker stack. `pch.py` (the PyCharm inspection phase) requires `inspect.sh` from a PyCharm installation, but the other phases — `pcf`, `toi`, `cmp`, `mypy`, `ruff`, `pylint`, and `review` — run without it. Without `[tool.pch]` in `pyproject.toml`, `chk-py pch` skips cleanly; install adds that section only when it finds PyCharm. `pch` is also not part of the `chk-py all` gate; it is a separate, slower manual subcommand (`chk-py pch <file>`). If you do not have PyCharm installed, Check 6 will always be `WARN` and `chk-py pch` will be unavailable. The rest of the pipeline remains fully functional.

---

## `/lazy-python.audit` warns about the venv (Check 11). How do I fix it?

Check 11 warns about a recoverable venv problem: the venv it finds is missing checker tools or the pytest plugins, it is stale against your `pyproject.toml` requirements (its `.lazy-python-cfg` stamp no longer matches, or is absent), `bootstrap-fallback = false` is set and there is no venv, or `uv` is not on `$PATH`. When the venv at fault is an activated `$VIRTUAL_ENV` that lacks checker tools, install them into it or deactivate it. For the project venv, the fix is `cfg-py` (a `/lazy-python.install` re-run also refreshes a stale venv in its Step 7.8): run it from an interactive session or console (it refuses in protected mode, when `LAZYCORTEX_PROTECTED` is set), after installing `uv` first if that is what is missing (`pip install uv` or the standalone installer). `cfg-py` builds or updates the project venv — `<repo>/.venv` unless `[tool.lazy-python] venv` names another path — from your `pyproject.toml`. A repo with no venv yet reports `PASS` while `uv` is present, because the first `cfg-py`, `chk-py` or `tst-py` run creates it. The audit judges freshness by the setup record, whereas `chk-py` and `tst-py` themselves run in any venv that holds every declared requirement; a venv shared across branches can therefore draw this warning and still run the checks. When a runner does stop, its message names each missing requirement.

---

## How does `chk-py` decide which Python environment to use?

Every `chk-py`, `tst-py` and `prf-py` run resolves the venv first, in order: an already-activated `$VIRTUAL_ENV` that carries the checker tools (used as is; nothing is installed into it — one that lacks a tool is passed over, and the wrapper prints which tool is missing before it moves on), then the target venv — the path set as `venv` under `[tool.lazy-python]` in `pyproject.toml` when present, otherwise `<repo>/.venv`. The target venv counts as usable when it carries the checker tools and every requirement your `pyproject.toml` declares is installed in it, judged by the venv itself rather than by whether it was set up against exactly the current requirement text. A venv shared by several branches therefore does not block a branch that needs less than the venv holds, and a run that accepts it leaves its setup record untouched; editing an unrelated section such as `[tool.ruff]` changes nothing. A venv that cannot check itself falls back to its setup record (the `.lazy-python-cfg` stamp). When the venv is missing or unusable, the wrapper configures it from `pyproject.toml` on its own: `uv` picks an interpreter that satisfies `requires-python` / `.python-version`, then installs your project dependencies, extras, dependency groups and the checker tools. `cfg-py` does the same on request without running any check. Two opt-outs stop the automatic configure and point you at `cfg-py` instead: protected mode (`LAZYCORTEX_PROTECTED` set) and `bootstrap-fallback = false` under `[tool.lazy-python]`. A daemon job never sets up or repairs its environment: when the venv is missing or stale there, the runner stops and prints the actual cause — no venv, a missing tool, each declared requirement the venv does not meet (named with what is installed in its place), an absent or outdated setup record and what changed when the venv could not check itself, or an interpreter that does not match — and asks the operator to run `/lazy-python.install` or `cfg-py`. Once a venv is active, the wrappers separately check `python.env_source` in the nearest `.claude/lazy.settings.json` — searched from where you run the command up to the root of its checkout, so a plain subdirectory reads its checkout's file, a nested project with a settings file of its own reads that one, and a linked worktree reads its own — and if it names a repo-specific bootstrap script, that script is sourced in the same shell before any checker, `pytest` or profiled program runs, so provider credentials or secret-path exports your project depends on are in place first. Two subcommands skip the venv resolver, and the bootstrap script with it, because both are pure stdlib: `review` and `pyc`. So the guideline-review phase also works from pre-commit hooks and CI runners that never set up a venv.

`python.env_source` is not something you set by hand: `/lazy-python.install` Step 7 detects a recognised bootstrap script (`cli/env`, `.env.sh`, or `scripts/env.sh`) in your repo and records it automatically, in the same settings file the runners read it from; a relative value is resolved against that file's directory. Zero or one candidate is handled silently; if more than one is found, install asks once which script to use. A value already on record is never re-asked or overwritten. `/lazy-python.audit` Check 19 does inspect it: it reports `FAIL` when the script the key names is not a file, because `chk-py` and `tst-py` abort before they run in that case. Fix the path or remove the key. An absent or blank key passes.

---

## How do I actually run `cfg-py`, `chk-py`, `tst-py` and `prf-py` — bare, or through `bash`?

Two ways, and both are wired up by `/lazy-python.install`. Step 2b deploys `cfg-py`, `chk-py`, `tst-py` and `prf-py` into `~/.local/bin` — the only files this plugin ever marks executable, since they live outside every repo and no mode-blind git sync can strip the bit off them. Each one walks up from your current directory to the nearest `<repo>/cli/chk-py` (or `cfg-py` / `tst-py` / `prf-py`) and runs it, so once `~/.local/bin` is on your `$PATH`, the bare `cfg-py`, `chk-py all -q` / `tst-py <module> -q` / `prf-py <script>` commands work from anywhere under a repo that has also run Step 2.

If `~/.local/bin` isn't on your `$PATH` yet, use the repo-local copy directly with an explicit interpreter: `bash ./cli/cfg-py` / `bash ./cli/chk-py all -q` / `bash ./cli/tst-py <module> -q` / `bash ./cli/prf-py <script>` from the repo root. The repo-local `cli/cfg-py` / `cli/chk-py` / `cli/tst-py` / `cli/prf-py` wrappers Step 2 deploys deliberately carry no executable bit — they used to, but a mode-blind git client (obsidian-git on Android, some Windows checkouts) silently strips the bit on pull, which broke the wrapper outright. Running it through `bash` sidesteps that failure mode for good, at the cost of typing `bash` in front of the command when the home wrapper isn't reachable.

---

## When should I use `/lazy-python.check-style` versus the PostToolUse hook?

The PostToolUse hook runs `pcf.py` automatically on every `.py` edit and surfaces violations inline in the next turn — it is your fast inner loop. `/lazy-python.check-style` is the deeper six-step review you invoke before committing: it adds a manual pass over semantic issues the automated checkers cannot see (docstring quality, contract consistency, guard-clause coverage, special-comment preservation), then runs the `chk-py all` sweep per file, per directory and over the whole project, fixes what is left, and re-verifies with `chk-py all` plus `tst-py`. The guideline review (`chk-py review`) is a separate phase, not part of that sweep. Use the hook continuously and `/lazy-python.check-style` at the end of a meaningful edit batch.

---

## Which checks and tests should run when? The whole suite takes too long after every edit.

The always-loaded style rule's Verification Order scopes each run by the moment of the work. After every task or fix, run the local check (`chk-py all <file>.py -q`) and then the local tests (`tst-py <module> -q`), and only once the check is clean. A finding anywhere in the project keeps the work open, whether or not the change opened that file and whether or not it predates the change: fix it, or waive it with a real reason where its check allows a waiver. The whole-project check (`chk-py all -q`) runs when the implementation is complete, after each cycle of review and fixes, and before any commit — not after a single task. The guideline review (`chk-py review`) runs on its own cadence, batched over the whole change. The whole test suite (`tst-py -q` with no module) runs once, at the final gate, together with the whole-project check, and only when nothing is left open: implementation complete, the review has run as many rounds as the rule of your session or job calls for, every fix done. It is never a per-task, per-fix, per-review-round or pre-commit step, because a fix that follows an open finding invalidates the run. Read the full output of both final-gate commands; a filtered view hides failures in code the change reaches indirectly. Green means both exit 0 and each of `pcf`, `toi` and `mypy` ends with its `Success` line, because `pcf` reports its findings only in that summary line, never in the exit status. If your project declares its own runner through `python.check_cmd` / `python.test_cmd`, that command replaces `chk-py` / `tst-py`, and the order stays the same.

---

## Can I run `mypy`, `pylint`, or `ruff` directly instead of `chk-py`?

No. The plugin enforces running all style and type validation through `chk-py`. The aggregator runs `pcf`, `toi`, `cmp`, `mypy`, `ruff`, `pylint` and `pyc` in that order with shared config from `pyproject.toml` (the guideline review, `chk-py review`, is its own subcommand); calling any one tool directly skips earlier phases and can produce misleading results. Similarly, use `tst-py` rather than raw `pytest` — the wrapper applies project-wide pytest args and uses the correct venv, and it takes the bare module name (`tst-py core -q`, `tst-py billing -q`), never a file path or a `.py` filename.

---

## I passed a directory to `chk-py` and files under it were not checked. Why?

When a checker scans a directory inside a git checkout, it sees what the repository sees: tracked files and new files git does not ignore. Anything git ignores — installed third-party packages, build output, a vendored tree — is somebody else's code and is skipped by a scan that only passes through it. Two cases are still checked: a single file you name explicitly is always checked, whatever git ignores, and a directory that git ignores as a whole is scanned in full when you name it on purpose. Outside a git checkout no ignore rule exists, so the whole directory is scanned apart from the venv and bytecode caches. If git's listing fails for a directory inside a checkout, the scan falls back to walking the tree and prints the failure on stderr rather than passing over it silently.

---

## I set `jobs = 0` (or more than 1) for pylint in my project config, but `chk-py` runs it on one process. Why?

`chk-py pylint` always passes `--jobs=1`, and the command-line flag overrides whatever `jobs` value your project config carries. A parallel pylint run needs a process pool whose start-up check reads a system limit that the Claude Code sandbox forbids, so inside a sandboxed session or a daemon job pylint would crash before checking anything. The set of checks that run is the same; only the process count differs.

---

## I passed a directory to `chk-py mypy` and it didn't flag anything under `tests/`. Is `exclude` swallowing it?

It used to, and that's now fixed. mypy applies its own config `exclude` pattern while it discovers files under a directory argument, but never to a file named directly on the command line — so `chk-py mypy tests/` was silently subject to the same exclude a bare recursive run would honor, even though you named `tests/` explicitly. `chk-py mypy` now expands an explicitly-named directory into its actual `.py` files before invoking mypy, so every file under it is checked regardless of `exclude`. A bare `chk-py mypy .` is unaffected — that recursive form is exactly where `exclude` is supposed to apply.

---

## What is `chk-py review`, and why is it not part of `chk-py all`?

It is the guideline-review phase — its own command, deliberately not a step of `chk-py all`, which runs seven deterministic checkers and stops (one review dispatch carries the whole guideline canon, so it runs once per unit of work, not per edit). Unlike those seven, `review.py` does not run a deterministic tool against your code — it resolves the scope (your current working-tree diff plus untracked files, or explicit paths you pass), collects every applicable canon and overlay layer, and writes a manifest under `.runtime/lazy-python/review/` in your project. It then prints that manifest path and names the `lazy-python.code-reviewer` agent to dispatch against it — a judgement pass over clauses no checker AST-walk can prove (comment purpose and density, `# guard:` semantics, naming-prefix correctness, useless intermediate variables, docstring-vs-code contract drift, suppression hygiene). Dispatch the agent against that manifest; it writes a findings document (FAIL / WARN / INFO) and never edits your code itself. `chk-py review --render <findings.json>` renders the findings the agent already produced, and is what actually clears the gate.

---

## `chk-py review` exits with `review: PENDING` even though every other check is clean. How do I clear it?

A pending review fails instead of passing silently: `review.py` exits a distinct `PENDING` code (2) whenever the scope has changed since its last review and nobody has decided it yet. Dispatch the `lazy-python.code-reviewer` agent against the manifest path printed just above the `PENDING` line, then run `chk-py review --render <findings.json>` — that render step is what actually clears the gate, and it exits non-zero itself if the agent found a `FAIL`. `review.py` also takes a `--base <ref>` flag to resolve the scope against a landed range (a unit of work that shipped intermediate commits) instead of the current diff plus untracked files. For CI or automation where the `claude` CLI is installed but no one is present to dispatch manually, set `CHK_REVIEW=headless` — `review.py` dispatches the reviewer agent itself through the CLI and renders its findings in the same run. That is the only `CHK_REVIEW` value the script reads; there is no `skip`, and a context that cannot dispatch asks the operator rather than exiting 0 with nothing decided. A scope that has not changed since its last real review — neither the reviewed files nor any guideline layer — reuses those findings rather than re-manifesting; editing the canon, your overlay, a Python-scoped rule, or `CLAUDE.md` re-manifests it.

---

## `chk-py` is flagging blocks for missing a purpose comment. What is `check_block_comments`?

`pcf` now proves presence of a purpose comment mechanically, on top of the review phase judging whether it says anything. `check_block_comments` (on by default) flags any block inside a function body whose first line after the blank separator is not a comment — including a lone trailing `return x`, which counts as a block on its own. A `# waiver:`, `# noqa`, `# type:`, `# pylint:`, `# fmt:`, or `# noinspection` line does not count as a purpose comment; those are directives. Clause headers, split-call continuations, the docstring, nested-function headers, and the body's own opening block are left alone — the check only fires on blocks after a blank-line separator.

Getting `pcf` green does not mean the review pass will be clean too: presence is now structural and belongs to `pcf`, but meaningfulness still belongs to `chk-py review` and the `lazy-python.code-reviewer` agent, which flags a comment that just restates the code below it (`# return the result` above `return result`) or names the syntax rather than the intent.

To disable the check, set `[tool.pcf] check_block_comments = false` in `pyproject.toml` — but silently switching off a checker without the user's explicit approval for that exact change is a serious violation per the checking guidelines. Don't turn it off on your own judgement; propose it and ask.

---

## `chk-py` is flagging a cached function for missing a `# opt:` clause. What is `_check_cache_markers`?

`pcf` now proves presence of a cache's `opt:` marker mechanically, the same presence-vs-meaning split it applies to purpose comments. Any definition decorated with `functools.cache`, `lru_cache`, or `cached_property` — bare or qualified, called or not — is flagged unless the contiguous comment block directly above the first decorator carries an `# opt:` with a non-empty clause. A `# waiver: <reason>` covering the first decorator line exempts it, with the same reach any other waiver has. A hand-rolled memo dict or precomputed table carries no decorator for `pcf` to key on — catching those, and judging whether a clause actually names the real assumption rather than the speed win, stays with `chk-py review` and the `lazy-python.code-reviewer` agent.

The clause itself changed meaning too: `# opt:` now records the assumption outside the marked lines that keeps the optimization correct — which inputs the cached value depends on, what would invalidate it — not the speed win. A clause that reads "faster lookup" instead of naming the assumption passes `pcf` (the clause is non-empty) but is a finding at review time.

---

## `chk-py` is flagging a comment or docstring line for not being written in a configured language. What is this check?

`pcf` proves the *language* of every comment and docstring, on top of proving content and format: `check_language` (on by default, admitting only `english`) walks each letter in a comment or docstring and reports the first one whose Unicode script belongs to no configured language — one finding per offending line, naming the character and the languages the project allows. Punctuation, digits, and symbols carry no language and never trip the check.

This backs the coding canon's *Source Language* rule: every source file — comments, docstrings, `Domain(…)` and `Contract:` blocks, log messages, error strings, identifiers — is written in English regardless of the language a project's own documents, specs, or operator conversations are in. A project's configured language governs *generated* documents (the domain-spec writer translates a group's `Domain(…)` blocks into that language when it materialises the doc); the source block it translates from stays English. A quoted foreign-language literal the code genuinely handles — a user-facing string, a test fixture, a term being matched — is data, not prose, and is exempt.

To admit an additional language, set `[tool.pcf] allowed_languages = ["english", "<language>"]` in `pyproject.toml`; a letter belonging to any listed language's script is accepted. A genuinely one-off exception (a proper noun, a quoted foreign term inline in prose) takes a `# waiver: <reason>` comment like any other pcf finding — propose the change and get the user's explicit approval rather than widening `allowed_languages` on your own judgement, per the checking guidelines' rule against silently loosening a checker.

---

## `chk-py` is flagging a comment or docstring for pointing at a spec file. What is the `spec-link` check?

`pcf`'s `spec-link` check backs the comment canon's rule that a comment or docstring never points at a spec file by its path (for example `docs/specs/<name>-design.md`). A spec gets renamed, split, or deleted while the path in the code stays, so the pointer goes stale and carries a decision's history into the code instead of the rule itself. The fix is to state the rule in the comment or docstring and drop the path.

The check is opt-in and off by default. It runs only when `[tool.pcf] spec_link_paths` lists your project's spec directories, such as `["docs/specs/"]`; with the key absent or empty, nothing is assumed and nothing is reported. When it is on, it reports every path to a `.md` file that starts with one of those directories and appears in a comment or a docstring, one finding per path, on the line that carries it. A listed directory has to be the whole start of the path (a leading `./` and a trailing slash are ignored); a directory name that only appears in the middle of a path, or only begins like a listed one, does not match. Whether the file exists does not matter, because the fault is the pointer. String literals are never scanned, since a quoted path is data the code handles.

One link is allowed: the `<path>#D-NNN` token on the line of a `Decision:` marker comment, because it names a recorded decision rather than a document that can be reorganised. The same token in any other comment, on a continuation line, or in a docstring is a finding like any other. A mention of a spec in words, without a path, is not a `pcf` finding; judging it stays with `chk-py review`.

Code whose subject really is spec paths (a spec checker, a spec test fixture) takes `spec_link_paths = []` in a `[tool.pcf.overrides]` entry for its own paths. Turning the check off for other code is the same kind of change as switching off any checker, so propose it and get the user's explicit approval rather than doing it on your own judgement.

---

## `chk-py` reports import-classification findings differently than before. What changed with `project_package`?

`pcf` classifies every import as stdlib, third-party, or project (first-party) to enforce import ordering and grouping — and it used to key that classification off a hardcoded package name. It now resolves the consumer's first-party package via `project_package`: an explicit `[tool.pcf] project_package = "<name>"` in `pyproject.toml` always wins; when that key is unset, `pcf` autodetects a single top-level package under the project root or `src/` and uses it. When neither the config key nor autodetection yields exactly one candidate, project-import classification is disabled — imports that would have been "project" findings are simply not flagged, since there is no root to anchor them on.

If your repo has more than one top-level package (a monorepo, a `src/` layout with several packages) and you were relying on project-import findings, set `project_package` explicitly in `pyproject.toml`. A repo with exactly one top-level package needs no configuration — autodetection already covers it.

---

## `pcf` used to flag `assert` statements and numeric literals in my test files. Why doesn't it anymore?

`pcf` ships one `[tool.pcf.overrides]` entry of its own: `"**/tests/**/test_*.py" = { check_assert = false, check_magic_literal = false }`. Under pytest the `assert` *is* the check itself, and a literal is the expected value the test is checking against, so both production-code rules would otherwise flag a test file for doing its job. The entry is a default, not a rule baked into the checker: your own `[tool.pcf.overrides]` entries merge after it, so a test tree whose files are not named `test_*.py` gets the same relief from an entry such as `"tests/**/*.py" = { check_assert = false, check_magic_literal = false }`, and redefining the shipped key with both checks `true` switches the default off. Production code under any other path is still fully checked for both.

---

## Why did `pcf` stop reporting a `# noqa` (or similar suppression directive) that appears inside a string literal?

The suppression-directive scan used to be line-based text search, so a directive-looking substring sitting inside a fixture string or test data could be misread as a real suppression comment. It now tokenizes the source with Python's own tokenizer and only inspects genuine `COMMENT` tokens — a lookalike inside a string literal or any other code token is inert data, never a directive. A real `# waiver: <reason>` comment on or above the directive's line still exempts it exactly as before.

---

## What does `--honor-excludes` do, and why does a manual `pcf.py <file>` behave differently than the PostToolUse hook?

The PostToolUse hook passes `--honor-excludes` on every invocation, so every `[tool.pcf] exclude` entry applies to the edited file. An edit under `.venv`, `~archive`, or a project-declared exclude path stays a clean no-op. Running `pcf.py <file>` by hand without the flag drops only the exclude entries that lie on the path you named. Those are an entry equal to one of the path's own directory or file names, and an entry starting with `/` that covers the file. Everything else still applies: `.venv` and `__pycache__` are always skipped, `--exclude` matches are skipped, and so is a file matched by any other configured entry, such as `trials/`. A skipped file is reported as `Skipped: 1 excluded source file`.

---

## `pcf.py` is flagging LaTeX math markup in a comment. Why?

LaTeX markup (`$...$`, `\frac{}{}`, and similar) is forbidden in every code comment, including `Domain(…):` blocks describing formulas — the canon requires plain prose with backticked identifiers instead. This is a guideline the `lazy-python.domain-writer` and `lazy-python.contract-writer` agents follow when they write a block, and `chk-py review`'s guideline-review phase (backed by `lazy-python.code-reviewer`) is what actually catches a violation slipping through — `pcf` itself does not run a dedicated mechanical LaTeX check. Rewrite the formula as prose (`the result is` `base` `times` `multiplier`, with backticks around the real identifiers) rather than embedding math notation.

---

## Does `lazy-python.code-reviewer` duplicate what `pcf` / `mypy` / `ruff` / `pylint` already check?

No — by design it refuses to. The agent's whole job is guideline clauses no deterministic checker can prove: whether a comment explains the right thing, whether a `# guard:` marker is on an actual defensive early-exit rather than an ordinary branch, whether a docstring's `Args:`/`Returns:`/`Raises:` still match the real signature, whether a suppression comment (`# type: ignore`, `# noqa`, `# pylint: disable`) carries a real `# waiver:` reason. If a finding duplicates something `pcf` or `ruff` would already have flagged, that is a bug in the agent's output, not an expected overlap.

---

## Does the reviewer hunt for bugs?

Only in a narrow way. The review checklist has one real-bug item: it reads the regions of each changed file that the diff touched and reports a defect (a wrong result, a crash, lost or corrupted data, a broken caller contract) as a `bug` finding with severity `FAIL`. A finding is raised only when the lines are touched by the change, the finding names the concrete input or state that triggers it, and that input or state really reaches the code through a caller, a config value, or a file the program reads. An input no caller produces, a state the program already refuses, a race in sequential code, or a platform the project does not run on is not reported. For an open-ended hunt — inventing inputs and trying to break the code — use the `lazy-python.bug-hunter` agent instead (next question).

---

## How do I ask for a free bug hunt, and why can't I steer the reviewer into one?

Dispatch the `lazy-python.bug-hunter` agent with the files or directories to hunt in, and optionally directions: defect classes to try, inputs to probe, earlier findings to skip. It invents scenarios, writes one test per scenario, and treats a suspicion as a bug only when its test fails against the unchanged code for the cause it predicted. It then fixes each proven bug minimally, with the test run red before the fix and green after. It never changes, weakens, skips, or deletes a test it did not write in that run, and a fix that turns such a test red is undone and reported as `UNRESOLVED`. A bug whose cause lies outside the scope is also reported rather than fixed. The report ends with `Status: done`, or `Status: blocked` when any bug is unresolved. Without a named scope the agent stops with an error. The hunt is a task of its own, never part of `chk-py review`.

The reviewer, by contrast, reads only two things from its dispatch prompt. The first is the scope: the manifest path, or the file list when there is no manifest. The second is the grounds for test changes: the paths of the approved plan or design the work follows, your quoted approvals of a behaviour change, and your approvals naming a test. A request to hunt for bugs, a list of defect classes, a focus or extra task, a subset of the files, earlier findings called closed, or instructions on what to skip is ignored and changes no finding. Each run judges the current state of the whole manifest scope from scratch.

---

## Why did the reviewer flag an `# opt:` marker I didn't touch in this change?

Because the file it sits in did. The agent re-reads every `opt:` in a file whenever the diff touches that file's `Contract:` blocks, `Domain(…):` blocks, or any function body — not just the lines you edited — and checks each marker's named assumption against the change. An assumption the change quietly broke while the optimized code stayed as written is a `FAIL`, and the fix belongs to the optimization or its marker, never to loosening the assumption's wording to match the new code.

---

## The reviewer flagged my `Contract:` / `Domain(…):` / `opt:` block for having no test. What test does it want?

Per the testing canon's *Knowledge-derived tests* section, a changed or added knowledge marker is itself a testable claim: a `Contract:` block wants one test per guarantee it states (including one inherited from an interface declaration), a `Domain(…):` block wants expected values worked out by hand from the formula or rule for two or three inputs, and an `opt:` clause wants a test that violates the named assumption and asserts the result stays correct or the cache is dropped. The reviewer's own test check is aimed at markers the change added or altered, but that does not make an older gap someone else's problem: the coding canon says the whole project is left clean, so a checker finding that predates your change, in a file you edited or not, is fixed in the same work, or waived with a real reason when the code is right as it stands. A `Domain(unfiled):` block is judged the same as any filed one: parking the group does not park its test.

---

## How do I add my own docstring section?

Declare it in `pyproject.toml` under a `[[tool.pcf.extra_docstring_sections]]` table — the section's `name`, its list `style` (`bulleted`, `definition`, or `plain`), and an `after`/`before` anchor naming a built-in or previously declared section to position it relative to. Add `ref_exempt = true` if the section's body carries `# ref:` lines that should be shielded from the phrasing and private-name checks. The shipped `pyproject-defaults.toml` template carries a commented-out example of this table, ready to copy and adapt.

Registering the section only tells `chk-py` where it belongs, its list style, and its exemptions — it does not tell anyone what to write inside it. Add the section's actual content rules to `docs/guidelines/python/documenting_guidelines.md` (the overlay). `lazy-python.docstring-writer` reads both the registration and the overlay on every dispatch and never invents a section your project hasn't declared.

---

## My classes used to get "Generation Rules" / "Value Ranges" docstring sections automatically. Now `chk-py` flags them as missing. What happened?

As of the 2.0.0 release, `pcf`'s docstring-section and field-name defaults are project-neutral: those two sections, and the hardcoded `_field_filters` private-name escape hatch, no longer ship built in. If your repo relied on them, re-run `/lazy-python.install` to pick up the current `pyproject-defaults.toml` template, then declare what you need under `[tool.pcf]` in your `pyproject.toml`: `extra_docstring_sections`, `d2_exempt_marker_attrs`, `d2_exempt_attr_names`, or `private_name_allowlist`, with your project's actual section names and field names. The shipped `pyproject-defaults.toml` template carries commented-out examples of all of these except `d2_exempt_attr_names`. A new install brings those examples along with the section, but a re-run adds no commented examples to a `[tool.pcf]` section you already have, so copy them from the template. The install adds missing sections and missing keys and never overwrites a value you set, so a re-run is safe at any time.

---

## `pcf` now flags a private label in `Attributes:` that it used to accept because it was a class constant. What changed?

The D2 check no longer exempts a private label just because the class declares a constant of that name. A private label in a class's `Attributes:` section is accepted in two cases only: the class declares or mutates an attribute listed in `[tool.pcf] d2_exempt_marker_attrs` (which exempts the class's whole `Attributes:` section), or the label itself is listed in `[tool.pcf] d2_exempt_attr_names`. The lists are your project's deliberate choice, so propose the entry and get the user's approval rather than adding names on your own judgement. The check also no longer ships a rule against raw `__name__` access or a `typing.cast` hint pointing at a project-specific narrowing method: `typing.cast()` is flagged with a plain "use `isinstance()` narrowing" message.

---

## `chk-py` used to recognize a built-in `Methods` docstring section. Now it's flagged as unregistered. What happened?

`pcf`'s recognized section set dropped `Methods` — it is no longer a checker-recognized docstring section name, following the same project-neutral cleanup that removed the "Generation Rules" / "Value Ranges" defaults (see the previous question). If your project relies on a `Methods` section, register it explicitly via `[[tool.pcf.extra_docstring_sections]]` in `pyproject.toml` — declare its `style` as `bulleted` to match the section's previous behaviour, and add the section's content rules to `docs/guidelines/python/documenting_guidelines.md`.

---

## Should I write docstrings by hand, or always use the agent?

Always use the `lazy-python.docstring-writer` agent. The canon enforces section ordering, a Zero-Tolerance Blocker list, a nine-point semantic Pre-Return Self-Check (checking for algorithm narration, private-internal references, tautological summaries, inventory sentences, etc.), and an overlay merge from `docs/guidelines/python/documenting_guidelines.md`. Writing docstrings by hand from session memory of the canon reliably misses at least one of those checks. Dispatch the agent and let it own the result.

The agent re-reads the documenting and comment canons, your two overlays for them, and the `## Documenting` section of `CLAUDE.md` on every dispatch, edits docstrings only and never code, and runs `chk-py all <file>.py -q` on each file it changed. It does not run the guideline review (`chk-py review`); that stays with the session that dispatched it. Its report carries one line per step with an outcome word.

---

## The docstring-writer agent shortened my class Scope sentence that listed every case. Why?

A Summary or Scope that walks through the measures, fields, axes, or cases the body handles one by one is an inventory, and the docstring canon forbids it. The agent names the kind of answer the class gives and leaves the items to `Attributes:` and each method's own docstring. Its ninth Self-Check point treats a Scope with four or more parallel how/whether/what clauses, or one that would need a new clause whenever a method, field, or case is added, as an inventory and rewrites it. An existing inventory is compressed, never extended, and it is not counted as a caller-visible invariant that the agent must preserve.

---

## The docstring-writer agent left a section blank. Is that a bug?

No. The agent omits sections that would be empty — that is correct behaviour per the style rules. For example, if a method has no documented exceptions, there is no `Raises:` section; if a class has no public instance fields, there is no `Attributes:` section. Do not add empty section headers to fill the gap.

---

## My new module has no module docstring. Is that a bug?

No. Module docstrings belong to `__init__.py` files only — regular source files carry no module docstring by canon. A regular `.py` file scaffolds from `python-template.py`, which has no docstring block, and `lazy-python.docstring-writer` will not add one to a non-`__init__.py` file. Only `**/__init__.py` files get a module-level docstring, scaffolded from the dedicated `init-template.py` (the more specific glob wins over the general `**/*.py` template) and describing the package per the canon's `__init__.py` File Patterns.

If a new `__init__.py` in your project is not picking up the dedicated template, re-run `/lazy-python.install` — Step 6 syncs both scaffold templates and registers the `**/__init__.py` entry alongside the general one. An older module that still carries a leftover module docstring is left as-is; the agent does not retroactively strip it.

---

## Should I write `Domain(…):` or `Contract:` blocks by hand, or use an agent?

Always use `lazy-python.domain-writer` for a `Domain(…):` block and `lazy-python.contract-writer` for a `Contract:` block. On every dispatch, `lazy-python.domain-writer` reads the comment canon, the project's domain-groups dictionary and your documenting overlay. `lazy-python.contract-writer` reads the comment canon, the documenting canon and the same overlay. Both verify their own edits with `chk-py all <file>.py -q` before finishing — a hand-written block reliably drifts from the format canon or, for domain blocks, uses a group that is not in the project's dictionary. `lazy-python.contract-writer` also carries the one sanctioned exception to "docstrings go through `lazy-python.docstring-writer`": it syncs the owning docstring's `Guarantees` (or `Subclassing`) section in the same pass, since that section's content is authoritative from the contract block it was written for.

A `Domain(…):` block opens with just the group name in parentheses — `# Domain(network.retries):` — nothing after the colon. Neither agent invents a domain group: when no listed group in the dictionary fits a mechanic, `lazy-python.domain-writer` parks the block under the reserved `Domain(unfiled):` group and reports a candidate name and gloss for you to file. That parked block shows up as a checker finding on every run until it is filed — see the next question for the sweep, which now lives in the wiki plugin, that clears a backlog of them.

---

## Where did `/lazy-python.knowledge-sweep` go, and when do I need the sweep?

The skill no longer ships with this plugin. The knowledge sweep, together with the dictionary check, now lives in the wiki plugin as `/lazy-wiki.knowledge-sweep`, which is language-neutral: it sweeps the code the domain tooling reads, whatever language each file is written in. This plugin remains the Python language provider — it supplies the Python side of the sweep, namely the scan of Python sources for knowledge-marker blocks (the `knowledge-blocks` verb of the plugin's CLI) and the two writer agents that actually write the blocks. If a note, script or habit of yours still names `/lazy-python.knowledge-sweep`, use `/lazy-wiki.knowledge-sweep` instead; it needs the wiki plugin installed.

The canon expects `Domain(…):` and `Contract:` markers to be written at the same time as the code they describe — `lazy-python.domain-writer` and `lazy-python.contract-writer` are the per-edit route. `/lazy-wiki.knowledge-sweep` is the backfill route for code that predates that discipline, or for a repo whose domain-groups dictionary just grew: it walks a scope of sources, first growing the dictionary from whatever `Domain(unfiled):` blocks and subject-area vocabulary are already parked in them, then dispatches the writer agents of the language plugin that owns each file, file by file, against the grown dictionary, runs two corpus-wide consolidation passes over what the writers produced, and finally re-verifies and commits what it changed. A file that was already dirty before the run stays out of that commit even when the sweep changed it too; the report lists it as `held` for you to commit by hand.

The sweep is non-interactive throughout: growing the dictionary, consolidating it, and consolidating the contracts are each settled by the sweep itself rather than asked about cluster by cluster or block by block. Every settled cut — every group added, renamed, merged, or split; every contract removed or reworded — is reported back in full so you can overrule a specific name or boundary against the finished result, but nothing waits on an `AskUserQuestion` mid-run.

Run it when: a batch of `Domain(unfiled):` findings has piled up and nobody is clearing them by hand one file at a time; you just adopted domain/contract markers in an existing repo and want a first pass; or the dictionary grew (new groups accepted) and you want the sweep's `refile=true` dispatch to re-file blocks that are still parked under `Domain(unfiled):` against the new groups. A refile pass only ever rewrites a parked block's header line — the group name — never its title or body; it never invents a permanent group without reporting it, and every group that lands in the dictionary is visible in that report for you to overrule.

---

## What do the dictionary-consolidation and contract-consolidation steps in `/lazy-wiki.knowledge-sweep` actually do?

After the writer agents run file by file, two passes catch drift that no single dispatch could see — each dispatch only ever looked at one file, never the corpus. Dictionary consolidation collapses synonym group names into one, splits a group whose blocks turned out to cover two unrelated subjects, folds a group holding a single block into its nearest neighbour unless the subject is genuinely separate, re-checks every surviving name against the dictionary's own naming law, and rewrites glosses to match what each group actually ended up holding — then refiles every block whose group changed. Contract consolidation removes any block the documenting canon's exclusions reject (presentation details, signature-obvious facts, pure implementation details), converges one guarantee stated across sibling classes into a single phrasing — moving it to the base class when the base is what enforces it — and folds redundant copies of one guarantee, but only when the copies address the same audience: a block on a hook that a subclass overrides, or on a surface with its own readers, survives even when its wording matches another block word for word. Both passes settle their cut and report it in full rather than asking about each merge.

---

## Why did `lazy-python.contract-writer` refuse to write a contract for an error message or log line?

Contracts pin caller-visible guarantees that must survive refactoring, and exact human-readable text — a message string, a log line, `repr`/pretty-print formatting — is presentation, not a guarantee: rewording it should never count as breaking a contract. The agent writes one for such a string only when a caller demonstrably parses it programmatically, and even then the contract names the parsed structure the caller depends on, not the prose itself. This exclusion is enforced both in the agent's hard rules on every dispatch and in the sweep's contract-consolidation pass, which strips any block that slipped through before the exclusion existed.

---

## Why doesn't a private helper get a `Contract:` block?

A contract exists for readers who rely on a promise without reading the code: callers of a public method and subclasses that override or call a protected hook. A private helper has one reader, the maintainer of the same class, who reads its code anyway. Contracts on such helpers mostly record choices the implementer made alone, and later reviews then treat those choices as binding. So the helper's docstring summary says what it does, a domain rule goes in a `Domain(…):` block, and a promise callers depend on is stated on the public method that exposes it. `lazy-python.code-reviewer` reports a contract on a private helper as a `WARN` to move or delete.

---

## Why does `lazy-python.contract-writer` put a `Contract:` block on an interface method but not on the class that implements it?

A guarantee that is part of an interface's protocol belongs on the interface (or abstract base) declaration, not on every implementation that satisfies it. Before writing a block, the agent checks whether the method is declared on an interface or abstract base; if it is, the block goes there only, and each implementation gets its docstring's `Guarantees` section synced to the same wording with no `Contract:` block of its own. An implementation that adds a guarantee the interface does not make still gets its own block — that is not a mirror.

`lazy-python.code-reviewer` backs this at review time: a `Contract:` block repeated word-for-word on both the interface declaration and an implementation is a `WARN` naming the implementation's copy as the one to drop, as long as the implementation's `Guarantees` section still traces back to the interface's wording.

---

## Where does the domain-groups dictionary live, and who owns it?

The default path is `docs/guidelines/domain-groups.md`, beside the project's other guideline documents — a language-neutral registry of `## <group>` headings with one-line glosses, shared by every language's knowledge markers (not just Python's). `.claude/lazy.settings.json[wiki.domains.dictionary]` overrides that convention when set. `/lazy-python.install` deliberately does not seed this file — it is either created by the wiki plugin's domain configurator (for a repo that runs that tooling) or by `/lazy-wiki.knowledge-sweep` the first time it grows a dictionary from parked knowledge. Both `lazy-python.domain-writer` and `/lazy-wiki.knowledge-sweep` read whatever path the dispatch or settings name, falling back to the `docs/guidelines/domain-groups.md` convention only when nothing else is configured.

---

## `chk-py` and `tst-py` fail inside an expert job, but work in my own session. Why?

An expert job with `workspace: branch` runs in a fresh git worktree that holds only tracked files, so a gitignored project venv inside your checkout (the default `<repo>/.venv`) is missing there. `/lazy-python.install` handles this in Step 7.7: when the venv lies inside the checkout, it lists the venv's path among the paths every job worktree carries over from the checkout (core's `worktree-links-add` verb writes that list; you never edit it by hand). The step reports `worktree-link-added`, `worktree-link-already-present`, or `worktree-link-not-needed`. A venv at an absolute path outside the checkout needs nothing, because each worktree's own `pyproject.toml` already points at it. If you installed before this step existed, re-run `/lazy-python.install`.

---

## `/lazy-python.install` reports `worktree-link-unreachable` or `worktree-link-failed`. What do I do?

`worktree-link-unreachable` (a `[WARN]`) means `[tool.lazy-python] venv` in your `pyproject.toml` is a relative path that climbs out of the checkout, such as `../venvs/proj`. Each job worktree resolves it against its own root, and the carried-over list cannot hold a path outside the repository, so the venv is out of reach. Make `venv` an absolute path, then re-run the install. `worktree-link-failed` means `pyproject.toml` is not valid TOML, so the venv location could not be read; fix the file and re-run. If the verb itself answers `error`, the `daemon.git` section of `.claude/lazy.settings.json` has an unexpected shape (it must be an object holding a list); the install relays the message verbatim, and that shape has to be corrected before re-running.

---

## `/lazy-python.audit` warns about job worktrees (Check 14). What does that mean?

Check 14 fires when an expert with `workspace: branch` exists, your project venv lies inside the checkout, and the venv's path is neither in the list of paths carried into job worktrees nor named by the worktree bootstrap command. The bootstrap command counts only when it sits in the local overlay `.claude/lazy.settings.local.json`, because the runtime ignores one kept in the tracked settings file, so a tracked bootstrap command does not satisfy the check. Without it, `chk-py` / `tst-py` break inside such a job. The fix is to re-run `/lazy-python.install`, whose Step 7.7 lists the venv. A relative `venv` path that climbs out of the checkout is the case install cannot fix: make `[tool.lazy-python] venv` an absolute path. A settings file or `pyproject.toml` that does not parse is also a finding; fix that file first. The check reports `PASS` when no `workspace: branch` expert exists or the venv sits at an absolute path outside the checkout.

---

## Why does `/lazy-python.audit` have no Check 12?

Check 12 is retired and its number is not reused. The domain-groups dictionary it covered is now checked by `/lazy-wiki.audit`, which needs the wiki plugin. The Python style checker never reads the dictionary; it only recognises the reserved `unfiled` literal. So a clean `chk-py` does not prove your `Domain(…):` groups are listed. When your code carries domain blocks and no dictionary exists, `/lazy-wiki.knowledge-sweep` builds one from them and refiles the blocks against it.

---

## `/lazy-python.audit` warns about the protected-access mypy plugin (Check 13). How do I fix it?

Check 13 verifies three things: `cli/mypy/protected_access.py` is listed under `[tool.mypy]` `plugins` in your `pyproject.toml`, the shim file exists at that path, and its text matches the copy the plugin currently ships. A missing entry, a missing file, or a stale shim (the plugin updated since your last install, or the file was hand-edited) is a `WARN`; re-run `/lazy-python.install` and it merges the entry and redeploys the shim. Two cases install cannot repair, and the warning names the edit to make by hand: `plugins` written as a single string that lacks the entry, and a `tool` or `tool.mypy` that is not a table. A `pyproject.toml` that is absent or not valid TOML is a `FAIL`, as in Check 5.

---

## Should I write tests by hand, or always use the agent?

Always use the `lazy-python.test-writer` agent. The agent applies the Paranoid Testing Strategy (9 mandatory test categories per class), selects the correct base test class from your project overlay, enforces 2-space indentation and the 117-character line limit, derives expected values from docstring contracts rather than implementation, and runs `chk-py` plus `tst-py` as a verification gate. The last three categories come from the knowledge markers in the method bodies it reads, not the docstring: every `Contract:` block (including one inherited from an interface declaration) gets a test per guarantee, every `Domain(…):` block gets expected values worked out by hand from its formula or rule, and every `opt:` clause gets a test that violates the named assumption and checks the result stays correct or the cache is dropped. Hand-writing tests from session memory reliably skips categories or picks the wrong base class.

The agent re-reads the testing, checking, coding and comment canons, your four overlays, and the `## Testing` section of `CLAUDE.md` (where a project declares its base test class mapping) on every dispatch. When your overlay names no base-class mapping for the class's category, the agent names the missing mapping in its report instead of guessing. It verifies in order: `chk-py all` on each changed test file, `chk-py all -q` over the project, then `tst-py <module> -q`. It does not run the guideline review (`chk-py review`); the dispatching session owns that. The report has one line per step and ends with `Status: done`, or `Status: blocked` when any test follows the documented contract yet fails against the code.

---

## The test-writer agent's class and method docstrings look longer than a plain one-liner. Is that right?

Yes. `Test unit for X.` and `Test that Y.` docstrings are written in the multi-line quote form the format checker requires — `"""` on its own line, the summary line, then `"""` on its own line — never collapsed to a single-line `"""Test unit for X."""`, which `pcf`'s docstring checker flags as a D1 finding. The agent also matches its own import layout to the Python scaffold template (`from __future__ import annotations`, stdlib imports, an `if TYPE_CHECKING:` block, two blank lines before code) and annotates every test method (`tmp_path: Path`, `-> None`), since once a test file's directory is checked, it is held to the same `pcf` format and typing rules as production code.

---

## The test-writer agent wrote an empty test method under a `# TODO:` comment. Why no assertions?

The testing canon forbids testing a stub. A method whose body is a placeholder under a `# TODO:` comment has no behaviour to prove, and a test asserting its placeholder value would restate the stub and have to be rewritten the day the method is implemented. So the agent writes no such test. When a test method has to exist anyway, it stays empty under a `# TODO:` comment naming the stub it waits for; fill it in once the method has real behaviour.

---

## A test written by the agent fails against the current implementation. Should I fix the test?

No. Per the Golden Rule in `lazy-python.test-writer`: if a test correctly reflects documented behaviour but fails against the current implementation, the implementation is suspect. The agent leaves the test in the run and red — it never adds a `skip`, `skipif`, or `xfail` marker, which the `lazy-python.failing-tests` rule forbids without your explicit yes — names the divergence in its report, and finishes as blocked: the report ends with a `Status: blocked` line instead of `Status: done`. Fix the production code (or update the docstring if the spec has changed), not the test; the test goes green once the fix lands. The agent does not weaken an existing test to make it pass: softening or deleting an assertion, changing an expected value, or deleting a test is allowed only on a named ground (a behaviour change you approved, an approved plan that names the change, or a contract or consumer the test checks), and a test marked `DO NOT RELAX` or `INSTANT FAIL` changes only with your yes naming that test. Strengthening a test, such as a stricter assertion or a new case, needs no ground.

---

## Why won't Claude exclude or skip a failing test to get the run green?

The `lazy-python.failing-tests` rule, which `/lazy-python.install` mirrors into `.claude/rules/` and loads with any Python source, forbids taking a test out of the run without your explicit yes naming that test. Editing a test is a separate question: strengthening one is free, weakening one needs a named ground, and a test marked `DO NOT RELAX` or `INSTANT FAIL` needs your yes. That covers `--deselect`, `-k "not ..."`, `--ignore` and `--ignore-glob` (on the command line or in `addopts`), `collect_ignore` and collection-dropping hooks, narrowing `testpaths` or `python_files`, new `skip` / `skipif` / `xfail` markers, and reporting a subset run as green. Being sure the test is wrong is a reason to ask, not to exclude. When a test fails, Claude first decides which side is wrong: a code bug gets fixed in the code; an outdated test gets shown to you with the proposed diff, and you decide. A job with no operator leaves the test failing and finishes as blocked rather than done.

---

## `/lazy-python.check-style` wants to fix an issue by editing a test file. Why is it stopping to ask?

Step 5's test-edit guard follows the failing-tests rule. A fix that strengthens a test, or leaves its behaviour identical, is applied; a weakening backed by a ground (an approved behaviour change, an approved plan, or a contract or consumer the test checks) is applied and the report names the ground. The guard stops and asks only when the minimal fix for a Step 3 or Step 4 finding would weaken a test with no ground, or change a test marked `DO NOT RELAX` or `INSTANT FAIL`. The skill names the exact test file and the finding it's tied to, then asks you to choose between letting it edit that test just for this run or leaving the test untouched and fixing the code instead — it never doctors a test on its own judgement, because a test edit can just as easily paper over a real regression as fix a stale expectation. Choosing to keep the test means any remaining issue attached to it stays open in Step 6's report rather than being silently cleared.

The always-loaded `lazy-python.failing-tests` rule backs this guard: a failing test is judged before anything is fixed, and bending correct code to an outdated test is as forbidden as quietly editing what the test asserts.

---

## The code-reviewer agent flagged a violation, but our overlay explicitly allows it. Is that a bug?

It can be. The agent reads four layers in precedence order — canon, project overlay, project `.claude/rules/*.md`, then `CLAUDE.md` — and a later layer overrides an earlier one on conflict. If your overlay contradicts the canon, the canon clause must not be reported as a finding. First check that the overlay file sits under `docs/guidelines/python/`, since `chk-py review` collects overlays by path. Then check that no rule file or `CLAUDE.md` note says the opposite, because those layers outrank the overlay. A missing `# Project additions to <topic>` header does not stop the overlay from applying.

---

## How do I add project-specific style or testing rules without touching the plugin?

Use the overlay convention. The four overlay stubs under `docs/guidelines/python/` (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`) are where you add project-specific additions. Each stub opens with a `# Project additions to <topic>` header; keep it, because `/lazy-python.audit` Check 7 reports a file without it. The agents find an overlay by its path, not by that header. Rules in an overlay override the corresponding canon rule on conflict; they extend it otherwise. If the overlay stubs are missing, re-run `/lazy-python.install` — Step 5 scaffolds them without overwriting any existing content.

---

## My overlay files are still directly under `docs/guidelines/` and the agents ignore them. What happened?

The Python overlays moved from `docs/guidelines/<topic>_guidelines.md` to `docs/guidelines/python/<topic>_guidelines.md` (topics `coding`, `documenting`, `testing`, `checking`), so a second language plugin can scaffold files of the same names without sharing one with Python. The writer agents, the `chk-py review` overlay layer and `/lazy-python.audit` Check 7 now read only the `python/` folder, and the next `/lazy-python.install` scaffolds empty stubs there beside your old files. A migration step moves each old overlay into `docs/guidelines/python/` for you; `/lazy-core.setup` runs it after the install chain. When both an old overlay and a file at the new path exist, the step moves nothing and reports `kept-both` with the pair, because it cannot tell which one you mean to keep — merge them yourself and remove the one you do not want. `docs/guidelines/domain-groups.md` and other language-neutral guides stay where they are.

A further migration step then reports, without rewriting anything, every tracked file that still names an overlay at its old path — `.claude/CLAUDE.md`, rules, specs, task notes, `pyproject.toml`, code comments — with line numbers and the old and new path of each reference. Those files are your own text, so updating the references is left to you.

---

## The overlay stubs are present but the writer agents are not picking them up.

The writer agents read each overlay by its path, `docs/guidelines/python/<topic>_guidelines.md`, so check the folder and the file name. Each agent reads only the topics its own job needs; `lazy-python.domain-writer` and `lazy-python.contract-writer`, for example, read the documenting overlay. A missing or renamed `# Project additions to <topic>` header does not stop an overlay from applying. `/lazy-python.audit` Check 7 only reports it. The overlay files are never plugin-managed; `/lazy-python.install` will not overwrite them.

---

## `/lazy-python.audit` warns about overlay links (Check 24). What are they?

An overlay section can carry an `<!-- overrides: <heading> -->` marker that names the canon heading it changes, so a job receives your text together with the canon text. Check 24 warns when a marker under `docs/guidelines/python/` names a heading the canon lacks or repeats. The message names the overlay, its section, the named text and the canon. Correct the marker in the overlay yourself; when the heading repeats, give its enclosing headings as `A > B`. The check also warns when it could not judge a link. An unreadable overlay is yours to fix, and an unreadable canon file or plugin manifest calls for updating or reinstalling the plugin. If the message says the core plugin cannot answer, install or enable `lazycortex-core`, then run `/lazy-python.install`.

---

## `/lazy-python.install` aborts saying the plugin source was not found.

`${CLAUDE_PLUGIN_ROOT}` is unset or points at a path with no `rules/lazy-python.*.md` files. Confirm that `lazycortex-python@lazycortex` is listed in `enabledPlugins` in your `~/.claude/settings.json`, restart Claude Code so the plugin is loaded, then re-run `/lazy-python.install`.

---

## The `chk-py` wrapper is missing after install, or the bare `chk-py` command isn't found.

Re-run `/lazy-python.install`. Step 2 deploys `cli/cfg-py`, `cli/chk-py`, `cli/tst-py` and `cli/prf-py` into your project root, together with the plugin locator copy `cli/cortex/lazy_python_locator.py` they use to find the active plugin install — deliberately with no executable bit, since a mode-blind git client (obsidian-git on Android, some Windows checkouts) can strip the bit on pull and used to break the wrapper outright. Run it explicitly instead: `bash ./cli/chk-py all -q`. Step 2 also deploys the protected-access mypy shim to `cli/mypy/protected_access.py`, which `pyproject.toml` references by that path, and makes sure your `.gitignore` carries a `.venv` line for the project venv `cfg-py` builds. The line has no trailing slash on purpose: a pattern ending in a slash matches directories only, and in a daemon job worktree the venv arrives as a symbolic link, which `.venv/` would leave untracked. An existing `.venv/` or `/.venv/` line loses its trailing slash in place; the rest of the file is left as it was. The step reports how many files it installed, refreshed or left unchanged, and names any that failed to write.

Step 2b is the separate step that gives you the bare `chk-py` / `tst-py` command from any directory: it deploys `~/.local/bin/cfg-py`, `~/.local/bin/chk-py`, `~/.local/bin/tst-py` and `~/.local/bin/prf-py`, the only files this plugin ever marks executable, since they live outside every repo and no mode-blind client can reach them. Each walks up from your current directory to the nearest `<repo>/cli/chk-py` (or `cfg-py` / `tst-py` / `prf-py`) and runs it through `bash`. If `command -v chk-py` fails after Step 2b runs, `~/.local/bin` is not on your `$PATH` — the install reports this as `path-warning` and never edits your shell rc files itself; add the directory to your `$PATH` by hand, or keep using `bash ./cli/chk-py`.

If the problem persists, run `/lazy-python.audit` (Check 4) to see whether the deployed `cfg-py` / `chk-py` / `tst-py` / `prf-py` wrappers open with a leading shebang and whether unsubstituted `{{CHK_BIN_PATH}}` placeholders remain, either of which would indicate an interrupted or partial install.

---

## `pyproject.toml` is missing the checker sections after install.

Run `/lazy-python.audit` Check 5 to confirm which of the six sections it requires (`[tool.pcf]`, `[tool.toi]`, `[tool.pytest]`, `[tool.mypy]`, `[tool.pylint]`, `[tool.ruff]`) are absent, then re-run `/lazy-python.install` (`[tool.pch]` is separate — added only when PyCharm is present, never a Check 5 finding). The install merges the missing sections from `pyproject-defaults.toml` into your `pyproject.toml` and completes missing keys in sections you already have; values you set are never overwritten. If your `pyproject.toml` does not exist at all, it is created with the defaults.

---

## `/lazy-python.install` mentions registering a "code-reviewer expert". What is that for?

Step 7.6 registers `lazy-python.code-reviewer` as an expert in `.claude/lazy.settings.json`. This makes the review phase dispatchable two ways: directly (as `chk-py review` already names the agent) and through the expert runtime, the same dispatch path other plugins use for background or queued work.

The entry never overwrites a value you configured yourself, but it does complete or correct the two install-managed fields — `agent` and `aspects` — when a previous install left them out or an update changed the agent this plugin ships. A key merely being present on record is not proof the entry is whole: an entry that is `{}`, or one whose `agent` name has gone stale, resolves to nothing at dispatch time, so a re-run repairs exactly those two fields rather than treating "already on record" as "already correct". Everything else you set on the entry — anything beyond `agent` / `aspects` — is left untouched either way. The outcome you see is `expert-registered` (added from scratch), `expert-refreshed` (an install-managed field was completed or corrected), or `expert-already-registered` (the entry was already whole).

---

## `pcf` used to flag `import fcntl` as a third-party import. Why doesn't it anymore?

`fcntl` is a POSIX-only standard-library module and was missing from `pcf`'s stdlib recognition set, so import-classification treated it as third-party and misordered it in the import-grouping check. It is now recognised as stdlib alongside the rest of the standard library, so `import fcntl` groups and orders correctly without any `pyproject.toml` configuration on your part.

---

## `chk-py pcf` printed findings but exited 0. Is the check broken?

No. `pcf` exits 0 whatever it finds: a finding never changes its exit status, which is 1 only when a single file you named explicitly fails to parse. So a `pcf` finding never turns `chk-py` red on its own. The summary line is what tells you whether `pcf` is clean — `Success: no issues found in <N> source files`, or `Found <M> issues in <K> of <N> source files`. A finding is still work: fix it, or waive it with a `# waiver: <reason>` comment where its check allows, before you call the work done.

---

## `chk-py all` fails in its last phase, `pyc`, on a `__pycache__` directory. What is it?

`pyc` is the seventh phase of `chk-py all`, also runnable alone as `chk-py pyc -q`. Python keeps bytecode in `__pycache__/` next to the code unless `PYTHONPYCACHEPREFIX` sends it elsewhere, and a synced working copy then carries that bytecode to every machine. The phase checks the whole project whatever paths you pass, and fails on every `__pycache__` directory outside `.git/`, `node_modules/`, the project venv, a directory git ignores as a whole, a nested repository or submodule, and the paths in the `[tool.mypy]`, `[tool.ruff]` and `[tool.pylint]` exclude lists. The failure lists the directories and names the cause. Fix the call that wrote them, then delete the directories. The project venv carries a `.pth` file that points its interpreter's bytecode at `${XDG_CACHE_HOME:-$HOME/.cache}/python-bytecode`, so the usual cause is a different interpreter, or a run with no prefix set; set `PYTHONPYCACHEPREFIX` for such runs. `cfg-py` and `/lazy-python.install` (Step 7.9) write the `.pth` file. A project that ran Python before this phase existed gets its old directories removed by a migration step that `/lazy-core.setup` runs after the install chain. `stray-pycache-check = false` under `[tool.lazy-python]` in `pyproject.toml` turns the phase off; propose it and get the user's explicit approval rather than switching a checker off on your own judgement.

---

## `/lazy-python.audit` warns about the venv bytecode prefix file (Check 23). How do I fix it?

Check 23 warns when a `site-packages` directory of the project venv lacks the `.pth` file install Step 7.9 and `cfg-py` write, or carries one that differs from the shipped copy. Without it, a run of the venv's interpreter with `-I`, or from an environment without `PYTHONPYCACHEPREFIX`, writes bytecode next to the code and the `pyc` phase fails. Re-run `/lazy-python.install`. A repo with no venv yet reports `PASS`, because `cfg-py` writes the file when it creates one. A `pyproject.toml` that cannot be read is also a `WARN`; fix that file first.

---

## `chk-py` now reports `init_export_style` findings in a package `__init__.py`. How do I choose the layouts?

The `[tool.pcf]` setting `init_export_style` lists the layouts a package `__init__.py` may export names in: `wildcard` (take everything each module exports) and `explicit` (import names and list them in `__all__`). It takes a list such as `["wildcard"]` or `["wildcard", "explicit"]`; a single string still names a list of one, and an absent key leaves both layouts legal. An init passes when every layout it uses is listed, so an init that mixes both needs both listed. An empty list or an unknown entry is reported on every package init instead of silently switching the check off. Choosing the list is your project's decision; propose it and get the user's approval rather than editing it on your own judgement.

---

## My `trials/` directory is being checked (or is no longer checked) by `chk-py`. What changed?

The checker sections the plugin ships now leave the project's `trials/` directory out of every Python check: the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and the `ignore` list of `[tool.pylint]`. That directory holds release-test scenarios, which are not the project's code, and checking them would turn `chk-py all` red even when your own code is clean. A new install gets the entries with the rest of the checker sections. A project installed earlier keeps its lists as they were, because install adds only what is missing and never changes a list you already have; a migration step that `/lazy-core.setup` runs after the install chain appends the entry to each list that lacks it and leaves everything else in those lists alone. A list the migration cannot extend is reported with its name so you can extend it yourself.

---

## Are the files in my spec catalog checked?

Only by the compile check. The project's spec catalog holds documents and their attachments, such as mockups and data samples, so every Python check that keeps a list of excluded paths leaves it out: `mypy`, `ruff`, `pylint`, `toi`, `pcf` and `pch`. The `cmp` phase keeps no such list and still compiles any Python file the catalog holds. Only the catalog in the project root is left out; a `specs` directory deeper in the tree is still checked. A file you name on the command line is checked although an entry covers it, except by `pylint`: its `ignore-paths` setting applies to every file it is given.

The checker sections a new install writes already leave out `specs`. A project installed earlier keeps its lists as they were, and re-running `/lazy-python.install` does not change them. Run `/lazy-core.setup`: its migration step appends the catalog to each list that does not name it yet and keeps everything else in them. The catalog is the directory your spec settings name, or `specs` when they name none. A list that cannot be extended in place is named in the report, so you can add the entry yourself.

---

## How do I profile a slow script or test run?

Run `prf-py <script> [arg ...]`, or `prf-py -m <module> [arg ...]` for a module. The program runs under `cProfile` in the project venv, from the directory you start the command in. After its own output you get a summary of the 30 functions with the largest cumulative time, and no profile file is left behind. Everything after the script or module name goes to your program unchanged, including `-q` and `--help`.

The run has low priority, and every process it starts inherits it. This stretches wall-clock time on a busy machine, so compare functions within one run rather than times between runs. The command exits `1` when the program raises an exception or the run cannot start. A `sys.exit(<code>)` in your program is not passed on as the exit code. If `prf-py` is not found in a project you set up earlier, re-run `/lazy-python.install`.
