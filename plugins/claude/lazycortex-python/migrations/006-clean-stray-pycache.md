---
since: 10.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-python, clean-pycache, --check]}
writes:
  - "**/__pycache__/**"
---
## Why

`chk-py all` now ends with the `pyc` phase, which fails on every `__pycache__` directory in the project tree outside the venv, git's store, a directory git ignores as a whole and the paths of the project's exclude lists. Bytecode next to the code is synced with the working copy to every machine. A project that ran Python without a bytecode prefix before this change already holds such directories, so its first `chk-py all` after the update would fail on bytecode nobody can trace to a call any more.

This step removes exactly the directories the `pyc` phase would report. Bytecode is rebuilt on demand, so nothing of the project is lost; the directories under the venv, `.git`, `node_modules`, an ignored directory or an excluded path stay.

## Steps

`<python-cli>` is `bin/lazycortex-python` under the root step 1 prints; `<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-python --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> clean-pycache --cwd "<repo-root>"`

## Done when

- Step 2 exited 0 and printed one JSON object whose `removed` lists every directory it deleted and whose `failed` is empty. That line is the step's closing line, which the migrate report quotes for the operator.
- `"${LAZYCORTEX_PYTHON:-python3}" <python-cli> clean-pycache --check --cwd "<repo-root>"` exits 1: no stray `__pycache__` directory is left.
