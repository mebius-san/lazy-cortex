---
since: 20.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-defect-links, --check]}
writes:
  - "{spec_root}/**/test-report.md"
---
## Why

A defect of a red test run that names an existing bug is an `[!asset-proposal] link` or `reopen` in the run's entry of `test-report.md`. Its `target` field is the bug's folder relative to its product's root, a bare path that Obsidian does not render as a link, so the operator choosing between the proposal's lines cannot open the bug from the report. The tester now writes a `link` field right after `target`, a wikilink to the bug's note, exactly as `bug-candidates` prints it. A proposal written before that change carries no such field. The `migrate-defect-links` verb adds it to every such bug proposal of every test report still under review, in every run entry, when the catalog holds the bug the proposal names. It adds one line and changes nothing else: ticked choice lines stay as they are, and a proposal whose bug is gone is left alone. The migration commit carries `Lazy-Watch: skip`, so it wakes no review round and no tester, and the decision gate passes over it when the operator's choice is judged. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-defect-links --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-defect-links --check --cwd "<repo-root>"` exits 1: no test report under review carries a bug `link` or `reopen` proposal without a `link` field whose bug the catalog holds.
