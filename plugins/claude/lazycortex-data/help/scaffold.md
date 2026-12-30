---
chapter_type: block
summary: "Install syncs one starter template per data format into .claude/templates/data/ and registers it, so a new data file starts from the canon's skeleton."
diagram_spec:
  anchor: "How a template reaches a new file"
  request: "Flow showing /lazy-data.install syncing the six format templates into .claude/templates/data/ and registering their globs with lazy-core.scaffold, then a new data file matching a glob being started from its template"
source_skills:
  - data/yaml-template.yaml
  - data/toml-template.toml
  - data/json-template.json
  - data/jsonc-template.jsonc
  - data/json5-template.json5
  - data/jsonl-template.jsonl
  - data/scaffold.entries.json
last_regen: 2026-12-30
source_sha: 3a9c67460f2c9c5f69c8927e4439e20a61383492
surface_sha: 57fe27e04448d87049ab32d39be827f725177fb49cad84b2ce9d835679499342
code_sha: 197f017dc1fa60bd394a2bc8ec35181cf8299e37cede623c321b572223de94ee
---

# Scaffold

A new data file is easiest to get right when it starts from the right shape. This block gives every data format the plugin covers a small starter template, so a YAML, TOML, JSON (including `.webmanifest`), JSONC, JSON5 or JSON Lines file begins with the structure the canon expects instead of an empty buffer. You do not run anything to use it: after install, creating a file whose name matches a registered pattern starts from the template for that format.

## What's in this block

**The templates.** Six skeleton files ship with the plugin, one per format. Each is deliberately tiny.

- `yaml-template.yaml` serves `.yaml` and `.yml` files. It holds a purpose comment on the first line and a single `name: example` key.
- `toml-template.toml` serves `.toml` files. It holds the same purpose comment and a single `name = "example"` key.
- `jsonc-template.jsonc` serves `.jsonc` files. It holds the purpose comment in `//` form above an object with one `name` key.
- `json5-template.json5` serves `.json5` files. It has the same shape as the JSONC template.
- `json-template.json` serves `.json` and `.webmanifest` files. It is an empty object, because plain JSON has no comments, so there is no place for a purpose comment.
- `jsonl-template.jsonl` serves `.jsonl` files. It is a single empty object on one line, the shape of one JSON Lines record.

In the formats that have comments, the first line is a placeholder purpose comment. It shows where the canon wants the file's purpose stated; replace it with what the file is for, and replace the `name` key with your real content.

**The registration list.** `scaffold.entries.json` is the plugin's list of which file patterns each template serves: `**/*.yaml` and `**/*.yml` for the YAML template, `**/*.json` and `**/*.webmanifest` for the JSON template, and one `**/*.<extension>` pattern for each of the other four. It is what install hands to `lazy-core.scaffold` so the templates are registered under the plugin's own key.

## How they work together

`/lazy-data.install` does the wiring in its scaffold step. It copies the six templates into `.claude/templates/data/` in your project (in your home directory when the plugin is enabled for your user) and registers the patterns from the list with `lazy-core.scaffold`. After that, a new file whose path matches a pattern is composed from the template for its format first, and you edit from there.

The step reports one line per template with a copy state, then the registry outcome:

- `installed` — the template was absent and is now copied.
- `unchanged` — the copy is byte-identical to the shipped one; nothing was written.
- `refreshed` — the copy differed and was overwritten from the shipped source.
- `protected` — you registered that template path as your own, under the scaffold registry's `_local` key, so install left your file alone.
- `failed` — the file could not be written, for example because the filesystem refused it, or the write did not verify.

After the per-template lines comes the registry outcome, one of `registered`, `unchanged`, `created-and-registered`, `none`, `collision` or `error`. The step has succeeded only when that outcome is printed.

The templates belong to the plugin. Install overwrites a differing copy without asking, so do not tailor them in place: a change there is lost on the next install. The one exception is a template path registered under `_local`, which install reports as `protected`. Project-specific rules for how your data files should look belong in the overlays under `docs/guidelines/data/`, which install scaffolds as stubs and never overwrites.

Re-run `/lazy-data.install` whenever a template is missing or stale, for example after a plugin update. It is idempotent and asks nothing. `/lazy-data.audit` has a check on this block (the scaffold registry entries): it passes when the registry carries the plugin's key, every template path from the list stands under it, and each template file exists. It does not compare the file patterns registered for those paths. A missing registry file, key, entry or template file shows as a warning, and the route it names is a re-run of `/lazy-data.install`. A scaffold registry file that cannot be read as a registry is a failure that you fix by hand, because that file holds your own entries.

If a template step exits with a write that did not verify, a file under `.claude/templates/data/` is write-protected. Unlock it and re-run install.

## Where this fits

The scaffold block is the starting point of the file's life; the rest of the plugin keeps it in shape afterwards. The comment conventions the placeholder purpose comment follows are in the discipline chapter, the `chk-data` checks that hold the finished file to the canon are in the checkers chapter, and the hook that checks every edit as it happens is in the hook chapter. Install and audit, which sync the templates and verify the registration, are described in the install-and-audit chapter.

## How a template reaches a new file

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runInstall["/lazy-data.install runs"]
  syncTemplates["Sync six format templates into .claude/templates/data/"]
  registerGlobs["Register template globs with lazy-core.scaffold"]
  startNewDataFile["New data file is started"]
  matchGlob{"Path matches a registered glob?"}
  readTemplate["Read the matching template"]
  startFromTemplate["File started from its template"]
  composeWithoutTemplate["Compose file without a template"]

  runInstall -->|copy templates| syncTemplates
  syncTemplates -->|add globs| registerGlobs
  registerGlobs -->|globs in registry| startNewDataFile
  startNewDataFile -->|check path| matchGlob
  matchGlob -->|match| readTemplate
  matchGlob -->|no match| composeWithoutTemplate
  readTemplate -->|start from it| startFromTemplate

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class runInstall entry
  class startNewDataFile entry
  class matchGlob guard
  class syncTemplates action
  class registerGlobs action
  class readTemplate action
  class composeWithoutTemplate action
  class startFromTemplate success
```
