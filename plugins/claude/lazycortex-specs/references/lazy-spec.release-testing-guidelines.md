---
description: Guideline for the tester of a release — what the release's test plan covers, what a run starts and checks, the sections of the product's standing test plan, the layout of the scenarios folder `trials/<product key>/` and the header each of its files carries, and how scenarios are reused and committed so a run fits one session.
---
# Release testing
<!-- when: unsure whether this guideline or the test-job playbook governs a release test -->

This guideline is read by the tester that writes a release's test plan and by the tester that runs it. It adds to the testing stage's playbook, `lazy-spec.test-job.md`, and overrides none of its rules.

## 1. What the release plan covers
<!-- when: choosing which test cases, smoke and regression go into a release test plan -->

- The release plan holds the test cases of the assets the release includes.
- The release plan holds the smoke of the product's standing plan.
- The release plan holds the regression of the product parts the release changes and of the parts that directly depend on them, and nothing more.
- A part the release leaves untouched: no regression of it; the build's unit tests hold it.

## 2. The parts list is a menu
<!-- when: picking regression from the standing plan, or writing a part into its parts list -->

- The standing plan's Regression section lists the product's parts and what directly depends on each: a release picks from it, never runs it whole.
- A part's bullet names the part's asset folder by path: the folder's name is the part's key in a scenario header (§ 6).
- A release changes a part: its regression and the regression of the parts listed as directly depending on it join the release plan.
- A release changes no listed part: the plan carries no regression beyond the smoke.

## 3. What a run starts
<!-- when: about to run unit tests, a source-reading check or a second test of one behaviour -->

- Unit tests, `tst-*`, `chk-*`: the run never starts them; they are the build's.
- One behaviour: one test checks it; a second test of the same behaviour is dropped.
- A check that reads the sources instead of exercising the running product: not part of the run.

## 4. The product's standing plan
<!-- when: writing the sections or the Mechanisms of a standing test-plan.md -->

- The standing `test-plan.md` holds the sections Mechanisms, Environment, Smoke, Regression and Exit criteria, in that order.
- Mechanisms names the path to everything a run needs: the scenarios folder `trials/<product key>/`, its bring-up harness, its launch script, the fakes the harness imports, the browser steps, and the runners the repository ships.
- A mechanism the plan names: verified present before it is written down.

## 5. A run fits one session
<!-- when: judging whether a release test plan is too long for one tester session -->

- A release plan: its run fits one tester session, the expert's `timeout_sec`.

## 6. The scenarios folder
<!-- when: adding a file under trials/, writing its trial header, or calling trials-index -->

The run's scenarios live in `trials/<product key>/` of the product repository:

- the bring-up harness, which starts the product with the repository's fakes; the fakes are imported from where the repository keeps them, never copied into the folder;
- the launch script, which starts the product on a port a browser can reach;
- one script per product part, named after the part;
- the browser steps, in `trials/<product key>/browser/`.

Every file in the folder opens with a header that says what it is. The header is the source of truth about the folder; no index file repeats it.

- A file with line comments: the first line, after a `#!` line and an encoding line, is the comment `trial: <role>`; the header goes on over the following comment lines of the form `<key>: <value>` and ends at the first other line. The comment marker is the file's own (`#`, `//`, `--`, `;`).
- A JSON file: the top-level key `trial` of its object holds the same fields, with `role` for the role and `case` as a list.
- `trial` names the role: `scenario`, `harness`, `launch`, `browser` or `support`.
- `part` names the product part a scenario checks: an asset folder named by the standing plan's Regression section, or `smoke`. Only a scenario carries it, and it carries exactly one.
- `run` gives the command that runs the file. A scenario, the launch script and a browser steps file carry it.
- `case` names one test case of the release plan the file checks, its `###` heading verbatim; one line per case. A scenario and a browser steps file carry at least one.

```
# trial: scenario
# part: <part>
# run: <command>
# case: <test case heading>
# case: <test case heading>
```

`"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> trials-index trials/<product key>/ --standing <standing test-plan.md> --plan <release test-plan.md>` reads the headers, never imports or runs a file, and prints one table of file, role, part, command and cases. Below the table it lists the files without a valid header, the parts the standing plan does not name, the cases the release plan does not hold, and the release plan's cases no header names. `<specs-cli>` is the specs plugin's `bin/lazycortex-specs` file, the installed copy `~/.claude/plugins/installed_plugins.json` records.

## 7. Artefacts stay out of git
<!-- when: a run produces snapshots, result.json, logs or temporary folders -->

- Snapshots, `result.json`, temporary folders, logs of a run: kept in the job's folder, never written under `trials/<product key>/`, never committed.

## 8. Reuse first
<!-- when: starting or ending a run, a case has no scenario, or a scenario fails or lacks a header -->

- A run starts: its first command is `trials-index` of § 6 over the scenarios folder, with the product's standing plan and the release plan.
- The summary names scenarios for the release plan's cases: the tester runs them by their `run` commands first.
- A case of the release plan no header names: the tester writes a new scenario for it, or adds the case to the header of the scenario of its part that checks it.
- A file without a valid header, or a scenario that checks several parts: the tester gives it a header in the same run, splitting the script by part first. A file older than the header format, a browser steps file and a generated file are no exception; a generated file gets its header from its generator.
- A run ends: `trials-index` runs again; the run's report names every file the run gave a header, and every file still without a valid header, with the reason it was left.
- A scenario an approved design change broke: the tester updates it to the approved behaviour.
- A scenario of a behaviour the product no longer has: the tester deletes it.
- A scenario that fails on a product defect: it stays as it is, and the defect goes to the report.

## 9. Commit at once
<!-- when: a scenario file was just written, changed or deleted, or is uncommitted when a run ends -->

- A scenario changes what it checks: its header changes in the same commit.
- A scenario works, or is updated or deleted: the tester commits it at once, with an explicit pathspec under `trials/<product key>/`, so a run stopped by the session limit loses nothing and the next run starts from what is committed.
- A file outside `trials/<product key>/`: the tester never commits it.
- Uncommitted scenario files at the end of a run: none; a file left dirty in a shared working copy stops the daemon.
