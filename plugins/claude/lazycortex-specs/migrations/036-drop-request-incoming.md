---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-request-incoming, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
wake: false
---
## Why

The plugin no longer takes requests from an incoming folder. The command its routine `lazy-spec.request-incoming` runs is gone, so a repository that still registers the routine calls a command that does not exist. The setting `spec.request_incoming_dir` has no reader any more, and the folder `requests/.incoming` waits for deliveries nobody takes.

The `migrate-request-incoming` verb removes the routine and the setting from the tracked settings and from the local overlay, each file alone, and deletes the folder when it holds no file. When `daemon.run_here` names another checkout on this host, that checkout's overlay and folder are cleaned too; its tracked files are never written and receive the change through git. On any other machine the plugin's daily cleanup deletes the folder in the daemon's checkout once the change has arrived there. A folder that holds a file, is a symlink or lies outside the repository is left as it is and named in the answer. Requests and their archive are not touched.

Git ignores the folder, so its deletion never shows in the tree. The `.gitignore` line was written by the plugin's install skill, and the install skill removes it. The daemon itself drops the routine's scheduling state and closes its open incidents once the routine is no longer registered.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-request-incoming --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-request-incoming --check --cwd "<repo-root>"` exits 1: neither settings file holds the routine or the setting, and no empty intake folder is left.
- The JSON answer of step 2 names the changed settings files in `settings`, the deleted folders in `removed`, the folders left in place in `kept`, and in `daemon` where this host's daemon runs.
