---
chapter_type: troubleshooting
summary: "Common failures when installing lazycortex-html and checking markup with chk-html and check-style — symptoms, likely causes, fixes."
diagram_spec:
  - anchor: "Symptoms during install"
    request: "Decision tree routing by observed symptom during /lazy-html.install: split on the symptom (exit 2 on repo root, Step 1 cannot read the plugin's rules folder or a rule file, failed copy, PATH warning, write-protected template, djLint via uvx or missing, no tier entries, expert failed, project.toml manual edit). Each leaf names the troubleshooting entry that solves it."
    kind_hint: decision-tree
  - anchor: "Symptoms during check-style"
    request: "Decision tree routing by observed symptom during /lazy-html.check-style: split on the symptom (chk-html missing, djl phase stops, phases not run, listing failed, manual findings with clean checker, review pending). Each leaf names the troubleshooting entry that solves it."
    kind_hint: decision-tree
source_skills:
  - lazy-html.check-style
  - lazy-html.install
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: ebcad09d682897b6aac3d662bbcd12fa25227fe55d043856d2dc1032d57ea8f0
code_sha: 80f55c5f7f22d44f3a49c40799008c58e24e56f43330941e95b25c8c53a0b3f5
---
# Troubleshooting

## An install step exits with code 2 and names the path it was given

**Symptom**: A step of `/lazy-html.install` exits 2 and prints the repository path it was handed. Nothing was written.

**Likely cause**: The install refuses a repository root that is relative, does not exist, is a subdirectory of a checkout rather than its root, or sits outside git when the call does not carry `--outside-git`.

**Fix**: Resolve the repository root again as Step 1 describes: use the absolute path the invoking prompt gives, otherwise the top-level directory of the checkout you are in. Outside git, use the current directory's absolute path and pass `--outside-git` with it. Then re-run `/lazy-html.install`. The install is safe to repeat.

---

## Install stops in Step 1 because the plugin's rules cannot be read

**Symptom**: The rules step of `/lazy-html.install` exits 1 with an error that names the plugin's `rules/` folder or a file in it, and prints no receipt.

**Likely cause**: The plugin tree the session loaded has no `rules/` folder, or the folder or one of its rule files cannot be read. A single rule file that is simply absent does not stop the step: the install copies the files the folder lists, and the absent one is left out of the receipt.

**Fix**: Run `/plugin update lazycortex-html@lazycortex`, then run `/lazy-html.install` again. Do the same when a rule is missing from the receipt.

---

## Step 2 reports `failed` when deploying `chk-html`

**Symptom**: The wrappers step of `/lazy-html.install` ends with `failed: <names>`.

**Likely cause**: The `cli/` or `cli/cortex/` folder in the repo is not writable. The install replaces each file in one step, so on macOS and Linux a write-protected file inside a writable folder does not block it.

**Fix**: Make `cli/` and `cli/cortex/` writable and re-run `/lazy-html.install`. The install is safe to repeat.

---

## Step 3 reports `path-warning`

**Symptom**: The install finishes the launcher step with `path-warning`, and typing `chk-html` in a terminal says the command is not found.

**Likely cause**: `~/.local/bin`, where the launcher is installed, is not on your `PATH`. The install never edits shell startup files.

**Fix**: Add `~/.local/bin` to `PATH` in your shell profile. Until then, `bash ./cli/chk-html` from the repo root works the same way.

---

## Step 5 exits with code 3

**Symptom**: The scaffold-template step of `/lazy-html.install` exits 3 and reports a template whose write did not verify.

**Likely cause**: A template under `.claude/templates/html/` is write-protected, so the install could not refresh it.

**Fix**: Remove the write protection from that template and re-run `/lazy-html.install`.

---

## Step 6 reports `djlint-via-uvx`

**Symptom**: The djLint step ends with `djlint-via-uvx`.

**Likely cause**: No `djlint` at the pinned version is on `PATH`. After an install attempt this means the directory `uv` installs tools into is not on `PATH`, or the install failed and the step relayed what `uv` printed. In protected mode (`LAZYCORTEX_PROTECTED` set to anything but empty or `0`) the step installs nothing.

**Fix**: Read any error `uv` printed. Add the directory that `uv tool dir --bin` prints to `PATH` in your shell profile and re-run `/lazy-html.install`. `chk-html` keeps working through `uvx` in the meantime.

---

## Step 6 reports `djlint-missing`

**Symptom**: The djLint step ends with `djlint-missing`.

**Likely cause**: Neither a `djlint` at the pinned version nor `uv` is available on `PATH`, so nothing could be installed or fetched.

**Fix**: Install `uv`, then re-run `/lazy-html.install`. The `hcf` phase of `chk-html` works without djLint in the meantime; only the `djl` phase needs it.

---

## Step 7 answers `no-entries`

**Symptom**: The agent-model seeding step reports `no-entries`.

**Likely cause**: The tier table in `lazycortex-core` lists no `lazycortex-html` agents yet, so there was nothing to seed.

**Fix**: Update `lazycortex-core` to the current version and re-run `/lazy-html.install`.

---

## Step 8 reports `expert-failed`

**Symptom**: The reviewer-expert step ends with `expert-failed` and the install leaves your settings file untouched.

**Likely cause**: `.claude/lazy.settings.json` cannot be read or written, is not a valid JSON object, or has an `experts` section that is not an object, so the install cannot register `html.code-reviewer`.

**Fix**: Repair the file or its permissions, then re-run `/lazy-html.install`. The install changes only the reviewer entry. When it does write the file, it rewrites it as JSON indented by two spaces, so other values stay the same but your own layout is not kept.

---

## Step 9 reports `project-manual-edit`

**Symptom**: The last step of `/lazy-html.install` ends with `project-manual-edit` and prints a note naming an edit to make. Nothing was written to `project.toml`.

**Likely cause**: `project.toml` is not valid TOML, or it defines `html` or `html.hcf` as an inline table or a plain value, so the install cannot add the missing keys without guessing at your layout.

**Fix**: Make the edit the note names in `project.toml`, then re-run `/lazy-html.install`. Every other table and comment in the file is left as you wrote it.

---

## `bash ./cli/chk-html` says the file does not exist

**Symptom**: Running the checker, or `/lazy-html.check-style` at its automated-checks step, fails because `cli/chk-html` cannot be found.

**Likely cause**: The wrapper was never deployed in this project.

**Fix**: Run `/lazy-html.install`, then repeat the check.

---

## The `djl` phase stops and names a djLint version

**Symptom**: `chk-html` stops in its `djl` phase with a line naming the pinned djLint version.

**Likely cause**: No `djlint` at that version is on `PATH`, and `uvx` is not available to fetch it.

**Fix**: Run `/lazy-html.install`. It installs the pinned djLint when `uv` is present; see the `djlint-missing` entry above if `uv` is not.

---

## A `chk all: FAILED at <phase>` line names phases that did not run

**Symptom**: The automated-checks step prints `chk all: FAILED at <phase> — not run: <phases>` on standard error.

**Likely cause**: One phase stopped the run, so the phases it lists never executed and their findings are still unknown.

**Fix**: Fix what stopped the run and run `chk-html all` again. Do not treat the file as clean until a run completes every phase.

---

## `/lazy-html.check-style` reports `listing-failed`

**Symptom**: The step that identifies modified files ends with `listing-failed` and the run goes straight to the report.

**Likely cause**: The directory is not a git repository, or `git` is not on `PATH`, so the changed files cannot be listed.

**Fix**: Pass the files explicitly, for example `/lazy-html.check-style templates/shop/cart.html`. Explicit paths skip the listing.

---

## The manual review finds issues but `chk-html` is clean

**Symptom**: `/lazy-html.check-style` reports issues in its manual review, yet the automated checks come back `chk-clean`.

**Likely cause**: This is expected. The checker proves form, not meaning; purpose comments, names, repeated markup and waiver reasons are judged by reading.

**Fix**: Let the run continue. The manual findings stand and are fixed in the fix step, then re-verified.

---

## The guideline review ends `review-pending`

**Symptom**: The report says `review-pending` and names a manifest path, or the run asked what to do because the review could not be dispatched.

**Likely cause**: `chk-html review` exited 2 with a review waiting, and the `lazy-html.code-reviewer` agent could not be dispatched in the current context.

**Fix**: Dispatch `lazy-html.code-reviewer` with the manifest path from a session that can, then render its findings with `bash ./cli/chk-html review --render <findings.json>`. Choosing `skip-review` in the question releases the scope for this run only; the next run asks again.

---

## Diagnostic flowchart

### Symptoms during install

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  installSymptom{"Observed symptom during /lazy-html.install?"}
  djlintReport{"djLint step report?"}

  exitCodeTwoEntry["Entry: An install step exits with code 2 and names the path it was given"]
  rulesUnreadableEntry["Entry: Install stops in Step 1 because the plugin's rules cannot be read"]
  failedCopyEntry["Entry: Step 2 reports failed when deploying chk-html"]
  pathWarningEntry["Entry: Step 3 reports path-warning"]
  exitCodeThreeEntry["Entry: Step 5 exits with code 3"]
  djlintViaUvxEntry["Entry: Step 6 reports djlint-via-uvx"]
  djlintMissingEntry["Entry: Step 6 reports djlint-missing"]
  noEntriesEntry["Entry: Step 7 answers no-entries"]
  expertFailedEntry["Entry: Step 8 reports expert-failed"]
  projectManualEditEntry["Entry: Step 9 reports project-manual-edit"]

  installSymptom -->|exit 2 on repo root| exitCodeTwoEntry
  installSymptom -->|Step 1 cannot read the plugin's rules folder or a rule file| rulesUnreadableEntry
  installSymptom -->|failed copy| failedCopyEntry
  installSymptom -->|PATH warning| pathWarningEntry
  installSymptom -->|write-protected template| exitCodeThreeEntry
  installSymptom -->|djLint via uvx or missing| djlintReport
  installSymptom -->|no tier entries| noEntriesEntry
  installSymptom -->|expert failed| expertFailedEntry
  installSymptom -->|project.toml manual edit| projectManualEditEntry

  djlintReport -->|djlint-via-uvx| djlintViaUvxEntry
  djlintReport -->|djlint-missing| djlintMissingEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class installSymptom guard
  class djlintReport guard
  class exitCodeTwoEntry success
  class rulesUnreadableEntry success
  class failedCopyEntry success
  class pathWarningEntry success
  class exitCodeThreeEntry success
  class djlintViaUvxEntry success
  class djlintMissingEntry success
  class noEntriesEntry success
  class expertFailedEntry success
  class projectManualEditEntry success
```

### Symptoms during check-style

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  observedSymptom{"Which symptom is observed during /lazy-html.check-style?"}

  chkHtmlMissingEntry["Troubleshooting entry: bash ./cli/chk-html says the file does not exist"]
  djlPhaseStopsEntry["Troubleshooting entry: the djl phase stops and names a djLint version"]
  phasesNotRunEntry["Troubleshooting entry: chk all FAILED at a phase names phases that did not run"]
  listingFailedEntry["Troubleshooting entry: /lazy-html.check-style reports listing-failed"]
  manualFindingsCleanEntry["Troubleshooting entry: the manual review finds issues but chk-html is clean"]
  reviewPendingEntry["Troubleshooting entry: the guideline review ends review-pending"]

  observedSymptom -->|"chk-html missing"| chkHtmlMissingEntry
  observedSymptom -->|"djl phase stops"| djlPhaseStopsEntry
  observedSymptom -->|"phases not run"| phasesNotRunEntry
  observedSymptom -->|"listing failed"| listingFailedEntry
  observedSymptom -->|"manual findings, clean checker"| manualFindingsCleanEntry
  observedSymptom -->|"review pending"| reviewPendingEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class observedSymptom guard
  class chkHtmlMissingEntry success
  class djlPhaseStopsEntry success
  class phasesNotRunEntry success
  class listingFailedEntry success
  class manualFindingsCleanEntry success
  class reviewPendingEntry success
```
