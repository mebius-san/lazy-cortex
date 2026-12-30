---
chapter_type: walkthrough
summary: "Adopt lazycortex-python in a repo with existing Python: inventory violations, fix them in chunks, then backfill knowledge markers."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Migration flow"
  request: "Sequence diagram: user invokes /lazy-python.install in a repo with pre-existing Python → install runs its ordered steps fully automatically (mirror rules, deploy cfg-py/chk-py/tst-py wrappers, detect PyCharm, bootstrap pyproject.toml, scaffold overlay, sync scaffold template, record python.env_source with a one-time disambiguation prompt only when multiple bootstrap-script candidates exist, seed agent-model tiers, register the code-reviewer expert, log) → user runs chk-py all -q → the seven-step gate (pcf, toi, cmp, mypy, ruff, pylint, pyc) stops at the first phase that exits non-zero (pcf never does, its findings show only in its summary line), so the user also runs each phase on its own to inventory the existing violations, including pcf's language and project-package findings and any stray __pycache__ directories → user fixes violations in chunks and commits iteratively until chk-py all exits clean → user runs /lazy-wiki.knowledge-sweep (owned by the wiki plugin; the Python plugin supplies the language provider and its writer agents) to grow the domain-groups dictionary from any parked Domain(unfiled) blocks the fixes surfaced and file them under real groups"
  kind_hint: sequence
source_skills:
  - lazy-python.install
  - chk
  - pcf.py
  - lazy-python.contract-writer
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 4f0a9f40aca2f425cd0a5c85aad8182a359427acf2114766e03e663988cdd640
code_sha: 9eec0fd5a475f596813df25839d3e0ba5f0ca8de23e0775645d957ea9e65353a
---
# Adopt the plugin in a repo with pre-existing Python that drifted from the canon

This walkthrough is for anyone bringing `lazycortex-python` into a repo that already has Python files — code written before the plugin existed, imported from another project, or accumulated without a consistent discipline layer. The install wires up the checker stack without touching your existing source; `chk-py` then inventories the violations the canon sees against your tree — style, type-only imports, syntax, types, and lint — so you can work through them in small, committed chunks rather than one enormous diff. Because `chk-py all` stops at the first phase that fails, the inventory runs each phase on its own. A drifted repo commonly surfaces two findings that a green-field repo never does: `pcf`'s language check (comments and docstrings not written in a configured language) and its project-package resolution (import-boundary checks aimed at the wrong first-party package). Once the checker gate is clean (every phase exits 0 and `pcf` ends with a `Success` summary line), `/lazy-wiki.knowledge-sweep` — a skill of the wiki plugin, with `lazycortex-python` acting as the Python language provider — catches up the repo's `Domain(...):` / `Contract:` knowledge markers, building the domain-groups dictionary from whatever the remediation pass parked along the way. By the end, every checker passes, the domain-groups dictionary reflects the repo's actual subject areas, and the PostToolUse hook prevents new drift from silently accumulating.

## Outcome

After this walkthrough you have:

- The full plugin wired: the four rule mirrors in `.claude/rules/` (style, docstrings, tests, and the failing-tests rule that governs how a failing test is judged before anything is changed), `cli/cfg-py` / `cli/chk-py` / `cli/tst-py` / `cli/prf-py` wrappers (`prf-py` runs one of your programs under the profiler at low priority; this walkthrough does not need it) plus the plugin locator they run (`cli/cortex/lazy_python_locator.py`) and the mypy plugin shim `cli/mypy/protected_access.py` (no exec bit needed — the wrappers launch through `bash`), matching human-facing `~/.local/bin/cfg-py` / `chk-py` / `tst-py` / `prf-py` copies, `pyproject.toml` checker sections, overlay stubs under `docs/guidelines/python/`, scaffold template, an up-to-date project venv whose bytecode is sent to a cache directory instead of the tree, and PostToolUse hook live.
- A baseline inventory — one run per checker phase, every pre-existing violation captured in its output — with nothing auto-fixed. Paths on a checker's exclude list, test directories among them for `pcf` and `toi`, are not part of it.
- A `[tool.pcf]` section in `pyproject.toml` that actually matches this repo — `allowed_languages` declared if the existing comments/docstrings aren't English, `project_package` pinned if autodetection picked the wrong first-party package.
- Each violation batch committed as a separate, passing checkpoint so `git log` reflects coherent units of remediation work.
- A domain-groups dictionary built (or grown) from the `Domain(unfiled):` blocks the remediation pass parked, with every block filed under a real group via `/lazy-wiki.knowledge-sweep`.
- A clean `chk-py all -q` run on the final tree — every phase exits 0 and the `pcf` summary line reads `Success` — the repo is now on the same footing as a green-field install.

## What you need

- `lazycortex-core` installed and enabled in Claude Code.
- `lazycortex-python@lazycortex` installed and enabled — `enabledPlugins` in your `~/.claude/settings.json`.
- Python 3.12 or newer reachable on `$PATH` — the version floor is checked by `/lazy-core.install`, so this install does not ask about it again.
- For Step 4: `lazycortex-wiki` installed and enabled, and domain tooling configured with `/lazy-wiki.configure domains` (the sweep refuses to start without a `wiki.domains` section that lists code globs). Steps 1–3, 5 and 6 need nothing from the wiki plugin.
- Write access to the repo root (`pyproject.toml`, `.gitignore`, `cli/`, `docs/guidelines/python/`, `.claude/`).
- No `pyproject.toml` is needed beforehand. If the repo predates it, the install creates the file with a minimal `[project]` section named after the repo directory, then adds the checker sections.
- A sense of what language the existing comments and docstrings are written in — `pcf` checks this by default (see Step 2) and a repo that isn't purely English needs a decision before remediation starts.

## The journey

### Step 1 — Run the install

In your Claude Code session, with the repo open, invoke:

```
/lazy-python.install
```

The install runs its ordered steps automatically and asks you almost nothing. Install scope doesn't need resolving — lazycortex-python always targets your project's `${CLAUDE_PROJECT_DIR}`, regardless of where the plugin is enabled. PyCharm support (`pch`) is derived from whether `inspect.sh` is present on the machine — the install probes for it and deploys `[tool.pch]` in `pyproject.toml` only when PyCharm is actually available. It records `python.env_source` in `.claude/lazy.settings.json` when your repo ships a recognised bootstrap script (`cli/env`, `.env.sh`, `scripts/env.sh`) — zero or one candidate is handled silently, and more than one triggers a one-time disambiguation prompt naming each candidate. That prompt is the only question this install ever raises, and it opens with a short context block (which step raised it, what the install found, why it can't decide alone) printed before the question itself, so you see the reasoning before picking an answer. Answering `skip` writes nothing and the question returns on the next run while several candidates remain.

The install treats two classes of file differently. Files copied verbatim from the plugin (the rule mirrors, the `cfg-py` / `chk-py` / `tst-py` / `prf-py` wrappers, the plugin locator, the mypy shim, the scaffold template) are refreshed from the shipped source without asking — a copy that differs from the shipped one counts as stale, and a rule the plugin no longer ships is left in place rather than deleted. Files you own and routinely edit (`pyproject.toml`, the `docs/guidelines/python/` overlays, `.gitignore`, `lazy.settings.json`) only gain what they lack; existing content stays, apart from two small extensions: the protected-access plugin joins the end of an existing `[tool.mypy]` `plugins` list, and a directory-only `.venv/` line in `.gitignore` loses its trailing slash. A value you set always stands, also where it differs from the shipped one — a checker key you set to another value is left as you wrote it, and nothing is asked. An existing overlay file is never compared and never written, whatever it holds. When the install cannot make an edit to `pyproject.toml` safely, it prints a `manual-edit:` line describing the change instead of applying it — carry those out by hand before moving on. The install never touches `CLAUDE.md` (the plugin rules load from `.claude/rules/` automatically once the plugin is enabled).

The `cli/cfg-py`, `cli/chk-py`, `cli/tst-py` and `cli/prf-py` wrappers need no execute bit. `cfg-py` configures the project venv from `pyproject.toml` (interpreter from `requires-python`, every dependency, extra and dependency group, plus the checker tools); `chk-py` / `tst-py` do the same automatically when the venv is missing or stale, except inside a background expert job, which never sets up or repairs its environment — so the install itself brings the project venv up to date as its last step (see below). Right after deploying the wrappers, the install also drops matching human-facing copies at `~/.local/bin/cfg-py`, `~/.local/bin/chk-py`, `~/.local/bin/tst-py` and `~/.local/bin/prf-py`, so once that directory is on your `$PATH` a bare `cfg-py` / `chk-py` / `tst-py` / `prf-py` works from anywhere under the repo. Both forms launch their target through the interpreter named on its own shebang line rather than by direct execution — so a mode-blind git client (a mobile sync app is the common case) stripping the exec bit from the tracked `cli/` copies no longer breaks the checker stack.

If your repo also runs background expert jobs that work in an isolated git worktree, the install makes the project venv reach them. Such a worktree holds only tracked files, so a gitignored venv kept inside the checkout (the default `.venv/`, or whatever `[tool.lazy-python].venv` names) would be missing there and `chk-py` / `tst-py` would break inside the job. The install reads the venv location by the same rule the runners use and, when it lies inside the checkout, lists it as a link every job worktree carries — through the core plugin's worktree-links mechanism, so you never edit that setting yourself. A venv at an absolute path outside the checkout needs nothing, because each worktree's own `pyproject.toml` already points at it. A relative `venv` path that climbs out of the checkout cannot be linked; the install reports a warning, and the fix is to make `[tool.lazy-python].venv` an absolute path in `pyproject.toml`. If `pyproject.toml` does not parse, this step reports a failure and writes nothing — fix the file and re-run the install.

The install then brings the project venv up to date: a fresh venv is left untouched, a missing or stale one is created or updated from `pyproject.toml` and stamped. When your repo runs a daemon from a different checkout on this host, that checkout's venv is refreshed the same way. A refresh that fails (no `uv` on `PATH`, a package that does not install, protected mode) is reported with its output; fix what it names and re-run the install.

Its last step points the venv's bytecode at a cache. Python otherwise writes `__pycache__/` directories next to your code, and a synced working copy carries them to every machine. The install drops a small `.pth` file into the venv's `site-packages` that sets the bytecode prefix to `${XDG_CACHE_HOME:-$HOME/.cache}/python-bytecode` whenever the venv's interpreter starts, unless you already set a prefix of your own. This matters for a migration because the checker stack's last phase, `pyc`, fails on every stray `__pycache__` directory in the project tree.

One step matters specifically for a migration: the install scaffolds the four overlay stubs (`coding`, `documenting`, `testing`, `checking` guidelines) under `docs/guidelines/python/` but deliberately does **not** seed `docs/guidelines/domain-groups.md` — that dictionary is a language-neutral project registry, and the wiki plugin owns it, and Step 4 of this walkthrough builds it from what your repo actually contains rather than guessing at empty groups up front.

Every step is idempotent — safe to re-run if interrupted.

If you run a wrapper by absolute path and the repo root contains a space (a synced-folder path such as `Acme Dropbox/...` is a common case), quote the path — `bash "<repo root>/cli/chk-py" all -q`. The relative `bash ./cli/chk-py` form used below needs no quoting.

**Migrating overlays from the old folder.** Earlier versions kept the overlays directly in `docs/guidelines/` (for example `docs/guidelines/coding_guidelines.md`). The writer agents, rules, audit and `chk-py review` now read only `docs/guidelines/python/`, so an overlay left at the old path is silently ignored and the install would scaffold an empty stub beside it. The plugin ships a migration step for this: after the install, `/lazy-core.setup` runs it and settles each of the four overlay topics (`coding`, `documenting`, `testing`, `checking`) by what the two files hold. Because the install has already scaffolded an empty stub at every new path, the step does not stop at "both exist": an old overlay with real content replaces a new path that holds only the stub (`replaced-stub`); an old overlay that is itself only the stub is removed (`removed-stub`); an old overlay with no file at the new path simply moves (`moved`); a topic with no old overlay reports `absent`. Only when both files carry real content does nothing change — the step reports `kept-both` with the pair, `/lazy-python.audit` keeps flagging it, and you merge them by hand and delete the one you don't want. A file with real content is never overwritten. `docs/guidelines/domain-groups.md` and other language-neutral guides stay where they are.

**Migrating the plugin locator.** Earlier versions deployed the locator to `cli/lazy_python_locator.py`; it now lives at `cli/cortex/lazy_python_locator.py`, and the wrappers and the mypy shim run it from there. The install never deletes a file, so the old copy stays beside the wrappers until `/lazy-core.setup` runs the plugin's migration step, which removes it once the new copy is in place. Nothing runs the old copy, so leaving it does no harm in the meantime.

**Migrating the checker exclude lists.** The checker sections the plugin ships now leave two directories out of the Python checks: the tester's `trials/` directory, and your spec catalog in the project root. The spec catalog holds documents and their attachments, such as mockups and data samples, rather than the project's code. It is the directory your `spec.vault_root` setting names, or `specs` when the setting names none. Only the catalog in the root is left out, so a `specs` directory deeper in the tree is still checked. The `cmp` phase keeps no exclude list and still compiles any Python file the catalog holds.

The install adds only what is absent, so a repo installed earlier keeps exclude lists without these entries. `/lazy-core.setup` runs the plugin's migration steps, which append each entry to the lists that lack it and leave every other byte of `pyproject.toml` as it was. A list they cannot extend safely is named in the step's report for you to extend by hand. Do this before Step 2, so the inventory does not count findings from the catalog.

**Migrating stray bytecode.** If this repo ran Python before the install, it may already hold `__pycache__/` directories beside its code. The plugin ships a migration step for them: `/lazy-core.setup` runs it after the install chain and removes exactly the directories the `pyc` phase would report (never anything under the venv, `.git`, `node_modules`, an ignored directory or an excluded path). Bytecode is rebuilt on demand, so nothing of yours is lost. Without it, your first `chk-py all` would end at `pyc` on bytecode nobody can trace to a call any more.

**Migrating from a pre-2.0 install.** If this repo adopted `lazycortex-python` before the 2.0.0 release, its docstrings may depend on things `pcf` used to ship built-in: `Generation Rules` / `Value Ranges` docstring sections and a hardcoded `_field_filters` private-name escape hatch. As of 2.0, none of that is baked in, and every project declares its own under `[tool.pcf]` in `pyproject.toml`. Re-running `/lazy-python.install` is safe for an existing `[tool.pcf]` block: it adds only the keys the block lacks and keeps every value you set. It cannot know your section or field names, so declare them yourself with `extra_docstring_sections`, `d2_exempt_marker_attrs` and `private_name_allowlist` before Step 2's inventory run. A `[tool.pcf]` section the install appends whole carries commented-out examples of these keys. `pcf` does not report a class for using a docstring section you have not declared, so the inventory will not remind you about `Generation Rules` or `Value Ranges`.

The same applies to private labels in a docstring's `Attributes` section. `pcf` no longer exempts a private label just because the class declares a matching class-level constant; a class either declares one of the configured `d2_exempt_marker_attrs`, or the label is listed by name in `[tool.pcf] d2_exempt_attr_names`. If your existing docstrings document private constants this way, expect a D2 finding on each one until you list the names there (or drop the private label from `Attributes`).

**Migrating past the 3.0 marker rename.** Release 3.0 renamed three marker comments to fit a name-register scheme (the register a marker's name uses now encodes its category): `REF:` became `ref:` (lowercase, one-line annotation), `# DOC(...):` became `# Domain(...):` (Capitalized, opens a standalone knowledge block), and `# Contract!` became `# Contract:` (also Capitalized, also standalone, with no text after the colon on the marker line itself). `pcf` raises no finding for a leftover old marker, so the inventory will not surface them. If this repo's Python predates 3.0, search for them yourself and rename them as part of remediation:

```bash
git grep -nE '#[[:space:]]*(REF:|DOC\(|Contract!)' -- '*.py'
```

What `pcf` does check is the blank-line boundary around the current block markers (`Domain(...):`, `Contract:`, `Decision:`). A marker glued to the line above, or a block whose last line touches the code below it, is a finding.

**Verification gate**: the install ends with a one-line-per-step report. Confirm each step shows an outcome word: the rule-mirror outcome covering all four shipped rules (style, docstrings, tests, and failing-tests), the wrapper outcome `wrappers: <N> installed, <M> refreshed, <K> unchanged + gitignore-ensured` (or `gitignore-already-present`), the human-facing wrapper install's per-copy state (`installed` / `unchanged` / `refreshed`) for `~/.local/bin/cfg-py`, `chk-py`, `tst-py` and `prf-py` — plus a `path-warning` note if `~/.local/bin` isn't on your `$PATH` — `pch-ready` or `pch-missing-inspect-sh`, `pyproject-bootstrapped`, `pyproject-already-complete` or `pyproject-manual-edit` (suffixed `+pch-enabled` or `+pch-skipped-no-pycharm`, and `+manual-edit` when the install printed a `manual-edit:` line), an `overlay-created-N` or `overlay-already-present` outcome for the overlay stubs, the scaffold-template sync (one copy state per template — `installed` / `unchanged` / `refreshed` / `protected` / `failed` — followed by the registry outcome), an `env-source-*` outcome, a `seeded` or `unchanged` tier-seed outcome, an `expert-registered`, `expert-refreshed`, or `expert-already-registered` outcome, a worktree-link outcome (`worktree-link-added`, `worktree-link-already-present`, or `worktree-link-not-needed`; `worktree-link-unreachable` is a warning with its own fix, `worktree-link-failed` means `pyproject.toml` did not parse), a project venv outcome (`venv-fresh`, `venv-configured`, or `venv-refresh-failed`) followed by a `daemon-venv-<state>` outcome for the daemon's checkout (`daemon-venv-missing` and `daemon-venv-failed` are warnings), a bytecode outcome (`pth-installed`, `pth-unchanged`, `pth-refreshed` or `pth-no-venv`; `pth-failed` is a warning), and so on. The rule-mirror step also prints a per-rule receipt (`installed` / `unchanged` / `refreshed` / `failed`) — a `failed` entry means a write did not verify, so fix that before proceeding. If any line shows `ERROR` or is missing, see the troubleshooting doc before proceeding.

### Step 2 — Take a full violation inventory

Run the checker stack against the entire tree. Start with the combined gate:

```bash
bash ./cli/chk-py all -q
```

The wrapper launches through `bash` rather than relying on an execute bit; once `~/.local/bin` is on your `$PATH` (Step 1 put it there), the same run is just `chk-py all -q` typed from anywhere under the repo. The install already configured the project venv (`.venv/` at the repo root by default) with the checker tools and the repo's own `pyproject.toml` requirements; if it is ever missing or stale (for instance after you change dependencies), the runner re-creates it before checking, which takes a while the first time. To refresh it up front from an interactive session, run `bash ./cli/cfg-py` (it needs `uv`, and refuses in protected mode).

`chk-py all` runs the seven-step gate in order: `pcf` (style critical-fail) → `toi` (type-only imports) → `cmp` (py_compile syntax check) → `mypy` → `rf` (ruff) → `pylint` → `pyc` (stray bytecode). It **stops at the first phase that exits non-zero**: it prints which phase failed and which phases did not run after it, then exits with that phase's own exit code. `pcf` is the exception to read carefully: it exits 0 whatever it finds, so its findings never stop `all` and never turn `chk-py` red. `pcf` is clean only when its closing summary line reads `Success: no issues found in <N> source files`; a `Found <M> issues in <K> of <N> source files` line means open work even though the exit status is 0. On a drifted repo the first run therefore scrolls `pcf`'s findings past and then usually stops at `toi`, `mypy` or another later phase, telling you nothing about the phases after it. To see the whole scope before touching a file, run each phase on its own — each one reports every violation of its kind regardless of the others:

```bash
bash ./cli/chk-py pcf -q
bash ./cli/chk-py toi -q
bash ./cli/chk-py cmp -q
bash ./cli/chk-py mypy -q
bash ./cli/chk-py rf -q
bash ./cli/chk-py pylint -q
bash ./cli/chk-py pyc -q
```

The runner accepts `-q` and ignores it, so the output is the same with or without the flag. The checkers skip files git ignores, so generated or vendored trees listed in `.gitignore` do not add noise to the inventory.

Save the output of every phase — together they are your remediation queue. The `pyc` phase always checks the whole project, whatever paths you give it. If it lists directories, the migration step above (or deleting them after fixing the call that wrote them) clears it; it can be turned off with `stray-pycache-check = false` under `[tool.lazy-python]`, but that is a relaxation of a check, so make it only if you decide it. Do not start fixing yet; complete the inventory first so you know the scope before touching any file.

**What to expect in a drifted repo**: `pcf` and `ruff` typically surface the most findings — missing or malformed docstrings, import-block ordering, line-length overruns, and bare `except` clauses. Two `pcf` finding classes are specific to repos that predate this discipline layer, and both are configured, not hand-fixed line by line:

- **Language.** `pcf` checks that every comment and docstring is written in a configured language — by default just `english` (the shipped default no longer admits Greek letters, so a formula comment using them needs `greek` added), resolved by matching each letter's Unicode script against the language names in `[tool.pcf] allowed_languages`. A repo whose existing comments were written in another language (or several) surfaces one finding per offending line, naming the first letter that doesn't match. Add the languages this repo actually uses to `[tool.pcf] allowed_languages` in `pyproject.toml` before working through the language findings — a single wrong assumption otherwise produces a finding on every non-English comment in the tree. A finding you genuinely want to keep as-is (a proper noun, a quoted external string) is exempted with a trailing `# waiver: <reason>` rather than a config change.
- **Project package.** `pcf`'s import-boundary checks (which imports count as first-party vs. third-party) resolve the project's own package name — from `[tool.pcf] project_package` when set, otherwise autodetected from the repo layout. A repo whose layout confuses the autodetector (an unconventional `src/` shape, multiple top-level packages) surfaces import-classification findings that trace back to the wrong package being treated as first-party. Pin `project_package` explicitly in `pyproject.toml` rather than fighting individual findings.
- **Test files.** A whole-tree run of `pcf` does not read your tests at all: the shipped `[tool.pcf] exclude` list names `tests`, and `[tool.toi]` leaves them out too. The entry matches any path containing that text. If your `[tool.pcf]` block already had its own `exclude` list, the install keeps yours. To include tests in the inventory, name the directory: `bash ./cli/chk-py pcf tests`. In test files named `tests/**/test_*.py`, `pcf` then keeps the magic-literal and assert checks off through a shipped `[tool.pcf.overrides]` entry, because an `assert` and the value it checks against are the point of a test. A test tree that names its files differently adds its own entry, such as `"tests/**/*.py" = { check_assert = false, check_magic_literal = false }`.
- **Package init layout.** If the repo sets `init_export_style` under `[tool.pcf]` — a list drawn from `"wildcard"` and `"explicit"` — each package `__init__.py` must use only the layouts listed. With the key absent both layouts pass. An existing package whose init mixes the two surfaces `import-form` findings once you list one layout, so decide the list before working through them.
- **Cache markers.** `pcf` requires every definition under a `functools` cache decorator (`cache`, `lru_cache`, `cached_property` — bare or qualified, called or not) to carry an `# opt:` clause in the contiguous comment block directly above the decorator stack, naming the assumption the cache rests on — which inputs the stored value depends on, what invalidates it. Pre-existing caches almost never carry this marker, so expect one finding per undocumented cache (`cached '<name>' has no '# opt:' clause naming what the cache assumes`), anchored on the first decorator line. Fix by adding the `# opt:` clause above the decorator, not by removing the cache; a specific case can be exempted with a `# waiver: <reason>` on the decorator line instead. A hand-rolled memo dict or precomputed table has no decorator to key on and isn't caught by this check — it stays a review-phase finding.

If Step 1's pre-2.0 migration note applies to your repo, `pcf` can flag private labels and private names in docstrings that the old `_field_filters` escape hatch used to allow. Go back to Step 1 and declare them before continuing. Leftover `REF:` / `DOC(...):` / `Contract!` markers do not appear in this output, so use the search from Step 1 for them. `Domain(...):` / `Contract:` / `Decision:` blocks that are not separated by blank lines do appear. `mypy` surfaces type annotation gaps. `pylint` adds naming and complexity findings. A repo with a few dozen Python files may produce hundreds of lines of output across the phases; that is normal and expected.

Also run the existing test suite once, before any remediation, so you know its starting state:

```bash
bash ./cli/tst-py -q
```

Called without a module argument, `tst-py` runs every module's tests (or bare `tst-py -q` once `~/.local/bin` is on your `$PATH`). Note any pre-existing failures now — those are not something this walkthrough introduces, and you don't want to chase them down mid-remediation thinking you caused them.

### Step 3 — Fix violations in chunks, committing as you go

Work through the violation queue in logical batches rather than one enormous commit. Recommended grouping:

1. **Language and project-package config** — Resolve these first, in `pyproject.toml` (`allowed_languages`, `project_package`), before touching individual files. Fixing config once clears an entire finding class; fixing it file-by-file only re-derives the same config change dozens of times.
2. **Syntax and critical style (`pcf` / `cmp` findings)** — These gate the other checkers; clear them first. `pcf` findings do not stop `chk-py all`, but they are still work: the `pcf` summary line must read `Success` before a batch counts as done. If this repo predates the 3.0 marker rename, fold the mechanical rename (`REF:` → `ref:`, `# DOC(...):` → `# Domain(...):`, `# Contract!` → `# Contract:`) into this same batch, found with the Step 1 search, along with the blank-line separation those blocks need.
3. **Type annotations (`mypy` findings)** — Group by module or class; one commit per module keeps the diff readable.
4. **Import ordering and minor style (`ruff` findings)** — Usually mechanical; `ruff` can auto-fix many of these. Run `ruff check --fix <path>` for the mechanical subset, review the diff, then let `pcf` confirm the critical-fail layer still passes.
5. **Naming, complexity, and docstrings (`pylint` / `pcf` docstring findings)** — Most labour-intensive; work file by file.

After each batch:

```bash
bash ./cli/chk-py all -q
bash ./cli/tst-py -q
```

Confirm the batch clears the targeted checker without introducing new violations elsewhere, and that `tst-py` still reports the same (or better) pass/fail state as your Step 2 baseline — a batch that turns `chk-py` green while breaking a previously-passing test is not done. Then commit:

```bash
git commit -am "fix(<scope>): remediate <checker> violations"
```

Repeat until `chk-py all -q` runs through all seven phases, exits 0, and its `pcf` summary line reads `Success`. Because `all` stops at the first phase that exits non-zero, clearing a phase simply moves the stop to the next one — run that phase alone to see its full list.

**Chunk sizing guidance**: aim for commits where `chk-py all -q` passes — not just "fewer violations than before". A partial-fix commit that still fails `mypy` is harder to bisect later than a commit that leaves `mypy` files untouched until they are fully resolved.

### Step 4 — Backfill domain and contract markers with the knowledge sweep

A drifted repo's remediation pass in Step 3 routinely surfaces (or writes) `Domain(unfiled):` blocks — mechanics documented without a listed group to file them under, because the repo has no domain-groups dictionary yet. This step belongs to the wiki plugin. If you have not yet told it where your code lives, run `/lazy-wiki.configure domains` first, then dispatch the sweep:

```
/lazy-wiki.knowledge-sweep
```

The sweep works out the dictionary path and its scope — the tracked files your configured `wiki.domains` code globs match, or only the paths you name — and then grows the dictionary from every parked `Domain(unfiled):` block plus the recurring subject-area vocabulary in your sources. It is non-interactive: it settles the finest cut the clusters justify, writes the groups into the dictionary, and reports the full cut back so you can overrule a name or a boundary against a finished result. Groups that are misspelled or invented at the keyboard (named in a `Domain(<group>):` block but absent from the dictionary) are resolved the same way — added when the name is sound, renamed into the listed group they duplicate — and every add and rename is reported.

`lazycortex-python` takes part as the Python language provider: the sweep asks it which files it owns and dispatches its `lazy-python.domain-writer` and `lazy-python.contract-writer` agents over them. Blocks already parked under `unfiled` are re-picked against the grown dictionary, not just newly written ones. Contract blocks live only on the public and protected surface: the contract writer declines a private helper and a hollow contract (one that only restates the docstring, the signature or a type hint, or pins presentation details such as exact message text), and reports where the guarantee belongs instead — the public method through which callers see it, or a `Domain(...):` or `Decision:` block. A file no enabled language plugin claims, or one that does not parse, is listed in the report and left alone; fix the parse error and the next sweep picks the file up.

Two corpus-level consolidation passes follow, each settled by the sweep itself and reported for you to overrule: one over the dictionary (collapsing synonym group names, splitting an overloaded group, folding thin single-block groups into a neighbour, re-checking names against the naming law) and one over the `Contract:` blocks the writers just wrote (dropping guarantees the canon excludes, converging one guarantee stated across sibling classes onto a single phrasing, folding a redundant block only when its readers already read the one it duplicates). The sweep then re-runs the checker gate over the touched files to catch cross-file fallout and commits what it changed under an explicit pathspec. Files you already had uncommitted that the sweep also changed stay out of its commit and are listed as `held` for you to commit by hand. If the index already holds staged content, the commit step refuses — commit or unstage it and the commit step re-runs. On a checkout without a background runtime, run `/lazy-wiki.domain-sync` afterwards so the generated domain documents catch up with the changed groups.

**A repo with nothing parked and no recognisable domain vocabulary yet** is a legitimate outcome — the sweep proposes no candidates and leaves the dictionary untouched. That's not a failure; it means this repo's Python doesn't (yet) carry domain-marker discipline, and the sweep has nothing to cluster from until some markers exist.

### Step 5 — Confirm the PostToolUse hook is live

Make a one-character whitespace edit to any `.py` file in Claude Code. The PostToolUse hook fires after the edit and appends any `pcf.py` violations for that file to the next turn's context — including a language finding if you introduce a comment outside the languages declared in `[tool.pcf] allowed_languages`. An edit to a file on the `[tool.pcf] exclude` list, such as a test file, reports nothing, so pick a file outside it. On a file you have already cleaned you should see no violations appended — that is the expected result.

You do not configure the hook. It auto-registers from the plugin's `hooks/hooks.json` manifest the moment the plugin is enabled; no `settings.json` write is involved.

### Step 6 — Run a final clean check

Once all violation batches are committed and the knowledge sweep has run:

```bash
bash ./cli/chk-py all -q
bash ./cli/tst-py -q
```

Confirm all seven checker steps report clean, with the `pcf` summary line reading `Success`, and `tst-py` shows every test passing (no new failures relative to your Step 2 baseline).

`chk-py all` does not include the guideline review phase. When you want the judgement layer no script can check, run `bash ./cli/chk-py review` — it prints a manifest of the current diff and names the `lazy-python.code-reviewer` agent to dispatch; the agent reports findings only and never edits code. The command exits 2 while the review is pending, so a CI job stays red until the review is dispatched; the reviewer's findings come back through `bash ./cli/chk-py review --render <findings.json>`, which exits non-zero on a FAIL. `pch` (PyCharm inspections) is likewise a separate manual subcommand, not part of `all`.

## After you're done

The install is idempotent — re-running `/lazy-python.install` after any future plugin update overwrites only what changed (rule mirrors, wrapper scripts, any missing `pyproject.toml` sections) and leaves your consumer sections and overlay stubs untouched. Re-running is the recommended upgrade path, not a manual diff.

`/lazy-python.audit` checks that background jobs running in isolated worktrees can reach the project venv (Check 14) and warns when they cannot; the repair is a re-run of `/lazy-python.install`, or an absolute `[tool.lazy-python].venv` when the venv path climbs out of the checkout.

`bash ./cli/chk-py all` (or bare `chk-py all` once `~/.local/bin` is on your `$PATH`), paired with `bash ./cli/tst-py` (or bare `tst-py`) for the test layer, is the routine pre-commit gate going forward. The PostToolUse hook covers the inner loop — every `.py` edit surfaces `pcf.py` violations (style, imports, language, project-package boundary) inline so drift is caught at the moment it is introduced rather than at commit time.

`/lazy-wiki.knowledge-sweep` isn't a one-time migration step — run it again whenever parked `Domain(unfiled):` findings pile up, or when the dictionary needs new groups for a subject area the codebase has grown into.

## Migration flow

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant pythonInstall as /lazy-python.install
  participant chkPy as chk-py
  participant repo as Repo with pre-existing Python
  participant knowledgeSweep as /lazy-wiki.knowledge-sweep
  participant pythonProvider as Python language provider and writer agents

  user->>pythonInstall: /lazy-python.install
  Note over pythonInstall: Fully automatic ordered steps - mirror rules, deploy cfg-py/chk-py/tst-py wrappers, detect PyCharm, bootstrap pyproject.toml, scaffold overlay, sync scaffold template
  alt multiple bootstrap-script candidates exist
    pythonInstall->>user: one-time disambiguation prompt
    user-->>pythonInstall: chosen bootstrap script
  end
  Note over pythonInstall: Record python.env_source, seed agent-model tiers, register the code-reviewer expert, log
  pythonInstall-->>user: install finished

  user->>chkPy: chk-py all -q
  Note over chkPy: Seven-step gate - pcf, toi, cmp, mypy, ruff, pylint, pyc. Stops at the first phase that exits non-zero. pcf never does, its findings show only in its summary line
  chkPy-->>user: non-zero exit at the first failing phase

  loop each phase on its own
    user->>chkPy: run one phase
    chkPy-->>user: existing violations, incl. pcf language and project-package findings and stray __pycache__ directories
  end

  loop until chk-py all exits clean
    user->>repo: fix violations in a chunk and commit
    user->>chkPy: chk-py all -q
    chkPy-->>user: exit status
  end

  user->>knowledgeSweep: /lazy-wiki.knowledge-sweep
  knowledgeSweep->>pythonProvider: parked Domain(unfiled) blocks the fixes surfaced
  pythonProvider-->>knowledgeSweep: blocks filed under real groups
  knowledgeSweep-->>user: domain-groups dictionary grown
```
