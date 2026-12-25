---
since: 23.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-request-folders, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
wake: false
---
## Why

A request may be a folder, `requests/<name>/`, with the note `<name>.md` and attachments beside it. Settings an earlier install wrote know only the file form. The `lazy-spec.request-open` and `lazy-spec.request-apply` routines watch `requests/*.md` and reject every folder-note through `folder_note: false`, and the `request` review class matches `requests/*.md` alone, so a folder request is never opened, reviewed or applied. The review classes also hand their experts no list of attachments, so an expert would read the note without its files.

The `migrate-request-folders` verb adds the mask of a folder request beside every request mask of the two routines and of the `request` classes, takes the `folder_note` clause out of the two routines' filters, and adds the `request-attachments.json` context entry to the `request` classes and to every class whose `context_from_frontmatter` names `spec_source_requests`. It migrates the tracked settings and the local overlay each alone, never creates an overlay that does not exist, and never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-request-folders --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-request-folders --check --cwd "<repo-root>"` exits 1. The check covers `.claude/lazy.settings.json` and, when it exists, `.claude/lazy.settings.local.json`.
- In each, a context entry named `request-attachments.json` the operator already wrote, whatever its command, a `context_from_verbs` value that is not a list, every other key, entry, routine and class, and the key order are left as written. An unregistered routine is not added.
- The JSON answer of step 2 names the changed routines in `routines_updated` and the changed classes in `classes_updated`, the tracked file's first and the local overlay's after them.
- Settings that cannot be read make step 2 and the check exit 2, never 1, with the error on standard error and no file written.
