---
since: 13.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-core, settings-localize, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

The daemon runs outside the sandbox and reads the tracked `.claude/lazy.settings.json` of its checkout, which a job can write. A few keys let the daemon run code outside the sandbox or hand a token away, so they are now read only from the local overlay `.claude/lazy.settings.local.json`, and a value in the tracked file is ignored:

- `sandbox.enabled` and `sandbox.allowUnsandboxedCommands`;
- `daemon.git.worktree_bootstrap_cmd`;
- the whole `daemon.supervisor` block (`dev_mode`, `login_shell`, `env_files` and any other key in it);
- `daemon.token_env`;
- the whole `providers` section.

A checkout that recorded any of them in the tracked file loses it on update: a daemon without `daemon.token_env` refuses to start, a supervisor unit loses its login shell and env files, a worktree job loses its bootstrap, an expert bound to a provider fails at dispatch, and a sandbox switched off in the tracked file is switched on again.

This step copies each such value into the local overlay of the checkout and, when `daemon.run_here` names another git checkout on this host for it, into that daemon checkout's local overlay too. A value an overlay already holds is never overwritten; inside an object only the keys the overlay lacks are added. Values are copied unchanged, so a sandbox switched off stays off until the operator switches it on. Then the step removes the keys from the tracked file of this checkout only. The daemon checkout's tracked file is never written, because a tracked write dirties the daemon's tree and halts it; the removal reaches it through git. Every other key of each file keeps its value and its place.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-localize --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-localize --check --cwd "<repo-root>"` exits 1: the tracked `.claude/lazy.settings.json` records none of the keys above.
- Step 1 prints one JSON object: `tracked` and `removed` name the keys moved, `overlays` names each local overlay filled with the keys it `copied` and the keys it already held (`kept`), and `daemon` gives the daemon checkout's `state` — `copied` with its `path` when its overlay was filled, `missing` when `daemon.run_here` names a path on this host that is not a git checkout, or the `daemon-run-here` verdict (`run-here`, `unset`, `invalid-shape`, `not-this-host`) when there is no other checkout here to fill. An exit 2 with one line on standard error means a settings file could not be read as one JSON object, or an overlay holds a non-object where a key must go; nothing was written: repair what the line names and run step 1 again.
- On `not-this-host` the daemon runs on another machine: run `/lazy-core.setup` in that checkout on that host, so its local overlay receives the values before its tracked file loses them through git.
