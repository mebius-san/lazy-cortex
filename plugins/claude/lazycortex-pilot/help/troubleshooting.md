---
chapter_type: troubleshooting
summary: "Fix requests that never open, route or apply, upstream units that stay stuck, and lazycortex-pilot installs that stop short."
diagram_spec:
  anchor: "Which problem is it"
  request: "Decision tree from the observed symptom (install stops or keeps a local value, request never opens, request waits at routing, approved request is not applied or is rejected, upstream source or unit problem) to the matching fix in this chapter"
source_skills:
  - lazy-pilot.audit
  - lazy-pilot.create-request
  - lazy-pilot.install
  - lazy-pilot.request-classify
  - lazy-pilot.request-find-candidates
  - lazy-pilot.upstream-run
last_regen: 2026-12-30
source_sha: 609b202da14ee0f1cb5e7624d24385d1a1834a0d
surface_sha: 78df1cbf6b099abce62a47f6e2014485bb6118dc516ee25e0b0934a85e722448
code_sha: 396f2b72be2265424d344e0bd5d26be11354d48cd53be11fbe599615cf867dc2
---
# Troubleshooting lazycortex-pilot

Start with `/lazy-pilot.audit` when you are not sure what is wrong. It changes nothing, and each finding names its repair.

## The install stops at once

**Symptom**

`/lazy-pilot.install` ends early. It says `not a git repository`, or that core or the specs plugin is not installed, or that the plugin itself is not installed.

**Likely cause**

The `pilot/` folder must live at the root of a git repository. The plugin also depends on lazycortex-core and lazycortex-specs, and must be enabled.

**Fix**

1. Run the install inside a repository, or run `git init` first.
2. Enable the missing plugin in `enabledPlugins`, then run `/plugin install lazycortex/<plugin>`.
3. Run `/lazy-pilot.install` again.

---

## The install keeps a local value or cannot write a setting

**Symptom**

The install report shows `kept-local`, `shape-kept-local`, `left-to-migration`, `settings-unparseable`, `classes-write-failed` or `classes-write-mismatch`.

**Likely cause**

1. `kept-local` and `shape-kept-local` mean your project holds a different value from the shipped one. The install never overwrites it.
2. `left-to-migration` means the repo still carries an earlier layout from `lazycortex-specs`.
3. `settings-unparseable` means `.claude/lazy.settings.json` is not valid JSON.
4. The two `classes-write` results mean the review classes were not saved as intended.

**Fix**

1. For a kept value you want to keep, do nothing.
2. To get the shipped version of a routine, run `/lazy-routine.unregister <name>` and then `/lazy-pilot.install`.
3. For `left-to-migration`, run `/lazy-core.setup`.
4. For `settings-unparseable`, repair the JSON syntax in the file the report names, then run the install again.
5. For a failed class write, run the install again. If it repeats, run `/lazy-core.doctor`.

---

## A note of the `pilot/` folder is missing or was not written

**Symptom**

The install report lists a path under Failed, or the audit warns that a note is missing.

**Likely cause**

The file or its folder could not be written, or the first install never finished.

A note you deleted yourself after a finished install is not a fault. The install reports it as not restored and leaves it deleted.

**Fix**

Clear whatever the error text names and run `/lazy-pilot.install` again. It creates only what is missing. To bring back a note you deleted on purpose, restore it from git history.

---

## A request is never opened for review

**Symptom**

You wrote a file into `pilot/requests/`, but it gets no frontmatter and no review.

**Likely cause**

1. Nobody has run `open-request` on it. No routine opens a review, so a new request waits, committed or not, with or without a daemon. The audit does not report this as a fault.
2. The file is not in a request place. A request is `pilot/requests/<name>.md` or `pilot/requests/<name>/<name>.md`. A differently named note inside a folder, or a deeper one, is ignored, and the command answers `not-a-request`.
3. The file already has frontmatter of your own without `request_status`. The command answers `unknown-state-skip` and leaves it alone.
4. The review plugin is missing, failed or timed out. The command prints the error, and the request stays exactly as you wrote it.

**Fix**

1. Commit the request with its attachments.
2. Run `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request pilot/requests/<name>.md`, where the path points at the pilot plugin's `bin/lazycortex-pilot` file. For a folder request, name the note inside the folder. The command opens the review and commits.
3. If the daemon works in its own checkout, push that commit.
4. For `not-a-request`, rename or move the file into one of the two request forms. The audit lists folders without a matching note.
5. For `unknown-state-skip`, remove your own frontmatter block, commit and run the command again.
6. For a review error, check that lazycortex-review is installed and enabled, then run the command again.

---

## A file and a folder share one request name

**Symptom**

`/lazy-pilot.audit` reports a `FAIL` for duplicate names.

**Likely cause**

`pilot/requests/` holds both `<name>.md` and a folder `<name>/` with its own note.

**Fix**

Rename one of them and commit. When you rename a folder, rename the note inside it to match.

---

## The request opens but nobody rewrites its text

**Symptom**

The review starts, and no expert turns your raw idea into a clear text.

**Likely cause**

No interpreter expert was registered when the plugin was installed, so the `request` review class has no writer.

**Fix**

Run `/lazy-experts.install`, then `/lazy-pilot.install`. The second run fills the missing writer.

---

## The request waits at a routing question

**Symptom**

The `# Routing` section holds a question with checkboxes, and nothing moves. Or your ticks were cleared.

**Likely cause**

1. No box is ticked. The router never asks twice and never answers for you.
2. Your ticks contradicted each other for one asset. Neither is applied, all boxes are cleared, and one line explains why.
3. The signature line `> — pilot.router` at the end of the question was removed. Without it your tick is not read.

**Fix**

1. Tick one option per asset and commit.
2. Keep the signature line in place.

---

## An approved request is not applied

**Symptom**

The review is approved, but the request stays in `pilot/requests/` with `request_status: draft`.

**Likely cause**

1. The apply routine is not registered, or the daemon is not running.
2. The repository holds uncommitted files. The daemon holds the apply routine back until the tree is clean.
3. A routing line was refused. Typical causes are an unregistered product key, an attach to a halted or cancelled asset, a path that does not resolve, or a new product on an occupied path. A refused decision changes nothing.
4. The specs plugin is missing, or the settings file cannot be read.

**Fix**

1. Run `/lazy-pilot.install` to register the routine. Without a daemon, run `/lazy-runtime.tick`.
2. Commit your pending changes.
3. Read the cause of a refusal. You can run the apply step by hand with `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> apply-request pilot/requests/<name>.md`, where the path points at the pilot plugin's `bin/lazycortex-pilot` file. It prints the reason. If nothing is wrong any more, it applies and commits the request.
4. Fix the cause. For a missing product, use `/lazy-spec.product-config`.
5. If the line itself is wrong, correct it in the routing block of the `# Routing` section and commit.

---

## A request was rejected although you wanted work done

**Symptom**

The request is in `pilot/requests/archive/` with a callout saying the routing named no resolvable target.

**Likely cause**

The routing block held no line that creates, attaches or references anything. A block with only an archive name counts as a rejection.

**Fix**

The callout tells you how to reopen it.

1. Move the request back to `pilot/requests/`.
2. Set `request_status: draft` and delete `review_result`.
3. Add the missing detail to the text and commit.
4. Run `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request pilot/requests/<name>.md`. The review does not reopen until you do.

---

## The router does not classify or find the asset you expected

**Symptom**

The class is `unknown`, or the router asks what the request is. Or it proposes a new asset although one seems to exist.

**Likely cause**

The text is too short or ambiguous to classify. The search for existing assets compares the words of your request and its title with each asset's name and start document. Weak overlap finds nothing.

**Fix**

Name the product and the existing feature in the request, using the words its documents use. State whether it is a defect, a change or something new. If a question is open, answer it in the question itself.

---

## An upstream pass finds nothing

**Symptom**

`/lazy-pilot.upstream-run` reports zero units, or the scheduled pass never runs.

**Likely cause**

1. No source is configured under `pilot.upstream`.
2. A mount's `units` globs match no directory.
3. You added a source after the install, so the `lazy-pilot.upstream-tick` routine is not registered.

**Fix**

1. Add the source to the `pilot.upstream` section of `.claude/lazy.settings.json`, or widen the glob.
2. Run `/lazy-pilot.install` again to register the schedule.

---

## A source cannot be fetched

**Symptom**

The pass lists the source under `errors`. After five failures in a row by default, the source's note reads `failing`.

**Likely cause**

The `url` or `branch` is unreachable, `url` is missing, or the local clone points at another remote than the configured `url`.

**Fix**

Correct the `url` or `branch`. For a clone with the wrong remote, remove `.runtime/lazy-pilot/upstreams/<repo-key>/` yourself. The plugin never re-points or deletes it.

---

## A unit does not appear or has no checkbox

**Symptom**

A directory in the source gets no unit, or its note offers nothing to tick.

**Likely cause**

1. The unit's root note is an asset status note that is not released. It does not land until the source releases it.
2. The note reads `excluded`, `orphaned`, `invalid`, `processed`, `postponed` or `in-review`. An `invalid` unit holds no markdown file.
3. Two `units` globs match nested or identical directories, so the whole mount reads `excluded`. The source's note names the mount.
4. The directory name contains `#`, `[`, `]`, `|` or `:`, or differs from a landed unit only in letter case. The source's note lists it.

**Fix**

1. For an unreleased unit, wait for the source to release it.
2. For a postponed unit, tick its resume box, or untick `Postpone`.
3. Narrow the `units` globs or add an `exclude`.
4. Rename the directory in the source repository.

---

## A unit stays `in-review`

**Symptom**

The unit does not move on after you ticked it.

**Likely cause**

1. The review of its request was never opened. The upstream pass writes the request and never opens a review.
2. The request is still under review or waiting to be applied, which is normal.
3. The request is finished, but no upstream pass has run since.
4. The linked request was deleted or the link is gone, so the unit cannot release itself.

**Fix**

1. Follow the request link on the unit's note. If the request has no frontmatter, run `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request <request-file>`, where the path points at the pilot plugin's `bin/lazycortex-pilot` file.
2. Finish the request.
3. Run `/lazy-pilot.upstream-run` to move the unit on without waiting for the schedule.
4. For a missing request, run `/lazy-pilot.audit`. For a `dangling-request-link` finding, run `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> upstream-doctor --apply` yourself. It returns the unit to `new` or `drifted`.

---

## The audit reports a damaged unit note

**Symptom**

The audit reports `missing-note`, `tag-status-mismatch`, `processed-without-snapshot`, `unknown-action-label`, `unconfigured-source` or `unconfigured-mount`.

**Likely cause**

A hand edit, an interrupted run, or a settings entry that was removed or renamed.

**Fix**

1. For a missing note, run `/lazy-pilot.upstream-run`.
2. For a tag mismatch, correct the tag so it matches the note's status.
3. For a missing snapshot, restore `processed/` from git.
4. For an unknown action label, remove that checkbox line.
5. For an unconfigured folder, add the settings entry back or remove the folder.

---

## An upstream pass fails

**Symptom**

The run exits with an error and names `units_failed`, `sources_failed` or `writes_failed`, or it stops before running and names the settings file.

**Likely cause**

1. One unit or source raised an error. Its message is in `errors`, and the other units were handled normally.
2. `writes_failed` usually means a full or read-only disk.
3. The settings file is not valid JSON, or `spec.vault_root` is absolute, climbs out with `..`, or names the repository root.

**Fix**

1. Read the message and run the pass again. A failed unit is retried.
2. Free the disk or restore write access.
3. Repair the settings file. The spec catalog must live in a subdirectory of the repository.

## Which problem is it

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  observedSymptom{"Which problem is it?"}
  upstreamProblem{"Which upstream source or unit problem?"}

  installStops["The install stops at once"]
  installKeepsValue["The install keeps a local value or cannot write a setting"]
  requestNeverOpens["A request is never opened for review"]
  routingWait["The request waits at a routing question"]
  notApplied["An approved request is not applied"]
  requestRejected["A request was rejected although you wanted work done"]
  sourceNotFetched["A source cannot be fetched"]
  unitMissing["A unit does not appear or has no checkbox"]
  unitInReview["A unit stays in-review"]

  observedSymptom -->|install stops| installStops
  observedSymptom -->|install keeps a local value| installKeepsValue
  observedSymptom -->|request never opens| requestNeverOpens
  observedSymptom -->|request waits at routing| routingWait
  observedSymptom -->|approved request is not applied| notApplied
  observedSymptom -->|request is rejected| requestRejected
  observedSymptom -->|upstream source or unit| upstreamProblem
  upstreamProblem -->|source is not fetched| sourceNotFetched
  upstreamProblem -->|unit is missing| unitMissing
  upstreamProblem -->|unit does not move on| unitInReview

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class observedSymptom,upstreamProblem guard
  class installStops,installKeepsValue,requestNeverOpens,routingWait,notApplied,requestRejected,sourceNotFetched,unitMissing,unitInReview success
```

