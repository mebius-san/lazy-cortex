---
since: 5.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-experts, grant-tester-commit, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

The tester of a release now keeps the scenarios of its runs in the product's repository under `trials/<product key>/` and commits each one as soon as it works, so a run stopped by the session limit loses nothing and the next run reuses them. That needs `can_commit_in_repo: true` on its expert entry. An older install left the tester without the key, and step 002 removed it, so the runtime keeps the tester from committing and every run writes its scenarios from scratch.

The `grant-tester-commit` verb writes `can_commit_in_repo: true` on every expert whose `agent` is `lazycortex-experts:lazy-experts.tester` and that carries no such key, in the tracked settings and in the gitignored local overlay `.claude/lazy.settings.local.json`. An explicit value the operator set, `false` included, stays as it is; an overlay that does not exist is never created, and every other key and the key order stay as they are. Step 002 still removes the tester's `workspace` and no longer touches `can_commit_in_repo`.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<experts-cli>` is `bin/lazycortex-experts` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <experts-cli> grant-tester-commit --core-cli "<core-cli>" --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <experts-cli> grant-tester-commit --check --cwd "<repo-root>"` exits 1: every expert naming `lazycortex-experts:lazy-experts.tester` as its agent carries `can_commit_in_repo` in `.claude/lazy.settings.json` and in `.claude/lazy.settings.local.json`.
- The JSON answer of step 2 lists the granted `<expert key>/can_commit_in_repo` pairs of the tracked file in `tester_commit_granted` and of the overlay in `local_tester_commit_granted`.
