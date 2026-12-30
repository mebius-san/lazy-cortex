---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-note-history, --check]}
writes:
  - "{spec_root}/**/*.md"
wake: false
---
## Why

The `# History` of an asset, product, catalog or release note is the operator's journal: a command and what came of it, an answer, a halt, a test run, a release. An earlier release also recorded there every coherence check and every fault of the tooling, such as a guideline that was not found or a coordinator job that died. Those lines bury the events: a check's conflicts are callouts in `# Gates`, and a fault now goes to the error ledger alone.

The `migrate-note-history` verb removes those lines, in English and in Russian, and the day headings they leave empty. Every other line keeps its words and its place, a journal of an upstream unit or of a request is not touched, and the verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-note-history --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-note-history --check --cwd "<repo-root>"` exits 1: no asset or level note under the spec content root still carries a coherence line or a warning of the tooling in its `# History`.
