---
since: 1.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-html, drop-settings-section, --check]}
writes:
  - ".claude/lazy.settings.json"
  - "**/.claude/lazy.settings.json"
---
## Why

`chk-html` no longer reads its settings from the `html` section of `.claude/lazy.settings.json`. It reads the `[html.hcf]` table of `project.toml`, which `/lazy-html.install` creates and completes. The old section is read by nothing and must not exist.

This step removes the `html` section from `.claude/lazy.settings.json` of every settings root of the checkout: the repository root and every nested directory that holds its own `.claude/lazy.settings.json`. It copies nothing anywhere and never writes `project.toml`. Every other byte of a settings file stays as it was, and a file without the section is not written.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<html-cli>` is `bin/lazycortex-html` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-html --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> drop-settings-section --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> drop-settings-section --check --cwd "<repo-root>"` exits 1: no `.claude/lazy.settings.json` of the checkout holds an `html` section.
- Step 2 prints one JSON line per settings root, its `root` relative to `<repo-root>` and its `state` `dropped` or `absent`. An exit 2 with one line on standard error means a settings file could not be read as one JSON object, or git could not list the checkout; that settings root was left as it was: repair what the line names and run step 2 again.
