---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-asset-shelves, --check]}
writes:
  - "{spec_root}/**"
  - ".state/**"
---
## Why

Every bug and change of a product used to lie in one folder, `bugs/<slug>/` or `changes/<slug>/`, whether it was in work, released or cancelled. A released one now lies in `bugs/released/<slug>/` and a cancelled one in `bugs/cancelled/<slug>/`, the same in `changes/`, and a reopened one comes back. The `migrate-asset-shelves` verb moves every finished bug and change, in every product, nested ones included, and rewrites every link to and from the moved folders across the catalog, the archived releases and requests, `spec_includes` and the release plans included. The marks, documents and counters of an asset stay as they are. An asset with an open review or an unfinished job, and one whose place is already taken, stay where they are and are listed under `skipped` in the verb's result with the reason; the `lazy-spec.collect` and `lazy-spec.runtime-gc` routines move the first two once their review and jobs are over. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-asset-shelves --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-asset-shelves --check --cwd "<repo-root>"` exits 1: no finished bug or change that can move now still lies among the ones in work. The assets under `skipped` in the result of step 2 are named to the operator.
