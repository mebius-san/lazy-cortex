---
since: 1.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-html, rewrite-overlay-stubs, --check]}
writes:
  - "docs/guidelines/html/markup_guidelines.md"
  - "docs/guidelines/html/css_guidelines.md"
---
## Why

`/lazy-html.install` writes a new overlay stub under `docs/guidelines/html/`: its header names the topic in lower case, as the file name does (`# Project additions to css guidelines`), and three comment lines point at the canon. A stub an earlier install wrote opens with another header (`# Project additions to CSS guidelines`) and carries one sentence instead, so `/lazy-html.audit` reports its header, and install never rewrites an overlay that is there.

This step rewrites every overlay that still holds, byte for byte, the stub an earlier install wrote into the stub install writes now. An overlay that differs from that stub by any byte is the consumer's and is left as it is; an overlay that is not there is left to install.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<html-cli>` is `bin/lazycortex-html` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-html --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> rewrite-overlay-stubs --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <html-cli> rewrite-overlay-stubs --check --cwd "<repo-root>"` exits 1: no overlay under `<repo-root>/docs/guidelines/html/` still holds the stub an earlier install wrote.
- Step 2 prints one JSON line per overlay that is there, its `path` relative to `<repo-root>` and its `state` `rewritten` or `untouched`. An exit 2 with one line on standard error means an overlay could not be read or written: repair the file that line names and run step 2 again.
