---
since: 18.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-journal-playbook, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

The experts that write a record of work — a build report, a test report, a test plan, a bug report — no longer carry a writing aspect: aspects are assigned by role, and a role whose product is code, data or a verdict gets none for the sake of its journal. The rules of such a record now reach the job as a playbook, `lazycortex-experts:lazy-experts.work-journal-job`, named in the `protocols` of the review class that dispatches the writer. Install names it on a new class only. A consumer whose settings already hold the classes keeps them without the playbook, so the writers get no rule for how an entry of the record is worded. The same holds for a class kept in the gitignored local overlay `.claude/lazy.settings.local.json`.

The `migrate-journal-playbook` verb adds the playbook last in `protocols` of the shared class of each of the kinds `system-test-plan`, `test-plan`, `code-report`, `test-report` and `bug`, and of every product-scoped `<kind>@<key>` class of those kinds. A class of any other kind is not touched, and neither is a class whose `protocols` is absent or not a list. It migrates each file alone, never creates an overlay that does not exist, and never commits. In a repository where the experts plugin is not installed it changes nothing: the playbook it would name does not exist there.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-journal-playbook --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-journal-playbook --check --cwd "<repo-root>"` exits 1. The check covers `.claude/lazy.settings.json` and, when it exists, `.claude/lazy.settings.local.json`. In each, the `protocols` list of every class of the five kinds, shared or product-scoped as `<kind>@<key>`, names `lazycortex-experts:lazy-experts.work-journal-job`, unless the operator left the class without `protocols` or set it to something that is not a list.
- Every other protocol, every other key, the key order and a class of any other kind are left as written. A missing local overlay is never created.
- The JSON answer of step 2 names the changed classes in `classes_updated`, the tracked file's first and the local overlay's after them.
- Settings that cannot be read make step 2 and the check exit 2 under every flag, never 1, with the error on standard error and no file written.
