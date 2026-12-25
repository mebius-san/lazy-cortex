---
chapter_type: block
summary: "Bootstrap data-file checking in a project with /lazy-data.install and verify the wiring with the read-only /lazy-data.audit."
diagram_spec:
  - anchor: "Install steps"
    request: "Flow of /lazy-data.install through its nine ordered steps, then the report."
    kind_hint: flow
  - anchor: "Audit checks 1 to 7"
    request: "Flow of /lazy-data.audit through the first seven of its thirteen read-only checks, in order: Check 1 Rule mirror integrity, Check 2 References resolve, Check 3 Artifacts present, Check 4 Wrappers deployed, Check 7 Overlay stub headers, Check 8 Scaffold registry entries, Check 10 Edit hook manifest; each check routes a WARN or FAIL to a re-run of /lazy-data.install."
    kind_hint: flow
  - anchor: "Audit checks 8 to 13 and the report"
    request: "Flow of /lazy-data.audit through the last six of its thirteen read-only checks, in order: Check 12 yamllint installed, Check 16 Code-reviewer expert registered, Check 17 Agent model tiers, Check 21 Seeded checker settings present, Check 22 Per-user command wrappers, Check 23 Checker settings valid, then the report with one line per check and the summary of the highest severity; each check routes a WARN or FAIL to a re-run of /lazy-data.install."
    kind_hint: flow
source_skills:
  - lazy-data.install
  - lazy-data.audit
  - data_install_phases.py
  - data_audit_checks.py
last_regen: 2026-12-25
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 27aca4cd2ed105ee05426fe617a200f8790a6aef01268b57d9b77aef4bd2c75d
---

# Install and audit

Data-file checking only works when several small things are all in place: the rules that load on every YAML, JSON and TOML file, the `chk-data` wrapper, a pinned yamllint, the overlay stubs, the scaffold templates, the reviewer expert and the checker settings. This block covers the two skills that put them there and prove they are still there: `/lazy-data.install` sets everything up, `/lazy-data.audit` reads the result and tells you what is off.

## What's in this block

**`/lazy-data.install`** bootstraps the plugin in the current repository. It asks you nothing, never touches `CLAUDE.md`, and is safe to re-run after every plugin update. It works through nine ordered steps and ends with one outcome line per step:

1. Mirrors the two plugin rules, `lazy-data.style` and `lazy-data.comments`, into `.claude/rules/`.
2. Deploys the `chk-data` wrapper into `cli/`, together with the locator copy the wrapper uses to find the active plugin install at run time, so it keeps working after a plugin update. The wrapper carries no exec bit; run it as `bash ./cli/chk-data`.
3. Installs the `~/.local/bin/chk-data` launcher, which walks up from the current directory to the nearest `cli/chk-data` and runs it. If `~/.local/bin` is not on your `PATH`, the step reports a path warning; it never edits shell startup files.
4. Scaffolds the overlay stubs `yaml_guidelines.md`, `json_guidelines.md` and `toml_guidelines.md` under `docs/guidelines/data/`. A stub that already exists is left byte for byte.
5. Syncs the file templates (YAML, TOML, JSON, JSONC, JSON5, JSON Lines) into `.claude/templates/data/` and registers them with the scaffold registry, so a new data file starts from the canon's skeleton.
6. Installs the pinned yamllint with `uv tool install` when no yamllint at that version is on `PATH`. In protected mode it installs nothing and only reports. If it cannot put the program on `PATH`, `chk-data` falls back to running yamllint through `uvx`.
7. Seeds the model tiers of the plugin's agents, so the expert runtime and interactive dispatch resolve a model for each of them.
8. Registers the reviewer as the expert `data.code-reviewer` in `.claude/lazy.settings.json`, so the review phase can be dispatched from the expert runtime as well as from `chk-data review`.
9. Creates `project.toml` if it is missing and adds the keys of the `[data.dcf]` table that the table lacks. A newly added `exclude` key holds `["tests/**", "specs/**"]`, so `chk-data` leaves your test fixtures and the spec catalog in the project root out when it walks a directory. A `specs` directory deeper in the tree is still checked, and so is any file you name on the command line.

Files fall into two groups. The rule mirrors, the wrapper, the locator copy, the home launcher and the scaffold templates belong to the plugin: absent files are copied, identical ones are left alone, and different ones are overwritten from the shipped source with no question. The overlay stubs, `project.toml` and `.claude/lazy.settings.json` belong to you: install adds only what is missing. A `[data.dcf]` value you set, every other table and every comment stay as they are, and the expert entry keeps every field you set apart from the two the plugin owns (`agent` and `aspects`).

**`/lazy-data.audit`** is the read-only counterpart. It runs thirteen checks over the surface and prints one line per check with its severity (`PASS`, `INFO`, `WARN` or `FAIL`), a message, and the repair route when the finding asks for an action. It changes nothing. The check numbers have gaps on purpose: a check shared with the other language plugins keeps the number it has in all of them.

| Check | What it verifies |
|---|---|
| 1 — Rule mirror integrity | Both plugin rules are present in `.claude/rules/` and identical to the shipped ones. |
| 2 — References resolve | Every `lazy-data.*.md` file the mirrored rules name is a reference or rule the plugin ships. |
| 3 — Artifacts present | The plugin tree on this machine is complete: manifest, rules, references, agents, hook, checker files, wrapper and file templates. |
| 4 — Wrappers deployed | `cli/chk-data` exists, opens with a shebang and holds no unsubstituted placeholder; the locator copy in `cli/cortex/` equals the shipped one. |
| 7 — Overlay stub headers | Each overlay under `docs/guidelines/data/` opens with its `Project additions to <topic> guidelines` header. |
| 8 — Scaffold registry entries | The scaffold registry file `.claude/scaffold.registry.json`, read through the core plugin's `scaffold list` verb, carries the plugin's key and every template path it declares, and each template file exists under `.claude/templates/data/`. An entry under another plugin's key does not count. |
| 10 — Edit hook manifest | The plugin's `hooks/hooks.json` parses and declares the `PostToolUse` entry that runs the check-style script. |
| 12 — yamllint installed | A yamllint at the pinned version is on `PATH`. |
| 16 — Code-reviewer expert registered | The `data.code-reviewer` entry exists and its `agent` and `aspects` fields hold what the plugin ships. |
| 17 — Agent model tiers | Every agent of the plugin that the repository can dispatch has a model tier. |
| 21 — Seeded checker settings present | `[data.dcf]` carries every key install seeds. Only presence is checked, never the value. |
| 22 — Per-user command wrappers | `~/.local/bin/chk-data` is present, current and executable. Never reports above `INFO`. |
| 23 — Checker settings valid | `[data.dcf]` reads the way `chk-data` reads it: `exclude`, `allowed_languages` and `spec_link_paths` are lists of strings, every language is known, `max_line_length` is a positive integer. A missing file, table or key is valid and means the default. |

The last line of the report is a summary with the highest severity present, counting `INFO` as `PASS`. A check that reports `FAIL` is a finding, not a crash; a crash of a check is a different thing and shows as a command error to inspect.

## How they work together

Run install first, audit whenever you want proof. The two are built as a loop: almost every audit finding that asks for an action names the same repair route, a re-run of `/lazy-data.install`. Install is idempotent, so re-running it is always the safe first move: a missing rule, a stale wrapper or locator, a missing overlay stub, an unregistered scaffold template, a missing expert entry, absent model tiers and absent `[data.dcf]` keys are all repaired by it.

Reach for the audit when the surface silently isn't working: `chk-data` missing or failing to launch, a `lazy-data.*` rule absent from `.claude/rules/`, yamllint not found, the edit hook not firing, or the reviewer expert not dispatching. Reach for install when you set a repository up for the first time, after every `lazycortex-data` update, or when the audit tells you to.

A re-run of install does not change an `exclude` list you already have. If your project was set up before the spec catalog was excluded by default, run `/lazy-core.setup` after updating the plugin. Its migration step appends the catalog to the list and keeps your other entries, comments and layout. The catalog is the directory that `spec.vault_root` in `.claude/lazy.settings.json` names, or `specs` when it names none. If the list cannot be extended in place, the step names the entry for you to add by hand and stays owed until you do.

A few findings are not repaired by install, and the audit says so in the message:

- **The plugin tree is incomplete or a manifest is broken** (checks 3 and 10): update or reinstall the plugin, because the problem is on the plugin side, not in your repository.
- **A file that holds your own text cannot be read or has the wrong header** (the overlays, check 7; the scaffold registry file, check 8): fix the file by hand, because install never overwrites your files.
- **The core plugin cannot answer** (check 8 reports `WARN` because the scaffold registry cannot be read through `lazycortex-core`): install or enable the `lazycortex-core` plugin, then re-run `/lazy-data.install`.
- **`project.toml` does not parse or holds a value the checker refuses** (checks 21 and 23): fix the file by hand. Check 23 matters most, because `chk-data` exits 2 on every run until it is repaired; its message names the key, whether it is `exclude`, `allowed_languages`, `spec_link_paths` or `max_line_length`.
- **No yamllint and no `uvx` reachable** (check 12): install `uv`, then re-run install. The `dcf` phase of `chk-data` still works without yamllint; only the `yml` phase stops.

Install can also end in a state it cannot finish alone, and each step names it in its outcome:

- **Step 1 stops on a missing file under the plugin's `rules/`**: the plugin tree is incomplete. Update the plugin, then re-run.
- **Step 2 reports `failed`**: `cli/` or a file in it is not writable. Fix the permissions and re-run.
- **Step 3 reports a path warning**: put `~/.local/bin` on your `PATH`. `bash ./cli/chk-data` works meanwhile.
- **Step 5 exits with a write failure**: a template under `.claude/templates/data/` is write-protected. Unlock it and re-run.
- **Step 6 reports yamllint via `uvx` after an install attempt**: the directory `uv tool dir --bin` prints is not on `PATH`. Add it and re-run; `chk-data` works through `uvx` meanwhile.
- **Step 6 reports yamllint missing**: install `uv`, then re-run.
- **Step 7 answers that there are no entries**: the core tier table lists no agent of this plugin yet. Update `lazycortex-core`, then re-run.
- **Step 8 reports `expert-failed`**: `.claude/lazy.settings.json` is not valid JSON, or its `experts` section is not an object. Repair the file and re-run.
- **Step 9 reports `project-manual-edit`**: `project.toml` does not parse, or defines `data` or `data.dcf` as an inline table or a plain value. Make the edit the note names and re-run.

## Where this fits

Install sits at the start of every other block: the rules it mirrors are the ones the discipline block describes, the wrapper it deploys is the checker, the stubs it scaffolds are the overlay, the templates it syncs are the scaffold block, and the expert it registers is the reviewer agent. Install needs `lazycortex-core` enabled, because the scaffold sync, the model-tier seeding and the expert registry go through core, and so does the audit's scaffold check. The hook needs no install step: it registers from the plugin's own manifest when the plugin is enabled, and the audit only verifies that manifest.

For a guided first run that goes from install to a clean file, see the install-and-first-check walkthrough.

## Install and audit flow

### Install steps

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  lazyDataInstall["/lazy-data.install"]
  mirrorPluginRules["1. Mirror the plugin rules into .claude/rules/"]
  deployChkData["2. Deploy chk-data and the locator into cli/"]
  installChkDataBin["3. Install ~/.local/bin/chk-data"]
  scaffoldOverlayGuidelines["4. Scaffold overlay guidelines under docs/guidelines/data/"]
  syncScaffoldTemplates["5. Sync scaffold templates via scaffold sync-plugin"]
  installYamllint["6. Install the pinned yamllint"]
  seedAgentModelTiers["7. Seed agent-model tiers"]
  registerCodeReviewer["8. Register the code-reviewer expert"]
  bootstrapDataDcf["9. Bootstrap the [data.dcf] table of project.toml"]
  reportResult["Report"]

  lazyDataInstall -->|start step 1| mirrorPluginRules
  mirrorPluginRules -->|rules mirrored| deployChkData
  deployChkData -->|cli deployed| installChkDataBin
  installChkDataBin -->|binary installed| scaffoldOverlayGuidelines
  scaffoldOverlayGuidelines -->|guidelines scaffolded| syncScaffoldTemplates
  syncScaffoldTemplates -->|templates synced| installYamllint
  installYamllint -->|yamllint installed| seedAgentModelTiers
  seedAgentModelTiers -->|tiers seeded| registerCodeReviewer
  registerCodeReviewer -->|expert registered| bootstrapDataDcf
  bootstrapDataDcf -->|table bootstrapped| reportResult

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class lazyDataInstall entry
  class mirrorPluginRules action
  class deployChkData action
  class installChkDataBin action
  class scaffoldOverlayGuidelines action
  class syncScaffoldTemplates action
  class installYamllint action
  class seedAgentModelTiers action
  class registerCodeReviewer action
  class bootstrapDataDcf action
  class reportResult success
```

### Audit checks 1 to 7

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  auditStart["/lazy-data.audit starts"]
  ruleMirrorIntegrity["Check 1 Rule mirror integrity"]
  referencesResolve["Check 2 References resolve"]
  artifactsPresent["Check 3 Artifacts present"]
  wrappersDeployed["Check 4 Wrappers deployed"]
  overlayStubHeaders["Check 7 Overlay stub headers"]
  scaffoldRegistryEntries["Check 8 Scaffold registry entries"]
  editHookManifest["Check 10 Edit hook manifest"]
  rerunInstall["Re-run /lazy-data.install"]
  sevenChecksDone["Seven checks done"]

  auditStart -->|run first check| ruleMirrorIntegrity
  ruleMirrorIntegrity -->|OK, next| referencesResolve
  referencesResolve -->|OK, next| artifactsPresent
  artifactsPresent -->|OK, next| wrappersDeployed
  wrappersDeployed -->|OK, next| overlayStubHeaders
  overlayStubHeaders -->|OK, next| scaffoldRegistryEntries
  scaffoldRegistryEntries -->|OK, next| editHookManifest
  editHookManifest -->|OK, finish| sevenChecksDone

  ruleMirrorIntegrity -->|WARN or FAIL| rerunInstall
  referencesResolve -->|WARN or FAIL| rerunInstall
  artifactsPresent -->|WARN or FAIL| rerunInstall
  wrappersDeployed -->|WARN or FAIL| rerunInstall
  overlayStubHeaders -->|WARN or FAIL| rerunInstall
  scaffoldRegistryEntries -->|WARN or FAIL| rerunInstall
  editHookManifest -->|WARN or FAIL| rerunInstall

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class auditStart entry
  class ruleMirrorIntegrity action
  class referencesResolve action
  class artifactsPresent action
  class wrappersDeployed action
  class overlayStubHeaders action
  class scaffoldRegistryEntries action
  class editHookManifest action
  class rerunInstall error
  class sevenChecksDone success
```

### Audit checks 8 to 13 and the report

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  auditStart["/lazy-data.audit reaches Check 12"]
  checkYamllint["Check 12 yamllint installed"]
  checkCodeReviewer["Check 16 Code-reviewer expert registered"]
  checkModelTiers["Check 17 Agent model tiers"]
  checkSeededSettings["Check 21 Seeded checker settings present"]
  checkCommandWrappers["Check 22 Per-user command wrappers"]
  checkSettingsValid["Check 23 Checker settings valid"]
  writeReport["Report with one line per check"]
  summarySeverity{"Highest severity?"}
  rerunInstall["Re-run /lazy-data.install"]
  auditClean["Summary OK, no re-run needed"]

  auditStart -->|run first| checkYamllint
  checkYamllint -->|then| checkCodeReviewer
  checkCodeReviewer -->|then| checkModelTiers
  checkModelTiers -->|then| checkSeededSettings
  checkSeededSettings -->|then| checkCommandWrappers
  checkCommandWrappers -->|then| checkSettingsValid
  checkSettingsValid -->|all checks done| writeReport
  writeReport -->|summarize| summarySeverity
  summarySeverity -->|WARN or FAIL| rerunInstall
  summarySeverity -->|OK| auditClean

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class auditStart entry
  class checkYamllint action
  class checkCodeReviewer action
  class checkModelTiers action
  class checkSeededSettings action
  class checkCommandWrappers action
  class checkSettingsValid action
  class writeReport action
  class summarySeverity guard
  class rerunInstall sub
  class auditClean success
```
