---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-release-version, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
wake: false
---
## Why

A release's version is now composed of its numbers: the first number is inherited from the product's previous version, the second is the number of the release, the third the number of the build. A product may name several files that state its version, so the setting `release.manifest` with one path became the list `release.version_files`; the release verbs refuse a product that still carries the old key.

A product whose version already runs above what its release numbers give would get a lower version than the one it has, and every release of it would be refused. Such a product keeps the numbering it had, by the release's content: the step writes `release.version_scheme: "delta"` into its record. Every other product takes the new numbering from the next build of its open release, or from its next release. No release note changes, and a published release keeps its version.

The `migrate-release-version` verb reads and writes the tracked settings file and the gitignored local overlay each on its own, and never creates an absent overlay. A product that already names a `version_scheme` is left as it is. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-version --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-version --check --cwd "<repo-root>"` exits 1: no `products.<key>.release` object carries `manifest`, and every product whose next version would be below its present one names `version_scheme`.
- The JSON answer of step 2 names the renamed settings in `renamed` and the products kept off the new numbering in `opted_out`.
- Settings that cannot be read make step 2 and the check exit 2, never 1, with the error on standard error.
