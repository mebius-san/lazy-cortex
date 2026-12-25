---
since: 3.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-html, exclude-spec-catalog, --check]}
writes:
  - "project.toml"
wake: false
---
## Why

The settings the plugin ships now leave the project's spec catalog out of the `hcf` and `djl` phases of `chk-html`: the `exclude` list of `[html.hcf]` in `project-defaults.toml` holds `specs/**`. The spec catalog holds documents and their attachments, such as mockups and data samples, which are not the project's code; checked, they turn `chk-html all` red on a project whose own code is clean. Only the catalog in the project root is left out: a directory of the same name elsewhere stays checked.

Install adds only the keys the `[html.hcf]` table lacks, so a project installed before this change keeps its `exclude` list without the new entry. This step appends the catalog to that list when it does not name it yet. Every other entry, the operator's own additions, comments and layout stay as they were. A project with no `project.toml`, no `[html.hcf]` table or no `exclude` key is left alone: install adds the key with the entry already in it. The catalog is the directory `spec.vault_root` of `.claude/lazy.settings.json` names, `specs` when it names none.

## Steps

`<html-cli>` is `bin/lazycortex-html` under the root step 1 prints; `<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-html --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> exclude-spec-catalog --cwd "<repo-root>"`

## Done when

- Step 2 exited 0 and printed one JSON object whose `exclude` is `extended`, `unchanged`, `absent` or `manual-edit`, and whose `manual_edits` name the entry the operator has to add by hand. That line is the step's closing line, which the migrate report quotes for the operator.
- `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> exclude-spec-catalog --check --cwd "<repo-root>"` exits 1: the `exclude` list names the catalog, or the project has no such list yet and install adds it with the entry. A list the verb cannot extend in place keeps the step owed until the operator adds the entry by hand.
