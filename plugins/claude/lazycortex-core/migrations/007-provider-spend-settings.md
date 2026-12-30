---
since: 17.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-core, settings-provider-spend, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
wake: false
---
## Why

The runtime now stops the jobs of each provider at a boundary of its own, so the single key `daemon.rate_limit_guard.warning_utilization_threshold`, a share between 0 and 1 for the Claude subscription alone, is no longer read. Its place is taken by `daemon.rate_limit_guard.stop_at_percent`, an object of percents keyed by provider name. A checkout that set the old key would silently work with the shipped boundary of 97 percent.

A provider entry now also says how the provider is paid, in `billing`: `api` or `subscription`. An entry without the key is read as `api`, which is what every entry written before was; this step writes the kind down, so the file says it.

The step moves the old share to `stop_at_percent.claude` in both settings files, times one hundred, and removes the old key. A boundary already set for `claude` is kept. An old value that was no usable share (zero, negative or not a number) is removed and named in the output, and the shipped boundary applies. Then it adds `billing: "api"` to every provider entry of the local overlay that has none. Every other key keeps its value and its place. No provider gets an account or a weekly limit: the operator sets those with `/lazy-core.providers`.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-provider-spend --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-provider-spend --check --cwd "<repo-root>"` exits 1: neither settings file holds the old key, and every provider entry of the local overlay names its billing kind.
- Step 1 prints one JSON object: `changes` lists what changed in each file, and `dropped` names an old value that could not be converted. The migration report quotes both. An exit 2 with one line on standard error means a settings file could not be read as one JSON object; nothing was written: repair what the line names and run step 1 again.
