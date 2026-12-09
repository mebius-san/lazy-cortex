---
since: 15.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-core, settings-localize, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

A job can write the tracked `.claude/lazy.settings.json` of its checkout, and the expert pump rebuilds the sandbox file from the `sandbox` settings section before every spawn. A job that added `excludedCommands` or `network.allowedDomains` there ran the next job outside its confinement. The whole `sandbox` section is now read only from the local overlay `.claude/lazy.settings.local.json`, as its path lists and its two switches already were; a `sandbox` section in the tracked file is ignored.

A checkout that declared its sandbox in the tracked file loses that declaration on update: a network allowlist, excluded commands or a `denyWrite` entry no longer reach the sandbox file.

This step merges the tracked `sandbox` section into the local overlay of the checkout and, when `daemon.run_here` names another git checkout on this host for it, into that daemon checkout's local overlay too. A key an overlay already sets is never overwritten; inside an object only the keys the overlay lacks are added, and the section's `_version` stamp is left behind. Then the step removes the section from the tracked file of this checkout only. The daemon checkout's tracked file is never written, because a tracked write dirties the daemon's tree and halts it; the removal reaches it through git. Every other key of each file keeps its value and its place.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-localize --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-localize --check --cwd "<repo-root>"` exits 1: the tracked `.claude/lazy.settings.json` records no `sandbox` section and none of the other local-only keys.
- Step 1 prints one JSON object: `tracked` and `removed` name the keys moved (`sandbox` for the section), `overlays` names each local overlay filled with the keys it `copied` and the keys it already held (`kept`), and `daemon` gives the daemon checkout's `state` — `copied` with its `path` when its overlay was filled, `missing` when `daemon.run_here` names a path on this host that is not a git checkout, or the `daemon-run-here` verdict (`run-here`, `unset`, `invalid-shape`, `not-this-host`) when there is no other checkout here to fill. An exit 2 with one line on standard error means a settings file could not be read as one JSON object, or an overlay holds a non-object where a key must go; nothing was written: repair what the line names and run step 1 again.
- On `not-this-host` the daemon runs on another machine: run `/lazy-core.setup` in that checkout on that host, so its local overlay receives the section before its tracked file loses it through git.
