---
since: 18.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-plan-design-validators, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

A release's plan is written from the design of what the release ships, and nobody checked that the plan covers that design: the plan review classes carried no validators. A code plan that named the design material in one general line was approved, and the build then made its own interface in place of the approved one. The plan classes now carry the authors of the design as validators. The designer validates `code-plan`, `test-plan` and `system-test-plan`. The ui-designer validates `code-plan` under the condition `when: the product has ui-design material`, which the review coordinator reads before it wakes that validator. Install names these validators on a new class only. A consumer whose settings already hold the classes keeps them without validators, so its plans stay unchecked. The same holds for a class kept in the gitignored local overlay `.claude/lazy.settings.local.json`.

The `migrate-plan-design-validators` verb adds the missing validators to every class of the three kinds, the shared class and every product-scoped `<kind>@<key>` class alike.

- A validator is the expert of the same domain as the class's first main writer: a class written by `<domain>.planner` gains `<domain>.designer`.
- The slot `designer_review` carries no condition. The slot `ui-designer_review` carries `when` and is added to a `code-plan` class only where a `ui-design` class of the same scope exists in either settings file: the shared `code-plan` beside the shared `ui-design`, `code-plan@<key>` beside `ui-design@<key>`.
- A slot already present and a validator the operator already wired stay as written; only what is missing is added.
- A validator whose expert is not registered under `experts` is not added, and the answer names it in `skipped` with the class and the expert.
- The verb migrates each file alone, never creates an overlay that does not exist, never commits, and changes the stage of no document: an approved `code-plan.md` or `test-plan.md` of an open release stays approved.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-plan-design-validators --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-plan-design-validators --check --cwd "<repo-root>"` exits 1. The check covers `.claude/lazy.settings.json` and, when it exists, `.claude/lazy.settings.local.json`. In each, every class of the three kinds, shared or product-scoped, carries the designer of its writer's domain as a validator, and every `code-plan` class beside a `ui-design` class of its scope carries the ui-designer with its `when`, unless the expert is not registered.
- Every other slot, every other key, the key order and a class of any other kind are left as written. A missing local overlay is never created.
- The JSON answer of step 2 names the changed classes in `classes_updated` and the validators left out in `skipped`, the tracked file's first and the local overlay's after them.
- Settings that cannot be read make step 2 and the check exit 2 under every flag, never 1, with the error on standard error and no file written.
