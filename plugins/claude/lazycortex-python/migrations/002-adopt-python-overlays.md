---
since: 6.0.0
supersedes: [1]
applies_when:
  - {verb: [lazycortex-python, adopt-overlays, --check]}
writes:
  - "docs/guidelines/**"
---
## Why

Step 001 moves each Python overlay from `docs/guidelines/<topic>_guidelines.md` to `docs/guidelines/python/<topic>_guidelines.md` and never overwrites an existing target. But `/lazy-core.setup` runs `/lazy-core.migrate` last, after `/lazy-python.install` Step 5 has already scaffolded a stub at every new path. Step 001 therefore always finds the target present, reports `kept-both`, and the plugin gets stamped: the project's real overlay stays at the old path, which no reader sees any more, while the readers get the empty stub.

This step supersedes 001 and settles each topic `coding`, `documenting`, `testing`, `checking` by what the two files hold. The stub is the exact text install Step 5 writes. With the new path absent, the old overlay moves there (`moved`). With the old overlay itself only the stub and the new path present, the old overlay is removed and the new path stays as it is (`removed-stub`). With the new path holding only the stub and the old overlay carrying real content, the old overlay replaces the stub (`replaced-stub`). With real content at both paths, both stay in place and the topic reports `kept-both`, the pair left for the operator to settle; `/lazy-python.audit` keeps reporting it until then. A topic without an old overlay reports `absent`. A file with real content is never overwritten, and `docs/guidelines/domain-groups.md` and every other guide stay where they are.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<python-cli>` is `bin/lazycortex-python` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-python --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> adopt-overlays --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> adopt-overlays --check --cwd "<repo-root>"` exits 1: no topic has an old overlay left that could move, replace a stub, or be removed as a stub.
- The JSON answer of step 2 maps each of `coding`, `documenting`, `testing`, `checking` to one of `absent`, `moved`, `replaced-stub`, `removed-stub`, `kept-both`; a `kept-both` topic leaves the pair `<repo-root>/docs/guidelines/<topic>_guidelines.md` and `<repo-root>/docs/guidelines/python/<topic>_guidelines.md` in place for the operator to settle.
