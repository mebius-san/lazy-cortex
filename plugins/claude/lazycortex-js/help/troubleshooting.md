---
chapter_type: troubleshooting
summary: Symptoms, causes and fixes for the lazycortex-js install, audit and check-style flows.
diagram_spec:
  - anchor: "Install steps 1 and 2"
    request: "Decision tree from a failing lazycortex-js install Step 1 or Step 2 to the fix for each symptom listed in this chapter"
  - anchor: "Install steps 4 to 7.8"
    request: "Decision tree from a failing lazycortex-js install Step 4 to Step 7.8 to the fix for each symptom listed in this chapter"
  - anchor: "Audit check"
    request: "Decision tree from a failing lazycortex-js audit check to the fix for each symptom listed in this chapter"
  - anchor: "Check-style"
    request: "Decision tree from a failing lazycortex-js check-style run to the fix for each symptom listed in this chapter"
source_skills:
  - lazy-js.audit
  - lazy-js.check-style
  - lazy-js.install
last_regen: 2026-12-25
source_sha: 07efebaaaa2723ed45b6a0b5628c30a8dcdd226e
surface_sha: a488b542cadd83ab8e3059bb92dbbe09ef3974cc210d9e107c174741cf6e4b53
---

# Troubleshooting

This chapter covers what can go wrong when you set up lazycortex-js (`/lazy-js.install`), verify the setup (`/lazy-js.audit`) or review your changes (`/lazy-js.check-style`). Each entry gives the symptom, the likely cause and the fix.

---

**Symptom**

An install phase call exits with code 2 and names the path it was given. Nothing was written.

**Likely cause**

The repo root passed to the phase was not acceptable. It was a relative path, a path that does not exist, a subdirectory of a checkout instead of the checkout's top level, or a path outside any git repository when the call did not carry the `--outside-git` flag.

**Fix**

Resolve the repo root again as Step 1 of the install describes: the absolute path of the repo's top level (in a headless run, the `repo=` path you were given). Outside git, every phase call carries `--outside-git` after the path. Then run `/lazy-js.install` again.

---

**Symptom**

`/lazy-js.install` stops in Step 1 with an error saying the plugin source was not found.

**Likely cause**

The installed plugin tree is incomplete: it has no `rules/` directory, or no rule file inside it.

**Fix**

Update or reinstall the plugin with `/plugin update lazycortex-js@lazycortex`, then run `/lazy-js.install` again.

---

**Symptom**

Step 1 of the install cannot write a rule file under `.claude/rules/` whose name starts with `lazy-js.`.

**Likely cause**

That rule file is write-protected. The install always overwrites its mirrored rules, so a protected file blocks it.

**Fix**

Unlock the file and run `/lazy-js.install` again.

---

**Symptom**

Step 2 of the install reports that a template is missing, a wrapper or a base-config template.

**Likely cause**

The installed plugin does not carry a template the install needs to copy.

**Fix**

Run `/plugin update lazycortex-js@lazycortex` to restore the plugin files, then run `/lazy-js.install` again.

---

**Symptom**

Step 4 of the install reports `package-manual-edit`.

**Likely cause**

`package.json` is not valid JSON, its top level is not an object, or an addition could not be placed without guessing at the layout of your file. The install refuses to guess.

**Fix**

Make the edits the `manual_edits` notes in the report name, then run `/lazy-js.install` again.

---

**Symptom**

Step 7.7 of the install reports `worktree-link-failed`.

**Likely cause**

The `package.json` at the repo root is not valid JSON.

**Fix**

Fix the JSON in `package.json` and run `/lazy-js.install` again.

---

**Symptom**

Step 7.7 of the install answers `error` when it adds the worktree links.

**Likely cause**

The `daemon.git.worktree_links` value in `.claude/lazy.settings.json` is not a list, or `daemon.git` is not an object.

**Fix**

Make `worktree_links` a list of repo-relative paths, as the install's own failure note says, then run `/lazy-js.install` again.

---

**Symptom**

Step 7.8 of the install reports `modules-refresh-failed`.

**Likely cause**

`cfg-js` could not install `node_modules`. The report's `detail` carries its output. Typical reasons: no `node` or `npm` on `PATH`, a Node older than the project's `engines` asks for, a package that does not install, or protected mode (where nothing installs).

**Fix**

Fix what the detail names, then run `/lazy-js.install` again, or run `cfg-js` on its own. In protected mode, run `cfg-js` from an interactive session.

---

**Symptom**

Step 7.8 of the install reports `daemon-modules-missing`.

**Likely cause**

The settings point the daemon at a checkout on this host that is not on disk.

**Fix**

Clone the daemon checkout to that location. If the gate points at the wrong place, repoint it with the daemon run-here verb from the right checkout rather than editing settings by hand.

---

**Symptom**

An audit check prints a usage line and exits with code 2.

**Likely cause**

The check was called without the `<repo-root>` argument, or it named a check outside `check1` to `check22`, or one of the unused numbers `check12`, `check13` and `check15`. That surface has not been judged yet.

**Fix**

Run the check again in the form its audit step gives. Until you do, treat that surface as not audited.

---

**Symptom**

An audit check exits with a non-zero code other than 2, or prints no JSON line.

**Likely cause**

The checks script itself crashed. Its stderr carries the traceback.

**Fix**

The audit reports that check as not run and quotes the stderr, with no invented severity. If the script is broken or missing, update or reinstall lazycortex-js, then run `/lazy-js.audit` again.

---

**Symptom**

`/lazy-js.check-style` cannot run its checker step because `cli/chk-js` is missing.

**Likely cause**

The repo never ran the install, or the wrappers were removed.

**Fix**

Run `/lazy-js.install`, then run `/lazy-js.check-style` again.

---

**Symptom**

`/lazy-js.check-style` ends its file-listing step with `listing-failed` and a `changed-files:` message.

**Likely cause**

`git` is not on `PATH`, the directory is not a git repository, or a git listing failed.

**Fix**

Fix what the message names, or pass the files to review explicitly.

---

**Symptom**

`/lazy-js.check-style` finds issues in its manual review, but `chk-js` reports clean.

**Likely cause**

The checkers do not enforce every rule of the guidelines. Documentation-block quality, contract consistency and comment preservation are out of their scope.

**Fix**

Nothing is broken. The manual pass is mandatory, and a clean `chk-js` does not mean a file is review-complete. Fix the issues the review found.

---

**Symptom**

`/lazy-js.check-style` wants to change a file under `tests/` and stops to ask you about it.

**Likely cause**

The fix would either weaken a test with no ground the project's failing-tests rule recognises, or change what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts. Only those two cases stop to ask. A change that strengthens a test, or leaves its behaviour identical, is applied without a question. A weakening that does rest on a ground the rule names is applied too, and the report names the ground beside the fix. The skill never retunes a test to keep the suite green, and never bends correct code to satisfy a test that encodes an outdated contract.

**Fix**

Decide which side is wrong, the test or the code, and answer the question. The skill names the specific test file. Answer `edit-test` to apply the fix to that file for this run only, or `keep-test` to leave the test untouched. With `keep-test` the code is fixed only where it broke a contract still in force, and otherwise the issue stays in the remaining-issues list.

---

**Symptom**

`/lazy-js.check-style` ends with `<N>-issues-remain` and a list of remaining issues.

**Likely cause**

The re-verify step still found violations after the fixes landed. A persistent violation usually means the issue spans more than one file, or a rule was misread.

**Fix**

Work through the listed issues, then run `/lazy-js.check-style` again. The skill reports the remainder instead of looping silently.

---

## Which fix applies

### Install steps 1 and 2

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  failingStep{"Which install step failed?"}
  stepOneSymptom{"What is the Step 1 symptom?"}

  fixPluginSource["Fix: update or reinstall the plugin with /plugin update lazycortex-js@lazycortex, then re-run /lazy-js.install"]
  fixWriteProtected["Fix: unlock the file, then re-run /lazy-js.install"]
  fixTemplate["Fix: run /plugin update lazycortex-js@lazycortex, then re-run /lazy-js.install"]

  failingStep -->|"Step 1"| stepOneSymptom
  failingStep -->|"Step 2: template missing (wrapper or base-config template)"| fixTemplate
  stepOneSymptom -->|"plugin source not found"| fixPluginSource
  stepOneSymptom -->|"cannot write a lazy-js. rule file under .claude/rules/ (write-protected)"| fixWriteProtected

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class failingStep guard
  class stepOneSymptom guard
  class fixPluginSource success
  class fixWriteProtected success
  class fixTemplate success
```

### Install steps 4 to 7.8

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  failingSymptom["Which symptom does the failing install show?"]
  protectedMode{"Protected mode?"}
  fixManualEdits["Make the edits the manual_edits notes name, re-run /lazy-js.install"]
  fixPackageJson["Fix the JSON in package.json, re-run /lazy-js.install"]
  fixWorktreeLinks["Make worktree_links a list of repo-relative paths, re-run /lazy-js.install"]
  fixDetailRerun["Fix what the detail names, re-run /lazy-js.install or run cfg-js"]
  fixDetailInteractive["Fix what the detail names, run cfg-js from an interactive session"]
  cloneDaemonCheckout["Clone the daemon checkout to that location, or repoint with the daemon run-here verb"]

  failingSymptom -->|"Step 4: package-manual-edit"| fixManualEdits
  failingSymptom -->|"Step 7.7: worktree-link-failed"| fixPackageJson
  failingSymptom -->|"Step 7.7: error on worktree links"| fixWorktreeLinks
  failingSymptom -->|"Step 7.8: modules-refresh-failed"| protectedMode
  failingSymptom -->|"Step 7.8: daemon-modules-missing"| cloneDaemonCheckout
  protectedMode -->|no| fixDetailRerun
  protectedMode -->|yes| fixDetailInteractive

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  class failingSymptom entry
  class protectedMode guard
  class fixManualEdits action
  class fixPackageJson action
  class fixWorktreeLinks action
  class fixDetailRerun action
  class fixDetailInteractive action
  class cloneDaemonCheckout action
```

### Audit check

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  failingAuditCheck{"Which symptom does the failing audit check show?"}

  rerunInAuditStepForm["Run the check again in the form its audit step gives. Surface not audited until then"]
  updateOrReinstall["Update or reinstall lazycortex-js, re-run /lazy-js.audit"]

  failingAuditCheck -->|usage line with exit code 2| rerunInAuditStepForm
  failingAuditCheck -->|non-zero exit other than 2 or no JSON line, script crashed| updateOrReinstall

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class failingAuditCheck guard
  class rerunInAuditStepForm success
  class updateOrReinstall success
```

### Check-style

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  whichSymptom{"Which check-style symptom?"}
  testOrCodeWrong{"Is the test or the code wrong?"}

  runInstall["Run /lazy-js.install, then /lazy-js.check-style again"]
  fixReviewIssues["Nothing is broken: fix the issues the review found"]
  changeTest["Answer yes: change the file under tests/"]
  keepTest["Answer no: keep tests/ and fix the code"]
  workThroughIssues["Work through the listed issues, then run /lazy-js.check-style again"]

  whichSymptom -->|cli/chk-js missing| runInstall
  whichSymptom -->|manual review finds issues, chk-js clean| fixReviewIssues
  whichSymptom -->|wants to change a file under tests/ and asks| testOrCodeWrong
  whichSymptom -->|ends with N-issues-remain| workThroughIssues
  testOrCodeWrong -->|test is wrong| changeTest
  testOrCodeWrong -->|code is wrong| keepTest

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class whichSymptom guard
  class testOrCodeWrong guard
  class runInstall success
  class fixReviewIssues success
  class changeTest success
  class keepTest success
  class workThroughIssues success
```
