---
since: 7.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-python, overlay-refs, --check]}
writes: []
---
## Why

Steps 001 and 002 move each Python overlay from `docs/guidelines/<topic>_guidelines.md` to `docs/guidelines/python/<topic>_guidelines.md`, for the topics `coding`, `documenting`, `testing` and `checking`. They move the files only. Every place the project itself names an old path keeps naming it: `.claude/CLAUDE.md`, rules and skills under `.claude/`, a guidelines index that links `coding_guidelines.md` from inside `docs/guidelines/`, specs and task notes, `pyproject.toml`, code comments. A reader that follows such a reference finds nothing, or the legacy file no reader uses any more.

These files are the operator's own text, so this step never edits them. A rewrite would have to guess what each sentence means and could change a line the operator wrote on purpose. The step only reports: it lists every tracked file that still names an old overlay path, with the line numbers and the old and the new path of each reference, so the operator can update them. A bare `<topic>_guidelines.md` counts only in a file directly in `docs/guidelines/` whose legacy file is gone; the new paths under `docs/guidelines/python/` are never reported. The step writes no file.

## Steps

`<python-cli>` is `bin/lazycortex-python` under the root step 1 prints; `<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-python --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> overlay-refs --cwd "<repo-root>"`

## Done when

- Step 2 exited 0 and printed one JSON object `{"files": [...]}`, one entry per tracked file with a stale reference, each with its `path` and its `refs` (`line`, `old`, `new`). That line is the step's closing line, which the migrate report quotes for the operator.
- No file changed: the references stay for the operator to update by hand.
