---
since: 6.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-wiki, structure-relocate, --check]}
writes:
  - "docs/structure.md"
---
## Why

The project-structure map `docs/structure.md` nests each entry under the entry of its parent directory. Older releases did not recognise a parent directory whose entry wrote its path in backticks or without the trailing `/`, so the structure curator put the entries below such a directory on the top level of the map. The map reads both spellings now, but the entries already written on the top level stay there: a reader of the map sees them detached from their directory, and a query for the directory's slice misses them.

The `structure-relocate` verb moves every top-level entry that has a described parent directory under the nearest one, together with the entries nested under it, at the place the order of paths gives among the parent's entries. Descriptions and the spelling of every path stay as they were, and an entry with no described parent directory stays where it is. A map with nothing to move keeps its bytes, and a repository without a map has nothing to repair.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<wiki-cli>` is `bin/lazycortex-wiki` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-wiki --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> structure-relocate --repo "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> structure-relocate --check --repo "<repo-root>"` exits 1: no top-level entry of the map has a described parent directory left to move under.
