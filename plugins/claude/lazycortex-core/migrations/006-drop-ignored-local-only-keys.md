---
since: 17.0.0
supersedes: [1, 4]
applies_when:
  - {verb: [lazycortex-core, settings-ignored]}
writes:
  - ".claude/lazy.settings.json"
wake: false
---
## Why

A few keys count only from the local overlay `.claude/lazy.settings.local.json`, because a job can write the tracked `.claude/lazy.settings.json` of its checkout: the whole `sandbox` section, `daemon.git.worktree_bootstrap_cmd`, `daemon.git.post_push_hook`, `daemon.git.allowed_hooks`, the whole `daemon.supervisor` block, `daemon.token_env`, the whole `providers` section, the whole `live_session` section, `external_dirs.root` and `external_dirs.confirmed`. Steps 001 and 004 copied such a key, `daemon.git.post_push_hook`, `daemon.git.allowed_hooks`, `live_session` and the two `external_dirs` keys excepted, from the tracked file into the overlay, so whatever a job wrote there became an active right.

This step supersedes both. It copies nothing: it removes the keys from the tracked file, where they enable nothing, and names them. A checkout that never ran 001 or 004 and still keeps such a key in the tracked file works without that setting until the operator writes it into the overlay: a daemon without `daemon.token_env` refuses to start, a supervisor unit loses its login shell and env files, a worktree job loses its bootstrap, nothing runs after a push, an expert bound to a provider fails at dispatch, a job runs with the default sandbox, and declared external directories are not linked. The operator sets each key they want in the overlay of the checkout that needs it, which for jobs and the daemon is the checkout the daemon runs from. The removed values stay in the git history of the tracked file.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-ignored --drop --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-ignored --cwd "<repo-root>"` exits 1: the tracked `.claude/lazy.settings.json` records none of the keys above.
- Step 1 prints one JSON object: `dropped` names the removed keys without their values, `commands`, present when `daemon.git.post_push_hook` was removed, holds that command in full, `overlay` names the file the operator sets them in, and `note` says how. The migration report quotes it, so the names and the command reach the operator.
