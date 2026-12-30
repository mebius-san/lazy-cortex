---
since: 7.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-review, migrate-part-watch, --check]}
writes:
  - ".claude/lazy.settings.json"
wake: false
---
## Why

A large spec document is now a folder: a note under review and the parts of its text. The operator answers a question in the file where it stands, so an answer often lands in a part. A part carries only the name of the document it belongs to, never `review_active`. The `lazy-review.coordinator-watch` routine installed by an earlier release filters on `review_active`, so a commit in a part wakes nobody and the review stands still. Install never rewrites the filter of a routine that is already there.

The `migrate-part-watch` verb adds to that filter a second condition for files that carry `spec_owner_doc`. Every other condition the operator gave the watch holds for the parts too. A filter that already names the parts, and one that no longer filters on `review_active`, stay as they are. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<review-cli>` is `bin/lazycortex-review` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-review --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> migrate-part-watch --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> migrate-part-watch --check --cwd "<repo-root>"` exits 1: the watch notices the parts of a split document.
