---
description: Guideline for the tester of a release — what the release's test plan covers, what a run starts and checks, the sections of the product's standing test plan, the layout of the scenarios folder `trials/<product key>/`, and how scenarios are reused and committed so a run fits one session.
---
# Release testing

This guideline is read by the tester that writes a release's test plan and by the tester that runs it. It adds to the testing stage's playbook, `lazy-spec.test-job.md`, and overrides none of its rules.

## 1. What the release plan covers

- The release plan holds the test cases of the assets the release includes.
- The release plan holds the smoke of the product's standing plan.
- The release plan holds the regression of the product parts the release changes and of the parts that directly depend on them, and nothing more.
- A part the release leaves untouched: no regression of it; the build's unit tests hold it.

## 2. The parts list is a menu

- The standing plan's Regression section lists the product's parts and what directly depends on each: a release picks from it, never runs it whole.
- A release changes a part: its regression and the regression of the parts listed as directly depending on it join the release plan.
- A release changes no listed part: the plan carries no regression beyond the smoke.

## 3. What a run starts

- Unit tests, `tst-*`, `chk-*`: the run never starts them; they are the build's.
- One behaviour: one test checks it; a second test of the same behaviour is dropped.
- A check that reads the sources instead of exercising the running product: not part of the run.

## 4. The product's standing plan

- The standing `test-plan.md` holds the sections Mechanisms, Environment, Smoke, Regression and Exit criteria, in that order.
- Mechanisms names the path to everything a run needs: the scenarios folder `trials/<product key>/`, its bring-up harness, its launch script, the fakes the harness imports, the browser steps, and the runners the repository ships.
- A mechanism the plan names: verified present before it is written down.

## 5. A run fits one session

- A release plan: its run fits one tester session, the expert's `timeout_sec`.

## 6. The scenarios folder

The run's scenarios live in `trials/<product key>/` of the product repository:

- the bring-up harness, which starts the product with the repository's fakes; the fakes are imported from where the repository keeps them, never copied into the folder;
- the launch script, which starts the product on a port a browser can reach;
- one script per product part, named after the part;
- the browser steps, in `trials/<product key>/browser/`.

## 7. Artefacts stay out of git

- Snapshots, `result.json`, temporary folders, logs of a run: kept in the job's folder, never written under `trials/<product key>/`, never committed.

## 8. Reuse first

- A run starts: it runs the existing scenarios first.
- A behaviour no scenario covers: the tester writes a new scenario for it.
- A scenario an approved design change broke: the tester updates it to the approved behaviour.
- A scenario of a behaviour the product no longer has: the tester deletes it.
- A scenario that fails on a product defect: it stays as it is, and the defect goes to the report.

## 9. Commit at once

- A scenario works, or is updated or deleted: the tester commits it at once, with an explicit pathspec under `trials/<product key>/`, so a run stopped by the session limit loses nothing and the next run starts from what is committed.
- A file outside `trials/<product key>/`: the tester never commits it.
- Uncommitted scenario files at the end of a run: none; a file left dirty in a shared working copy stops the daemon.
