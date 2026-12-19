---
since: 1.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-data, exclude-tests, --check]}
writes:
  - "project.toml"
---
## Why

The settings the plugin ships now leave the project's `tests/` directory out of the `dcf` and `yml` phases of `chk-data`: the `exclude` list of `[data.dcf]` in `project-defaults.toml` holds `tests/**`. The data files under `tests/` are fixtures, often malformed on purpose; checked, they turn `chk-data all` red on a project whose own data is clean.

Install adds only the keys the `[data.dcf]` table lacks, so a project installed before this change keeps its `exclude` list without the new entry. This step appends `tests/**` to that list when it lacks it. Every other entry, the operator's own additions, comments and layout stay as they were. A project with no `project.toml`, no `[data.dcf]` table or no `exclude` key is left alone: install adds the key with the entry already in it.

## Steps

`<data-cli>` is `bin/lazycortex-data` under the root step 1 prints; `<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-data --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> exclude-tests --cwd "<repo-root>"`

## Done when

- Step 2 exited 0 and printed one JSON object whose `exclude` is `extended`, `unchanged`, `absent` or `manual-edit`, and whose `manual_edits` name the entry the operator has to add by hand. That line is the step's closing line, which the migrate report quotes for the operator.
- `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> exclude-tests --check --cwd "<repo-root>"` exits 1: the `exclude` list holds the entry, or the project has no such list yet and install adds it with the entry. A list the verb cannot extend in place keeps the step owed until the operator adds the entry by hand.
