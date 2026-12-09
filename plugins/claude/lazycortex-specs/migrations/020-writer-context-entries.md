---
since: 18.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-writer-context, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

The writer of a release's `code-plan.md` names the project's own check and test commands, and every expert that writes or validates a spec document starts from the system documents of the whole chain of products that own it. These experts run without a shell, so the review plugin hands them the values as context files through the `context_from_verbs` field of the review class: `runners.json`, computed by `resolve-product runners-by-path` on the plan, for the `code-plan` class, and `product-chain.json`, computed by `resolve-product chain-by-path` on the document, for every review class install seeds for spec documents. Install seeds the entries on a new class only. A consumer whose settings already hold the classes keeps them without the entries, so the experts get no such file. The same holds for a class kept in the gitignored local overlay `.claude/lazy.settings.local.json`. The `migrate-writer-context` verb adds each missing entry to the shared class of every seeded kind and to every product-scoped `<kind>@<key>` class of that kind; a class the consumer created under a name of their own is not touched. It migrates each file alone, never creates an overlay that does not exist, and never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-writer-context --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-writer-context --check --cwd "<repo-root>"` exits 1. The check covers `.claude/lazy.settings.json` and, when it exists, `.claude/lazy.settings.local.json`. In each, the `context_from_verbs` of the shared `code-plan` class and of every `code-plan@<key>` class holds an entry named `runners.json`, and that of every class install seeds for spec documents, shared or product-scoped as `<kind>@<key>`, holds an entry named `product-chain.json`, unless the operator set `context_from_verbs` to something that is not a list.
- An entry of that name the operator already wrote, whatever its command, is left as written, and so are every other entry, every other key, the key order and a class of a kind install does not seed, the consumer's own or a renamed one. A missing local overlay is never created.
- The JSON answer of step 2 names the changed classes in `classes_updated`, the tracked file's first and the local overlay's after them.
- Settings that cannot be read make step 2 and the check exit 2 under every flag, never 1, with the error on standard error and no file written.
