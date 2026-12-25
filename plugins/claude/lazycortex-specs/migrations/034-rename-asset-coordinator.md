---
since: 23.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-asset-coordinator, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
  - "{spec_root}/**/*.md"
wake: false
---
## Why

The coordinator of assets is now the expert `spec.asset-coordinator` with the agent `lazy-spec.asset-coordinator`; it was `spec.coordinator` with the agent `lazy-spec.coordinator`. Its two routines are now `lazy-spec.asset-coordinator-watch` and `lazy-spec.asset-coordinator-deletes`. A repository set up earlier still names the old ones: the settings hold the expert, its model tier and both routines under the old keys, open questions in the notes are signed `> — spec.coordinator`, and queued jobs name an agent that no longer exists. Left as it is, both the old and the new routine run, an answer to a question signed the old way wakes nobody, and a queued job fails.

The `migrate-asset-coordinator` verb renames the keys and the values in the tracked settings, in the local overlay and in the user-scope `~/.claude/lazy.settings.json`, each file alone. Where install already added an entry under the new key, one entry stays: the operator's old one, and for a routine the keys install manages come from the new one. The verb signs the callouts anew. It then moves the daemon's state of both routines, the job markers and the job bundles, which are gitignored; they and the user-scope file are therefore not named in `writes`. When `daemon.run_here` names another checkout on this host, that checkout's local overlay, state and jobs move too; its tracked files are never written and receive the change through git. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-asset-coordinator --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-asset-coordinator --check --cwd "<repo-root>"` exits 1: no settings file, signed callout, routine state, job marker or job bundle carries the old name.
- The JSON answer of step 2 names the changed settings files in `settings`, the re-signed documents in `documents`, the checkouts whose state moved in `runtime`, and in `daemon` where this host's daemon runs.
- An exit 2 of step 2 that names a running job means nothing was written: let the daemon finish or cancel that job, then run the migration again.
- On `not-this-host` in `daemon` the daemon runs on another machine: once its checkout has pulled this change, run step 2 there with that checkout as `<repo-root>`, so its state and queued jobs move too.
