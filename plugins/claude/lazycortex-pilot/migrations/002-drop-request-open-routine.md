---
since: 0.1.1
supersedes: []
applies_when:
  - {verb: [lazycortex-pilot, migrate-request-open, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
wake: false
---
## Why

The routine `lazy-pilot.request-open` put every new note of `pilot/requests/` under review as soon as it was committed. The order in which requests are taken up belongs to the operator, so no routine opens a review any more: a request waits until `open-request` is run on it. Install no longer registers the routine and never removes one, and the plugin no longer declares `open-request` as a routine command. A routine left in the shared settings would therefore be refused on every pass, and one kept in the local file would go on opening reviews.

The `migrate-request-open` verb removes that one routine from the tracked settings and from the local overlay, each file alone. Every other routine and its schedule stays as it is. When `daemon.run_here` names another checkout on this host, that checkout's local overlay is cleaned too; its tracked settings receive the change through git. A review that is already open goes on. The verb never commits.

A project that has not run step 001 yet is served by both steps. The verb of step 001 now renames only the apply and the upstream routine and removes `lazy-spec.request-open`, although the text of that step still speaks of three renamed routines. This step then finds nothing to remove, unless the project's settings already held `lazy-pilot.request-open`.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<pilot-cli>` is `bin/lazycortex-pilot` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-pilot --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <pilot-cli> migrate-request-open --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <pilot-cli> migrate-request-open --check --cwd "<repo-root>"` exits 1: neither settings file holds the routine `lazy-pilot.request-open`.
- The JSON answer of step 2 names the changed settings sections in `settings`.
- Settings that cannot be read make step 2 and the check exit 2, never 1, with the error on standard error and no file written.
