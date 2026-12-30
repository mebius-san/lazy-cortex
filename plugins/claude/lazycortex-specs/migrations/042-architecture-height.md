---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-architecture-height, --check]}
writes:
  - ".claude/lazy.settings.json"
wake: false
---
## Why

An architecture document keeps the modules, their boundaries, dependencies and public contracts. The document-height protocol now says so, to the writer and to the validators alike. An earlier release installed the `system-architecture` review class without that protocol, and install never rewrites a class that is already there.

The `migrate-architecture-height` verb adds the protocol to the `protocols` list of the `system-architecture` class and of its product variants. Every other key and class keeps its value and its order, and the verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-architecture-height --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-architecture-height --check --cwd "<repo-root>"` exits 1: every `system-architecture` review class names the document-height protocol.
