---
since: 23.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-request-archive, --check]}
writes:
  - "{spec_root}/**"
  - "upstream/**/*.md"
wake: false
---
## Why

An applied request moves to `requests/archive/`, so `requests/` shows only what waits for work. Requests an earlier version applied still lie in `requests/` beside the new ones, and apply never returns to them.

The `migrate-request-archive` verb moves every request whose `request_status` is `accepted` or `rejected`, a folder with everything in it. The request keeps its name; a name the archive already holds gets the first free `-2`, `-3` suffix. Every path-qualified wikilink to a moved request under the content root and in the upstream unit notes is rewritten, `spec_source_requests`, `## Requests` and `## Source requests` among them. Drafts, and an applied request an operator put back under review, stay where they are. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-request-archive --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-request-archive --check --cwd "<repo-root>"` exits 1: no applied request is left in `requests/`, except one under review.
- The JSON answer of step 2 names each move in `moved` and each rewritten document in `relinked`.
- A catalog that cannot be read makes step 2 and the check exit 2, never 1, with the error on standard error.
