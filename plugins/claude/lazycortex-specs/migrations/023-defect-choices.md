---
since: 19.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-defect-choices, --check]}
writes:
  - "{spec_root}/**/test-report.md"
---
## Why

A defect of a red test run is an `[!asset-proposal]` in the run's entry of `test-report.md`, with choice lines the operator ticks. An earlier version had the tester search only its own product's bugs and end every proposal with two lines: the next build fixes the defect, or the defect becomes a bug asset. Now the tester searches the bugs of every product of the catalog, the proposal names the product of its bug in a `product` field, and a `create` carries three lines while a `link` or `reopen` carries two. A proposal left in the old shape offers a `create` for a defect another product already tracks as a bug, and its two lines no longer match what the coordinator reads. The `migrate-defect-choices` verb rewrites every such proposal still waiting for the operator: only in the newest entry of a report under review, only when no line is ticked. It looks the proposed slug up across the catalog, turns a `create` into a `link` of an open bug or a `reopen` of a released or cancelled one, names the product, and puts the current lines in place in the report's language. A ticked choice and a report no longer under review stay as they are, and the verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-defect-choices --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-defect-choices --check --cwd "<repo-root>"` exits 1: no test report under review still carries an unticked bug proposal without a `product` field in its newest entry.
