---
since: 7.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-review, migrate-review-log, --catalog, --check]}
writes:
  - "{spec_root}/**"
wake: false
---
## Why

A document under review used to keep the line of every round in `# History`, which stayed in the document after the approval. The rounds now go into `# Review log`, which the approval removes, and `# History` keeps only what was turned down or taken out. The review looks for the round lines in the log, so a document whose review began before the change needs its section renamed. The `migrate-review-log` verb changes the heading and the tag of that section in every catalog document with an open review and leaves the lines as they are. An approved document is left alone: its old history is sorted when its next review opens. A document outside the catalog gets its log from the review itself on the next wake. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<review-cli>` is `bin/lazycortex-review` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-review --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> migrate-review-log --catalog --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> migrate-review-log --catalog --check --cwd "<repo-root>"` exits 1: no catalog document with an open review still keeps its rounds in `# History`. The files under `skipped` in the result of step 2 are named to the operator.
