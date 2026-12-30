---
since: 0.1.0
supersedes: []
applies_when:
  - {verb: [lazycortex-pilot, migrate-from-specs, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
  - "**/.claude/lazy.settings.json"
  - "{spec_root}/**"
  - "pilot/**"
  - "upstream/**"
  - "docs/domains/**"
  - "docs/guidelines/**"
  - "docs/structure.md"
wake: false
---
## Why

Requests and the upstream mirror used to belong to `lazycortex-specs`. Now this plugin owns them, and they lie in `pilot/requests/` and `pilot/upstream/`. A project that was set up before still keeps them in `<content-root>/requests/` and `upstream/`, names the old routines and commands in its settings, and lists its upstream sources in `spec.upstream`. The new routines watch only the new folder, so a request left in the old one would stop once the old routines are gone.

The `migrate-from-specs` verb moves every request, archived ones and attachments included, and the whole mirror. The `move-documents` verb of the specs plugin makes the moves and rewrites the links in the catalog, and this plugin rewrites the links in its own notes, in `docs/domains/`, `docs/guidelines/` and `docs/structure.md`. A name that is taken gets the first free number, and nothing is overwritten. A closed request that was never archived goes to the archive. Then the settings follow, the tracked file and the local overlay each on its own: the three routines are renamed in place and keep the operator's schedule, the `request` review class gets the new masks and the router `pilot.router`, and the sources move to `pilot.upstream`.

A request that experts are working on stops the run before the first write, because their result is addressed to the old place. Until the step is run again, the old routines and the old review class serve every request as before. A request under review that waits for the operator moves with the rest, and its review goes on from the request's own text.

The daemon rebuilds its schedule state for the renamed routines on its own, and the upstream tick clones its sources anew under `.runtime/lazy-pilot/`, so nothing under `.runtime/` is moved.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<pilot-cli>` is `bin/lazycortex-pilot` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-pilot --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <pilot-cli> migrate-from-specs --cwd "<repo-root>"`

Exit 2 of step 2 with a message that names requests means that a review is at work on them. Nothing was changed. Let the daemon finish and commit, then run `/lazy-core.setup` again.

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <pilot-cli> migrate-from-specs --check --cwd "<repo-root>"` exits 1: no request, mirrored source or setting is left in its former place.
- The JSON answer of step 2 names the moved notes in `moved`, the rewritten documents in `relinked`, the changed settings sections in `settings`, what stayed in its former place with the reason in `kept`, and in `stale_links` the documents that link to a former place and lie outside what a step may write. The report passes `kept` and `stale_links` on to the operator.
