---
chapter_type: block
summary: "Canonical Python file skeletons — python-template.py for regular files, init-template.py for __init__.py — installed via /lazy-python.install Step 6."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the templates reach your project"
  request: "Flow showing python-template.py, init-template.py, and scaffold.entries.json shipping from the plugin, scaffold-sync copying both templates into .claude/templates/python/ in the consumer project, and the lazy-core.scaffold rule matching a new *.py file against python-template.py or, when the file is an __init__.py, against init-template.py instead (the more specific glob wins)"
source_skills:
  - python/python-template.py
  - python/init-template.py
  - python/scaffold.entries.json
  - lazy-python.install
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 55f9a14ef58031d2f11c0cb328e8929cf1e6bac5d2014d64e001515997ec5119
code_sha: 9eec0fd5a475f596813df25839d3e0ba5f0ca8de23e0775645d957ea9e65353a
---
# Python file scaffold

Every Python file Claude composes starts from the same canonical skeleton rather than from the model's session memory. The scaffold block ships two template files and a manifest that `/lazy-python.install` copies into your project during Step 6 and registers with `lazy-core.scaffold`. From that point on, any new `*.py` file Claude creates begins from the project-local copy of the matching template — a regular module gets the correct import order and `TYPE_CHECKING` guard, with the module-docstring slot left open for a file that defines no classes, while a new `__init__.py` gets the package-docstring shape instead, with either export layout documented. The scaffold rule always picks the more specific template when both globs could match.

## What's in this block

**`python-template.py`** is the canonical module skeleton for regular source files. It encodes the conventions from `lazy-python.coding-guidelines.md` sections "Module Structure" and "Import Organization" directly into a starting shape: a `from __future__ import annotations` declaration, the import blocks in canonical order (typing, stdlib, third-party, local project, and the `TYPE_CHECKING`-guarded block for deferred annotations), a comment slot for module-level constants and TypeVars, and a separator-commented example class stub. The authoring note at the top states the template's own shape: a file that defines classes opens without a module docstring because each class documents itself, while a file that defines none — a CLI entry point, a worker script — may open with one in the same spot; `__init__.py` always carries one, scaffolded separately from `init-template.py`. That note is stricter than the canon, which requires a module docstring in `__init__.py` and permits one in any other module, so under the canon a module that defines classes may carry one too. The same note instructs Claude to replace all placeholder markers and strip the scaffolding comment before adding real content.

**`init-template.py`** is the dedicated skeleton for `__init__.py` files. It encodes the canon's `__init__.py` File Patterns section: a module-level package docstring with a one-sentence summary and an optional one-to-three-sentence description of the package's role and member pattern, followed by `from __future__ import annotations` and a starting import block written in the wildcard layout (`from .submodule import *`). The template documents a second layout in its authoring note: each name imported explicitly from the submodule and listed in `__all__`, placed two blank lines under the imports. Which layout a package uses is the project's call — the template tells Claude to use a layout that the `init_export_style` setting lists (a list drawn from `"wildcard"` and `"explicit"`, in the `[tool.pcf]` section of `pyproject.toml`), and, with no such setting, the layout the package's neighbours already use. The authoring note also tells Claude to replace the placeholders, omit empty sections entirely, and remove the note itself. It also states that the package docstring never enumerates the package's submodules, subpackages, or classes by name — the import chain is the inventory — and that a docstring is required in `__init__.py` but optional in other modules, so a regular source file that defines classes still scaffolds from `python-template.py` without one.

**`scaffold.entries.json`** is the manifest that tells the sync exactly what to install and how. It declares two entries under a `templates` key: `.claude/templates/python/python-template.py` mapped to the glob `**/*.py`, and `.claude/templates/python/init-template.py` mapped to the more specific glob `**/__init__.py`. When `/lazy-python.install` Step 6 runs the core `scaffold sync-plugin` verb, the sync reads this manifest, copies both templates to their consumer-local paths, and upserts a `lazycortex-python` key in the project's scaffold registry, `.claude/scaffold.registry.json` — so the scaffold rule fires on every new `.py` file you compose and resolves to the right template.

## How they work together

The three members are a template-pair-and-manifest set that do nothing in isolation inside the plugin but become active once they land in your project. When you run `/lazy-python.install`, Step 6 runs the core `scaffold sync-plugin` verb with the plugin's resolved install path and detected scope, asking you nothing. The sync reads `scaffold.entries.json` to discover what to install, copies `python-template.py` and `init-template.py` into `.claude/templates/python/` in your project, and upserts the template-to-glob mapping in your scaffold registry, `.claude/scaffold.registry.json`, under the `lazycortex-python` key. The `_local` key and any existing `lazycortex-core` key in that registry keep their entries unchanged — the upsert is surgical.

After the install, the scaffold rule is live and matches on two globs at once. The next time Claude composes any new `.py` file in your project, `lazy-core.scaffold` checks the filename first: an `__init__.py` matches the more specific `**/__init__.py` glob and starts from `init-template.py`, picking up the package-docstring shape; every other new `.py` file matches the broader `**/*.py` glob and starts from `python-template.py`. Either way the import order, the `from __future__ import annotations` line, and the file's canonical shape are in place before a single line of real code is written. Claude's task becomes filling in the blanks rather than reconstructing conventions from memory.

Both templates are install-managed mirrors, not consumer-owned config: the plugin owns their bytes end to end. If the plugin updates a template, re-running `/lazy-python.install` runs Step 6 again, and the sync byte-compares your consumer-local copy against the shipped source — `unchanged` when they match, `refreshed` when it overwrites a stale copy (a first copy reports `installed`). Install prints one line per template with its state, then the registry outcome (`registered`, `unchanged`, `created-and-registered`, `none`, `collision`, or `error`). Besides `installed`, `unchanged` and `refreshed`, a template can report `protected` or `failed`; `failed` means the write did not verify on re-read, and the sync exits with code 3 and names the template, so re-run the install after fixing whatever blocked the write. The install report always carries the sync's own reply — a sync line with no registry outcome behind it means the step did not complete. There is no merge step and no preserved local edit; a copy that differs from the shipped source is treated as stale, not as a customisation, and is overwritten silently.

## Common adjustments

Do not hand-edit `.claude/templates/python/python-template.py` or `init-template.py` directly expecting the change to stick — as install-managed mirrors, both are overwritten the next time `/lazy-python.install` runs and finds them diverged from the shipped source. If you want different starting content, author your own template file and register it as a `_local` entry by running `/lazy-core.scaffold-local` instead of editing the scaffold registry by hand: a `_local` entry wins over the plugin's `lazycortex-python` entry at equal glob specificity, and the sync never touches `_local` entries on any re-run. Use this to add project-specific header comments, swap the example class for a base class from your own codebase, or adjust the package-docstring shape `init-template.py` expects. To make the style check enforce one export layout rather than only guide the template, set `init_export_style` as described in the checkers chapter; the template itself needs no edit for that.

The globs the plugin registers are intentionally broad (`**/*.py` and `**/__init__.py`). If you want your own template only in a subtree, register a `_local` entry with a narrower glob through `/lazy-core.scaffold-local`, under a group name other than `python`, which belongs to the plugin. Of two matching globs, the one with more wildcard-free path segments wins; on a tie, the one with more literal (non-wildcard) characters; on a further tie, the `_local` entry. A `_local` entry for `src/**/*.py` therefore covers the regular modules under `src/`, but not the `__init__.py` files there: they still start from the plugin's `**/__init__.py` template, because that glob has as many wildcard-free segments and more literal characters. To override those too, register a `_local` entry with a narrower glob such as `src/**/__init__.py`. The plugin's own entries stay as the install wrote them and are refreshed by every re-run.

## Where this fits

The templates cover only the starting shape of a file. The rules behind that shape live in the plugin's guideline canon, and your project's own deltas to it live in the overlay stubs that `/lazy-python.install` Step 5 creates under `docs/guidelines/python/` (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`). The overlay is read after the canon and wins on conflict, and an existing overlay file is never touched by a re-run. Both templates and the overlay are written by the same install run, but they are separate mechanisms: the templates are install-managed mirrors that get overwritten, while the overlay files are yours.
## How the templates reach your project

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  pluginShipsPythonTemplate[Plugin ships python-template.py]
  pluginShipsInitTemplate[Plugin ships init-template.py]
  pluginShipsScaffoldEntries[Plugin ships scaffold.entries.json]
  scaffoldSyncRuns[scaffold-sync copies templates and registry entries]
  templatesDirPopulated[.claude/templates/python/ populated in consumer project]
  newPyFileCreated["New *.py file created"]
  isInitFile{File is __init__.py?}
  matchInitTemplate[lazy-core.scaffold matches init-template.py - more specific glob wins]
  matchPythonTemplate[lazy-core.scaffold matches python-template.py]

  pluginShipsPythonTemplate -->|ships| scaffoldSyncRuns
  pluginShipsInitTemplate -->|ships| scaffoldSyncRuns
  pluginShipsScaffoldEntries -->|ships| scaffoldSyncRuns
  scaffoldSyncRuns -->|copies into| templatesDirPopulated
  newPyFileCreated -->|triggers| isInitFile
  isInitFile -->|yes| matchInitTemplate
  isInitFile -->|no| matchPythonTemplate
  templatesDirPopulated -->|enables match against| matchInitTemplate
  templatesDirPopulated -->|enables match against| matchPythonTemplate

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class pluginShipsPythonTemplate entry
  class pluginShipsInitTemplate entry
  class pluginShipsScaffoldEntries entry
  class newPyFileCreated entry
  class scaffoldSyncRuns action
  class templatesDirPopulated action
  class isInitFile guard
  class matchInitTemplate success
  class matchPythonTemplate success
```
