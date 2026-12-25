---
since: 11.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-python, exclude-spec-catalog, --check]}
writes:
  - "pyproject.toml"
wake: false
---
## Why

The checker sections the plugin ships now leave the project's spec catalog out of every Python check: the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and the `ignore-paths` list of `[tool.pylint]`. The spec catalog holds documents and their attachments, such as mockups and data samples, which are not the project's code; checked, they turn `chk-py all` red on a project whose own code is clean. Only the catalog in the project root is left out: a directory of the same name elsewhere stays checked.

Install merges a checker section only when it is absent and completes only the sub-keys a section lacks, so a project installed before this change keeps its lists without the new entry. This step appends the entry to each list that does not name the catalog yet. Every other entry, the operator's own additions, comments and layout stay as they were. A section or a list the project does not have is left alone: install adds it later with the entry already in place. The catalog is the directory `spec.vault_root` of `.claude/lazy.settings.json` names, `specs` when it names none.

## Steps

`<python-cli>` is `bin/lazycortex-python` under the root step 1 prints; `<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-python --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> exclude-spec-catalog --cwd "<repo-root>"`

## Done when

- Step 2 exited 0 and printed one JSON object whose `lists` map each checker list to `extended`, `unchanged`, `absent` or `manual-edit`, and whose `manual_edits` name every list the operator has to extend by hand. That line is the step's closing line, which the migrate report quotes for the operator.
- `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> exclude-spec-catalog --check --cwd "<repo-root>"` exits 1: every list the project has names the catalog. A list the verb cannot extend in place keeps the step owed until the operator adds the entry by hand.
