---
chapter_type: troubleshooting
summary: "Symptoms, causes, and fixes for lazycortex-python install, audit, style checks, the guideline-review gate, and writer agents."
last_regen: 2026-12-30
diagram_spec:
  - anchor: "Audit check failures"
    request: "Decision-tree routing /lazy-python.audit failures: branch splits on check number, each leaf names exactly this fix: check-crash -> read stderr, confirm the check name, rerun /lazy-python.audit; check1 drift -> rerun /lazy-python.install; check2 broken-pointer -> rerun /lazy-python.install, file an issue if it persists; check3 artifact-missing -> /plugin update lazycortex-python@lazycortex; check4 placeholder -> rerun /lazy-python.install to redeploy the wrappers; check10 invalid-json -> /plugin update lazycortex-python@lazycortex; check11 venv-degraded -> run cfg-py; check24 stale overrides marker -> fix the marker in the overlay by hand; domain-groups-dictionary-missing -> /lazy-wiki.audit, then /lazy-wiki.knowledge-sweep"
    kind_hint: decision-tree
  - anchor: "Check-style and pcf failures"
    request: "Decision-tree routing check-style and pcf failures: check-style branch splits on step (step3-manual-vs-chk, step5-test-gate, step6-violations-persist); pcf branch splits on new-violations-after-upgrade: (a) D2/D5/D7/D9 firing on previously-passing docstrings because project-neutral defaults dropped a project's implicit Generation Rules / Value Ranges / _field_filters conventions, needing [tool.pcf] extra_docstring_sections / d2_exempt_marker_attrs / private_name_allowlist declared; (b) check_language flagging comments/docstrings written outside [tool.pcf] allowed_languages (default english-only), needing translation, allowed_languages, or a # waiver:; (c) project_package autodetection resolving to nothing on an ambiguous src/ + root layout, misclassifying first-party imports, needing [tool.pcf] project_package declared explicitly; each leaf names the fix action"
    kind_hint: decision-tree
  - anchor: "Review failures"
    request: "Decision-tree routing chk-py review failures: review branch splits on: chk-py-all-no-longer-runs-review (review left chk-py all as of 4.0.0 and needs its own chk-py review dispatch, mandatory at the end of a planned-work cycle) vs chk-py-review-base-ref-unresolvable (typo'd or unfetched --base ref, fetch or use git merge-base) vs chk-py-review-render-still-fails-with-FAIL-finding (fix the code, re-run — new scope key re-manifests); each leaf names the fix action"
    kind_hint: decision-tree
  - anchor: "Writer failures"
    request: "Decision-tree routing writer failures: top-level branch on writer (docstring-writer vs test-writer); docstring-writer branch (step6-chk-violations); test-writer branch (step6-mismatch-flagged, step7-left-red); both test-writer leaves name the same fix: the red test is a bug report, so fix the production code or the docstring / marker that overstates it, never weaken, skip or xfail the test; each leaf names the fix action"
    kind_hint: decision-tree
source_skills:
  - lazy-python.install
  - lazy-python.audit
  - lazy-python.check-style
  - chk
  - tst
  - review.py
  - lazy-python.docstring-writer
  - lazy-python.test-writer
  - lazy-python.code-reviewer
  - lazy-python.domain-writer
  - lazy-python.contract-writer
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: dd1d7121531d9735bddc158a2ac77b97bb817eda04ea3c42737624157140cce4
code_sha: fe1a07128c9511f281552c493b6d75db67f43d3fc95dcf521f673eec98582216
---
# Troubleshooting

## `/lazy-python.install` stops immediately: "plugin source not found"

**Symptom**: Running `/lazy-python.install` aborts at the very first phase with a message that `${CLAUDE_PLUGIN_ROOT}` is unset or contains no `rules/lazy-python.*.md` files.

**Likely cause**: The `lazycortex-python` plugin is not installed or not enabled in `~/.claude/settings.json`, so Claude Code never set `CLAUDE_PLUGIN_ROOT` for it.

**Fix**: Confirm `lazycortex-python@lazycortex` appears under `enabledPlugins` in `~/.claude/settings.json` and that the marketplace entry for `lazycortex` is present. Restart Claude Code after saving, then re-run `/lazy-python.install`.

---

## `/lazy-python.install` stops with exit code 2 naming the repository path

**Symptom**: A phase of `/lazy-python.install` exits with code 2 and a message naming the path it was given as the repository root. Nothing was written by that phase.

**Likely cause**: Every install phase takes the repository root as an absolute path and refuses anything else. Exit 2 means the path was relative, did not exist, was a subdirectory of a checkout rather than its root, or lay outside any git repository while the `--outside-git` flag was not passed. This typically happens when the install ran from a nested folder, or when a headless run was handed a stale or mistyped `repo=` path.

**Fix**: Re-run `/lazy-python.install` from the repository root, or hand it the absolute path of the checkout's root. In a git repository the install resolves the root itself with `git rev-parse --show-toplevel`. When the directory is genuinely not under git, the install falls back to the absolute working directory, warns you, and passes `--outside-git` on every phase call, so confirm you really meant to install there. Nothing was written, so the re-run starts clean.

---

## `/lazy-python.install` Step 1 fails: rule file is read-only

**Symptom**: Phase 1 of the install exits with a permission error when trying to write one of the four mirrored rule files under `.claude/rules/`.

**Likely cause**: A previous session or version-control operation left a `lazy-python.*.md` rule file with no write permission. The mirror step always overwrites, so a locked file blocks it.

**Fix**: Unlock the affected file (`chmod u+w .claude/rules/lazy-python.<name>.md`) and re-run `/lazy-python.install`. The mirror is intentionally clobbered — do not hand-edit the file after unlocking; the install will write the correct canon content.

---

## `/lazy-python.install` Step 2 fails: wrapper template missing

**Symptom**: Phase 2 cannot find `cfg-wrapper.sh`, `chk-wrapper.sh`, `tst-wrapper.sh` or `prf-wrapper.sh` under the plugin's `templates/` directory, leaving `cli/cfg-py`, `cli/chk-py`, `cli/tst-py` and `cli/prf-py` undeployed.

**Likely cause**: The local plugin cache is incomplete — the templates directory was not fully synced when the plugin was installed or last updated.

**Fix**: Run `/plugin update lazycortex-python@lazycortex` to restore the full plugin cache, then re-run `/lazy-python.install`.

---

## `chk-py`, `tst-py` or `prf-py` cannot locate the lazycortex-python plugin

**Symptom**: Running `chk-py`, `tst-py` or `prf-py` from the terminal (or via `/lazy-python.check-style`) fails immediately with a message like "cannot locate the lazycortex-python plugin" — even though the wrappers are present in `cli/`.

**Likely cause**: The wrapper scripts deployed in `cli/` are self-resolving, path-agnostic scripts — `/lazy-python.install` Phase 2 copies the template verbatim (no path substitution), and each wrapper resolves the active `lazycortex-python` install at the moment it runs, through a plugin locator that Phase 2 deploys beside the wrappers as `cli/cortex/lazy_python_locator.py`. The locator tries the exported plugin directories (for daemon-spawned processes), then the install that Claude Code's `installed_plugins.json` records for this repository or for the whole user. It never takes another project's install, and never this checkout's own `plugins/claude/` tree unless an export names it. Each wrapper then launches the found `bin/chk` (or `bin/tst`, `bin/cfg`, `bin/prf`) by reading its own shebang line; none of them check for an executable bit, since a mode-blind git client (Obsidian-git on Android, a Windows checkout) can strip it at any commit. The error fires when the locator finds nothing — most often because the plugin genuinely is not installed or not enabled for the current session, or `installed_plugins.json` is missing or unreadable — or when the located plugin tree does not carry the runner. A variant of the message says `cli/cortex/lazy_python_locator.py is missing; re-run /lazy-python.install`: the locator copy was deleted or never deployed (a repo installed before the locator existed).

**Fix**: Confirm `lazycortex-python@lazycortex` is installed and enabled (`enabledPlugins` in `~/.claude/settings.json`), then retry. If the plugin is enabled and the error persists, or the message names the missing locator, re-run `/lazy-python.install` — Phase 2 redeploys the wrappers (`cfg-py`, `chk-py`, `tst-py`, `prf-py`) and the locator unconditionally from the current plugin.

---

## `./cli/chk-py` fails with "Permission denied" when run directly

**Symptom**: Running `./cli/cfg-py`, `./cli/chk-py`, `./cli/tst-py` or `./cli/prf-py` directly from the repo root (`./cli/chk-py all -q`) fails with a shell permission error, even right after a fresh `/lazy-python.install`.

**Likely cause**: `/lazy-python.install` Step 2 deploys the wrapper without ever setting an executable bit on it — the exec bit is deliberately not part of the contract for any file tracked in the repo, because a mode-blind git client (Obsidian-git on Android is the motivating case) resets every tracked file to `100644` on commit, silently stripping any bit the install had set. The wrapper is designed to be launched through a shell rather than executed directly.

**Fix**: Run it through `bash` instead of directly: `bash ./cli/cfg-py` / `bash ./cli/chk-py` / `bash ./cli/tst-py` / `bash ./cli/prf-py`. For a bare `cfg-py` / `chk-py` / `tst-py` / `prf-py` command that works the same way from any directory, use the human-facing copies `/lazy-python.install` Step 2b deploys to `~/.local/bin/cfg-py`, `~/.local/bin/chk-py`, `~/.local/bin/tst-py` and `~/.local/bin/prf-py` — those four files are the only ones this plugin ever marks executable, since `~/.local/bin` lives outside any git-tracked vault and nothing can strip their bit. Re-run `/lazy-python.install` if they are not there yet.

---

## `cfg-py` / `chk-py` / `tst-py` / `prf-py` not found in a fresh shell

**Symptom**: Typing `cfg-py`, `chk-py`, `tst-py` or `prf-py` bare in a new terminal reports "command not found", even though `/lazy-python.install` has already run and `cli/chk-py` exists in the repo.

**Likely cause**: Step 2b deploys the human-facing wrappers to `~/.local/bin/cfg-py`, `~/.local/bin/chk-py`, `~/.local/bin/tst-py` and `~/.local/bin/prf-py`, but it never edits shell rc files — it only writes the four files. If `~/.local/bin` is not already on `$PATH`, the shell has no way to find them. The install step itself checks for this: right after Step 2b it runs `command -v chk-py`, and reports `path-warning` in its own output when that check fails, without attempting a fix.

**Fix**: Add `~/.local/bin` to `$PATH` in your shell profile (`~/.zshrc`, `~/.bashrc`, or equivalent) yourself — this is the one thing `/lazy-python.install` deliberately leaves to you. Open a new shell (or re-source the profile) and confirm with `command -v chk-py`. Until then, run `bash ./cli/chk-py` (or `cfg-py` / `tst-py` / `prf-py`) from inside the repo directly.

---

## `chk-py: no cli/chk-py found between $PWD and /`

**Symptom**: The `~/.local/bin/chk-py` command is on `$PATH` and runs, but immediately exits 1 with a message that no `cli/chk-py` was found between the current directory and `/`.

**Likely cause**: The home wrapper deployed by Step 2b walks up from the current working directory looking for the nearest `<repo>/cli/chk-py`, and gives up at the filesystem root when it never finds one. This fires whenever the current directory is outside any repo that has completed `/lazy-python.install` Step 2 (the step that plants `cli/chk-py`) — including a repo where `cli/` was later deleted, renamed, or never committed.

**Fix**: `cd` into (or below) a repo where `/lazy-python.install` has already run, or run `/lazy-python.install` in the current repo to deploy `cli/chk-py` there first. The `cfg-py`, `tst-py` and `prf-py` home commands search for their own repo copy the same way.

---

## `/lazy-python.install` Step 4 reports `pyproject-manual-edit`

**Symptom**: Install finishes, but Step 4 ends with `pyproject-manual-edit` (or a `+manual-edit` suffix on another outcome) and the report lists one or more `manual_edits` notes. Some checker sections or the mypy `plugins` entry are reported as `manual-edit` instead of `installed` or `extended`.

**Likely cause**: The install writes only edits it can make safely. It leaves `pyproject.toml` untouched, and says so in a note, when the file does not parse as TOML, when `tool` is not a table, when a section has no header line of its own, or when the mypy `plugins` value is not a list. In those cases every affected section comes back `manual-edit` rather than risk corrupting the file.

**Fix**: Make the change each `manual_edits` note names, in `pyproject.toml` itself (it is your file, not a skill-managed one), then re-run `/lazy-python.install`; the sections it can now merge come back `installed` or `extended`, and `/lazy-python.audit` check 5 and check 13 confirm the result.

---

## `/lazy-python.install` Step 4 reports `pyproject-failed`

**Symptom**: Install finishes the other steps, but Step 4 ends with `pyproject-failed` and the checker sections are not in `pyproject.toml`.

**Likely cause**: The write to `pyproject.toml` did not land — the file or its directory is read-only. The install leaves the file exactly as it was.

**Fix**: Make `pyproject.toml` (and its directory) writable, then re-run `/lazy-python.install`. Nothing was changed, so the re-run starts clean.

---

## Checker sections are missing from `pyproject.toml`

**Symptom**: The always-on checker sections (`[tool.pcf]`, `[tool.toi]`, `[tool.pytest]`, `[tool.mypy]`, `[tool.pylint]`, `[tool.ruff]`, plus `[tool.protected_access]` and `[tool.lazy-python]`) are missing when you run `/lazy-python.audit` (`[tool.pch]` is separate — added only when PyCharm is present, never a finding). The audit reports `check5 FAIL` (three or more of the first six missing, or `pyproject.toml` not found); `check21` also reports `WARN` for a missing section or a missing seeded key inside any section.

**Likely cause**: `/lazy-python.install` has not run in this repo, its Step 4 ended with `pyproject-failed` or `pyproject-manual-edit`, or the sections were removed afterwards.

**Fix**: Run `/lazy-python.install` from the repository root. Step 4 appends every missing section and key, and a repo with no `pyproject.toml` gets one, named after the repository directory. If Step 4 reports a failure or a manual edit, follow the matching entry above.

---

## After upgrading to lazycortex-python 2.x, `pcf` flags docstring sections that used to pass

**Symptom**: A repo that was clean under `chk-py` before the upgrade now reports new `D2`, `D5`, `D7`, or `D9` violations on docstrings nobody touched — private-attribute labels in `Attributes:` sections, unrecognized custom sections, or private-name references in prose that were previously tolerated.

**Likely cause**: `pcf`'s docstring rules used to bake in one project's own conventions (custom section names like Generation Rules / Value Ranges, an implicit private-attribute escape hatch for `_field_filters`-style markers) as hardcoded defaults. As of 2.0.0, those defaults are gone — `pcf` ships project-neutral, and any project that relied on the old built-in behavior sees it as a fresh set of violations until the project declares its own equivalents.

**Fix**: Add the missing declarations under `[tool.pcf]` in `pyproject.toml` (this section is consumer-owned config — `/lazy-python.install` only merges in missing keys, it never overwrites values you set):

- `extra_docstring_sections` — register any custom docstring section your project used to rely on (name, list style, and an `after`/`before` order anchor).
- `d2_exempt_marker_attrs` — class attribute names whose presence exempts a class from the private-attribute check in `Attributes:` (`D2`).
- `private_name_allowlist` — private identifiers your project's docstrings are allowed to reference by name in prose (`D9`).

Re-run `chk-py all -q` after saving; the newly-declared config keys restore the previous pass/fail boundary for your project without reintroducing project-specific behavior into the plugin's shipped defaults.

---

## After the marker-register-scheme upgrade, `chk-py` flags markers that used to pass

**Symptom**: Code carrying `# DOC(group):`, `# REF:`, or `# Contract!` markers that passed `pcf` before the 3.0.0 upgrade now fails — `pcf` either reports the old marker spelling as unrecognized text, or reports a block marker as "glued to the line above" / "touches the code below its body" even though the marker itself is unchanged.

**Likely cause**: 3.0.0 renamed three marker forms as part of a register scheme where a marker's capitalization now encodes its category: CAPS markers (`TODO:`, `TMP:`, `DBG:`) stay temporary annotations, Capitalized markers (`Domain(…):`, `Contract:`, `Decision:`) open standalone knowledge blocks, and lowercase markers (`opt:`, `guard:`, `limit:`, `waiver:`, `ref:`) are one-line annotations. `DOC(group):` is renamed to `Domain(group):`, `REF:` is renamed to lowercase `ref:`, and `Contract!` is renamed to `Contract:` (a colon, no bang) so it shares the Capitalized register with `Decision:`. `pcf` also gained a new structural check alongside the renames: a block marker (`Domain(…):`, `Contract:`, `Decision:`) must now be a standalone block — separated from the code above it and from the code below its body by a blank line — because every `#` line adjacent to the marker is read as part of the block's own text, never as a comment glued to a statement.

**Fix**: Rename every `DOC(group):` to `Domain(group):`, every `REF:` to lowercase `ref:`, and every `Contract!` to `Contract:` across your project's Python source — this is a mechanical rename; the marker's meaning and placement rules are otherwise unchanged. Then check every `Domain(…):`, `Contract:`, and `Decision:` block has a blank line both above it and after its last body line — glue a block onto a `def`/class line or a preceding comment and `pcf` now reports it. If your project registered `[tool.pcf] extra_docstring_sections` with `ref_exempt = true`, the exemption now covers `# ref:` lines (lowercase) rather than `# REF:` — no config change needed, just the marker rename. Re-run `chk-py all -q` after the renames and re-spacing; the checks that passed under the old spellings resolve once the text and layout match the new register.

---

## `pcf` suddenly flags comments or docstrings as written in the wrong language

**Symptom**: A file that always passed `chk-py all` (or the PostToolUse hook) now reports a new finding — something like `comment is not written in a configured language -- 'т' is CYRILLIC, allowed: english (add '# waiver: <reason>' to exempt)` (or `docstring` in place of `comment`) — on prose nobody thought was a violation.

**Likely cause**: `pcf` gained a `check_language` check. `[tool.pcf] allowed_languages` (default `["english"]`) declares which natural languages a project's comments and docstrings may use; a letter is admitted by the unicode script its language maps to (Latin covers every Latin-alphabet language, Cyrillic covers Russian and Ukrainian, and so on), so any prose written in a script outside the configured set is a finding — one per offending line, naming only the first offending letter. String literals are exempt (a quoted foreign word is data the code handles, not prose a reader follows); only real comments and docstrings are scanned. This backs the plugin's own Source Language norm: comments, docstrings, and knowledge-marker blocks (`Domain(…):`, `Contract:`) are meant to stay English regardless of the project's own configured language — translation, when a project needs one, happens only where a document is generated from them (the wiki plugin's domain-spec writer), never in the source.

**Fix**: Translate the flagged comment or docstring text into English. If the project genuinely needs another language admitted project-wide (e.g. a codebase whose whole team writes comments in Russian), declare it explicitly: `[tool.pcf] allowed_languages = ["english", "russian"]`. A one-off exception — a deliberately foreign proper noun or quoted phrase inside otherwise-English prose — gets a `# waiver: <reason>` on the line above instead of widening the project-wide list. Re-run `chk-py all -q` to confirm the finding cleared.

---

## `pcf` misclassifies the project's own imports as third-party (or vice versa) after upgrading

**Symptom**: Import-ordering findings from `pcf` change shape after a plugin upgrade with no import changes on your part — either your own package's imports start being sorted as third-party instead of first-party, or a parent-import violation that used to be caught stops firing at all.

**Likely cause**: `pcf` used to classify "first-party" imports against a hardcoded package name. It now resolves `[tool.pcf] project_package` if the project set it, otherwise autodetects it by scanning the project root and `src/` for a single top-level directory carrying `__init__.py` (skipping hidden directories, virtualenvs, caches, and `tests/`). Autodetection only resolves when exactly one candidate is found — a `src/`-layout repo that also carries a top-level tooling or namespace package at the root, or a monorepo with more than one top-level package, autodetects to nothing, which silently disables both project-import classification and the parent-import check.

**Fix**: Declare the package explicitly in `pyproject.toml`: `[tool.pcf] project_package = "<your_package_name>"`. An explicit value always wins over autodetection, so a layout that can never resolve to exactly one candidate on its own still gets correct classification. Re-run `chk-py all -q` to confirm import findings are back to the expected shape.

---

## `chk-py pcf` flags a `@lru_cache` / `@cache` / `@cached_property` as missing `# opt:`

**Symptom**: `chk-py pcf <file>.py` (or the PostToolUse hook) reports something like `cached '<name>' has no '# opt:' clause naming what the cache assumes` against a function or property that was never flagged before — nothing about the caching itself changed.

**Likely cause**: `pcf` checks every `functools.cache` / `functools.lru_cache` / `functools.cached_property` decorator for a contiguous `# opt:` comment block directly above the decorator line, naming the assumption the cache rests on — not the speed win it buys. A definition that picked up one of these decorators without ever adding the marker, or whose `# opt:` comment sits somewhere other than directly above the decorator (a blank line breaks the contiguous block), trips this finding. The marker's own required wording changed too: `# opt:` is now expected to name the assumption ("memoised per root — the project's files do not change during one run"), not the motive ("cached for speed") — a clause stating only the motive is a manual-review finding even when `pcf` itself passes it as non-empty.

**Fix**: Add (or move) a `# opt:` comment directly above the decorator line, naming the specific condition that must stay true for the cached result to remain correct. Re-run `chk-py pcf <file>.py -q` to confirm the finding cleared.

---

## `chk-py mypy` or `chk-py pcf` reports violations on a path listed in `[tool.pcf] exclude`

**Symptom**: Running `chk-py mypy <dir>` or `chk-py pcf <file>` directly against a path that's listed in `[tool.pcf] exclude` in `pyproject.toml` now reports findings on it — the same command used to skip it silently.

**Likely cause**: Both checkers now treat a path named explicitly on the command line as something you asked to check, not something to filter. `chk-py mypy <dir>` expands the directory to its individual `*.py` files before invoking `mypy`, so mypy's own `exclude` config — which only applies while mypy is discovering files under a directory, never to a file passed on the command line — no longer swallows it; `chk-py mypy .` still honors the exclude list, because a bare `.` is the recursive, discovery-driven run the exclude list is for. `pcf.py` follows the same rule for a single file: a `[tool.pcf] exclude` entry matching the named path is dropped when that path is named explicitly. Only the PostToolUse check-style hook still respects excludes on the file it's reacting to — it invokes `pcf.py --honor-excludes` specifically so an edit under `.venv`, an archive directory, or a project-declared exclude path stays a no-op there.

**Fix**: This is intentional, not a regression — naming a path on the command line means you want it checked. If a path genuinely should never be checked (a vendored copy, generated code), keep or add it under `[tool.pcf] exclude`; that entry still governs the recursive `chk-py all` / `chk-py mypy .` run and the edit-loop hook. It just no longer silently swallows a target you named directly.

---

## `chk-py` skips files in a directory that git ignores

**Symptom**: Running `chk-py all`, `chk-py mypy <dir>` or `chk-py pcf <dir>` over a directory reports nothing for a Python file you expected to be checked — a generated module, a vendored copy, build output — while the same file named on its own is checked.

**Likely cause**: A directory scan inside a git checkout sees what the repository sees: tracked files and new files git does not ignore. A file that `.gitignore` excludes is somebody else's code, such as installed packages or build output, and is passed over. A single file named on the command line is always checked, and so is a directory that git ignores as a whole when you name it yourself. Outside a git checkout nothing is ignored; the whole directory is scanned except the venv and bytecode caches.

**Fix**: This is intentional. To have such a file checked, name it on the command line, or stop ignoring it in `.gitignore`. If git cannot list the directory, the checker walks the tree instead and says so on stderr.

---

## `chk-py all` is red on files under the project's `trials/` directory

**Symptom**: After updating the plugin, `chk-py all -q` still reports findings on files under a `trials/` directory at the repo root (the tester's release scenarios), and a release build whose own code is clean stops on them.

**Likely cause**: The checker sections the plugin ships now leave `trials/` out of every Python check — the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and the `ignore` list of `[tool.pylint]`. `/lazy-python.install` merges a checker section only when it is absent and completes only the sub-keys a section lacks, so a project installed before this change keeps its lists without the new entry.

**Fix**: Run `/lazy-core.migrate` (or `/lazy-core.setup`, which runs migrations after the install chain). The `005-exclude-trials` step appends the entry to each list that lacks it and leaves every other entry, comment and line of `pyproject.toml` as it was. A list the step cannot extend safely is named in its report as a manual edit; make that change in `pyproject.toml` as the report says. A section the project does not have yet is left alone, because the next `/lazy-python.install` adds it with the entry already in place.

---

## `chk-py all` is red on files in the project's spec catalog

**Symptom**: `chk-py all -q` reports findings on mockups, data samples or other attachments under the spec catalog, although the project's own code is clean.

**Likely cause**: The checker sections the plugin ships leave the spec catalog in the project root out of every Python check: the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and the `ignore-paths` list of `[tool.pylint]`. The shipped entries name `specs`. A project installed before this change keeps its lists without the entry, and a project whose `spec.vault_root` names another directory needs an entry for that directory. A deeper directory of the same name is still checked.

**Fix**: Run `/lazy-core.setup` (or `/lazy-core.migrate`). The `007-exclude-spec-catalog` step appends the catalog (the directory `spec.vault_root` names, else `specs`) to each list that lacks it and keeps everything else in `pyproject.toml`. A list it cannot extend safely is named in its report as a manual edit; make that change as the report says.

---

## `chk-py` or `/lazy-python.audit` `check23` complains about bytecode in the project tree

**Symptom**: The `pyc` phase of `chk-py all` (or `chk-py pyc -q`) fails and lists `__pycache__` directories, or audit check 23 reports `WARN` for the venv's `.pth` file.

**Likely cause**: Python wrote bytecode next to the code. The project venv carries `00-lazy-python-bytecode.pth`, which points bytecode at a cache directory; `check23` warns when that file is missing or differs from the shipped one. A run of another interpreter is not covered by it, and a call with `-I` ignores `PYTHONPYCACHEPREFIX`.

**Fix**: For `check23`, run `/lazy-python.install`; if it reports that `pyproject.toml` cannot be read, fix that file first. For the `pyc` phase, fix the call that wrote the directories (set `PYTHONPYCACHEPREFIX` if the message says it is unset), then delete them. A project that does not want the check sets `stray-pycache-check = false` under `[tool.lazy-python]`.

---

## `prf-py` refuses to start or prints no summary

**Symptom**: `prf-py` exits `1` with `prf: no such script: <path>`, `prf: -m needs a module name`, `prf: unknown option before the program: <option>` or `prf: name a script, or -m and a module, to profile`, or it ends with `prf: the program left no profile, so there is no summary`.

**Likely cause**: The command line must be `prf-py <script> [arg ...]` or `prf-py -m <module> [arg ...]`, so an option placed before the program is refused. A missing profile means the program was killed or ended through `os._exit`. Exit `0` does not mean the program reported success: the profiler does not pass on the code of a `sys.exit(<code>)`.

**Fix**: Put the script or `-m <module>` first; everything after it goes to your program unchanged. For a missing summary, let the program end normally. A runner of your own that needs every argument passed to the profiler as given sets `LAZYCORTEX_PRF_PASSTHROUGH_PY` to `1`; that mode adds no checks and no summary.

---

## `chk-py pcf` import-spacing findings changed for a multi-line import

**Symptom**: After an upgrade, a file whose last import is a parenthesised multi-line import (or which ends its import section with a `TYPE_CHECKING` block) gets a different spacing finding from `pcf` than before, or a finding that used to fire no longer does.

**Likely cause**: `pcf` now measures the import section's end from the last line of the final import statement (the closing `)` of a multi-line import, or the last line of a trailing `TYPE_CHECKING` block), where it used to measure from the line the statement started on. The blank-line rules around the end of the imports follow that boundary.

**Fix**: This is a correction, not a regression. Put the blank line the finding asks for after the closing line of the last import, and re-run `chk-py pcf <file>.py -q` to confirm it cleared.

---

## `chk-py pch` always skips: PyCharm `inspect.sh` not found

**Symptom**: Running `chk-py pch <file>.py` exits immediately with a message that `inspect.sh` was not found. `/lazy-python.audit` reports `check6 WARN`.

**Likely cause**: PyCharm is not installed, or the checker cannot find it. `chk-py pch` and audit check 6 look for `inspect.sh` the same way: first under the directory named by the `PYCHARM_HOME` environment variable (`$PYCHARM_HOME/bin/inspect.sh`), then in the standard PyCharm app bundles (`PyCharm.app` and `PyCharm Professional.app`, under `/Applications` or `~/Applications`). An `inspect.sh` that is only on `$PATH` does not count, so a PyCharm installed somewhere else is still reported as missing. The `pch` component of the aggregator depends on this script to run PyCharm's offline inspections.

**Fix**: The rest of the checker stack (`pcf`, `toi`, `mypy`, `pylint`, `pytest`, `ruff`, `review`) is unaffected. Install PyCharm in one of the standard locations, or set `PYCHARM_HOME` to the PyCharm install directory, if full `pch` coverage is needed. No skill in this plugin installs PyCharm. Re-run `/lazy-python.install` afterwards so it deploys the `[tool.pch]` section (install adds it only when it finds PyCharm). Until then, `check6 WARN` is expected and safe to ignore.

---

## `/lazy-python.install` Step 6 scaffold-sync fails or skips

**Symptom**: After install, `cli/chk-py` and the rules are in place, but new `*.py` files are not being matched to the Python scaffold template by `lazy-core.scaffold`. The audit's `check8` reports `WARN`: the scaffold registry has no `python-template.py` entry, lists it under a path other than the consumer-local `.claude/templates/python/python-template.py`, cannot be read as a registry, or `lazycortex-core` could not answer at all.

**Likely cause**: Audit check 8 reads the scaffold registry file `.claude/scaffold.registry.json` through the `scaffold list` verb that `lazycortex-core` ships, so it needs core installed and enabled. Step 6 runs the `scaffold sync-plugin` verb from the same plugin, and that verb asks nothing. If `lazycortex-core` is not installed or cannot be reached, the registry entry is never written and the check cannot read the registry either. The verb prints one JSON line: a `status` of `collision` or `error`, or exit code 3 with a `failed` list naming a template whose write did not verify, means the copy or the registration did not land. The install step succeeds only when the verb's `status` came back, so a missing reply is a failed step, not a silent skip. The audit's own call to that verb is bounded to 30 seconds: a verb that does not answer in time is reported the same way as one that could not be started, instead of hanging the audit.

**Fix**: Verify `lazycortex-core` is installed and enabled, then re-run `/lazy-python.install`. Step 6 runs the verb again, copies the Python templates into `.claude/templates/python/`, and upserts the `python-template.py` entry. If the reply names a failed template, fix the write problem it points at (for example a read-only target) before re-running. If check 8 says the registry file cannot be read as a registry, the file itself is damaged and has to be repaired by hand, since it also holds your own entries beside the plugins'.

---

## `chk-py` / `tst-py` seem to run against the wrong Python or environment

**Symptom**: Style, type, or test runs behave as though a different environment is active than expected — for example `mypy` / `pylint` report against packages that don't match what's installed in the repo's own `.venv`, or a secret / credential from an unrelated bootstrap script shows up during a run.

**Likely cause**: Two resolvers run back-to-back before every `chk-py` / `tst-py` / `prf-py` invocation. `_ensure_venv.sh` picks the Python venv first (active `$VIRTUAL_ENV`, then `<repo>/.venv`, then a `pyproject.toml`-configured path, then a fallback bootstrap). A `$VIRTUAL_ENV` that lacks a checker tool is passed over, and the run says so on stderr (`not using $VIRTUAL_ENV (...): it lacks <tool>`) before moving to the project venv. Immediately after, `_ensure_env.sh` sources whichever script is on record as `python.env_source`; the settings file and a relative `env_source` path are read from the nearest directory holding `.claude/lazy.settings.json` between where you run and the checkout root (a subdirectory reads its checkout's settings, a linked worktree its own). `/lazy-python.install` Step 7 records that key automatically when it finds exactly one candidate bootstrap script (`cli/env`, `.env.sh`, `scripts/env.sh`) — but when a repo ships more than one candidate and nothing is recorded yet, the value stays unset until you disambiguate, and any checker run in the meantime sources none of them (or picks up stray state from your shell instead).

**Fix**: Re-run `/lazy-python.install`. If `python.env_source` has not been recorded yet, Step 7 detects the multiple candidates and asks — via `AskUserQuestion`, naming each script — which one your project actually uses (with a `skip` option). Pick the correct script; the install records it, and every subsequent `chk-py` / `tst-py` run sources it automatically alongside the resolved venv. A value already on record is never silently replaced — the disambiguation only fires when nothing is recorded yet, so if the repo's bootstrap script layout changed since the last recorded choice, confirm which script your project intends before re-running.

---

## `tst-py <module>` refuses with "no such module" instead of a pytest collection error

**Symptom**: Running `tst-py <name>` for a name that has no `tests/<name>/` directory now exits immediately with `tst: no such module '<name>' — tests/<name>/ does not exist`, followed by a list of the modules that do exist, instead of pytest's own "file or directory not found" error.

**Likely cause**: `tst` now checks that `tests/<module>/` exists before invoking pytest at all, so an unknown or mistyped module name is refused up front with the available module list rather than handed to pytest as a path it cannot find. `all` is also recognized explicitly as the whole-suite module name now — `tst-py all` and a bare `tst-py` (or `tst-py -q`) run the exact same suite.

**Fix**: Check the module name against the list the error prints — a typo, or a module that was renamed or removed under `tests/`, is the usual cause. Run `tst-py` with no argument, or `tst-py all`, to run the whole suite instead of one module.

---

## `tst-py` stops with "unexpected extra arg" or ignores a pytest option I passed

**Symptom**: `tst-py core -k parser` (or any call with a second positional argument or a pytest flag) exits `1` with `tst: unexpected extra arg: <arg>` and prints the usage text. The only flag it accepts is `-q`, which is a no-op.

**Likely cause**: `tst-py` is a module-scoped runner: it takes at most one module name (or `all`) and builds the pytest target `tests/<module>/` itself, so it has nowhere to forward extra arguments.

**Fix**: Run the module through `tst-py <module> -q` and narrow further from pytest directly if you need `-k` or a single file. A project whose own test runner calls `tst-py` and needs every argument forwarded unchanged sets the passthrough variable described in the next entry instead.

---

## A project's own test runner calling `tst-py` gets the wrong tests or no `-q`

**Symptom**: A wrapper script of your own runs `tst-py` with pytest arguments (node ids, markers, `--co`). Depending on the setup, it is refused with "no such module", or the arguments it sent are ignored and the whole suite runs instead of the selection.

**Likely cause**: Without a switch, `tst-py` treats its first argument as a module under `tests/` and always runs `pytest -q` against that directory. Passthrough mode is opt-in: when the environment variable `LAZYCORTEX_TST_PASSTHROUGH_PY` is set to anything but empty or `0`, every argument goes to pytest exactly as given — no module check, no added `-q`, no help shortcut. The only addition is the CPU-yield plugin, and the re-export dedup plugin is not loaded, so the set of tests the caller selects is exactly what runs. In that mode the caller owns what is run and what is refused, so a bad module name or path is a pytest error, not a `tst:` message.

**Fix**: Set `LAZYCORTEX_TST_PASSTHROUGH_PY=1` in the environment of the runner that calls `tst-py` when you want pytest's own argument handling, and leave it unset for ordinary `tst-py <module> -q` use. If the variable is set by accident in your shell, `tst-py <module>` stops behaving as a module runner; unset it.

---

## `tst-py` refuses with "LAZYCORTEX_TOOL_PYTEST names no file"

**Symptom**: `tst-py` exits `1` immediately with `tst: LAZYCORTEX_TOOL_PYTEST names no file: <path>`, before any test runs.

**Likely cause**: `LAZYCORTEX_TOOL_PYTEST` is set in the environment and points at a path that is not a file. When it is set, `tst-py` runs that pytest executable instead of the project venv's, skips the venv resolver entirely, and puts the executable's directory first on `PATH` the way an activated venv would. A path that does not exist (a moved or deleted venv, a typo, a variable left over from another project) is refused up front rather than falling back silently.

**Fix**: Correct the path to an existing pytest executable, or unset `LAZYCORTEX_TOOL_PYTEST` so `tst-py` goes back to resolving the project venv. Remember that while the variable is set the venv freshness checks do not run, so a stale-venv message will not appear for that run.

---

## `chk-py all -q` passes clean, but the guideline review never ran

**Symptom**: A unit of work runs `chk-py all -q` and gets a fully clean seven-step gate — but the change still gets flagged later (in `/lazy-python.check-style`, at the end of a plan, or by a human reviewer) for never having gone through the guideline review. `chk-py all -q` itself gives no warning that a review is outstanding.

**Likely cause**: As of lazycortex-python 4.0.0, the guideline review is no longer a step of `chk-py all`. It used to run as the aggregator's seventh phase, which meant the inner edit loop manifested a fresh review scope after every batch of edits — expensive, since one dispatch carries the entire guideline canon regardless of how many files it judges. `chk-py all` is now deterministic checks only (`pcf → toi → cmp → mypy → ruff → pylint → pyc`); `chk-py review` is a standalone command with its own cadence, and nothing runs it for you.

**Fix**: Per the always-loaded style rule's Verification Order, `chk-py review` is a distinct fourth step, not part of `chk-py all`: recommended at the end of a logical piece of work or after a subagent cycle that produced substantial Python, and **mandatory** at the end of a full cycle of planned work — a plan whose last step didn't run it is not finished. Run `chk-py review` yourself (add `--base <ref>` to cover a unit of work with intermediate commits — see the next entry). It prints a manifest path and exits `2` (pending) until the scope is judged; dispatch `lazy-python.code-reviewer` against that manifest, then render its findings with `chk-py review --render <findings.json>`. There is no `CHK_REVIEW=skip` escape hatch anymore — it existed only so nested writer agents could suppress a phase they had no way to resolve, and neither `lazy-python.docstring-writer` nor `lazy-python.test-writer` triggers the review phase at all now. If you genuinely cannot dispatch the agent in the current context, ask the operator via `AskUserQuestion` what to do with the pending scope — moving on and mentioning it in a summary is not a substitute.

---

## `chk-py review --base <ref>` exits with an unresolvable-ref error

**Symptom**: `chk-py review --base <ref>` prints `review: base ref '<ref>' does not resolve to a commit` and exits `1` — no manifest is written, so there is nothing to dispatch the reviewer agent against.

**Likely cause**: `--base` widens the review scope from the default (the working tree against `HEAD`) to a named starting point, so a unit of work that landed several intermediate commits gets reviewed whole instead of only its tail — typically the branch's merge-base with its integration branch. The command resolves the ref with `git rev-parse --verify` before doing anything else and refuses outright on failure, rather than falling back to an empty scope: an empty scope would print exactly like "nothing to review", and silently waving through a typo would be worse than failing loudly.

**Fix**: Confirm the ref resolves locally — fetch it first if it names a remote branch that hasn't been fetched yet, or pass the actual merge-base instead of a branch name that might not exist as a local ref: `chk-py review --base "$(git merge-base HEAD <integration-branch>)"`. Re-run once the ref resolves.

---

## `chk-py review --render` still exits non-zero after the findings are rendered

**Symptom**: After dispatching `lazy-python.code-reviewer` and running `chk-py review --render <findings.json>`, the command prints one or more `fail:`-severity lines followed by `Found blocking guideline issues: <N> finding(s)`, and exits `1`.

**Likely cause**: The reviewer recorded at least one `FAIL`-severity finding — a violated guideline clause the deterministic checkers cannot see, such as an unapproved test-assertion change, a checker-relaxing suppression without a `# waiver:` reason, a docstring that contradicts the code it documents, or a real bug in the changed code (rule `bug`). A `WARN`-only review (missing purpose comments, naming mismatches, useless locals) does not block; only a `FAIL` does.

**Fix**: Apply the fix the finding names — in the code the finding cites, never by editing the findings document itself. Re-run `chk-py review`: because the file content changed, the scope key changes too, so the review phase re-manifests and needs a fresh `lazy-python.code-reviewer` dispatch against the new scope before it can pass.

---

## `lazy-python.code-reviewer` ignored the bug list, focus, or "already fixed" notes in my dispatch

**Symptom**: You dispatched `lazy-python.code-reviewer` with a list of defect classes to probe, a narrower part of the scope, a priority, or a note that earlier findings are closed. The findings cover the whole scope and the checklist only; nothing you asked it to probe appears, and "closed" items are reported again if they still hold.

**Likely cause**: The reviewer takes exactly two things from its dispatch prompt: the review scope (the manifest path, or a file list when there is no manifest) and your approvals of test changes, each naming the test it approves. Everything else is ignored by design: bug-hunt requests, inputs to try, focus or priority, a subset of the manifest's `files`, earlier rounds' findings, and instructions on what to read or skip. Each run judges the current state of every file in the manifest against the fixed checklist.

**Fix**: This is expected behaviour. To get a free-form hunt for bugs with invented inputs, dispatch `lazy-python.bug-hunter` as a task of its own; it is never part of the guideline review. To have a test change accepted by the review, name the exact test in the dispatch. A finding that is no longer true goes away by fixing the code and re-running `chk-py review`, not by telling the reviewer it is closed.

---

## `lazy-python.code-reviewer` reports a `bug` finding at `FAIL`

**Symptom**: A review finding with rule `bug` and severity `FAIL` names a concrete input or state and the wrong outcome it produces in code the diff touched.

**Likely cause**: The reviewer's checklist reads the touched regions of changed files for defects: a wrong result, a crash, lost or corrupted data, a broken caller contract. It reports one only when it sits in lines the diff touched or is caused by them, a concrete trigger can be named, and that trigger actually reaches the code through a caller, a config value, or a file the program really reads. An input no caller produces, a state the program already refuses, a race in sequential code, or a platform the project does not run under is not reported.

**Fix**: Fix the code the finding cites, in the changed lines or the cause the finding names. If you believe the named trigger cannot reach the code, check the caller path the finding relies on; the finding must hold up against the source, so a wrong trace is corrected by the next run, not by editing the findings document. Re-run `chk-py review`: the changed files give a new scope key and the review needs a fresh dispatch.

---

## `/lazy-python.audit` reports a check crash instead of a `FAIL`

**Symptom**: Running `/lazy-python.audit` exits with a stack trace, or `audit_checks.py check<N>` returns a non-zero exit code, instead of a clean `PASS` / `WARN` / `FAIL` line landing in the report.

**Likely cause**: The check itself crashed — a missing positional argument, an unrecognized check ID, or an internal exception — rather than finding an actual invariant violation. A check that finds a real problem always reports `FAIL` and exits `0`; a crash is a different failure class and means the check never ran to completion.

**Fix**: Read the command's stderr for the underlying traceback, confirm the check argument is one of the audit's check names (`check1` to `check11`, `check13` to `check19`, `check21` to `check24` — numbers 12 and 20 do not exist), and re-run `/lazy-python.audit`. If the crash persists on a clean re-run with a valid argument, the plugin's own `audit_checks.py` has a bug — file an issue against `lazycortex-python@lazycortex` rather than treating it as a project-level finding.

---

## `/lazy-python.audit` `check1` reports `FAIL` — rule drift detected

**Symptom**: Audit check 1 shows `FAIL` with a message that one or more `.claude/rules/lazy-python.*.md` files differ from the plugin canon.

**Likely cause**: A rule file under `.claude/rules/` (`lazy-python.style.md`, `lazy-python.docstrings.md`, `lazy-python.tests.md`, or `lazy-python.failing-tests.md`) was hand-edited after install, or a rule the plugin gained since your last install is not mirrored yet. The mirror is plugin-managed; consumer edits are not supported and will be clobbered on the next install run.

**Fix**: Re-run `/lazy-python.install`. Phase 1 intentionally overwrites the mirror with the current plugin canon. If you need project-specific overrides, add them to the overlay files under `docs/guidelines/python/` — writer agents read those after the canon and overlay rules win on conflict.

---

## `/lazy-python.audit` `check2` reports `FAIL` — broken reference pointer

**Symptom**: Check 2 exits `FAIL` reporting that a mirrored rule cites a `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.*.md` path that no longer exists in the plugin.

**Likely cause**: Either the plugin's canon was reorganised (a references file was renamed or removed) and your local mirror is stale, or the plugin shipped an inconsistent release.

**Fix**: Re-run `/lazy-python.install` first — the new mirror may reference the correct path and resolve the check. If the error persists after reinstall, the plugin itself has a broken reference; file an issue against `lazycortex-python@lazycortex`.

---

## `/lazy-python.audit` `check3` reports `FAIL` — plugin tree incomplete

**Symptom**: Check 3 exits `FAIL` listing one or more artifact paths (rules including the failing-tests rule, references, binaries, hook script, `hooks.json`, skill files, agent files, templates) that are absent from `${CLAUDE_PLUGIN_ROOT}`.

**Likely cause**: The plugin was only partially synced to the local cache, or a file was deleted from the plugin directory after install.

**Fix**: Run `/plugin update lazycortex-python@lazycortex` to restore the full plugin tree, then re-run `/lazy-python.audit` to confirm all checks pass.

---

## `/lazy-python.audit` `check4` reports `FAIL` — unsubstituted placeholder in wrapper

**Symptom**: Check 4 exits `FAIL` reporting that a wrapper such as `cli/chk-py` or `cli/tst-py` still contains a `{{CHK_BIN_PATH}}` or `{{TST_BIN_PATH}}` literal — the template was copied but the path substitution never ran.

**Likely cause**: The current wrapper template is self-resolving and path-agnostic — `/lazy-python.install` Phase 2 now copies it verbatim, with no substitution step at all, so a wrapper it deploys can never contain a `{{..._BIN_PATH}}` literal. This finding only fires against a wrapper deployed by an older, pre-redesign version of the plugin (one whose Phase 2 did substitute a path into the template) whose install was interrupted after the copy but before the substitution completed, and the repo has not re-run install since upgrading past that redesign.

**Fix**: Re-run `/lazy-python.install`. Phase 2 redeploys the wrappers unconditionally from the current, path-agnostic templates, replacing any stale pre-redesign copy outright — no substitution step to complete. Check 4 also confirms each wrapper opens with a shebang line rather than checking for an executable bit — the wrappers no longer carry one on purpose (see the "Permission denied" entry above), so `WARN`, not `FAIL`, is what fires if a wrapper is simply missing.

---

## `/lazy-python.audit` `check4` reports `WARN` — wrapper or locator missing or stale

**Symptom**: Check 4 shows `WARN` with a message that one of `cli/cfg-py`, `cli/chk-py`, `cli/tst-py`, `cli/prf-py` is missing, or that `cli/cortex/lazy_python_locator.py` is missing or stale against the plugin's locator.

**Likely cause**: A missing wrapper means install has not run since the plugin gained it (`prf-py` is the newest). The wrappers and the mypy shim find the plugin through the locator copy that install deploys verbatim into `cli/cortex/`. A missing copy means install never ran since the locator was introduced; a differing copy means the plugin updated since the last install, or the file was hand-edited. Until it is restored, the wrappers may stop with "cannot locate the lazycortex-python plugin" (see the entry above).

**Fix**: Re-run `/lazy-python.install`; Phase 2 deploys the wrappers and overwrites the locator with the shipped copy. Do not edit the file by hand — it is overwritten on every install. Re-run `/lazy-python.audit` to confirm `check4` returns to `PASS`.

---

## `/lazy-python.audit` `check7` reports `WARN` or `FAIL` — overlay files missing or in the old folder

**Symptom**: Check 7 reports that one or more of `coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md` under `docs/guidelines/python/` are missing or do not open with the `# Project additions to <topic>` header. Or, after an upgrade, the writer agents and the guideline review no longer apply your project's overlay rules, and `docs/guidelines/` still holds the old `<topic>_guidelines.md` files.

**Likely cause**: The Python overlays moved from `docs/guidelines/<topic>_guidelines.md` to `docs/guidelines/python/<topic>_guidelines.md`, so another language's overlays and the language-neutral guides no longer share the folder. The writer agents, the rules, check 7 and `chk-py review` read only the new folder, so overlays left in the old place are invisible to them, and the next install scaffolds empty stubs at the new path beside them. A `WARN` (one or two files) or `FAIL` (three or more) can also mean a stub was never scaffolded, or a consumer-edited overlay lost its header line.

**Fix**: Run `/lazy-core.migrate` (or `/lazy-core.setup`, which runs migrations after the install chain). The `001-python-overlay-folder` step moves each old overlay into `docs/guidelines/python/`. When both an old and a new file exist for a topic, the step leaves both in place and reports `kept-both` with the pair; compare them and decide which one you mean to keep. `docs/guidelines/domain-groups.md` and other language-neutral guides stay where they are. For a missing stub, re-run `/lazy-python.install`; Phase 5 scaffolds absent overlays and leaves existing ones untouched. If only the header is missing from an overlay you edited, restore the `# Project additions to <topic>` first line yourself — install keeps the body of your file.

---

## `/lazy-python.audit` `check10` reports `FAIL` — `hooks.json` is invalid JSON

**Symptom**: Check 10 exits `FAIL` (not `WARN`) with a JSON parse error on the plugin's `hooks/hooks.json` manifest. The PostToolUse check-style hook will not auto-register until this is fixed.

**Likely cause**: The plugin cache on disk is corrupted — the `hooks.json` file was partially written or manually edited.

**Fix**: Run `/plugin update lazycortex-python@lazycortex` to restore the manifest, then re-run `/lazy-python.audit` to confirm `check10` passes.

---

## `/lazy-python.audit` `check11` reports `WARN` — venv degraded

**Symptom**: Check 11 shows `WARN`. Running `cli/chk-py` fails because `mypy`, `pylint`, `pytest`, or `ruff` is not found, the `pytest-clarity`/`pytest-sugar` plugins are absent from the venv, or the project venv is out of date with `pyproject.toml`.

**Likely cause**: One of the recoverable degradations the check reports: a venv that is found but is missing tools or the two pytest plugins; a stale venv (its `.lazy-python-cfg` stamp no longer matches the requirement inputs in `pyproject.toml` — `requires-python`, dependencies, extras, dependency groups, `.python-version`, or the tool list — or it has no stamp at all); no venv while `[tool.lazy-python] bootstrap-fallback = false` forbids creating one; or no `uv` on `$PATH`. A venv that is simply missing is not a warning while `uv` is present and `bootstrap-fallback` is not `false` — `cfg-py` or the first `chk-py` creates it.

**Fix**: Run `cfg-py` (`bash ./cli/cfg-py`, or bare `cfg-py` once `~/.local/bin` is on `$PATH`) from an interactive session or a console. It creates or updates the project venv from `pyproject.toml` — the interpreter `requires-python` asks for, every dependency, extra and dependency group, plus the checker tools — and records a fresh stamp. Install `uv` first if it is missing. `cfg-py` refuses to run in protected mode (`LAZYCORTEX_PROTECTED` set), so use a session outside it. Re-run `/lazy-python.audit`; check 11 returns to `PASS`. Alternatively, activate a venv of your own that has `mypy`, `pylint`, `pytest`, `ruff`, `pytest-clarity` and `pytest-sugar` (a `$VIRTUAL_ENV` venv is judged on completeness alone). If `cfg-py` is not in `cli/` yet, re-run `/lazy-python.install` first.

---

## `chk-py` / `tst-py` stop with "the project venv ... does not exist / lacks ... / is out of date"

**Symptom**: `chk-py` or `tst-py` exits with a `[lazy-python]` message naming the project venv and one cause — "does not exist", "lacks `<tool>`", "was never set up by cfg-py", or "is out of date: `<inputs>` changed since it was set up" (optionally followed by a line that the venv's Python does not match the version the project asks for) — and then "The job stops here. It does not repair or set up the environment itself."

**Likely cause**: Normally `chk-py` and `tst-py` configure the venv themselves when it is missing or stale. They do not when protected mode is on (`LAZYCORTEX_PROTECTED` is set, nothing is installed there, which includes daemon jobs) or when `[tool.lazy-python] bootstrap-fallback = false` opts out of the automatic configure. The message names the most basic cause that holds: no venv at all, then a missing checker tool, then no setup record, then a record that no longer matches `pyproject.toml` (naming the changed inputs when it can tell).

**Fix**: Do what the message says: run `/lazy-python.install`, or `cfg-py` in a console outside protected mode, then continue or rebuild the job. `/lazy-python.install` Step 7.8 also brings the venv up to date on every run. With `bootstrap-fallback = false` you can instead activate a venv that carries the checker tools, which sets `$VIRTUAL_ENV`.

---

## `/lazy-python.install` Step 7.8 reports `venv-refresh-failed`, `daemon-venv-missing` or `daemon-venv-failed`

**Symptom**: Install finishes, but Step 7.8 ends with `venv-refresh-failed`, or with `daemon-venv-missing` / `daemon-venv-failed` (reported as a `[WARN]` with a detail), and the step is not reported as done.

**Likely cause**: Step 7.8 brings the project venv up to date, and also the venv of the checkout this host's daemon runs in when that venv is a different path. `venv-refresh-failed` means `cfg-py`'s logic could not create or update the venv: no `uv` on `PATH`, a package that does not install, or protected mode. `daemon-venv-missing` means the repository's `daemon.run_here` gate names a checkout on this host that is not on disk. `daemon-venv-failed` means that checkout's venv could not be refreshed.

**Fix**: Read the `detail` the step prints; it carries the output of the refresh. Fix what it names (install `uv`, resolve the failing package, leave protected mode), then re-run `/lazy-python.install` or `cfg-py`. For `daemon-venv-missing`, clone the daemon checkout at the path the gate names, or point the gate at the right path with `daemon-run-here set --on` from that checkout.

---

## `/lazy-python.audit` has no `check12`, but the domain-groups dictionary is missing

**Symptom**: `/lazy-python.audit` runs 22 checks, numbered 1–11, 13–19 and 21–24 (12 is retired and never reused; 20 belongs to the JavaScript audit), so there is no `check12` line — yet your sources carry `Domain(…)` blocks and no domain-groups dictionary exists.

**Likely cause**: The style checker deliberately never validates a `Domain(<group>):` marker's group against anything — it only ever matches the reserved `unfiled` literal — so a project whose markers all cite real-looking group names passes every checker even if the dictionary that defines those groups was never created. That dictionary check no longer belongs to this plugin: the audit skips number 12, and `/lazy-wiki.audit` checks the dictionary now.

**Fix**: Run `/lazy-wiki.audit` to see the finding, then run `/lazy-wiki.knowledge-sweep`, which builds the dictionary from the project's parked and in-use `Domain(…)` groups and refiles blocks that do not yet cite a real one. It needs the wiki plugin installed and a `domains` section configured by `/lazy-wiki.configure domains`.

---

## `/lazy-python.audit` `check13` reports `WARN` or `FAIL` — protected-access mypy plugin not wired

**Symptom**: Check 13 shows `WARN` saying `[tool.mypy]` `plugins` in `pyproject.toml` omits `cli/mypy/protected_access.py`, that the shim file `cli/mypy/protected_access.py` is missing, or that it is stale against the shipped template. It shows `FAIL` when `pyproject.toml` is absent or is not valid TOML.

**Likely cause**: `/lazy-python.install` deploys the mypy shim verbatim into `cli/mypy/protected_access.py` and adds that path to the `[tool.mypy]` `plugins` list. A missing entry or file means the install never ran or predates this feature; a differing shim means the plugin updated since the last install or the shim was hand-edited. A `plugins` value written as one comma-separated string counts as listing each of its entries, but install only extends a list — so a string form without the entry, or a `tool` / `tool.mypy` that is not a table, is a `WARN` the install cannot repair on its own.

**Fix**: Re-run `/lazy-python.install` — it is idempotent and overwrites the shim with the current shipped copy. If the finding came from the string-form or non-table case, the install prints a `manual-edit:` line naming the exact change; make that edit in `pyproject.toml` as the line says, then re-run `/lazy-python.audit`. For a `FAIL`, fix or create `pyproject.toml` first (see the `pyproject.toml` entry above), then re-run the install.

---

## `/lazy-python.audit` `check14` reports `WARN` — job worktrees cannot reach the project venv

**Symptom**: Check 14 shows `WARN`. Either it says a daemon job would run without the project venv, or it says a relative venv path lies outside the checkout, or it says a settings file or `pyproject.toml` does not parse. Inside such a job `chk-py` and `tst-py` fail because the venv is missing.

**Likely cause**: An expert with `workspace: branch` runs in a fresh git worktree that holds only tracked files. A project venv kept inside the checkout (`[tool.lazy-python].venv`, else `.venv`) is untracked, so it reaches the worktree only when it is listed among the paths every job worktree links from the checkout, or when the daemon's worktree bootstrap command names it. The bootstrap command counts only when it sits in the local settings overlay (`.claude/lazy.settings.local.json`): the daemon ignores a value in the tracked settings file, so a tracked bootstrap command never reaches job worktrees and the check does not credit it either. Neither route is set for your venv. A venv at an absolute path outside the checkout needs nothing, because each worktree's own `pyproject.toml` points at it. A relative venv path that climbs out of the checkout (for example `../venvs/proj`) cannot be linked at all, since each worktree resolves it against its own root.

**Fix**: For the missing link, re-run `/lazy-python.install` — Step 7.7 finds the venv and records it through the core worktree-links verb, with no hand edit of the settings file. For a relative path outside the checkout, make `[tool.lazy-python].venv` in `pyproject.toml` an absolute path. For a file that does not parse, repair that file, then re-run `/lazy-python.audit`; check 14 returns to `PASS`.

---

## `/lazy-python.install` Step 7.7 reports `worktree-link-failed` or the link verb answers `error`

**Symptom**: Install finishes the other steps, but Step 7.7 ends with `worktree-link-failed`, or the core worktree-links verb replies with `error` and the venv is not recorded for job worktrees.

**Likely cause**: Two separate causes. `worktree-link-failed` means `pyproject.toml` at the repo root is not valid TOML, so the venv location cannot be read. An `error` reply from the verb means the core `daemon.git.worktree_links` setting is not a list, or `daemon.git` is not an object. In both cases nothing was written.

**Fix**: For `worktree-link-failed`, fix `pyproject.toml` and re-run `/lazy-python.install`. For the `error` reply, the install documents a manual fallback: make `daemon.git.worktree_links` in `.claude/lazy.settings.json` a list of repo-relative paths (and `daemon.git` an object), then re-run `/lazy-python.install`. `/lazy-python.audit` check 14 confirms the result.

---

## `/lazy-python.audit` `check15` reports `WARN` — overlay still at the legacy path

**Symptom**: Check 15 shows `WARN` naming a topic (`coding`, `documenting`, `testing` or `checking`) whose overlay still sits at `docs/guidelines/<topic>_guidelines.md`.

**Likely cause**: Nothing reads the legacy path. The writer agents, the rules, check 7 and the guideline review read only `docs/guidelines/python/`.

**Fix**: Run `/lazy-core.migrate` when the message says the migration can settle it. When both files of a topic carry real content, merge what matters into `docs/guidelines/python/<topic>_guidelines.md` and delete the legacy file. A legacy path that is not a regular file needs fixing by hand.

---

## `/lazy-python.audit` `check16` or `check17` reports `WARN` — expert or agent tier missing

**Symptom**: Check 16 says the `python.code-reviewer` expert is not registered in `.claude/lazy.settings.json`, or that its managed fields hold another value. Check 17 says an agent of this plugin has no model tier.

**Likely cause**: Install Step 7.6 registers the expert and Step 7.5 seeds the agent model tiers. Either install has not run since the plugin gained them, or the entry was changed away from what the plugin ships. For check 17, a message about the core verb means `lazycortex-core` could not be reached, or its verb did not answer within 30 seconds.

**Fix**: Run `/lazy-python.install`. If check 17 names the core verb, install or enable `lazycortex-core` first, then run `/lazy-python.install`. A settings file that cannot be read has to be repaired by hand.

---

## `/lazy-python.audit` `check18` reports `WARN` — `.venv` is not git-ignored

**Symptom**: Check 18 shows `WARN` about `.gitignore`.

**Likely cause**: `.gitignore` has no line of its own ignoring `.venv` or `/.venv`. A directory-only `.venv/` does not count, because a job worktree receives the venv as a symbolic link, which a directory-only pattern does not ignore.

**Fix**: Run `/lazy-python.install`; it appends the line and rewrites a directory-only one. A `.gitignore` that is not UTF-8 text has to be fixed by hand.

---

## `/lazy-python.audit` `check19` reports `FAIL` — `python.env_source` names no file

**Symptom**: Check 19 shows `FAIL`, and every `chk-py` and `tst-py` run aborts before any checker or test starts.

**Likely cause**: `python.env_source` in `.claude/lazy.settings.json` names a bootstrap script that is not a file. A relative path is resolved from the directory holding the settings file. An absent or blank key is fine.

**Fix**: Fix the path or remove the key — re-running `/lazy-python.install` Step 7 lets you pick the project's bootstrap script again when more than one candidate exists. A settings file that cannot be read has to be fixed by hand.

---

## `/lazy-python.audit` `check21` reports `WARN` — seeded checker keys missing

**Symptom**: Check 21 shows `WARN` naming a checker section or a key inside one that is missing from `pyproject.toml`. A `FAIL` says the plugin's own defaults file is unreadable.

**Likely cause**: Install seeds every key of each `[tool.<section>]` from the plugin's defaults and never changes a value you set. An absent key means the checker runs on its built-in default, and a later change of the shipped default would reach the project unseen.

**Fix**: Run `/lazy-python.install`; it merges the missing keys and leaves your values. For a `pyproject.toml` that is not valid TOML, or a `tool` that is not a table, fix the file by hand. For the `FAIL`, update or reinstall the lazycortex-python plugin.

---

## `/lazy-python.audit` `check22` reports `INFO` — per-user wrappers missing or stale

**Symptom**: Check 22 shows `INFO` saying one of `~/.local/bin/cfg-py`, `chk-py`, `tst-py`, `prf-py` is missing, differs from the shipped one, or is not executable.

**Likely cause**: Those home-directory copies belong to one user and sit outside the repository; the repository's own `cli/` wrappers work without them, so this never rises above `INFO`.

**Fix**: No action is needed. To get bare `cfg-py` / `chk-py` / `tst-py` / `prf-py` commands, run `/lazy-python.install`, which deploys them.

---

## `/lazy-python.audit` `check24` reports `WARN` — overlay `overrides` marker is stale or unchecked

**Symptom**: Check 24 shows `WARN`. It either lists `overrides` markers that do not name exactly one canon heading (with the overlay, its section, the named text and the canon), or says that not every overlay link could be checked, or that `lazycortex-core` could not be asked which links are stale.

**Likely cause**: A `<!-- overrides: <heading> -->` marker in an overlay under `docs/guidelines/python/` names the canon section that the overlay section changes. The marker is stale when the canon has no such heading, or repeats it. The other two messages mean that the question stayed open: an overlay, a canon file or a plugin manifest could not be read, or the core plugin is missing, too old to answer, or refused.

**Fix**: For a stale marker, edit the overlay yourself and name one canon heading. When the canon repeats the heading, add the enclosing headings, outermost first, joined by ` > `, as in `Classes > General Rules`. For an unreadable file, repair it by hand if it is your project's, else update or reinstall `lazycortex-python`. For an unreachable core, install or enable `lazycortex-core`, then run `/lazy-python.install`. Re-run `/lazy-python.audit` to confirm.

---

## `/lazy-python.check-style` Step 2 reports `listing-failed`

**Symptom**: `/lazy-python.check-style` stops at Step 2 with `listing-failed` and never builds the list of files to review.

**Likely cause**: The skill lists the changed Python files through git. The directory is not a git repository, or `git` is not on `PATH`.

**Fix**: Run it from inside a git checkout with `git` available, or pass the files to review explicitly.

---

## `chk-py` reports clean but `/lazy-python.check-style` still finds issues

**Symptom**: Step 4 of `/lazy-python.check-style` shows no `chk-py` violations, but Step 3 (manual review) already recorded issues — or the user can see obvious style problems that the checker did not flag.

**Likely cause**: The automated checkers cover syntactic and type-level rules; they do not enforce semantic docstring quality, contract consistency (docstring vs. signature drift), guard-clause presence, method ordering, or comment preservation. A clean `chk-py` run does not mean the file is review-complete.

**Fix**: This is expected behaviour. The manual review in Step 3 is mandatory precisely because the checkers have this gap. Work through the manual-review categories (docstring quality, contract consistency, guard clauses, method organization, naming, comment preservation) and apply targeted fixes via Step 5 before treating the file as done.

---

## `/lazy-python.check-style` Step 5 stops and asks before editing a test file

**Symptom**: During the fix pass, the skill pauses and asks via `AskUserQuestion` whether it may edit a file under `tests/**`, naming the specific file.

**Likely cause**: A fix for a violation found in Step 3 or Step 4 would weaken a test with no ground the always-loaded `lazy-python.failing-tests` rule names, or would change what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts. A strengthening, or a change that leaves behaviour identical, is applied without asking.

**Fix**: This is correct behaviour, not a bug. Answer `edit-test` to apply the fix for this run only, or `keep-test` to leave the test untouched. With `keep-test`, the code is fixed only where it broke a contract still in force, and the issue otherwise stays in the Step 6 remaining list. Code is never bent back to match an outdated test.

---

## `/lazy-python.check-style` Step 6 still reports violations after fixes landed

**Symptom**: After Step 5 applied targeted fixes, the re-verify pass in Step 6 reports that violations remain. The skill surfaces the remaining list and asks how to proceed rather than looping. The re-verify pass runs `chk-py all` per file and over the whole project, then `tst-py <module>` for each module the edits touched, so a failing test counts as a remaining issue too.

**Likely cause**: The fix was targeted at a single file or line, but the violation spans multiple files (a removed public API, a broken import chain, a cross-file type reference) or the canon rule was misread and the fix introduced a different issue.

**Fix**: Read the remaining violation list carefully. If the issue is cross-file, run `chk-py all -q` manually to see the full picture and address each file in turn. If the violation is a misread rule, consult `${CLAUDE_PLUGIN_ROOT}/references/lazy-python.coding-guidelines.md` for the canonical wording before re-applying the fix.

---

## `lazy-python.docstring-writer` Step 6 reports `chk-py` violations after writing

**Symptom**: After the agent writes or fixes docstrings, its Step 6 verification run of `chk-py all <file>.py -q` reports violations — typically line-length errors (exceeding 117 characters) or indentation issues inside the newly written docstring blocks.

**Likely cause**: The generated docstring text exceeded the 117-character line limit, or a section body was indented at the wrong depth. These are syntactic violations the agent should have caught in its Step 5 self-check but may have missed on long prose lines.

**Fix**: The agent will apply targeted fixes in Step 6 and re-run the check. If violations persist, the agent reports them and stops. You can re-dispatch `lazy-python.docstring-writer` against the specific file, or run `/lazy-python.check-style` to perform the full review loop — Step 4 will surface the remaining violations and Step 5 will fix them.

---

## `lazy-python.test-writer` leaves a test method empty under a `TODO:` comment

**Symptom**: A method you expected to see tested has either no test at all or an empty test method with only a `# TODO:` comment naming the stub it waits for. The agent's report does not flag it as a failure.

**Likely cause**: The target method's body is a placeholder under a `# TODO:` comment. The agent writes no test asserting a placeholder value, because such a test would pin down behaviour that is about to be replaced. A test method that has to exist anyway stays empty, with the `TODO:` comment naming the stub.

**Fix**: Implement the method, then re-dispatch `lazy-python.test-writer` against it so it derives a real test from the finished behaviour. Do not ask it to assert the placeholder.

---

## `lazy-python.test-writer` uses a `<YourBaseTest>` placeholder as the test base class

**Symptom**: The tests the agent wrote inherit from a literal `<YourBaseTest>` placeholder instead of a real base class, and its report says the project names no base-class mapping for the class's category.

**Likely cause**: The agent picks the test base class from the project's own mapping of production-class categories (plain classes, subclasses of a shared framework base, and so on) to base classes. That mapping lives in the project's testing overlay (`docs/guidelines/python/testing_guidelines.md`) or the `## Testing` section of the project's `CLAUDE.md`. When neither names a base class for the category, the agent does not invent one: it uses the placeholder and says so in the report.

**Fix**: Declare the mapping for that category in the testing overlay or in the `## Testing` section of `CLAUDE.md`, then re-dispatch `lazy-python.test-writer` against the class. Until the mapping exists, replace the placeholder with the base class your project uses before running `tst-py`.

---

## `lazy-python.docstring-writer` compresses a Summary or Scope instead of extending it

**Symptom**: You asked for a docstring to cover a new field, case, or measure, but the agent left the Scope sentence short (or shortened it) rather than adding a clause for the new item.

**Likely cause**: The docstring canon forbids inventory in Summary and Scope: a sentence that walks through the measures, fields, axes, or cases the body handles one by one. The agent's Step 5 self-check (nine points) flags a Scope with four or more parallel how/whether/what clauses, or one that would need a new clause whenever an item is added, and rewrites it to name the kind of answer. The individual items belong in the `Attributes:` section and the methods' own docstrings.

**Fix**: This is expected behaviour. Put the new item in `Attributes:` or in the relevant method's docstring rather than in the Scope sentence. An existing inventory is compressed, never appended to.

---

## `lazy-python.test-writer` finishes as blocked with a test left red

**Symptom**: After `lazy-python.test-writer` finishes, its report ends with `Status: blocked` instead of `Status: done`, and `tst-py <module> -q` shows one or more of the new tests failing. The report names each failing test together with the divergence it found. The test carries no `skip`, `skipif`, or `xfail` marker.

**Likely cause**: A test correctly reflects documented behaviour (what the class's docstring promises, or what a `Contract:` / `Domain(…):` / `opt:` marker states) but fails against the current implementation. The agent follows the Golden Rule: it does not alter the test to match a possibly buggy implementation, it does not delete the test, and it does not mute it with a `skip` or `xfail` marker — the `lazy-python.failing-tests` rule forbids those markers without the operator's explicit yes. It leaves the test red on purpose, names the divergence in the report, and finishes as blocked rather than done. Its checker step reports `<N>-left-red` for the same reason.

**Fix**: The red test is a bug report, not a broken test. Investigate the production class: either the implementation has a defect (fix the code), or the docstring/marker overstates what the class actually does (update the docstring via `lazy-python.docstring-writer`, or the marker via `lazy-python.domain-writer` / `lazy-python.contract-writer`, to reflect the real contract, then revisit the test). Once the code is fixed, the test passes with no further change to the test file. Do not add a `skip` or `xfail` marker, and do not weaken the assertion, while the divergence still stands — unless you decide so yourself and say so explicitly.

---

## `/lazy-python.knowledge-sweep` is gone

**Symptom**: `/lazy-python.knowledge-sweep` is not found, or an older note or habit still points at it for filing `Domain(unfiled):` blocks or building the domain-groups dictionary.

**Likely cause**: The knowledge sweep and the dictionary check moved to the wiki plugin. This plugin no longer ships a sweep skill; it now serves as the Python language provider, and the sweep asks it for the knowledge blocks in your Python sources through its `knowledge-blocks` verb.

**Fix**: Run `/lazy-wiki.knowledge-sweep` instead. For any sweep failure — a `refused` verb, a step that does not commit, a missing dictionary — read the failure modes in that skill. If the refusal is `provider_failed` and names this plugin, run `/lazy-python.audit` and fix what it reports, then re-run the sweep; nothing was written.

---

## `Domain(unfiled):` blocks keep appearing after a sweep or a direct `lazy-python.domain-writer` dispatch

**Symptom**: After running `/lazy-wiki.knowledge-sweep` or dispatching `lazy-python.domain-writer` directly, one or more blocks land under (or stay under) the reserved `Domain(unfiled):` group instead of a real one.

**Likely cause**: `Domain(unfiled):` is the parking group the agent uses whenever no listed group in the domain-groups dictionary fits the concept it just documented — it never invents a permanent group on its own. This is the expected outcome when the dictionary doesn't yet cover that subject area, not a defect in the write itself.

**Fix**: The agent's report names the candidate group and a one-line gloss for each parked block. Add the candidate to the dictionary, renaming it if you prefer — by hand, or by re-running `/lazy-wiki.knowledge-sweep`, whose Step 2 walks parked blocks, clusters them, and writes the groups it settles on for exactly this case — then re-dispatch `lazy-python.domain-writer` with `refile=true` against the affected file so it re-picks the group for the now-fileable blocks. A block that still matches nothing after the dictionary grows stays parked; `/lazy-wiki.audit` (see above) keeps flagging it until it's filed.

---

## `lazy-python.domain-writer` or `lazy-python.contract-writer` won't touch a block I asked it to change

**Symptom**: Dispatching either agent to update an existing `Domain(…)` or `Contract:` block leaves the block's text unchanged, even though the dispatch described a change.

**Likely cause**: Both agents enforce a hard rule: neither ever removes or alters an existing block without the dispatch prompt explicitly approving that exact block. A vague dispatch ("update the domain comments in this file") does not name a specific block, so the agent has nothing it is authorized to rewrite.

**Fix**: Name the exact block — the symbol it sits on, or the concept/guarantee it states — and describe what changed. For `lazy-python.domain-writer`, the one standing exception is refile mode (`refile=true`), which authorizes rewriting the header (group) line — never the body — of already-parked or `rename=`-named blocks; it does not license rewording an existing block's text.

---

## `lazy-python.contract-writer` refuses to formalize the guarantee I asked for

**Symptom**: Dispatching `lazy-python.contract-writer` against a method or class produces no new `Contract:` block, and the agent's report names the requested guarantee as out of scope.

**Likely cause**: The agent judges every requested guarantee against the canon's significance test before writing anything: would calling code build on it, and could a plausible change silently break it. A block with any of five hollow signs is not written, and the report records `declined-hollow: <name> — <sign>`. The signs are: it restates the docstring's summary line, the signature, or a type hint; it describes how the code is built rather than what is promised (an internal step, a data structure, a call sequence); any correct implementation satisfies it; it copies the base class's or interface's contract verbatim; or it sits on a private helper. Presentation details (exact message text, log lines, formatting) usually fail the first or second sign — they are only contractable when a caller demonstrably parses the string programmatically, and even then the contract names the parsed structure, not the prose. The agent judges the guarantee against the code alone: a nearby comment or docstring is never a reason to skip a real guarantee, and it is never a reason to write a hollow one.

**Fix**: This is expected behaviour, not a bug — writing a contract for one of these would violate the plugin's own documenting canon. If the guarantee is genuinely caller-visible (a return value's shape, a side effect, an invariant that must survive refactoring), re-describe it in those terms in the dispatch. If it records a fork with a reason ("X is not done here because Y does it"), the report names the `Decision:` marker as its destination. If it's presentation-only, it belongs in a code comment or the docstring's ordinary prose instead of a `Contract:` block.

---

## `lazy-python.contract-writer` declines a contract on a private helper

**Symptom**: Dispatching `lazy-python.contract-writer` against a leading-underscore method writes nothing, and the report lists the target as `declined-private` with a suggested destination.

**Likely cause**: The canon limits contracts to the public surface. A private helper, used only inside its own class or module and never overridden, has one reader who reads its code anyway, so a contract there only turns an implementation choice into binding law.

**Fix**: Put the guarantee where the report points. A rule callers rely on goes into the contract of the public method that exposes it, a domain rule into a `Domain(…):` block, and your own design choice into a `Decision:` marker. If subclasses actually override or call the method, it is a protected hook, and a re-dispatch after the override exists gets the contract written.

---

## `lazy-python.contract-writer` won't write a contract block on an implementation — only a synced `Guarantees` section

**Symptom**: Dispatching `lazy-python.contract-writer` against a method that overrides an interface or abstract base leaves no new `Contract:` block on the implementation — only its docstring's `Guarantees` section changes, tracing back to a guarantee stated elsewhere.

**Likely cause**: Before writing, the agent checks whether the method is declared on an interface or abstract base. When it is, the guarantee belongs on that declaration only — the implementation gets a synced `Guarantees` section (so a reader still sees the guarantee in the class the caller actually calls) but never its own copy of the `Contract:` block. Mirroring the same contract text onto both layers is exactly what the agent is built to avoid.

**Fix**: This is expected behaviour. Dispatch the agent against the interface or abstract base declaration instead if the block itself needs writing or updating; dispatch it against the implementation only when that method isn't declared elsewhere. If `lazy-python.code-reviewer` already flagged an existing mirrored block (see the next entry), the fix is to delete the implementation's copy, not to write a new one.

---

## `lazy-python.code-reviewer` reports a `WARN` for a "mirrored contract"

**Symptom**: A review finding names a `Contract:` block on an implementation as a mirror of one already on the interface or abstract base it implements, at `WARN` severity.

**Likely cause**: The reviewer's checklist treats a guarantee repeated verbatim on both an interface declaration and an implementation of the same method as redundant — the guarantee belongs on the interface, and the implementation should only trace to it through a synced `Guarantees` docstring section. This does not fire for a block that states an extra guarantee only the implementation itself adds; only an actual duplicate.

**Fix**: Drop the implementation's copy of the `Contract:` block and confirm its docstring's `Guarantees` section still states the guarantee in prose (add it if the section is missing it). If the implementation genuinely enforces something extra beyond what the interface promises, a block there is fine for that additional guarantee only — never a re-statement of the interface's.

---

## `lazy-python.code-reviewer` flags a `# guard:` marker as misplaced

**Symptom**: A review finding says a `# guard:` marker sits on the wrong branch, or that a protective branch has no marker, even though the branch exits early.

**Likely cause**: The reviewer reads `# guard:` as labelling a protective branch only: an `if` or `case` that shields the code below from an invalid, missing, or degenerate input or state, either by leaving early (`return`, `continue`, `break`, `raise`) or by repairing the state (a default for a missing value, a normalised input). A branch that carries the regular work, such as the main path, a regular outcome, an accumulation, or one branch of a dispatch, is a finding when it carries the marker, even if its body exits. A protective branch that lacks the marker is a finding too.

**Fix**: Remove the marker from branches that do regular work, and add it to branches that protect against bad input or state, including ones that repair the state rather than exit. Re-run `chk-py review` so the changed scope is judged again.

---

## `lazy-python.code-reviewer` reports a `FAIL` for a stale `opt:` assumption

**Symptom**: A review finding names an `# opt:` clause as `FAIL`-severity, citing an assumption the current change broke — even though the marked-optimization code itself (the cache, memo, or precomputed table) was not touched by the diff.

**Likely cause**: The reviewer's checklist re-reads every `opt:` clause in a file whenever the diff touches a `Contract:` block, a `Domain(…):` block, or any function body in that same file — not just the lines the `opt:` clause sits above. If the change altered something the assumption depends on (the shape of an input, a contract the cached result relies on, a domain rule the precomputed table encodes) while leaving the cache itself unchanged, the assumption is now false even though nothing about the optimization's own code moved.

**Fix**: Read the cited `opt:` clause and confirm whether the assumption still holds after the change. If it does not, either fix the optimization (invalidate the cache on the new condition, recompute the table) or rewrite the `# opt:` clause to name the assumption that is actually still true. This is not a false positive — the finding exists specifically to catch a cache silently outliving the code it was built for.

---

## `lazy-python.code-reviewer` reports a finding for a knowledge marker with no derived test

**Symptom**: A review finding cites a `Contract:`, `Domain(…):`, or `opt:` block as changed or newly added, with no matching test changed in the same diff.

**Likely cause**: The canon's *Knowledge-derived tests* rule requires each of these three block kinds to have at least one test derived from it — `lazy-python.test-writer`'s Paranoid Testing strategy covers this as three of its nine categories. The reviewer's checklist enforces the same rule on review: a changed or newly-added block whose derived test did not change alongside it is a finding, on the theory that an untested marker is a claim nobody verified. This only fires against the touched region of a changed file — a pre-existing untested block elsewhere is not review debt.

**Fix**: Add or update the test that exercises the cited block — for a `Contract:`, a test of the guarantee it states; for a `Domain(…):`, a test whose expected values are worked out by hand from the block's formula, never read off the implementation; for an `opt:`, a test that violates the named assumption and confirms the result stays correct or the cache is dropped. Dispatch `lazy-python.test-writer` against the file if the whole test suite needs rebuilding, or add the targeted test by hand.

---

## Diagnostic flowchart

### Audit check failures

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  failedCheck{"Which /lazy-python.audit check failed?"}

  checkCrashFix["Read stderr, confirm the check name, rerun /lazy-python.audit"]
  driftFix["Rerun /lazy-python.install"]
  brokenPointerFix["Rerun /lazy-python.install, file an issue if it persists"]
  artifactMissingFix["/plugin update lazycortex-python@lazycortex"]
  placeholderFix["Rerun /lazy-python.install to redeploy the wrappers"]
  invalidJsonFix["/plugin update lazycortex-python@lazycortex"]
  venvDegradedFix["Run cfg-py"]
  staleOverridesFix["Fix the marker in the overlay by hand"]
  domainGroupsFix["/lazy-wiki.audit, then /lazy-wiki.knowledge-sweep"]

  failedCheck -->|check-crash| checkCrashFix
  failedCheck -->|check1 drift| driftFix
  failedCheck -->|check2 broken-pointer| brokenPointerFix
  failedCheck -->|check3 artifact-missing| artifactMissingFix
  failedCheck -->|check4 placeholder| placeholderFix
  failedCheck -->|check10 invalid-json| invalidJsonFix
  failedCheck -->|check11 venv-degraded| venvDegradedFix
  failedCheck -->|check24 stale overrides marker| staleOverridesFix
  failedCheck -->|domain-groups-dictionary-missing| domainGroupsFix

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class failedCheck guard
  class checkCrashFix success
  class driftFix success
  class brokenPointerFix success
  class artifactMissingFix success
  class placeholderFix success
  class invalidJsonFix success
  class venvDegradedFix success
  class staleOverridesFix success
  class domainGroupsFix success
```

### Check-style and pcf failures

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  whichFailure{"Which failure?"}
  checkStyleStep{"Which check-style step failed?"}
  pcfNewViolations{"What new violation after upgrade?"}

  fixStep3["Fix: resolve the step 3 manual-vs-chk mismatch"]
  fixStep5["Fix: repair the step 5 test gate"]
  fixStep6["Fix: clear the step 6 violations that persist"]
  fixDocstrings["Fix: declare extra_docstring_sections, d2_exempt_marker_attrs, private_name_allowlist in [tool.pcf]"]
  fixLanguage["Fix: translate, set allowed_languages in [tool.pcf], or add a # waiver:"]
  fixPackage["Fix: declare project_package explicitly in [tool.pcf]"]

  whichFailure -->|check-style| checkStyleStep
  whichFailure -->|pcf| pcfNewViolations

  checkStyleStep -->|step3-manual-vs-chk| fixStep3
  checkStyleStep -->|step5-test-gate| fixStep5
  checkStyleStep -->|step6-violations-persist| fixStep6

  pcfNewViolations -->|D2/D5/D7/D9 fire on passing docstrings| fixDocstrings
  pcfNewViolations -->|check_language flags comments or docstrings| fixLanguage
  pcfNewViolations -->|project_package resolves to nothing| fixPackage

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class whichFailure guard
  class checkStyleStep guard
  class pcfNewViolations guard
  class fixStep3 success
  class fixStep5 success
  class fixStep6 success
  class fixDocstrings success
  class fixLanguage success
  class fixPackage success
```

### Review failures

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  reviewFailureCause{"Which chk-py review failure?"}

  runReviewDispatch["Fix: dispatch chk-py review on its own, mandatory at the end of a planned-work cycle"]
  fixBaseRef["Fix: fetch the ref or use git merge-base for --base"]
  fixCodeRerun["Fix: fix the code and re-run, the new scope key re-manifests"]

  reviewFailureCause -->|chk-py all no longer runs review, left chk-py all as of 4.0.0| runReviewDispatch
  reviewFailureCause -->|base ref unresolvable, typo'd or unfetched --base ref| fixBaseRef
  reviewFailureCause -->|render still fails with FAIL finding| fixCodeRerun

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class reviewFailureCause guard
  class runReviewDispatch success
  class fixBaseRef success
  class fixCodeRerun success
```

### Writer failures

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  writerChoice{"Which writer failed?"}
  testWriterSymptom{"Which test-writer failure?"}

  docstringChkViolations["step6-chk-violations<br/>Fix: resolve the violations chk reports"]
  testMismatchFlagged["step6-mismatch-flagged<br/>The red test is a bug report<br/>Fix the production code or the docstring / marker that overstates it<br/>Never weaken, skip or xfail the test"]
  testLeftRed["step7-left-red<br/>The red test is a bug report<br/>Fix the production code or the docstring / marker that overstates it<br/>Never weaken, skip or xfail the test"]

  writerChoice -->|docstring-writer| docstringChkViolations
  writerChoice -->|test-writer| testWriterSymptom
  testWriterSymptom -->|step6-mismatch-flagged| testMismatchFlagged
  testWriterSymptom -->|step7-left-red| testLeftRed

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class writerChoice,testWriterSymptom guard
  class docstringChkViolations,testMismatchFlagged,testLeftRed success
```
