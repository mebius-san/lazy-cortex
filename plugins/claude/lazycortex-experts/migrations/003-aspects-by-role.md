---
since: 4.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-experts, assign-aspects, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
  - "**/.claude/lazy.settings.json"
---
## Why

Aspects are now assigned by role: an expert carries the aspects that govern its own work and no other. An older install seeded one list for a whole class, so every entry in `lazy.settings.json[experts]` carries aspects its role no longer composes. Three things in that state break or mislead:

- The plugin no longer ships `lazy-experts.terms-aspect` and `lazy-experts.structure-aspect`: their rules moved into the `lazy-wiki.terms` and `lazy-wiki.structure` skills. An entry that still names either one points at a file that does not exist.
- An entry carries aspects its role does not compose — a writing aspect on a role whose product is code, a product aspect on a role that only checks, the memory persona aspect on a role that executes what another one decided.
- The interpreter is one expert per project, `common.interpreter`: requests are shared by every product. An older install seeded one `<domain>.interpreter` per class, and the `request` review class names one of them.

The `assign-aspects` verb brings the entries to the new state, in the tracked settings and in the gitignored local overlay `.claude/lazy.settings.local.json`, each written through its own layer; an overlay that does not exist is never created.

- The two retired aspects leave every entry, whatever its key and agent.
- An entry `<domain>.<role>` of a role this plugin ships that runs one of this plugin's agents also loses every aspect this plugin ships, and the memory persona aspect, that its role does not compose. Nothing is added, the order of what stays is kept, and an aspect of the project or of another plugin stays.
- The `<domain>.interpreter` entries of the product classes this plugin ships become one `common.interpreter`; an interpreter the operator registered under a domain of their own stays as it is. The one entry is built from the entry the `request` review class names, else from the first one. A `git_author` install seeded follows the new key; one the operator set stays. A `common.interpreter` that already names its agent is kept exactly as it is. Only the tracked file is merged: in the local overlay the verb trims aspects and repoints review classes, and builds, merges and removes nothing. The merged entries are removed, and every review class writer that named one names `common.interpreter`.
- A project nested in the checkout that keeps a git-tracked `.claude/lazy.settings.json` of its own is served by the same experts: in that file a review class writer that names an interpreter no expert answers to names `common.interpreter` too. Nothing else in a nested file changes.
- The review classes are repointed before the merged entries are removed, and a run that stopped midway is finished by the next one.

Two things are left as they are:

- A memory folder `.memory/<domain>.interpreter/` an old entry left behind is not touched: the interpreter keeps no memory any more.
- An interpreter entry of a product class kept in the local overlay `.claude/lazy.settings.local.json`, whole or only a few overriding fields, is never merged and never removed. The verb names it in `local_leftover`, and the operator of the project moves it onto `common.interpreter` or drops it by hand. The same holds for an entry in the tracked file that names no agent, once nobody runs under its key: it is named in `leftover`. A leftover is information: it never makes the check report work.
- The gitignored local overlay of a nested project, `<nested project>/.claude/lazy.settings.local.json`, is never read or written. A `request` review class a nested project keeps there goes on naming the old `<domain>.interpreter`, and the operator of that project changes the name to `common.interpreter` by hand. `/lazy-review.audit` finds such a class: it reports a class that names an expert absent from `experts` as `expert_<name>_missing`.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<experts-cli>` is `bin/lazycortex-experts` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <experts-cli> assign-aspects --core-cli "<core-cli>" --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <experts-cli> assign-aspects --check --cwd "<repo-root>"` exits 1: no entry in `.claude/lazy.settings.json` or `.claude/lazy.settings.local.json` names a retired aspect or carries a shipped aspect its role does not compose, no `<domain>.interpreter` entry of a product domain is left, and no review class of the root or of a nested project names one.
- The JSON answer of step 2 lists, for the tracked file, the removed `<expert key>/<aspect ref>` pairs in `removed`, the merged interpreter keys in `merged` and the repointed review classes in `repointed`, the same for the overlay in `local_removed`, `local_merged` and `local_repointed`, the `<settings file>/<class>` pairs repointed in nested projects in `nested_repointed`, and the partial entries left in place in `leftover` and `local_leftover`.
