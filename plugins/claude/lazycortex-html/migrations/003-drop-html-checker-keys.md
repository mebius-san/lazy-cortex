---
since: 2.0.0
supersedes: [1]
applies_when:
  - {verb: [lazycortex-html, drop-settings-section, --check]}
writes:
  - ".claude/lazy.settings.json"
  - "**/.claude/lazy.settings.json"
---
## Why

`chk-html` no longer reads its checker settings from the `html` section of `.claude/lazy.settings.json`. It reads the `[html.hcf]` table of `project.toml`, which `/lazy-html.install` creates and completes. The three checker keys of the old section, `exclude`, `allowed_languages` and `max_line_length`, are read by nothing. The section itself stays: `html.check_cmd` is the project-runner key the canon names, and any other key of the section is the operator's.

Step 001 removed the whole section, `check_cmd` with it; this step replaces it. It removes only the three checker keys from the `html` section of `.claude/lazy.settings.json` of every settings root of the checkout: the repository root and every nested directory that holds its own `.claude/lazy.settings.json`. A section the removal leaves empty is removed with them. It copies no value anywhere and never writes `project.toml`. Every other byte of a settings file stays as it was, and a file whose section holds none of the three keys is not written.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<html-cli>` is `bin/lazycortex-html` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-html --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> drop-settings-section --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> drop-settings-section --check --cwd "<repo-root>"` exits 1: no `html` section of a `.claude/lazy.settings.json` of the checkout holds `exclude`, `allowed_languages` or `max_line_length`.
- Step 2 prints one JSON line per settings root, its `root` relative to `<repo-root>` and its `state` `dropped` or `absent`. An exit 2 with one line on standard error means a settings file could not be read as one JSON object, or git could not list the checkout; that settings root was left as it was: repair what the line names and run step 2 again.
