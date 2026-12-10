---
since: 6.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-experts, grant-tester-commit, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

A tester run can stop before it commits the scenarios it wrote under `trials/`, at its time limit or by a cancel, and the scenarios left uncommitted then halt the runtime as an unclean tree. The runtime now commits, after every session of an expert, the uncommitted files under the path prefixes the expert's entry names in `commit_after_run`, whatever the session's outcome. An older install left the tester without that key, so its leftover scenarios still halt the runtime.

The `grant-tester-commit` verb now also writes `commit_after_run: ["trials/"]` on every expert whose `agent` is `lazycortex-experts:lazy-experts.tester` and that carries neither that key nor an explicit `can_commit_in_repo: false`, in the tracked settings and in the gitignored local overlay `.claude/lazy.settings.local.json`. An explicit value the operator set stays as it is; an overlay that does not exist is never created, and every other key and the key order stay as they are.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<experts-cli>` is `bin/lazycortex-experts` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <experts-cli> grant-tester-commit --core-cli "<core-cli>" --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <experts-cli> grant-tester-commit --check --cwd "<repo-root>"` exits 1: every expert naming `lazycortex-experts:lazy-experts.tester` as its agent and not barred from committing carries `commit_after_run` in `.claude/lazy.settings.json` and in `.claude/lazy.settings.local.json`.
- The JSON answer of step 2 lists the granted `<expert key>/commit_after_run` pairs of the tracked file in `tester_keep_granted` and of the overlay in `local_tester_keep_granted`.
