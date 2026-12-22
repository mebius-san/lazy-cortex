---
since: 22.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-product-signals, --check]}
writes:
  - "{spec_root}/**"
---
## Why

A product's level note now carries `spec_signal: waits-operator` while any asset it counts, or any release in its `releases/` folder, waits on the operator, so the product folder turns `#fdba74` in the tree. Before, only group folders carried the key, and a product with a waiting asset in `bugs/` stayed grey. A product note keeps its old state until something under it changes, so the `migrate-product-signals` verb sets or removes the key on every product note at once. It changes only that key and never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-product-signals --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-product-signals --check --cwd "<repo-root>"` exits 1: every product note carries the signal its assets and releases call for.
