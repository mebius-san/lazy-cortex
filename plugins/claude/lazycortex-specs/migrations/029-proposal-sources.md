---
since: 21.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-proposal-sources, --check]}
writes:
  - "{spec_root}/**"
---
## Why

The coordinator used to materialize an expert's `[!asset-proposal]` `create` as a bare status note: no link to the document the proposal stood in, an empty `# Summary`, and no wake of the new asset's coordinator, so no `Write` row ever appeared and the asset stayed an empty folder. A proposal is now materialized through the `materialize-proposal` verb, which links the note to its source in `spec_source_requests` and `## Source requests` and wakes the coordinator. The `migrate-proposal-sources` verb finds every asset an earlier version left bare — its folder holds only its note, it names no source, and an authored document outside it links it — links each to the documents that link it, commits them, and wakes their coordinators, which hang the first rows and write `# Summary` and `# Status brief`. The verb commits by itself, because the wake must come after the commit.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-proposal-sources --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-proposal-sources --check --cwd "<repo-root>"` exits 1: no bare materialized asset is left without the link to its proposal's document.
