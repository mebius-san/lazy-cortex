---
chapter_type: block
summary: "The chk-py, tst-py and cfg-py runners behind every Python change, the prf-py profiler, and how the project venv gets built."
last_regen: 2026-12-25
diagram_spec:
  - anchor: "The chk-py gate"
    request: "Flow diagram: chk-py as the entry point; chk-py all runs the seven-step gate pcf → toi → cmp → mypy → ruff → pylint → pyc in order, pyc being the stray-bytecode check; chk-py also has two standalone subcommands outside the gate, pch (PyCharm inspection) and review (guideline review), each run only on request."
    kind_hint: flow
  - anchor: "Tests and the edit hook"
    request: "Flow diagram: tst-py runs pytest with the _pytest_dedup plugin loaded via -p; separately, the PostToolUse hook runs pcf on every .py file an edit touches."
    kind_hint: flow
  - anchor: "Configuration from pyproject.toml"
    request: "Flow diagram: pyproject.toml configures each tool — pcf, toi, cmp, mypy, ruff, pylint, pytest; for pcf it also supplies the allowed_languages list for the comment and docstring language check and the [tool.pcf] project_package naming the first-party package, which pcf autodetects when the key is absent."
    kind_hint: flow
  - anchor: "Review lifecycle"
    request: "State diagram of a guideline review: chk-py review --base <ref> builds a manifest naming the lazy-python.code-reviewer agent and enters Pending (exit 2); from Pending the review is dispatched either by the user or, with CHK_REVIEW=headless, by review.py through the claude CLI in the same run; the agent writes findings; chk-py review --render reads them and ends Passed (exit 0) or Failed (non-zero on any FAIL finding); a pending review that is never dispatched keeps failing chk-py review and any CI step built around it."
    kind_hint: state
  - anchor: "How the venv is chosen"
    request: "Decision flow of _ensure_venv.sh: is an activated VIRTUAL_ENV carrying the checker tools? yes → use it as is; no → target venv is [tool.lazy-python].venv, else project .venv; is it usable, meaning the venv's own check finds the checker tools and every requirement pyproject.toml declares met by what is installed (a venv that cannot check itself is judged by its setup stamp instead)? yes → use it; no (missing or unusable) → is protected mode (LAZYCORTEX_PROTECTED) on or bootstrap-fallback = false? yes → fail and point at cfg-py; no → configure the venv the way cfg-py does (bin/cfg, bin/_cfg_venv.sh, bin/venv_spec.py; uv creates or updates it), then use it."
    kind_hint: flow
  - anchor: "Wrapper setup chain"
    request: "Sequence diagram: the user runs chk-py, tst-py or prf-py; the wrapper sources _ensure_venv.sh, which returns a ready venv; the wrapper then sources _ensure_env.sh, which sources the repo's env-bootstrap script when python.env_source names one and does nothing otherwise; the wrapper then runs the checks (chk-py), pytest (tst-py) or the profiled program (prf-py) and returns the exit code to the user."
    kind_hint: sequence
source_skills:
  - cfg
  - chk
  - tst
  - prf
  - pcf.py
  - toi.py
  - pch.py
  - review.py
  - _ensure_venv.sh
  - _cfg_venv.sh
  - venv_spec.py
  - mypy_protected_access.py
  - mypy-protected-access-shim.py
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 1965505e9c11972408c523209e47d24237dff7e8c99b2b674a43fd30a1ca38d2
---
# Python checkers

`chk-py` and `tst-py` are the two commands you use every day in a project that has lazycortex-python installed; `cfg-py` creates and updates the project venv they run in, and `prf-py` shows where a slow program spends its time. `chk-py` runs the style, type, and guideline pipeline — format rules, type-only import analysis, syntax checking, mypy, ruff, pylint, a stray-bytecode check, and a guideline review pass — against any path you point it at. `tst-py` runs pytest scoped to the module you name, or the whole `tests/` tree when you omit the argument. All four are thin wrappers in your project's `cli/` directory; they resolve the active lazycortex-python plugin at exec time, through a small locator file the install deploys beside them (`cli/cortex/lazy_python_locator.py`), rather than delegating to a path frozen at install time, so they keep working across plugin version updates without needing to be re-deployed. No `cli/` copy carries the executable bit — a mode-blind git client (obsidian-git on Android, any Windows checkout) strips it anyway, so the wrappers launch through the interpreter named on their own shebang line instead of relying on it. Call them as `bash ./cli/chk-py` / `bash ./cli/tst-py` / `bash ./cli/cfg-py` / `bash ./cli/prf-py` from the repo root, or install the `~/.local/bin/chk-py` / `~/.local/bin/tst-py` / `~/.local/bin/cfg-py` / `~/.local/bin/prf-py` home wrappers (`/lazy-python.install` Step 2b) to get plain `chk-py` / `tst-py` / `cfg-py` / `prf-py` from anywhere under the repo once `~/.local/bin` is on your `$PATH`. If a wrapper ever cannot find the plugin (or its locator file is missing) it prints a clear error directing you to re-run `/lazy-python.install`.

Behind `chk-py`, `tst-py` and `prf-py` sits `_ensure_venv.sh`, a shared venv resolver that finds mypy, pylint, pytest, and ruff in an activated venv or in your project venv (a path in `pyproject.toml`, else `.venv/` in the repo root), and builds that venv from `pyproject.toml` when it is missing or does not meet what the project declares — without requiring any environment setup beyond a plain terminal. The same logic is what `cfg-py` runs on request. Right after the venv is active, all three wrappers also source `_ensure_env.sh`, an optional hook that loads your project's own environment-bootstrap script when one is on record, so checks, tests and profiling runs get the same secrets/config your project normally needs. The script and its settings are looked up from the nearest directory holding `.claude/lazy.settings.json` (walking up from `$LAZY_REPO_ROOT` or the working directory to the checkout root, else the checkout root, else the working directory), so a subdirectory reads its checkout's settings and a nested project with its own settings file reads that one.

## What's in this block

**`chk`** is the style, type, and guideline aggregator wrapper. You call it as `chk-py <subcommand> [path ...]`. The `all` subcommand runs seven checks in sequence — `pcf`, `toi`, `cmp`, `mypy`, `rf`, `pylint`, `pyc` — across every path you supply (defaulting to `.`); the last one, `pyc`, always looks at the whole project whatever paths you give. When a step fails, `all` stops there, prints which step failed and which steps did not run, and exits with that step's own exit code. The `cmp` step compiles into a scratch directory that is removed afterwards, so it never leaves bytecode in your tree. Each subcommand is also callable on its own, so `chk-py mypy src/` runs only mypy. When you name a directory explicitly (anything but a bare `.`), `chk-py mypy` expands it to its individual `.py` files before invoking mypy: mypy's own `exclude` config in `pyproject.toml` applies while it discovers files under a directory, but never to a file named directly on its command line, so without the expansion a directory that happened to match that exclude pattern would silently go unchecked even though you named it explicitly. A bare `.` keeps the recursive run, where the exclude config is the whole point. The `pylint` step always runs single-process (`--jobs=1`), whatever `jobs` your project config says: a parallel run needs a process pool whose start-up calls a system-limits query that the Claude Code sandbox forbids, so pylint would crash before checking anything; the checks themselves are the same. Inside a git checkout, a directory you name is expanded to the Python files under it minus whatever git ignores there — an installed third-party package or build output inside the tree is never checked. A file you name explicitly is always checked, whatever git ignores, and a directory that git ignores as a whole is read in full when you name it, because naming it was deliberate; outside a git checkout every file is listed. The `-q` flag is accepted as a no-op for compatibility with the `lazy-python.style.md` verification-order mandate, which asks for it on every automated run (see "How they work together" for which run goes when). `pch` and `review` are both separate standalone subcommands that are NOT part of the `all` gate: `pch` (`chk-py pch <file>`) is also opt-in per repo via a `[tool.pch]` section in `pyproject.toml` — when that section is absent, `chk-py pch` prints a diagnostic and exits cleanly without affecting any other check, and inside a daemon expert job it always skips with exit 0, section or not; `review` (`chk-py review`) runs the guideline-review phase on its own cadence — see below.

**`pcf.py`** is the Python Code Format checker. It parses each `.py` file with the `ast` module and checks import block ordering (future → typing → stdlib → third-party → project → local → TYPE_CHECKING), blank-line rules between import blocks, required `from __future__ import annotations` and `if TYPE_CHECKING:` guards, docstring structure and banned phrases, line length, and code-level rules such as bare `assert` statements, magic literals, and purpose comments on code blocks. The stdlib recognition list backing that ordering check is a fixed name set built into `pcf.py` (patched from time to time as gaps are found — `fcntl` is one of the names now recognised) rather than something you configure. The `project` block in that ordering, and the parent-import check, key on the consumer's first-party package name: set it explicitly with `[tool.pcf] project_package = "<name>"`, or leave it unset and `pcf.py` autodetects a single top-level package under the repo root or `src/`; when neither the config nor autodetection resolves a name, both checks disable rather than guessing wrong. A parent-module import the ban would flag is exempt when it carries a `# waiver: <reason>` comment, the same convention the other checks honour. Configuration lives under `[tool.pcf]` in the nearest `pyproject.toml` found walking up from the checked path, never above the root of its checkout (so a nested subproject keeps its own); per-path overrides go in `[tool.pcf.overrides]`. `pcf.py` is also the tool the PostToolUse hook invokes on every `.py` edit — the hook passes the just-written file through `pcf.py --honor-excludes` and surfaces any violations as `additionalContext` in the next turn so style errors appear inline rather than at commit time. That flag is what keeps an edit under a `[tool.pcf] exclude` path a clean no-op inside the hook; called directly from the terminal without it, `pcf.py` checks any file you name explicitly regardless of config excludes, the same way naming a directory already does.

`pcf.py` closes every run with one summary line, `Success: no issues found in <N> source files` or `Found <M> issues in <K> of <N> source files`, and it exits 0 whatever it finds: a finding never changes the exit status, which is 1 only when a single file you named explicitly cannot be parsed. A `pcf` finding therefore never turns `chk-py` red by itself, but it is still work — read the summary line, not the exit status, to know whether `pcf` is clean, and fix the finding or waive it where the check accepts a waiver. A run counts as green only when the command exits 0 and each phase that prints a summary line (`pcf`, `toi`, `mypy`) ends it with `Success`.

`check_block_comments` (on by default; set `check_block_comments = false` under `[tool.pcf]` to disable) requires that every code block inside a function or method body — any chunk of statements that follows a blank separator line, including branches nested inside `if`/`for`/`try`/`match` — opens with a comment on its first line. A `# waiver:`, `# noqa`, `# type:`, `# pylint:`, `# fmt:`, or `# noinspection` line does not count as a purpose comment; those exempt a checker rule, they don't state why the block exists. The body's opening statement is exempt (the docstring above it already carries the purpose), and a clause header (`elif`/`else`/`except`/`finally`/`case`) or a continuation line of a multi-line call never opens a block of its own. `pcf.py` only proves the comment is *present* — whether it actually says something, rather than restating the line below it, is judged by `chk-py review` (see below).

Line numbers in `pcf.py` and `toi.py` findings count source lines the way Python's tokenizer does: a line ends only at a line feed or a carriage return. A Unicode line or paragraph separator, the next-line control, a vertical tab, a form feed, or a file, group or record separator inside a line does not end it, so a finding stands on the line your interpreter and editor show.

`pcf.py` also flags an `opt:`, `limit:`, or `Decision:` marker comment whose colon ends the line and carries no clause at all — `# opt:`, `# limit:`, or `# Decision:` with nothing after it. The whole value of each marker is the text after the colon: `opt:` names the assumption a performance-driven choice rests on — never the speed win itself, `limit:` names the ceiling of a deliberate simplification and the upgrade path past it, `Decision:` states the thesis of a recorded design fork (`chose X, not Y — why`, with overflow continuing on the following `#` lines and an optional `<asset-or-product path>#D-NNN` token linking to a decision record in the spec catalog). A marker that stops at the colon states none of them. As with block comments, `pcf.py` only proves the clause is *non-empty* — whether it names something real is `chk-py review`'s call, made by the `lazy-python.code-reviewer` agent. This check reads real comment tokens via the stdlib `tokenize` module, so the same text inside a string literal is not a marker, and inside a docstring it is a separate finding (the `doc-marker` marker-in-docstring check) rather than this one. The marker canon is `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Contract:`, and `Domain(…):` — a marker's register encodes its category: CAPS markers (`TODO:`, `TMP:`, `DBG:`) are temporary and die before the work is done, Capitalized markers (`Domain(…):`, `Contract:`, `Decision:`) open standalone knowledge blocks, lowercase markers (`opt:`, `guard:`, `limit:`, `waiver:`, `ref:`) are one-line annotations. `REF:` renamed to `ref:` and `DOC(…):` renamed to `Domain(…):` to fold both into that lowercase/Capitalized split; `limit:` and `Decision:` are both covered by the `doc-marker` marker-in-docstring check the same way the rest of the set is.

`pcf.py` also requires an `# opt:` clause above any function or property decorated with a `functools` cache — `cache`, `lru_cache`, or `cached_property`, bare or qualified, called or not. The check looks for a non-empty `# opt:` clause in the comment block directly above the first decorator line; a `# waiver: <reason>` covering that same line, with the reach every waiver has, exempts the definition instead. A hand-rolled memo dict or precomputed table carries no decorator to key on, so this check does not reach it — that case is left to the review phase. As with the other marker checks, `pcf.py` only proves the clause is present — whether it names the real assumption the cache depends on is `chk-py review`'s call.

`pcf.py` separately checks that every `# Contract:` marker is followed by guarantee text. `Contract:` marks caller-visible guarantees — the marker line itself carries no text (a bare `# Contract:`, nothing after the colon), and the guarantee lives on the `#` lines that follow it. A `# Contract:` with no comment line after it, or with an empty one, is flagged as carrying no guarantee. `Contract:` comments are the source of truth for a docstring's `Guarantees` section — nothing lands there without tracing back to either a `Contract:` comment or the public protocol. As with the other marker checks, `pcf.py` only proves the guarantee text is present — whether it names a real caller-visible invariant is `chk-py review`'s call.

`pcf.py` also checks that every block marker — `Domain(…):`, a bare `Contract:`, or `Decision:` — opens a standalone comment block. These Capitalized markers are not a comment to a code line: every `#` line adjacent to one is read as the block's own body, so `pcf.py` requires a blank line above the marker and a blank line after the block's last `#` line. A marker glued directly below a code line or below a foreign comment is flagged as glued to the line above; a block whose last body line runs straight into the code below it is flagged as touching the code below its body. `# Contract: see hook-writing rules` (text trailing the colon) is prose referencing a contract, not the marker, so it opens no block and is exempt from this check; a one-line `Decision:` marker is still a block and still needs blank-line separation on both sides. Like the other marker checks, this one only proves the shape — whether the block's content is worth keeping is the review phase's call.

Several `[tool.pcf]` keys let your project register its own docstring conventions instead of only accepting the built-ins (`Responsibilities`, `Guarantees`, `Args`, `Attributes`, and the rest): `extra_docstring_sections` lets you declare a project-specific section by name, list style (`bulleted`, `definition`, or `plain`), and an `after`/`before` anchor that positions it relative to an existing section — add `ref_exempt = true` to shield the section's own `# ref:` lines from the phrasing and private-name checks, and a `definition`-style section is skipped by the private-name narrative scan the same way built-in definition sections (`Attributes`, `Args`, `Raises`) already are. `d2_exempt_marker_attrs` names class attributes whose declaration exempts that class from the private-label-in-`Attributes:` rule. `d2_exempt_attr_names` names individual private labels (like `_my_registry`) that may appear in the `Attributes:` section of any class; a private label is never exempt merely because the class declares it as a class-level constant — only because your project listed it by name. `private_name_allowlist` names specific private identifiers (like `_my_filters`) that are allowed to appear in docstring narrative even outside an exempted section. All of these default to empty — pcf ships with no built-in Generation Rules / Value Ranges / project-specific field-filter sections baked in, so a fresh install accepts only the stock sections until you register your own. Commented examples live in the `[tool.pcf]` block of the shipped `pyproject.toml` template. The shipped template's `allowed_languages` default is `["english"]` only; add `greek` (or any other language) yourself if your docstrings carry symbols such as π.

The magic-literal check's built-in trivial set — numeric values never flagged, currently `{-1, 0, 0.25, 0.5, 1, 2, 4}` — is a starting point, not the whole story. Two more `[tool.pcf]` keys extend it per project: `allowed_magic_numbers` and `allowed_magic_strings` each take a list of extra literal values that are merged onto (never replace) the built-in set, so a project with domain constants — angles like 45/90/180/270/360, or status strings like `ACTIVE`/`PENDING` — can register them once instead of waiving every occurrence.

`pcf.py` also checks that every comment and docstring is written in a configured language. `check_language` (on by default; set `check_language = false` under `[tool.pcf]` to disable) reads `[tool.pcf] allowed_languages` — a list of language names, defaulting to `["english"]` — and flags the first letter of a comment or docstring that belongs to no listed language's unicode script. Admission is by script rather than exact language, so one `russian` (or `cyrillic`) entry covers every Cyrillic-written language, and `greek`, `hebrew`, `arabic`, `chinese`, `japanese`, `korean`, and their siblings are available the same way by name; an unrecognised language name narrows the check rather than silently widening it. Punctuation, digits, symbols, and separator-line drawing carry no script and always pass, and string literals are never scanned — a quoted foreign word is data the code handles, not prose a reader follows. One finding per line names the offending letter and its script; add `# waiver: <reason>` above the line to exempt it. As with the other presence checks, `pcf.py` only proves the language — prose that is grammatically English but reads as a transliteration is a call the review phase makes, not this one.

`pcf.py` also has an opt-in check that keeps comments and docstrings from pointing at a spec file by its path. It is off until you list your spec directories in `[tool.pcf] spec_link_paths` — a list of repo-relative directories — and stays off while the key is absent or empty. A path is reported when it names a `.md` file and one of the listed directories is the whole start of it; a trailing slash on the listed directory and a leading `./` on the path make no difference, while a listed directory that only appears in the middle of a path, or whose name merely begins like a listed one, does not match. Whether the file exists does not matter, since the fault is the pointer: a path to a spec goes stale the moment the spec moves, and the finding asks you to state the rule itself in the comment instead. Both comments and docstring lines are read; string literals never are, because a quoted path is data the code handles. One finding is reported per path, on the line that carries it, under the `spec-link` check. The one pointer allowed is the decision-record token — a spec path followed by `#D-NNN` — and only on the line of a `# Decision:` marker comment, where it links the recorded decision to the code; the same token on a continuation line, in any other comment, or in a docstring is a finding like any other spec path.

`pcf.py` also polices how a package `__init__.py` exports names, through `[tool.pcf] init_export_style`. A package may hand out its modules' names either by wildcard imports (`from .submodule import *`) or by explicit name imports listed in `__all__`. The key lists the layouts your project allows, `["wildcard"]`, `["explicit"]` or both; a single layout written as a plain string is read as a one-entry list, and while the key is absent, the default, both layouts pass. A package passes when every layout it uses is listed, so listing both accepts a package that mixes them. Without `"wildcard"` in the list, `pcf.py` reports every wildcard import from the package's own modules; without `"explicit"` it reports every explicit name import from the package's own modules and any `__all__` in the init; with `"explicit"` listed, a package init that imports names from its own modules without listing them in `__all__` is reported. Only imports relative to the package itself (`from .submodule import ...`) at the top level of the file count, inside a condition, `try`, `with` block or `match` case there too, and in the `else` branch of a `TYPE_CHECKING` guard; imports from outside the package, imports inside the guard's own body, and imports inside a function or class are judged by neither layout. An empty list or an entry that is neither `"wildcard"` nor `"explicit"`, a non-string one included, is reported once on every package init, so a misspelt value never switches the check off silently. Findings appear under the `import-form` check, and the message names the layouts the setting allows. The shipped `pyproject.toml` template carries the key as a commented example, and `/lazy-python.install` brings that template up to date.

`pcf.py` also flags an unwaived error-suppression comment — `# type: ignore`, `# noqa`, or `# pylint: disable` / `# pylint: disable-next` — reported as `error suppression comment found: '<directive>' -- fix root cause or add a '# waiver: <reason>' comment to exempt`. The check reads only real comment tokens via the stdlib `tokenize` module, so a directive-looking string inside a string literal — test fixture data, a docstring example — is data, not a suppression, and is never mistaken for one.

`pcf.py` ships one `[tool.pcf.overrides]` entry of its own, `"**/tests/**/test_*.py" = { check_assert = false, check_magic_literal = false }` — under pytest the bare `assert` statement is the check itself, and a literal in a test is the expected value being checked for, not a magic number or string standing in for one. Both checks still run on other files under `tests/` (helpers, `conftest.py`, fixtures not named `test_*.py`) unless your own `[tool.pcf.overrides]` entry covers them; a test tree that names its files after the source they test, say `tests/pkg/module.py`, adds `"tests/**/*.py" = { check_assert = false, check_magic_literal = false }`, documented below.

**`toi.py`** is the type-only import analyzer. It walks the AST and distinguishes names used at runtime from names used only in type annotations. For each import that is annotation-only, it emits a `file:line: note:` suggestion to move it into the `if TYPE_CHECKING:` block. This keeps the runtime import footprint lean and avoids circular-import problems caused by type-only dependencies. Configuration is under `[tool.toi]` in the nearest `pyproject.toml` between the working directory and the root of its checkout. `toi.py` also honours the same `# waiver: <reason>` comment convention as `pcf.py`, for the case where a runtime library actually resolves a name from its annotation (`inspect.signature(eval_str=True)`, `get_type_hints`, pydantic, FastMCP/FastAPI) and moving the import would break it: place the comment above or inline on the imported name to silence just that name, or above/inline on the `from x import (` header line to silence every name in the block. An empty-reason `# waiver:` marker never suppresses the finding — `-v`/`--verbose` reports both the count of waived findings and any empty-reason markers, flagged as invalid.

**`review.py`** is the guideline review phase, invoked as its own subcommand (`chk-py review`) rather than as a step of `chk-py all` — one dispatch carries the entire guideline canon, so its cost is fixed per run rather than per file, and it belongs at the end of a unit of work rather than inside the edit loop. Unlike the seven checks in `all`, it does not run a deterministic tool against your code; deterministic checkers can only prove what an AST walk proves (import order, syntax, types, and now — via `pcf.py`'s `check_block_comments` and `check_language` — whether a purpose comment or a configured-language sentence is present), and the project's other rules — whether a purpose comment actually states a purpose rather than restating the code below it, logical-block separation, naming semantics, your own overlay clauses — need a reader, not a parser. `chk-py review` works in the checkout `$LAZY_REPO_ROOT` names, else the one your working directory sits in, and takes relative explicit paths from where you run it. It resolves the scope (explicit paths, your current working-tree diff plus untracked files when you pass none, or everything since a named ref with `--base <ref>` so a unit of work with intermediate commits is reviewed whole rather than from its last commit), collects every applicable guideline layer in precedence order — the canon reference guidelines, your overlay under `docs/guidelines/python/`, any `.claude/rules/*.md` whose frontmatter carries an `always_loaded` key or whose `paths` scope names a Python glob (a mere mention of `.py` in the rule body does not count), and `CLAUDE.md` — and writes a manifest under `.runtime/lazy-python/review/`. It then prints the manifest path and names the `lazy-python.code-reviewer` agent to dispatch against it, and exits `2` (a distinct `PENDING` code) so a manifested-but-undecided scope fails `chk-py review` — and any CI job that runs it — rather than passing silently. You (or the calling skill) run that agent, which writes a findings document; `chk-py review --render <findings.json>` prints those findings in the same `file:line: severity: message` shape as the other checkers and exits non-zero on a `FAIL`. One escape hatch exists for callers that cannot dispatch an agent mid-run: `CHK_REVIEW=headless` has `review.py` dispatch the reviewer agent itself through the `claude -p` CLI and render its findings in the same run, for CI or automation contexts where the CLI is installed but no one is present to dispatch manually. `headless` is the only value `review.py` reads; there is no `CHK_REVIEW=skip` — it existed only so nested writer agents could suppress a phase they had no way to resolve, and no writer agent triggers the phase any more. A caller that genuinely cannot dispatch asks the operator what to do with the pending scope. A scope that has not changed since its last review reuses those findings instead of asking you to re-dispatch; the scope covers both the reviewed files and the content of every guideline layer, so a guideline edit alone is enough to require a fresh review.

**`pch.py`** is the PyCharm offline inspection runner. It is opt-in per repo: `chk-py pch` only runs when `[tool.pch]` is present in the nearest `pyproject.toml` between your working directory and the root of its checkout (that directory is the project the inspection runs on, and the path you pass is taken relative to it); without that section it prints a skip diagnostic and exits zero. Inside a daemon expert job it never starts the IDE at all: `chk-py pch` prints a skip line and exits zero even when `[tool.pch]` is enabled, so PyCharm inspections run only when you start them by hand. Outside a daemon job and with the section present, it locates `inspect.sh` (via `PYCHARM_HOME`, then known macOS paths), builds a sandbox config directory that symlinks your real PyCharm SDK and stubs while skipping exclusively-locked files, runs the inspection scoped to the path you supply, parses the XML results, filters them through `[tool.pch]` exclusions in `pyproject.toml`, and prints findings in the same `file:line: severity: description [inspection]` format as `pcf.py` and mypy. When PyCharm is not installed, the command prints a diagnostic and exits non-zero. A run counts as complete only when PyCharm produced result files: results with a non-zero exit mean findings were reported, while no results at all fails the run even if `inspect.sh` exited zero, because a clean run still writes result files. When several PyCharm settings directories exist, the one whose name sorts highest as plain text is used, so a community-edition directory can outrank a newer professional one. Because `pch` is slow and depends on an optional external IDE, it is invoked manually rather than being part of the `all` gate. The install adds `[tool.pch]` to `pyproject.toml` automatically when PyCharm is present on the machine (and omits it otherwise — no prompt); if you install PyCharm later, add the section by hand to enable `pch` for the repo.

**`pyc`** is the stray-bytecode check, the last step of `chk-py all` and a subcommand of its own (`chk-py pyc`). Python keeps compiled bytecode in `__pycache__/` directories next to the code, and a working copy that is synced between machines (Dropbox and the like) carries that bytecode to every one of them. `pyc` fails when it finds such a directory anywhere in the project, and it always checks the whole project, whatever paths you give it. It does not look in `.git/`, `node_modules/`, the project venv (`.venv/`, or `[tool.lazy-python] venv` when that lies inside the project), a nested repository or submodule, a directory git ignores as a whole, or the paths your `[tool.mypy].exclude`, `[tool.ruff].exclude`, `[tool.ruff].extend-exclude` and `[tool.pylint].ignore` lists name (an entry without a slash matches a path component by name, an entry with a slash matches a project-relative path prefix, and a leading `./` stands for the project root). The ignore rule on the `__pycache__` directory itself does not excuse it: every project ignores bytecode, yet it is still synced. The failure lists the directories and names the cause; with `PYTHONPYCACHEPREFIX` unset it also advises setting it. The fix is to find the call that wrote the bytecode, send it elsewhere, and delete the directories. When there is nothing stray it prints `pyc: no stray bytecode directories`. Set `stray-pycache-check = false` under `[tool.lazy-python]` in `pyproject.toml` to switch the phase off; absent or `true`, it runs. `pyc` is pure standard library, so it skips the venv resolver and also works where no venv exists.

**`tst`** is the test runner aggregator wrapper. You call it as `tst-py [module]`. With no argument, or with `all` named explicitly, it runs `pytest -q tests/` — `tst-py all` and a bare `tst-py` are the same whole-suite run — the form reserved for the final gate; during the work you name the affected module. With any other module name it runs `pytest -q tests/<module>/`, and refuses up front — naming the modules that actually exist under `tests/` — when that directory doesn't exist, rather than handing pytest a path it cannot find. The `-q` flag is accepted as a no-op for compatibility. Pytest configuration lives under `[tool.pytest.ini_options]` in `pyproject.toml`. `tst-py` also always loads `_pytest_dedup.py` (via `pytest -p _pytest_dedup`) — it de-duplicates tests collected twice through re-export shims, keeping the first occurrence of each test and printing a one-line summary when it removes any; in a repo with no re-export shims it is a silent no-op. It also loads `_pytest_git_ignored.py` (`-p _pytest_git_ignored`), so collection never enters a path git ignores — installed third-party packages and build output inside the tested tree are not collected — while a path you name on the command line is still collected, together with everything under it; outside a git checkout it changes nothing. It loads another plugin the same way, `_pytest_cpu_yield.py` (`-p _pytest_cpu_yield`), so a test run yields the machine to whatever else you are doing: the pytest process and every xdist worker lower their own scheduling priority (niceness 10 on POSIX, the below-normal priority class on Windows; a process already running lower keeps its priority, and a refusal by the system never fails the run), and an automatic xdist worker count (`-n auto`) is capped at the number of CPUs minus two, never below one. A worker count you name explicitly, on the command line or through `PYTEST_XDIST_AUTO_NUM_WORKERS`, is left to xdist as given.

Two environment variables change how `tst-py` runs; with neither set it behaves as described above.

- `LAZYCORTEX_TST_PASSTHROUGH_PY` (anything but empty or `0`) turns on passthrough mode, for a project's own test runner that calls `tst-py`. Every argument goes to pytest exactly as given: no module check, no `-q`, no `--help` shortcut, and no `all` shorthand, so the caller owns what is run and what is refused. The only addition is the CPU-yield plugin; the dedup and git-ignore plugins are not loaded, so the set of tests the caller selects is exactly what runs.
- `LAZYCORTEX_TOOL_PYTEST` names the pytest executable to run. The venv resolver (`_ensure_venv.sh`) is skipped, because the caller has chosen its environment; the directory of that executable goes first on `PATH`, the way an activated venv would put it, and the project env bootstrap (`python.env_source`) still runs afterwards. A path that names no file is refused up front with a message naming the variable and the path.

**`prf`** is the profiling runner, called as `prf-py`. `prf-py <script> [arg ...]` profiles a script and `prf-py -m <module> [arg ...]` profiles a module, both under `cProfile`, from the directory you start it in. Everything after the script or module name goes to your program as given, `-q` and `--help` included. After the program's own output comes a summary of the 30 costliest functions, sorted by cumulative time (the function plus what it calls). No profile file is left in your working directory.

`prf-py` runs your program in the project venv, with your environment bootstrap sourced, the same way `chk-py` and `tst-py` get theirs. It runs the program at low priority, by the same measure as a test run, and every process the program starts inherits it. A loaded machine therefore stretches the wall-clock time, so compare functions within one run rather than times between runs. The exit code is `0` when the program ends, also through `sys.exit` with any code, because `cProfile` does not pass that code on. It is `1` when the program dies with an uncaught exception, which is still summarised, or when the run could not start. A program that is killed or leaves through `os._exit` produces no summary, and the run says so and exits non-zero.

A project that profiles through its own command can call `prf-py` from it. `LAZYCORTEX_PRF_PASSTHROUGH_PY` (anything but empty or `0`) turns on passthrough mode: every argument goes to `cProfile` as given, with no check, no help shortcut and no added summary, and the only addition is the lowered priority.

**`cfg`** is the project-venv configurator, called as `cfg-py`. It creates the venv — or brings an existing one up to date — from what `pyproject.toml` (and `.python-version`) asks for: an interpreter that satisfies `requires-python`, every entry of `[project].dependencies`, every extra, every `[dependency-groups]` group, and on top of those the checker tools (mypy, pylint, pytest, ruff, pytest-clarity, pytest-sugar, pytest-xdist — the last one lets a project run its suite in parallel with `-n auto`). The target is `[tool.lazy-python] venv` when set, else `.venv/` in the repo root. An existing venv whose interpreter no longer satisfies the project's Python requirement is recreated; otherwise its packages are updated in place. If `uv` itself fails while judging the interpreter, `cfg-py` prints `uv`'s own error, leaves the venv exactly as it is, and exits non-zero — a `uv` failure is never read as a mismatch, so it never triggers a recreate. It needs `uv` on `PATH` and a venv on Python 3.11 or newer (the requirements are read with `tomllib`). It also writes a small `.pth` file (`00-lazy-python-bytecode.pth`) into the venv's `site-packages`: at every start of the venv's interpreter, `-I` included, it sets the bytecode prefix to `${XDG_CACHE_HOME:-$HOME/.cache}/python-bytecode` unless a prefix is already set, so running the venv's Python never writes `__pycache__` next to your code; a venv with no package directory is left without the file, and only a failed write stops the run. A successful run records a digest of exactly those requirement inputs in `.lazy-python-cfg` inside the venv. In protected mode (`LAZYCORTEX_PROTECTED` set to anything but empty or `0`) `cfg-py` installs nothing and exits non-zero — run it from an interactive session or console. `-q` is accepted as a no-op. `--if-stale` leaves a venv that is already fresh untouched and prints `fresh`; otherwise it configures the venv and prints `configured`. No other argument is accepted.

**`_ensure_venv.sh`** is sourced by `chk`, `tst` and `prf` before invoking any tool (`tst-py` skips it only when `LAZYCORTEX_TOOL_PYTEST` names the pytest to run). It resolves the project root as the top level of the checkout (the one Claude Code's project directory names when set, else the one the shell runs in — `$LAZY_REPO_ROOT` first, then the working directory; outside git, the start directory itself), then decides in order: (1) `$VIRTUAL_ENV`, when it is set and carries mypy, pylint, pytest, ruff, pytest-clarity, pytest-sugar, and pytest-xdist, is used as is — your explicit choice, with no freshness check and nothing installed; a set `$VIRTUAL_ENV` that lacks one of them is passed over with a line naming the missing tool; (2) the target venv (`[tool.lazy-python] venv`, else `<project>/.venv/`) is activated when it is usable, meaning it carries those tools and meets every requirement the project declares. The venv judges that itself: a small checker (`venv_check.py`) runs under the venv's own Python and compares its installed distributions with the project's dependencies, every optional extra, every dependency group, the checker tools, and the Python version the project asks for. Nothing is installed or fetched to find out. A venv set up for a superset of what the project now asks for is therefore usable as it stands and is never restamped, while a venv that lost a package by hand is refused even though `pyproject.toml` did not change. A venv whose Python cannot import `packaging` cannot check itself; for that venv the resolver falls back to the stamp test, where the `.lazy-python-cfg` stamp must match the current requirement digest (a venv with no stamp counts as stale). A missing or unusable venv is then handled one of three ways: in protected mode nothing is installed and the run fails with a message that states the actual cause — no venv, a missing checker tool, each requirement the venv does not meet (naming what is installed in its place), or an interpreter that does not match the project's Python requirement; a venv that could not check itself is explained by its setup record instead — never set up by `cfg-py`, or set up against requirements that have since changed (naming which ones, when the venv recorded them) — and then the message says the job stops and the operator should run `/lazy-python.install` or `cfg-py` in a console. Only `uv` can judge the interpreter from outside the venv: without `uv`, or when `uv` itself fails while judging, that cause is left out of the message, `uv`'s own error output is printed as it came, and the other causes still stand. The check buffers nothing in a temporary file, so it works in a sandboxed job that may not write the system temp directory, and the diagnosis also runs under the bash 3.2 that macOS ships; with `bootstrap-fallback = false` under `[tool.lazy-python]` it fails and points at `cfg-py` or an activated venv; otherwise it runs the same configure logic as `cfg-py` and then activates the venv. Once configured, later runs find the venv fresh and skip the work. Using the git-derived root means the venv always lands at the repo root, even when you run `chk-py` from a subdirectory. `review` is the one subcommand that skips this resolver entirely — it is pure stdlib, by design, so the guideline-review phase also works from pre-commit and CI where no venv is set up.

**`venv_spec.py`** is the reader of what your `pyproject.toml` asks of the venv; `cfg-py` and `_ensure_venv.sh` both rely on it. It names the installer arguments for the project's dependencies, extras, dependency groups and the checker tools, tells whether a venv is `fresh` or `stale` against the requirement digest (the test `cfg-py --if-stale` uses to decide whether to reinstall), and records the stamp after a successful configure; next to the stamp it keeps a per-input record, which is what lets a message name the requirements that changed when a venv could not check itself. It also explains why a venv cannot be used as it stands, giving the most basic cause that holds: no venv, a missing checker tool, the requirements the venv's own report found unmet, and only when the venv could not check itself, its setup record. It also answers one more question for the install: where the venv sits relative to the checkout, because a daemon job of an expert with `workspace: branch` runs in an isolated git worktree that holds only tracked files, so a gitignored venv is missing there unless it is carried in. There are three answers. A venv inside the checkout (the default `.venv/`, or a relative `[tool.lazy-python].venv` that stays inside) is carried into job worktrees: `/lazy-python.install` records its repo-relative path through core's `worktree-links-add` verb, which lists it under `daemon.git.worktree_links`. A venv at an absolute path outside the checkout needs nothing, since every worktree's own `pyproject.toml` points at the same place. A relative venv path that climbs out of the checkout cannot be carried — each worktree would resolve it against its own root — so the install reports a warning and asks you to make `[tool.lazy-python].venv` an absolute path. If `pyproject.toml` is not valid TOML the install relays the parse error and writes nothing. `/lazy-python.audit` Check 14 warns when a `workspace: branch` expert exists and the venv would not reach its worktree.

**`mypy_protected_access.py`** is the `protected-access` mypy plugin, loaded by the `mypy` step of `chk-py`. It reports an access to a protected class member — a name starting with an underscore — made from outside the class hierarchy that declares it. Reading, writing, and calling a protected member is allowed only from code lexically inside a class whose MRO contains the declaring class; module-level code and unrelated classes are reported under the `protected-access` error code, as `Access to protected member "<name>" of "<class>" from outside its class hierarchy`. Names that only look protected are public: dunder names (`__x__`), sunder names (`_x_`, as the enum hooks use), and, on a namedtuple class only, its five documented API names (`_asdict`, `_fields`, `_field_defaults`, `_make`, `_replace`) — the same names on any other class stay protected. Exempt paths are never reported in: they come from `[tool.protected_access] exempt_paths` in `pyproject.toml`, a list of repo-relative globs, and the shipped default `["**/tests/**/*.py"]` covers every file under a directory named exactly `tests` inside the project, at any depth (a file named `tests.py` or a directory such as `tests_util` is checked as usual); a file outside the project root is matched on its path as given, so a `tests` directory anywhere in that path exempts it; a change of the list invalidates mypy's cache for the plugin. The plugin only reports — it never changes the type mypy inferred — and it stays silent for a receiver typed `Any`, access through `getattr` with a string name, a bound method referenced without a call, and a method call or class-object access whose receiver is typed as a `TypeVar`, as `Self`, or as a tuple. It depends on mypy internals outside the plugin API and is verified against mypy 2.1.0; if mypy cannot supply the checker it needs, the plugin raises an error rather than skipping the check silently. Editing the plugin file invalidates the mypy cache automatically.

**`mypy-protected-access-shim.py`** is the small consumer-side wrapper that makes the plugin reachable. `/lazy-python.install` copies it verbatim to `cli/mypy/protected_access.py` and merges `plugins = ["cli/mypy/protected_access.py"]` into `[tool.mypy]` in `pyproject.toml`. At mypy start-up the shim asks the same locator file the wrappers use (`cli/cortex/lazy_python_locator.py`, in the `cortex/` directory beside the `mypy/` directory that holds the shim) for the live lazycortex-python install — the exported plugin directories (the operator's explicit request to run from development sources), then the source tree beside the asking code when that code itself runs from one, last the install Claude Code's registry records for this repository or for the whole user, never another project's install. A checkout that merely carries plugin sources under `plugins/claude/` does not win over the install — and delegates to the plugin there, so the entry survives plugin version bumps without a frozen path. If the locator file is missing, no install is found, or the found plugin carries no plugin file, it fails at import with an error naming every place it searched; re-run `/lazy-python.install`.

**The `knowledge-blocks` verb** is how this plugin acts as the Python language provider for the wiki plugin. It is a verb of the plugin's own CLI (alongside `adopt-overlays`, `exclude-trials` and `overlay-refs`), not a `chk-py` subcommand, and you do not call it by hand. For each Python file it is asked about, it reports the knowledge blocks the file carries for the marker patterns the caller supplies (such as `Domain(…):` or `Contract:`) — each with its marker, header line, comment text, the symbol that owns it and a digest of the owning code — plus any marker header a lossy read found. A file that does not parse as Python is owned as a whole. The sweep that backfills these markers across a codebase which adopted the discipline late, and the dictionary check, are no longer part of this plugin: run `/lazy-wiki.knowledge-sweep`, which reads Python through this verb.

## How they work together

The moment of the work decides how wide each run is. Run it in this order:

- **After every task or fix** — the local check, `chk-py all <file>.py -q` on the one or two files you edited (`chk-py all <module-dir>/ -q` for a module-wide refactor), then the local tests, `tst-py <module> -q`, only once the check is clean. Leave each changed file clean as a whole, not only on its new lines.
- **When the implementation is complete, after each cycle of review and fixes, and before any commit** — the whole-project check, `chk-py all -q` with no path, plus the local tests for the affected module. It catches cross-file regressions such as broken imports or dangling type references.
- **At the end of a unit of work** — `chk-py review`, on its own cadence (see below).
- **Final gate, once, at the very end** — `chk-py all -q` with no path and `tst-py -q` with no module, the whole project and the whole suite. It starts only when nothing is left open: the implementation is complete, the last review left no open finding, and every fix is done. It is the only place the whole test suite runs, never a per-task or pre-commit step, and a red result keeps the work open.

If `python.check_cmd` or `python.test_cmd` is set in `.claude/lazy.settings.json`, that command replaces `chk-py` or `tst-py` at every step; only the command differs, never the order.

Profiling sits outside that order. When something is slow, run `prf-py <script>` and start with the functions at the top of the table. Profile through `prf-py` rather than calling a profiler yourself, so the run keeps its low priority.

`chk-py all` is the canonical gate behind the whole-project and final-gate runs. It executes the seven-step pipeline in order: `pcf` (import, format, and block-comment rules), `toi` (type-only import suggestions), `cmp` (`py_compile` syntax check), `mypy` (type checking, with the `protected-access` plugin loaded through the `cli/mypy/protected_access.py` shim), `rf` (ruff lint), `pylint` (semantic lint), `pyc` (stray `__pycache__` directories, whole project). Each step runs to completion before the next begins; if any step exits non-zero, the overall command exits non-zero. `chk-py review` is a separate command with its own cadence — run it at the end of a unit of work (or from CI as its own step), not chained inside `all`. A printed `review: PENDING` line means that command — and any CI job built around it — fails until you close it: dispatch the named `lazy-python.code-reviewer` agent against the printed manifest, then run `chk-py review --render <findings.json>` to get the real verdict, which exits non-zero on a `FAIL`. Set `CHK_REVIEW=headless` to have `review.py` dispatch the reviewer agent itself via the `claude` CLI and render its findings without a manual step — useful for CI runners that have the CLI installed. That is the only `CHK_REVIEW` value the script reads, and it does not waive the review; it performs it. Pass `chk-py review --base <ref>` when a unit of work landed intermediate commits, so the whole thing is reviewed rather than only the tail since the last commit.

`chk-py pch` is a separate, slower flow. Because PyCharm's offline inspection requires `inspect.sh` from a PyCharm installation and takes noticeably longer than the other checks, it is invoked on demand rather than as part of the `all` gate. It also requires an explicit `[tool.pch]` section in `pyproject.toml` to activate for your repo — without it the command skips cleanly. Even with the section enabled, it is skipped with exit 0 inside a daemon expert job: the inspection runs only by hand. Run it when you want the depth of PyCharm's cross-file and semantic analysis, particularly for inspections that mypy and pylint do not cover.

`chk-py`, `tst-py` and `prf-py` source `_ensure_venv.sh` before running your checks, tests or program, so they always run against the same Python environment (the one exception is `tst-py` with `LAZYCORTEX_TOOL_PYTEST` set, where you name the pytest and its environment yourself). The resolver's order means an activated shell venv carrying the tools takes priority, the project venv comes next if it is usable (it meets every requirement the project declares), and a missing or unusable one is configured from `pyproject.toml` last — making the commands safe to call from any terminal, CI runner, or Claude skill without pre-activating an environment. Where installing is forbidden (protected mode, `bootstrap-fallback = false`) they fail loudly instead, and you run `cfg-py` yourself. Right after the venv resolves, all three wrappers also source `_ensure_env.sh` in the same shell — so if your project records `python.env_source`, every checker subcommand, pytest run and profiling run picks up that environment automatically, with no extra flag or manual sourcing on your part.

`tst-py` additionally loads `_pytest_dedup.py`, `_pytest_cpu_yield.py` and `_pytest_git_ignored.py` on every run, so the dedup pass, the lowered priority and the skipping of git-ignored paths happen automatically alongside the venv and env resolution — you don't call them separately, and in a repo without re-export shims the dedup makes no difference to the output. In passthrough mode (`LAZYCORTEX_TST_PASSTHROUGH_PY`) only the CPU-yield plugin is loaded.

The PostToolUse hook slots into this block at the `pcf` level: on every `.py` edit it runs `pcf.py --honor-excludes` against the touched file (that flag is what makes a `[tool.pcf] exclude` path a no-op inside the hook) and returns violations as `additionalContext`. This gives you format feedback inline after each write rather than only at the end of a session.

## Where this fits

The `install-and-audit` block is what puts `cfg-py`, `chk-py`, `tst-py` and `prf-py` in your project's `cli/` directory (and makes sure `.venv/` is gitignored). The wrappers are self-resolving: each time you run one, it locates the active lazycortex-python install through the locator file in the `cortex/` directory beside it (the exported plugin directories first, then the install recorded for this repository or user; the checkout's own plugin sources are used only when an export names them) rather than delegating to a path frozen at install time. This means the wrappers keep working across plugin version updates — the versioned cache dir changes on every `/plugin update`, but the wrapper finds the new location automatically. If the wrapper cannot locate the plugin — for example after an unusual cache clear — it prints `chk-py: cannot locate the lazycortex-python plugin` and directs you to re-run `/lazy-python.install`. That install's Step 2b additionally deploys `~/.local/bin/cfg-py`, `~/.local/bin/chk-py`, `~/.local/bin/tst-py` and `~/.local/bin/prf-py` — the only files this plugin ever marks executable, since they live outside any git-tracked tree and no mode-blind git client can strip their bit. Each home wrapper walks up from your current directory to the nearest `cli/chk-py` (or `cli/cfg-py`, `cli/tst-py`, `cli/prf-py`) and runs it through `bash`, so the same `chk-py <subcommand>` you'd type at the repo root also works from any subdirectory once `~/.local/bin` is on your `$PATH`; the install skill checks `command -v chk-py` after this step and reports a `path-warning` when it fails, but it never edits your shell rc files, so adding the directory to `$PATH` is on you. The install also seeds the `[tool.pcf]`, `[tool.toi]`, and `[tool.ruff]` sections in `pyproject.toml` that these checkers read (plus `[tool.pch]` when PyCharm is present on the machine), and it is the same install step that records `python.env_source` when your repo ships an environment-bootstrap script. The `discipline` block documents the rules and guidelines that `pcf.py` enforces and that the writer agents consult when generating or reviewing code — the same canon and overlay layers `review.py` collects into its manifest.

## Common adjustments

**Excluding directories from pcf or toi.** Add paths to the `exclude` list under `[tool.pcf]` or `[tool.toi]` in `pyproject.toml`. The install wizard seeds these sections with defaults (`.venv`, `.claude`, `tests`, `~archive`, `~sandbox`, `trials/` and `/specs/`); extend them for project-specific generated directories. In `[tool.pcf]`, `[tool.toi]` and `[tool.pch]` an entry is matched as part of a path, so `trials/` leaves out a `trials` directory at any depth. An entry that starts with `/` is read from the directory of `pyproject.toml` only: `/specs/` is the `specs` directory in the project root, and a `specs` directory deeper in the tree is still checked. When you explicitly target a directory that is normally excluded — `chk-py pcf tests/` — `pcf.py` drops that directory's exclusion entry so the scan runs as requested.

**The `trials/` directory is left out of every Python check.** The tester's release scenarios live in a project's `trials/` directory; they are not the project's code, and checked they would turn `chk-py all` red and stop a release build whose own code is clean. The shipped checker sections therefore exclude it: the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and the `ignore` list of `[tool.pylint]`. A tool that matches an entry as a substring or a pattern gets `trials/` with the trailing slash, so a file such as `trials_index.py` stays checked; a tool that matches whole names gets the bare `trials`. A project installed before that change keeps its old lists, and the `exclude-trials` verb of the plugin's own CLI completes them: it appends the entry only to a list that lacks it, at the end, leaves every other byte of `pyproject.toml` as it was, and leaves a section or list the project does not have for `/lazy-python.install` to add whole. A list it cannot extend safely (a value that is not an array, or an edit it cannot prove changes nothing else) is reported in the verb's `manual_edits` note naming the entry to add by hand. The plugin's migration step runs it for you when you run `/lazy-core.setup`, so you do not call it yourself.

**The spec catalog is left out of the Python checks.** The spec catalog in the project root holds documents and their attachments, such as mockups and data samples, not your code. It is the directory `spec.vault_root` names in your project settings, else `specs`. The shipped sections exclude it, each in its tool's own spelling: the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and the `ignore-paths` list of `[tool.pylint]`. The `cmp` step keeps no such list and still compiles the Python files the catalog holds. A project installed before the catalog was excluded gets the entries when you run `/lazy-core.setup`, which names any list you have to extend by hand. Naming a file or directory on the command line checks it anyway where `pcf`, `toi` or `mypy` would otherwise skip it.

**Per-path pcf overrides.** Add entries to `[tool.pcf.overrides]` for paths that need relaxed rules, for example `"tools" = { check_magic_literal = false }` or `"tests/**/*.py" = { check_assert = false, check_magic_literal = false }`. A key is a repo-relative glob (`**` spans directories, `*` and `?` stay within one segment) or a plain path prefix naming a directory or file and everything below it. The last matching key wins, and your entries merge after the shipped `"**/tests/**/test_*.py"` default — redefine that key to change what it does.

**Registering a project-specific docstring section.** Add a `[[tool.pcf.extra_docstring_sections]]` table to `pyproject.toml` naming the section, its list style, and an `after`/`before` anchor, for example a `Field Semantics` bulleted section placed after `Guarantees`. Set `ref_exempt = true` if the section cites code via `# ref:` lines that should not trip the banned-phrase or private-name checks.

**Allowing a private name in docstring narrative.** Add the identifier to `private_name_allowlist` under `[tool.pcf]` in `pyproject.toml` (name the class attribute that should exempt a whole class's `Attributes:` section in `d2_exempt_marker_attrs`, or list a private label that may appear in any class's `Attributes:` section in `d2_exempt_attr_names`). All of these default to empty, so nothing is allowlisted until your project opts in.

**Widening the magic-literal allowlist.** Add values to `allowed_magic_numbers` or `allowed_magic_strings` under `[tool.pcf]` in `pyproject.toml` when a project has its own trivial constants — angle values, status-code strings, and the like — so `pcf.py` stops flagging them project-wide instead of you adding a `# waiver:` comment at every occurrence. Both lists merge onto the built-in trivial sets; they never replace them.

**Naming the project's first-party package.** Set `project_package = "<name>"` under `[tool.pcf]` in `pyproject.toml` when your package layout doesn't autodetect cleanly. A single top-level package under the repo root or `src/` autodetects on its own — no action needed. With neither a configured name nor a clean autodetect, the project-import-block and the parent-import check both disable rather than guessing wrong.

**Keeping a justified parent-module import.** Add a `# waiver: <reason>` comment on or directly above the import `pcf.py` flags as importing from a parent module. The waiver exempts that one import from the parent-import ban, so you no longer have to disable the whole check.

**Allowing another source language.** Add language names to `allowed_languages` under `[tool.pcf]` in `pyproject.toml` — the default is `["english"]`. Admission is by unicode script, so `russian` (or `cyrillic`), `greek`, `hebrew`, `arabic`, `chinese`, `japanese`, `korean`, and their siblings are available by name, and one entry covers every language written in that script. Set `check_language = false` to turn the check off entirely for a repo that intentionally mixes languages in comments and docstrings.

**Keeping spec-file paths out of comments and docstrings.** Set `spec_link_paths` under `[tool.pcf]` in `pyproject.toml` to the repo-relative directories that hold your specs, for example `["docs/specs"]`. From then on `pcf.py` reports every comment or docstring line that names a `.md` file under one of them, and the fix is to write the rule into the comment rather than point at the document. Leave the key out (or empty) and the check never runs. A `<path>#D-NNN` decision-record token stays legal on the line of a `# Decision:` marker comment.

**Requiring one export layout in package inits.** Set `init_export_style` under `[tool.pcf]` in `pyproject.toml` to the list of layouts your project allows — `["wildcard"]`, `["explicit"]`, or both — when the project wants every package `__init__.py` to export names a controlled way. With only `"wildcard"`, explicit name imports from the package's own modules and `__all__` are reported; with only `"explicit"`, wildcard imports are reported and a package that imports names must list them in `__all__`; with both listed, a package may use either or mix them. Leave the key out and both layouts pass. The fix for a finding is to rewrite the init in an allowed layout; imports from outside the package are never affected.

**`chk-py pyc` fails on `__pycache__` directories.** Something ran Python without a bytecode prefix and left compiled files next to your code. Delete the listed directories and find the call that wrote them: a call of Python with `-I` ignores `PYTHONPYCACHEPREFIX`, so pass `-X pycache_prefix="$PYTHONPYCACHEPREFIX"` there, or set the variable. The project venv's own interpreter is covered by the `.pth` file `cfg-py` and `/lazy-python.install` write into it; a venv configured before that change gets the file when you re-run `/lazy-python.install`, and `/lazy-python.audit` warns when it is missing. A project that already holds bytecode directories from before the update has them removed by the plugin's migration step when you run `/lazy-core.setup`. To exclude a directory from the check, list it in `[tool.mypy].exclude`, `[tool.ruff].exclude`, `[tool.ruff].extend-exclude` or `[tool.pylint].ignore`; to turn the phase off, set `stray-pycache-check = false` under `[tool.lazy-python]`.

**Disabling the block-comment check.** Set `check_block_comments = false` under `[tool.pcf]` in `pyproject.toml` when a file or project intentionally skips the purpose-comment-on-every-block requirement. `chk-py review`'s comment-substance clause still judges whatever purpose comments are present in the code either way — this only turns off `pcf.py`'s presence gate, not the review-phase judgment call.

**Silencing a false type-only-import finding.** Add a `# waiver: <reason>` comment above or inline on the imported name (or on the `from x import (` header line to cover the whole block) when a runtime library actually resolves the name from its annotation — `inspect.signature(eval_str=True)`, `get_type_hints`, pydantic, and FastMCP/FastAPI are the common cases. `toi.py` requires a non-empty reason; an empty `# waiver:` marker is reported as invalid rather than silencing the finding.

**Banned docstring phrases.** The `banned_docstring_phrases` list under `[tool.pcf]` rejects any phrase appearing anywhere in a docstring body. Add project-specific phrases to the list directly in `pyproject.toml`.

**Enabling PyCharm inspections.** Ask the install wizard to add `[tool.pch]` during `/lazy-python.install`, or add the section to `pyproject.toml` manually. To suppress noisy inspections such as `"Spelling"`, `"Grammar"`, or `"Duplicated code fragment"`, add their names to the `ignore` list under `[tool.pch]`.

**A `protected-access` finding on code that is right.** The plugin reports any `_member` access from outside the declaring class hierarchy, so the fix is normally to go through the class's public API. When the access is genuinely correct, add a `# waiver: <reason>` comment on the line above, like any other suppression, rather than restructuring working code. Test code under a `tests/` directory is already exempt.

**The protected-access plugin or its shim is missing or stale.** The shim at `cli/mypy/protected_access.py` is an install-managed mirror: do not edit it. Re-run `/lazy-python.install` to redeploy it and restore the `plugins` entry in `[tool.mypy]`; `/lazy-python.audit` reports a missing entry, a missing shim, or a shim out of date with the shipped template. If install prints a `manual-edit:` line for `pyproject.toml` (for example when `plugins` is not a list), apply the change it names yourself.

**Pointing to a specific venv.** Set `[tool.lazy-python] venv = "<path>"` in `pyproject.toml` to use a venv that is not at `.venv/` and not activated in the shell. Tilde expansion and relative paths (resolved against the project root) are both supported. That venv is the one `cfg-py` configures and the one `chk-py` / `tst-py` / `prf-py` verify.

**`chk-py` / `tst-py` break inside an isolated job worktree (venv missing).** Re-run `/lazy-python.install`: its worktree step lists a project venv that lies inside the checkout in the daemon's worktree links, so job worktrees carry it. `/lazy-python.audit` Check 14 reports the gap as a warning when a `workspace: branch` expert exists. If the warning says the venv is a relative path outside the repository, set `[tool.lazy-python] venv` to an absolute path and re-run the install; no link can carry a path that climbs out of the checkout.

**Building or refreshing the project venv on demand.** Run `cfg-py`. It creates the venv, or updates it in place, from `requires-python`, the project's dependencies, extras and dependency groups, plus the checker tools. Run it after changing any of those inputs if you would rather rebuild now than at the next `chk-py` / `tst-py` / `prf-py`, which do the same automatically when they find the venv unable to meet the project's requirements. `cfg-py --if-stale` leaves a venv alone when its setup stamp still matches.

**Disabling the automatic configure.** Set `[tool.lazy-python] bootstrap-fallback = false` in `pyproject.toml` when you want `chk-py`, `tst-py` and `prf-py` to fail loudly rather than create or update the venv themselves; they then point you at `cfg-py`. Useful in CI where the project venv is always pre-activated.

**Running in protected mode.** With `LAZYCORTEX_PROTECTED` set (anything but empty or `0`), nothing installs: `cfg-py` refuses, and `chk-py` / `tst-py` / `prf-py` run only against an activated venv with the tools or a project venv that meets the project's requirements. If the venv is missing or does not meet them they stop and ask you to run `cfg-py` from an interactive session or console outside protected mode.

**Bootstrapping a repo-specific environment for checks and tests.** If your repo has its own environment script (`cli/env`, `.env.sh`, or `scripts/env.sh`) that exports secret paths or provider credentials, re-run `/lazy-python.install` — it detects the script and records it as `python.env_source`, so `chk-py`, `tst-py` and `prf-py` source it automatically on every run. If more than one candidate script is present, the install skill asks you which one to use.

**Closing a pending guideline review.** `chk-py review` exits `2` and prints a manifest path plus a dispatch directive whenever a scope has changed since its last review — this is a standalone command, not a step inside `chk-py all`, so it fails on its own cadence (typically its own CI job) rather than blocking every `all` run. Dispatch the named `lazy-python.code-reviewer` agent against that manifest, then run `chk-py review --render <findings.json>` to print its findings and get the real pass/fail exit code — that render is what clears the gate. For CI or scripted runs that have the `claude` CLI available, set `CHK_REVIEW=headless` to have `review.py` dispatch the reviewer agent itself and render its findings in the same run. For a context with no way to dispatch at all, ask the operator what to do with the pending scope — there is no flag that exits 0 without a decision.

**Reviewing a whole unit of work, not just the last commit.** The default `chk-py review` scope is the working-tree diff against `HEAD` plus untracked files, so a unit of work that landed intermediate commits only gets its tail reviewed. Pass `chk-py review --base <ref>` naming the commit (or merge-base) the work started from to review the whole thing at once.

**Naming an `opt:`, `limit:`, or `Decision:` marker.** `pcf.py` only requires the colon to be followed by something — `# opt: assumes the project tree does not change during one run`, `# limit: global lock, per-account locks if throughput matters`, or `# Decision: dict over dataclass — the schema drifts with the config` all pass. A bare `# opt:`, `# limit:`, or `# Decision:` with nothing after the colon fails; the marker exists precisely to record the assumption, the ceiling, or the fork's thesis, and an empty one records none of them.

**Marking a `functools` cache with `opt:`.** Any definition wearing `@cache`, `@lru_cache`, or `@cached_property` needs a `# opt: <assumption>` comment block directly above the decorator stack, or `pcf.py` flags it. Cover the decorator line with a `# waiver: <reason>` instead on the rare definition that genuinely needs no such note. A hand-rolled memo dict or precomputed table isn't decorator-based, so this particular check never reaches it — the review phase still expects the same discipline there.

**Silencing a flagged error-suppression comment.** Add a `# waiver: <reason>` comment on or above the line carrying `# type: ignore`, `# noqa`, or `# pylint: disable[-next]` when the suppression is genuinely needed — `pcf.py` otherwise flags it and asks you to fix the root cause instead. The check reads only real comment tokens via `tokenize`, so the same text sitting inside a string literal (test fixture data, a docstring example) is never flagged.

**Recording a `Contract:` guarantee.** Open the block with a bare `# Contract:` line (nothing after the colon), then state the guarantee on the `#` lines that follow it. `pcf.py` fails a `# Contract:` with no comment line after it, or with an empty one — the guarantee text is what a docstring's `Guarantees` section is allowed to trace back to.

**Separating a `Domain(…):`, `Contract:`, or `Decision:` block from surrounding code.** These Capitalized markers open a standalone comment block, not a comment to a code line: put a blank line above the marker and a blank line after the block's last `#` line, every time — including a one-line `Decision:`. `pcf.py` flags a marker glued to the code or a foreign comment above it, and a block whose body runs straight into the code below it.

**A stdlib import getting misclassified in the ordering check.** `pcf.py` recognises stdlib modules from a fixed built-in name set, not from your environment's actual `sys.stdlib_module_names` — if a module you import is missing from that set, `pcf.py` reports the whole stdlib block as misordered even though it isn't. This is a bug in the checker's list, not something you configure around; report it (or check `CHANGELOG.public.md` — `fcntl` was one such gap, fixed in a later patch) rather than reordering your imports to work around it.

**`cfg-py` / `chk-py` / `tst-py` / `prf-py` not found on `$PATH`.** Re-run `/lazy-python.install` — Step 2b deploys `~/.local/bin/cfg-py`, `~/.local/bin/chk-py`, `~/.local/bin/tst-py` and `~/.local/bin/prf-py`, which walk up from your current directory to the nearest `cli/` copy of the same name and run it through `bash`. If `command -v chk-py` still fails afterward, `~/.local/bin` is not on your `$PATH` — add it yourself in your shell's rc file; the install skill reports this as `path-warning` but never edits shell rc files for you. Until then, call the repo-root copies directly with `bash ./cli/cfg-py` / `bash ./cli/chk-py` / `bash ./cli/tst-py` / `bash ./cli/prf-py` — none carries the executable bit, so a bare `./cli/chk-py` fails.

**`uv` is missing when the venv needs configuring.** Creating or updating the venv always goes through `uv`; without it `cfg-py` (and the automatic configure in `chk-py` / `tst-py` / `prf-py`) stops with a message naming the problem. Install `uv`, or activate a venv that already carries mypy, pylint, pytest, ruff, pytest-clarity, pytest-sugar, and pytest-xdist. An activated venv that predates pytest-xdist no longer counts as carrying the tools, so the resolver falls through to the project venv and brings it up to date.

**`cfg-py` stops with a message from `uv` and leaves the venv alone.** `uv` could not say whether the venv's interpreter satisfies the project's Python requirement, so nothing was recreated or changed; the lines above the `cfg-py` message are `uv`'s own explanation. Fix what `uv` reports (a missing or unreadable interpreter, a bad `requires-python`) and run `cfg-py` again.

## How the pieces connect

The checkers fit together in a few parts: what `chk-py` runs, what `tst-py` and the edit hook run, where every tool takes its settings from, how a guideline review moves from pending to rendered, how the venv is picked or built, and the setup every wrapper goes through before it runs anything.

### The chk-py gate

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  chkPy["chk-py"]
  pickSubcommand{"Which subcommand?"}
  pcf["pcf"]
  toi["toi"]
  cmp["cmp"]
  mypy["mypy"]
  ruff["ruff"]
  pylint["pylint"]
  pyc["pyc (stray-bytecode check)"]
  gateDone["Gate complete"]
  pch["pch (PyCharm inspection)"]
  review["review (guideline review)"]

  chkPy -->|run| pickSubcommand
  pickSubcommand -->|all| pcf
  pcf -->|next| toi
  toi -->|next| cmp
  cmp -->|next| mypy
  mypy -->|next| ruff
  ruff -->|next| pylint
  pylint -->|next| pyc
  pyc -->|finish| gateDone
  pickSubcommand -->|pch, on request| pch
  pickSubcommand -->|review, on request| review

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class chkPy entry
  class pickSubcommand guard
  class pcf action
  class toi action
  class cmp action
  class mypy action
  class ruff action
  class pylint action
  class pyc action
  class pch sub
  class review sub
  class gateDone success
```

`chk-py all` runs seven checks in a fixed order — pcf, toi, cmp, mypy, ruff, pylint, pyc — and stops at the first one that fails. Two more subcommands sit outside that gate and run only when you call them: `pch` (PyCharm inspection) and `review` (the guideline review, on its own cadence).

### Tests and the edit hook

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  tstPy["tst-py"]
  pytestRun["pytest"]
  pytestDedupPlugin["_pytest_dedup plugin"]
  editTouchesPyFiles["Edit touches .py files"]
  postToolUseHook["PostToolUse hook"]
  pcfRun["pcf on every touched .py file"]

  tstPy -->|runs| pytestRun
  pytestDedupPlugin -->|loaded via -p into| pytestRun
  editTouchesPyFiles -->|triggers| postToolUseHook
  postToolUseHook -->|runs| pcfRun

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef service fill:#1e4a5f,stroke:#4abce2,color:#fff
  class tstPy entry
  class editTouchesPyFiles entry
  class pytestRun action
  class pcfRun action
  class pytestDedupPlugin service
  class postToolUseHook service
```

`tst-py` runs pytest with the `_pytest_dedup` plugin loaded, scoped to the module you name. Separately from both commands, the PostToolUse hook calls pcf on every `.py` file an edit touches, so format findings show up as you work.

### Configuration from pyproject.toml

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  pyprojectToml["pyproject.toml"]
  pcfTool["pcf"]
  toiTool["toi"]
  cmpTool["cmp"]
  mypyTool["mypy"]
  ruffTool["ruff"]
  pylintTool["pylint"]
  pytestTool["pytest"]
  allowedLanguages["allowed_languages list"]
  projectPackage["[tool.pcf] project_package"]
  languageCheck["Comment and docstring language check"]
  autodetectPackage["pcf autodetects the first-party package"]

  pyprojectToml -->|configures| pcfTool
  pyprojectToml -->|configures| toiTool
  pyprojectToml -->|configures| cmpTool
  pyprojectToml -->|configures| mypyTool
  pyprojectToml -->|configures| ruffTool
  pyprojectToml -->|configures| pylintTool
  pyprojectToml -->|configures| pytestTool
  pyprojectToml -->|supplies for pcf| allowedLanguages
  pyprojectToml -->|supplies for pcf| projectPackage
  allowedLanguages -->|feeds| languageCheck
  projectPackage -->|names first-party package| pcfTool
  projectPackage -->|key absent| autodetectPackage
  autodetectPackage -->|resolves package for| pcfTool

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef service fill:#1e4a5f,stroke:#4abce2,color:#fff
  class pyprojectToml entry
  class pcfTool action
  class toiTool action
  class cmpTool action
  class mypyTool action
  class ruffTool action
  class pylintTool action
  class pytestTool action
  class allowedLanguages sub
  class projectPackage sub
  class languageCheck service
  class autodetectPackage service
```

Every tool reads its settings from `pyproject.toml`. That includes pcf, which checks the language of comments and docstrings against `allowed_languages` and finds your first-party package from `[tool.pcf] project_package`, or by autodetection when the key is absent.

### Review lifecycle

```mermaid
%%{init: {'themeVariables':{'background':'transparent','transitionColor':'#000','transitionLabelColor':'#000','labelBackgroundColor':'#fff','edgeLabelBackground':'#fff','stateLabelColor':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','state':{'diagramPadding':5,'useMaxWidth':true}}}%%
stateDiagram-v2
  [*] --> pending : chk-py review --base ref builds manifest naming lazy-python.code-reviewer, exit 2
  pending --> dispatched : dispatched by the user, or by review.py through the claude CLI with CHK_REVIEW=headless
  pending --> pending : never dispatched, chk-py review keeps failing
  dispatched --> findingsWritten : agent writes findings
  findingsWritten --> passed : chk-py review --render, no FAIL finding, exit 0
  findingsWritten --> failed : chk-py review --render, any FAIL finding, non-zero
  passed --> [*]
  failed --> [*]

  style pending fill:#5f4a1e,stroke:#e2a14a,color:#fff
  style dispatched fill:#1e5f3a,stroke:#4ae290,color:#fff
  style findingsWritten fill:#1e5f3a,stroke:#4ae290,color:#fff
  style passed fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  style failed fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
```

`chk-py review --base <ref>` does not judge the code itself: it builds a manifest of the change and names the `lazy-python.code-reviewer` agent to read it, then exits `2` (pending) until that review has run and its findings are rendered — so a CI step built around it fails instead of passing silently. With `CHK_REVIEW=headless`, `review.py` dispatches the reviewer through the claude CLI in the same run. `chk-py review --render` reads the agent's findings and exits non-zero when any of them is a FAIL.

### How the venv is chosen

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  ensureVenvStarts["_ensure_venv.sh starts"]
  activatedHasTools{"Activated VIRTUAL_ENV carries the checker tools?"}
  useActivatedVenv["Use the activated VIRTUAL_ENV as is"]
  pickTargetVenv["Target venv is [tool.lazy-python].venv, else project .venv"]
  venvUsable{"Target venv usable? Own check finds the checker tools and every pyproject.toml requirement is met, a venv that cannot check itself is judged by its setup stamp"}
  useTargetVenv["Use the target venv"]
  protectedOrNoFallback{"Protected mode (LAZYCORTEX_PROTECTED) on or bootstrap-fallback = false?"}
  failPointCfgPy["Fail and point at cfg-py"]
  configureVenv["Configure the venv the way cfg-py does (bin/cfg, bin/_cfg_venv.sh, bin/venv_spec.py), uv creates or updates it"]
  useConfiguredVenv["Use the configured venv"]

  ensureVenvStarts -->|check VIRTUAL_ENV| activatedHasTools
  activatedHasTools -->|yes| useActivatedVenv
  activatedHasTools -->|no| pickTargetVenv
  pickTargetVenv -->|inspect venv| venvUsable
  venvUsable -->|yes| useTargetVenv
  venvUsable -->|no, missing or unusable| protectedOrNoFallback
  protectedOrNoFallback -->|yes| failPointCfgPy
  protectedOrNoFallback -->|no| configureVenv
  configureVenv -->|venv ready| useConfiguredVenv

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class ensureVenvStarts entry
  class activatedHasTools guard
  class venvUsable guard
  class protectedOrNoFallback guard
  class pickTargetVenv action
  class configureVenv action
  class useActivatedVenv success
  class useTargetVenv success
  class useConfiguredVenv success
  class failPointCfgPy error
```

An activated `$VIRTUAL_ENV` that already carries the checker tools is used as is. Otherwise `_ensure_venv.sh` checks the target venv — `[tool.lazy-python].venv`, else `.venv/` — by asking the venv whether it carries the checker tools and meets every requirement `pyproject.toml` declares (a venv that cannot check itself is judged by its setup stamp instead). A usable venv is used as it stands; a missing or unusable one is built or updated the same way `cfg-py` does it, through `uv`, unless protected mode (`LAZYCORTEX_PROTECTED`) or `bootstrap-fallback = false` forbids that, in which case the run stops and points you at `cfg-py`.

### Wrapper setup chain

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant wrapper as Wrapper (chk-py, tst-py, prf-py)
  participant ensureVenv as _ensure_venv.sh
  participant ensureEnv as _ensure_env.sh
  participant envBootstrap as Env-bootstrap script
  participant runTarget as Checks, pytest or profiled program

  user->>wrapper: run chk-py, tst-py or prf-py
  wrapper->>ensureVenv: source _ensure_venv.sh
  ensureVenv-->>wrapper: ready venv
  wrapper->>ensureEnv: source _ensure_env.sh
  alt python.env_source names an env-bootstrap script
    ensureEnv->>envBootstrap: source the repo's env-bootstrap script
    envBootstrap-->>ensureEnv: return from env-bootstrap script
  else python.env_source names no script
    Note over ensureEnv: does nothing
  end
  ensureEnv-->>wrapper: return from _ensure_env.sh
  wrapper->>runTarget: run checks (chk-py), pytest (tst-py) or profiled program (prf-py)
  runTarget-->>wrapper: exit code
  wrapper-->>user: return the exit code
```

Every wrapper runs the same setup before its real work: it sources `_ensure_venv.sh` to get a ready venv, then `_ensure_env.sh`, which sources your project's own bootstrap script when `python.env_source` names one, and only then runs `chk-py`'s checks, `tst-py`'s pytest or the program `prf-py` profiles.
