---
since: 22.0.0
supersedes: [26]
applies_when:
  - {verb: [lazycortex-specs, migrate-release-retest, --check]}
writes:
  - "{spec_root}/**/*.md"
wake: true
---
## Why

An earlier version hung the `Rebuild` row of a release note for every reason, also for a reason that only called for another test run: a new or re-approved test-cases document, a re-approved release `test-plan.md`, a failed `Test` job. Its tick started a build that rebuilt nothing and only raised the build number. A test reason now hangs `Test` for the same build, and `Rebuild` hangs only for a reason that needs a build of the code. An unticked `Rebuild` row left by the earlier version would keep offering a rebuild for a test reason.

The step drops every unticked `Rebuild` row from the `# Gates` of release status notes. Its commit carries no `Lazy-Watch: skip` trailer, so it wakes each changed note's coordinator, which hangs `Rebuild` again for a build reason and `Test` for a test reason. A ticked `Rebuild` row stays, and the coordinator enacts it on its next wake. It replaces step 026, which dropped the same rows under the trailer: no coordinator woke, and a release could stand with no action row at all.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-retest --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-retest --check --cwd "<repo-root>"` exits 1: no release status note under the spec content root carries an unticked `Rebuild` row in its `# Gates`.
