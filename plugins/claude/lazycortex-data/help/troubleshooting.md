---
chapter_type: troubleshooting
summary: "Common failure modes of lazycortex-data install and check-style — symptoms, likely causes, and fixes."
diagram_spec:
  - anchor: "When install stops"
    request: "Decision tree routing by the install step that stopped (exit code 2 naming a path, rules files, cli folder, PATH, templates, yamllint via uvx or missing, expert tiers with no entries, expert registration failed, project.toml manual edit); each leaf names the troubleshooting entry that solves it"
    kind_hint: decision-tree
  - anchor: "When check-style misbehaves"
    request: "Decision tree routing by the check-style problem (missing cli/chk-data wrapper, yamllint version in the yml phase, listing-failed, clean Step 4 after issues in Step 3, review-pending); each leaf names the troubleshooting entry that solves it"
    kind_hint: decision-tree
source_skills:
  - lazy-data.install
  - lazy-data.check-style
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: 4380d59cca283ea628bc6d169cf317306adf77fc2d4c1accc157e0a74c8ce6c9
code_sha: e7b0da7ba55bb7410d901d1e796b9b6e5be0cb673fa6993b81d619bf137e2f3b
---
# Troubleshooting

## An install step exits with code 2 and names a path

**Symptom**: one of the install steps stops with exit code 2 and prints the path it was given. Nothing was written.

**Likely cause**: the repository root the install worked with was not usable. It was a relative path, a path that does not exist, a subdirectory of a checkout rather than the checkout's top level, or a directory outside any git repository that was passed without the outside-git flag.

**Fix**: run `/lazy-data.install` again from inside the repository, so the root is resolved afresh as the top-level directory of your checkout. Outside a git repository the install passes the outside-git flag itself, with a warning in its report. Because the failed step wrote nothing, the re-run is safe.

---

## Install stops in Step 1 with a missing file under `rules/`

**Symptom**: `/lazy-data.install` stops at the first step and names a file under `rules/` that cannot be found.

**Likely cause**: the installed plugin tree is incomplete, so the plugin root points at a copy that lacks some of its files.

**Fix**: run `/plugin update lazycortex-data@lazycortex`, then run `/lazy-data.install` again.

---

## Install reports `failed` in Step 2

**Symptom**: Step 2 reports `failed` when it deploys the wrappers.

**Likely cause**: the `cli/` folder at the repository root, or a file in it, is not writable.

**Fix**: fix the permissions on `cli/` and run `/lazy-data.install` again.

---

## Install reports `path-warning` in Step 3

**Symptom**: Step 3 reports `path-warning` and `chk-data` is not found as a bare command.

**Likely cause**: `~/.local/bin` is not on your `PATH`.

**Fix**: add `~/.local/bin` to your shell profile. Until then `bash ./cli/chk-data` runs the same checker from the repository root.

---

## Install exits with code 3 in Step 5

**Symptom**: Step 5 exits with code 3 while placing the templates.

**Likely cause**: a template under `.claude/templates/data/` is write-protected.

**Fix**: unlock the protected template and run `/lazy-data.install` again.

---

## Install reports `yamllint-via-uvx` in Step 6

**Symptom**: Step 6 reports `yamllint-via-uvx`, so no `yamllint` at the pinned version is found on your `PATH`.

**Likely cause**: one of these applies. The `uv tool install` attempt failed, and the step relays what went wrong. Or the install went through, but the directory `uv` installs tools into is not on your `PATH`, or another `yamllint` version comes first there. Or protected mode is on (`LAZYCORTEX_PROTECTED` is set to something other than empty or `0`), so the step installs nothing.

**Fix**: if the step relayed an error from `uv`, resolve it. Otherwise make sure the directory printed by `uv tool dir --bin` is on your `PATH`, ahead of any other `yamllint`. In protected mode, turn it off if you want the install to happen. Then run `/lazy-data.install` again. `chk-data` keeps working through `uvx` in the meantime.

---

## Install reports `yamllint-missing` in Step 6

**Symptom**: Step 6 reports `yamllint-missing`.

**Likely cause**: neither a `yamllint` at the pinned version nor `uv` is on your `PATH`, so nothing can provide it.

**Fix**: install `uv`, then run `/lazy-data.install` again.

---

## Install answers `no-entries` in Step 7

**Symptom**: Step 7, which seeds model tiers for the plugin's agents, answers `no-entries`.

**Likely cause**: the model tier table of `lazycortex-core` does not list a `lazycortex-data:` agent yet, so core is older than this plugin expects.

**Fix**: update `lazycortex-core`, then run `/lazy-data.install` again.

---

## Install reports `expert-failed` in Step 8

**Symptom**: Step 8 reports `expert-failed` while registering the plugin's experts.

**Likely cause**: `.claude/lazy.settings.json` is not valid JSON, its `experts` section is not an object, or the file cannot be read or written.

**Fix**: repair the file so it parses, with `experts` as an object, and check that it is readable and writable. Then run `/lazy-data.install` again.

---

## Install reports `project-manual-edit` in Step 9

**Symptom**: Step 9 reports `project-manual-edit` and prints a note.

**Likely cause**: `project.toml` does not parse, or it defines `data` or `data.dcf` as an inline table or a plain value, which the install cannot extend safely.

**Fix**: make the edit the note names, then run `/lazy-data.install` again.

---

## `cli/chk-data` does not exist

**Symptom**: `/lazy-data.check-style` or a direct call cannot find `cli/chk-data` in the repository.

**Likely cause**: the wrapper was never deployed in this project.

**Fix**: run `/lazy-data.install`, which deploys it.

---

## The `yml` phase stops naming a yamllint version

**Symptom**: the `yml` phase of the check stops with a line naming a pinned `yamllint` version.

**Likely cause**: there is no `yamllint` at that version on `PATH`, and `uvx` is not available to fetch it.

**Fix**: run `/lazy-data.install`. It installs the pinned `yamllint` when `uv` is present.

---

## Check-style reports `listing-failed` in Step 2

**Symptom**: Step 2 of `/lazy-data.check-style` reports `listing-failed` and no files are collected.

**Likely cause**: the step relays a one-line message that names it. Either the changed files cannot be listed because the directory is not a git repository, `git` is not on `PATH`, or a `git` command failed. Or the listing had to consult the `project.toml` at the root of your checkout, to decide on a changed file that is skipped by default (in `node_modules`, for example), and could not read it: the file is not valid TOML, or a `[data.dcf]` value has the wrong shape.

**Fix**: if the message names `project.toml`, repair what it reports and run `/lazy-data.check-style` again. For a `git` cause, pass the files to check explicitly.

---

## Step 3 finds issues but Step 4 reports clean

**Symptom**: the manual review in Step 3 finds issues, yet the automated `chk-data` run in Step 4 reports clean.

**Likely cause**: the checker proves form, not meaning. Step 3 judges things such as naming, duplication and comment purpose, which `chk-data` cannot prove.

**Fix**: nothing is wrong with the tool. The manual findings stand, and they are fixed in Step 6.

---

## Check-style ends `review-pending` in Step 5

**Symptom**: the run ends in Step 5 with `review-pending` and no review findings.

**Likely cause**: the reviewer agent could not be dispatched from this session.

**Fix**: dispatch `lazy-data.code-reviewer` with the manifest path from a session that can, then render its findings.

---

## Diagnostic flowchart

### When install stops

#### Early install steps

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  whichStepStopped{"Which early install step stopped?"}

  exitCodeTwoEntry["Troubleshooting entry: an install step exits with code 2 and names a path"]
  step1MissingFileEntry["Troubleshooting entry: install stops in Step 1 with a missing file under rules/"]
  step2FailedEntry["Troubleshooting entry: install reports failed in Step 2"]
  step3PathWarningEntry["Troubleshooting entry: install reports path-warning in Step 3"]

  whichStepStopped -->|"exit code 2 naming a path"| exitCodeTwoEntry
  whichStepStopped -->|"Step 1, missing file under rules/"| step1MissingFileEntry
  whichStepStopped -->|"Step 2 failed"| step2FailedEntry
  whichStepStopped -->|"Step 3 path-warning"| step3PathWarningEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class whichStepStopped guard
  class exitCodeTwoEntry success
  class step1MissingFileEntry success
  class step2FailedEntry success
  class step3PathWarningEntry success
```

#### Tooling steps

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  whichStep{"Which tooling install step stopped?"}
  step5Failed{"Install exits with code 3 in Step 5?"}
  step6Report{"Which Step 6 report does install show?"}

  exitCode3Entry["Troubleshooting entry: Install exits with code 3 in Step 5"]
  yamllintUvxEntry["Troubleshooting entry: Install reports yamllint-via-uvx in Step 6"]
  yamllintMissingEntry["Troubleshooting entry: Install reports yamllint-missing in Step 6"]

  whichStep -->|Step 5| step5Failed
  whichStep -->|Step 6| step6Report
  step5Failed -->|exit code 3 on templates| exitCode3Entry
  step6Report -->|yamllint-via-uvx| yamllintUvxEntry
  step6Report -->|yamllint-missing| yamllintMissingEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class whichStep guard
  class step5Failed guard
  class step6Report guard
  class exitCode3Entry success
  class yamllintUvxEntry success
  class yamllintMissingEntry success
```

#### Expert and project steps

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  stoppedStep{"Which install step stopped?"}
  step7Stop{"Step 7 expert tiers with no entries?"}
  step8Stop{"Step 8 expert registration failed?"}
  step9Stop{"Step 9 project.toml manual edit?"}

  noEntriesEntry["Entry: Install answers no-entries in Step 7"]
  expertFailedEntry["Entry: Install reports expert-failed in Step 8"]
  projectManualEditEntry["Entry: Install reports project-manual-edit in Step 9"]

  stoppedStep -->|expert tiers step| step7Stop
  stoppedStep -->|expert registration step| step8Stop
  stoppedStep -->|project install step| step9Stop
  step7Stop -->|yes, no entries| noEntriesEntry
  step8Stop -->|yes, registration failed| expertFailedEntry
  step9Stop -->|yes, manual edit needed| projectManualEditEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class stoppedStep guard
  class step7Stop guard
  class step8Stop guard
  class step9Stop guard
  class noEntriesEntry success
  class expertFailedEntry success
  class projectManualEditEntry success
```

### When check-style misbehaves

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  wrapperExists{"Does cli/chk-data exist?"}
  ymlNamesVersion{"Does the yml phase stop naming a yamllint version?"}
  listingFailed{"Does check-style report listing-failed in Step 2?"}
  cleanAfterIssues{"Does Step 3 find issues but Step 4 report clean?"}
  reviewPending{"Does check-style end review-pending in Step 5?"}

  missingWrapperEntry["Troubleshooting entry: cli/chk-data does not exist"]
  yamllintEntry["Troubleshooting entry: yml phase stops naming a yamllint version"]
  listingFailedEntry["Troubleshooting entry: listing-failed in Step 2"]
  cleanStep4Entry["Troubleshooting entry: Step 3 finds issues but Step 4 reports clean"]
  reviewPendingEntry["Troubleshooting entry: review-pending in Step 5"]
  noMatchEntry["No check-style troubleshooting entry matches"]

  wrapperExists -->|no| missingWrapperEntry
  wrapperExists -->|yes| ymlNamesVersion
  ymlNamesVersion -->|yes| yamllintEntry
  ymlNamesVersion -->|no| listingFailed
  listingFailed -->|yes| listingFailedEntry
  listingFailed -->|no| cleanAfterIssues
  cleanAfterIssues -->|yes| cleanStep4Entry
  cleanAfterIssues -->|no| reviewPending
  reviewPending -->|yes| reviewPendingEntry
  reviewPending -->|no| noMatchEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class wrapperExists guard
  class ymlNamesVersion guard
  class listingFailed guard
  class cleanAfterIssues guard
  class reviewPending guard
  class missingWrapperEntry success
  class yamllintEntry success
  class listingFailedEntry success
  class cleanStep4Entry success
  class reviewPendingEntry success
  class noMatchEntry success
```
