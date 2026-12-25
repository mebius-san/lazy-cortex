---
since: 2.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-js, exclude-spec-catalog, --check]}
writes:
  - "package.json"
  - "tsconfig.json"
wake: false
---
## Why

The project files install creates now leave the project's spec catalog out of every JavaScript check: the `exclude` lists of `lazy-js.jscf` and `lazy-js.pch` in `package.json` hold `/specs/`, and `exclude` of `tsconfig.json` holds `specs`. The spec catalog holds documents and their attachments, such as mockups and data samples, which are not the project's code; checked, they turn `chk-js all` red on a project whose own code is clean. Only the catalog in the project root is left out: a directory of the same name elsewhere stays checked.

Install never changes a list the project already has, so a project installed before this change keeps its lists without the new entry. This step appends the catalog to each of the three lists that does not name it yet, and changes nothing else in either file: every other entry, the operator's own keys, comments and layout stay as they were. A file, a section or a list the project does not have is left alone. The catalog is the directory `spec.vault_root` of `.claude/lazy.settings.json` names, `specs` when it names none.

## Steps

`<js-cli>` is `bin/lazycortex-js` under the root step 1 prints; `<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-js --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> exclude-spec-catalog --cwd "<repo-root>"`

## Done when

- Step 2 exited 0 and printed one JSON object whose `lists` map `jscf.exclude`, `pch.exclude` and `tsconfig.exclude` to `extended`, `unchanged`, `absent` or `manual-edit`, and whose `manual_edits` name every list the operator has to extend by hand. That line is the step's closing line, which the migrate report quotes for the operator.
- `"${LAZYCORTEX_PYTHON:-python3}" <js-cli> exclude-spec-catalog --check --cwd "<repo-root>"` exits 1: every list the project has names the catalog. A list the verb cannot extend in place keeps the step owed until the operator adds the entry by hand.
