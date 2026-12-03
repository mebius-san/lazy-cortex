---
since: 2.0.0
supersedes: []
applies_when:
  - {path_exists: "cli/lazy_html_locator.py"}
  - {path_exists: "cli/cortex/lazy_html_locator.py"}
writes:
  - "cli/lazy_html_locator.py"
---
## Why

Install now deploys the plugin locator to `cli/cortex/lazy_html_locator.py` instead of `cli/lazy_html_locator.py`, and the `chk-html` wrapper runs it from there. Install never deletes a consumer file, so a consumer that installed the old version keeps the old copy beside the wrapper. Nothing runs that copy any more, and it never receives a later locator change.

The step applies only once install has deployed the new copy, so a wrapper still waiting for its refresh keeps the locator it runs.

## Steps

`<repo-root>` is the root of the repository being migrated.

1. `rm "<repo-root>/cli/lazy_html_locator.py"`

## Done when

- `cli/lazy_html_locator.py` is absent while `cli/cortex/lazy_html_locator.py` is present.
