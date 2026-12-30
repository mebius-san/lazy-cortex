---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-release-close, --check]}
writes:
  - "{spec_root}/**/*.md"
wake: true
---
## Why

The row that closes a release is now `Close release`, and its tick runs `release-close`; the row was `Publish` and the verb `release-publish`. The tick never published anything: it freezes the release and marks its assets released. A release note that hung the row before the update still carries `Publish`, and no playbook declares that label any more, so a tick on it would start nothing.

The `migrate-release-close` verb renames the row in the `# Gates` of every release status note. A ticked row stays ticked and an unticked one stays unticked. Where the coordinator already hung `Close release` beside the old row, one row stays, ticked when either was. The past lines of `# History` keep their words. The verb never commits. The step's commit carries no `Lazy-Watch: skip` trailer, so it wakes the coordinator of each changed note, which enacts a ticked row and rewrites `# Status brief`.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-close --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-close --check --cwd "<repo-root>"` exits 1: no release status note under the spec content root carries a `Publish` row in its `# Gates`.
