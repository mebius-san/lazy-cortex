---
chapter_type: troubleshooting
summary: Common failures when installing lazycortex-html and checking markup with chk-html and check-style — symptoms, likely causes, fixes.
diagram_spec:
  - anchor: "Symptoms during install"
    request: "Decision tree routing by observed symptom during /lazy-html.install: split on the symptom (missing rules file, failed copy, PATH warning, write-protected template, djLint via uvx or missing, no tier entries, expert failed). Each leaf names the troubleshooting entry that solves it."
    kind_hint: decision-tree
  - anchor: "Symptoms during check-style"
    request: "Decision tree routing by observed symptom during /lazy-html.check-style: split on the symptom (chk-html missing, djl phase stops, listing failed, manual findings with clean checker, review pending). Each leaf names the troubleshooting entry that solves it."
    kind_hint: decision-tree
source_skills:
  - lazy-html.check-style
  - lazy-html.install
last_regen: 2026-12-02
source_sha: 56db5207d6853233715997d17008016c5aac1d0e
surface_sha: 4d7c9a0bab1d74b11cba724c41bec9a25b3cb1d2aabb7932ee68441bbd40e570
---
# Troubleshooting

## Install stops in Step 1 with a missing file under `rules/`

**Symptom**: `/lazy-html.install` stops while mirroring the rules and names a file that is missing from the plugin's `rules/` folder.

**Likely cause**: The plugin tree the session loaded is incomplete, so the rule files install should copy are not there.

**Fix**: Run `/plugin update lazycortex-html@lazycortex`, then run `/lazy-html.install` again.

---

## Step 2 reports `failed` when deploying `chk-html`

**Symptom**: The wrappers step of `/lazy-html.install` ends with `failed: <names>`.

**Likely cause**: The `cli/` folder in the repo, or a file inside it, is not writable.

**Fix**: Fix the permissions on `cli/` and re-run `/lazy-html.install`. The install is safe to repeat.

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

**Symptom**: The djLint step ends with `djlint-via-uvx` after the install tried to install it.

**Likely cause**: djLint was installed (or the install failed and was relayed), but the directory `uv` installs tools into is not on `PATH`. `chk-html` falls back to fetching djLint through `uvx` on demand.

**Fix**: Add the directory that `uv tool dir --bin` prints to `PATH` in your shell profile and re-run `/lazy-html.install`. `chk-html` keeps working through `uvx` in the meantime.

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

**Likely cause**: `.claude/lazy.settings.json` is not valid JSON, or its `experts` section is not an object, so the install cannot register `html.code-reviewer`.

**Fix**: Repair the syntax error in the file, then re-run `/lazy-html.install`. The install adds only the reviewer entry and leaves everything else in the file as you wrote it.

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
  installSymptom{"Which symptom appears during /lazy-html.install?"}
  djlintStatus{"Which status does the djLint step report?"}

  missingRulesEntry["Entry: Install stops in Step 1 with a missing file under rules/"]
  failedCopyEntry["Entry: Step 2 reports failed when deploying chk-html"]
  pathWarningEntry["Entry: Step 3 reports path-warning"]
  writeProtectedEntry["Entry: Step 5 exits with code 3"]
  djlintViaUvxEntry["Entry: Step 6 reports djlint-via-uvx"]
  djlintMissingEntry["Entry: Step 6 reports djlint-missing"]
  noEntriesEntry["Entry: Step 7 answers no-entries"]
  expertFailedEntry["Entry: Step 8 reports expert-failed"]

  installSymptom -->|missing rules file| missingRulesEntry
  installSymptom -->|failed copy| failedCopyEntry
  installSymptom -->|PATH warning| pathWarningEntry
  installSymptom -->|write-protected template| writeProtectedEntry
  installSymptom -->|djLint step| djlintStatus
  installSymptom -->|no tier entries| noEntriesEntry
  installSymptom -->|expert failed| expertFailedEntry
  djlintStatus -->|djLint via uvx| djlintViaUvxEntry
  djlintStatus -->|djLint missing| djlintMissingEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class installSymptom guard
  class djlintStatus guard
  class missingRulesEntry success
  class failedCopyEntry success
  class pathWarningEntry success
  class writeProtectedEntry success
  class djlintViaUvxEntry success
  class djlintMissingEntry success
  class noEntriesEntry success
  class expertFailedEntry success
```

### Symptoms during check-style

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  observedSymptom{"Which symptom appears during /lazy-html.check-style?"}

  chkHtmlMissingEntry["Troubleshooting entry: chk-html missing"]
  djlPhaseStopsEntry["Troubleshooting entry: djl phase stops"]
  listingFailedEntry["Troubleshooting entry: listing failed"]
  manualFindingsEntry["Troubleshooting entry: manual findings with clean checker"]
  reviewPendingEntry["Troubleshooting entry: review pending"]

  observedSymptom -->|chk-html missing| chkHtmlMissingEntry
  observedSymptom -->|djl phase stops| djlPhaseStopsEntry
  observedSymptom -->|listing failed| listingFailedEntry
  observedSymptom -->|manual findings, clean checker| manualFindingsEntry
  observedSymptom -->|review pending| reviewPendingEntry

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class observedSymptom guard
  class chkHtmlMissingEntry success
  class djlPhaseStopsEntry success
  class listingFailedEntry success
  class manualFindingsEntry success
  class reviewPendingEntry success
```
