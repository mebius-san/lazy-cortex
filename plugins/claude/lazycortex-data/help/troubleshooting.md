---
chapter_type: troubleshooting
summary: Common failure modes of lazycortex-data install and check-style — symptoms, likely causes, and fixes.
diagram_spec:
  - anchor: "When install stops"
    request: "Decision tree routing by the install step that stopped (rules files, cli folder, PATH, templates, yamllint via uvx or missing, expert tiers with no entries, expert registration failed, project.toml manual edit); each leaf names the troubleshooting entry that solves it"
    kind_hint: decision-tree
  - anchor: "When check-style misbehaves"
    request: "Decision tree routing by the check-style problem (missing cli/chk-data wrapper, yamllint version in the yml phase, listing-failed, clean Step 4 after issues in Step 3, review-pending); each leaf names the troubleshooting entry that solves it"
    kind_hint: decision-tree
source_skills:
  - lazy-data.install
  - lazy-data.check-style
last_regen: 2026-12-03
source_sha: 1b62453c4ad8bc1505ed6d5a52d3757a589215a2
surface_sha: 946054c1297b8c5f2c0c784c8a3e9e8f7421e692cdbae6a4eddf7dfd5b340094
---
# Troubleshooting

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

**Symptom**: after an install attempt for `yamllint`, Step 6 reports `yamllint-via-uvx`.

**Likely cause**: the directory `uv` installs tools into is not on your `PATH`, so the freshly installed tool is not found directly.

**Fix**: add the directory printed by `uv tool dir --bin` to your shell profile and run `/lazy-data.install` again. `chk-data` keeps working through `uvx` in the meantime.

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

**Likely cause**: `.claude/lazy.settings.json` is not valid JSON, or its `experts` section is not an object.

**Fix**: repair the file so it parses, with `experts` as an object, then run `/lazy-data.install` again.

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

**Likely cause**: the directory is not a git repository, or `git` is not on `PATH`, so the changed files cannot be listed.

**Fix**: pass the files to check explicitly.

---

## Step 3 finds issues but Step 4 reports clean

**Symptom**: the checker's phase finds issues, yet the following clean-up phase reports nothing to fix.

**Likely cause**: the checker proves form, not meaning. The issues it found are manual findings that no automatic pass can correct.

**Fix**: nothing is wrong with the tool. The manual findings stand, and you fix them in Step 6.

---

## Check-style ends `review-pending` in Step 5

**Symptom**: the run ends in Step 5 with `review-pending` and no review findings.

**Likely cause**: the reviewer agent could not be dispatched from this session.

**Fix**: dispatch `lazy-data.code-reviewer` with the manifest path from a session that can, then render its findings.

---

## Diagnostic flowchart

### When install stops

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  whichStep{"Which install step stopped?"}

  rulesMissing["Troubleshooting entry: missing file under rules/"]
  step2Failed["Troubleshooting entry: failed in Step 2"]
  pathWarning["Troubleshooting entry: path-warning"]
  exitCode3["Troubleshooting entry: exit code 3 in Step 5"]
  yamllintViaUvx["Troubleshooting entry: yamllint-via-uvx"]
  yamllintMissing["Troubleshooting entry: yamllint-missing"]
  noEntries["Troubleshooting entry: no-entries"]
  expertFailed["Troubleshooting entry: expert-failed"]
  projectManualEdit["Troubleshooting entry: project-manual-edit"]

  whichStep -->|"Step 1, missing file under rules/"| rulesMissing
  whichStep -->|"Step 2, failed"| step2Failed
  whichStep -->|"Step 3, path-warning"| pathWarning
  whichStep -->|"Step 5, exit code 3"| exitCode3
  whichStep -->|"Step 6, yamllint-via-uvx"| yamllintViaUvx
  whichStep -->|"Step 6, yamllint-missing"| yamllintMissing
  whichStep -->|"Step 7, no-entries"| noEntries
  whichStep -->|"Step 8, expert-failed"| expertFailed
  whichStep -->|"Step 9, project-manual-edit"| projectManualEdit

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class whichStep guard
  class rulesMissing success
  class step2Failed success
  class pathWarning success
  class exitCode3 success
  class yamllintViaUvx success
  class yamllintMissing success
  class noEntries success
  class expertFailed success
  class projectManualEdit success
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
