---
since: 17.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-release-rules, --check]}
writes:
  - "{spec_root}/**/releases/releases.md"
---
## Why

A product's releases group note, `releases/releases.md`, now carries two sections the operator writes rules into: `# Build rules` for how a release's build works and `# Test rules` for how its test run works. The coordinator hands both to the jobs through the `job-rules` verb. A note written before this version has neither section, so the operator would have to type the headings and their tags by hand. The `migrate-release-rules` verb adds each missing section, with its tag, right after the note's `# Coordinator rules` section; a section already there is kept as it is, every other byte of the note stays, and the verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-rules --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-rules --check --cwd "<repo-root>"` exits 1: every product's releases group note carries both `# Build rules` and `# Test rules`.
- A releases group note that cannot be read or written, is not UTF-8 text, or holds a code fence left open above the place the sections go, makes step 2 and the check exit 2 under every flag, never 1, with the error naming the note on standard error. A note that fails to read refuses the run before any note is written; one that fails to write leaves the notes before it rewritten. Settle that note and run step 2 again.
