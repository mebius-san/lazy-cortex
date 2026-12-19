---
since: 20.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-release-deploy, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
  - "{spec_root}/**/*.md"
---
## Why

Deploying a release left the plugin: a product no longer declares where its builds are deployed or where its tester works, the `release-deploy` verb is gone, `Publish` deploys nothing and the tester always works on a local instance it brings up inside its own job. The `release.deploy` and `release.test` objects of a product's settings record therefore have no reader any more; left in place they only suggest that a deploy still runs. A `Deploy staging` row an earlier version hung in the `# Gates` of a release note has no tick handler left either, so it would hang there forever and a tick on it would launch nothing. The step drops both objects from every product of `.claude/lazy.settings.json` and of the gitignored local overlay `.claude/lazy.settings.local.json`, and the `Deploy staging` rows, ticked or not, from release status notes. Each settings file is read and written alone, never as the merged view, and an overlay that does not exist is never created. The deploy lines an earlier version journaled in a release's `# History` stay: they are plain text and still read without error.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-deploy --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-deploy --check --cwd "<repo-root>"` exits 1: in neither `.claude/lazy.settings.json` nor `.claude/lazy.settings.local.json` does a `products.<key>.release` object carry `deploy` or `test`, and no release status note under the spec content root carries a `Deploy staging` row in its `# Gates`.
