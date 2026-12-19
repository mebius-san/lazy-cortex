---
since: 20.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-plan-architect-validator, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

A release's plan could make its own decision about the shape of the code and keep it only in the plan. The product's architecture then stopped describing the code, and nothing in the chain noticed. The `code-plan` class now carries the architect as a validator, `architect_review`, beside the designer and the ui-designer: it checks that every decision of the plan about the shape of the code stands in `architecture.md`. The three plan classes also carry `source_verdicts: true`, which lets a validator of a plan answer that its own document must change because the plan's variant is better. The review then closes the plan as `sent-to-source`, and the spec coordinator carries the variant into that document. Install names the slot and the key on a new class only, so a consumer whose settings already hold the classes keeps them unchecked by the architect, and a validator there can never send its own document to be fixed. The same holds for a class kept in the gitignored local overlay `.claude/lazy.settings.local.json`.

The `migrate-plan-architect-validator` verb adds what is missing to every class of the plan kinds, the shared class and every product-scoped `<kind>@<key>` class alike.

- A `code-plan` class gains `architect_review`, the architect of the same domain as the class's first main writer: a class written by `<domain>.planner` gains `<domain>.architect`, with no condition.
- Every `code-plan`, `test-plan` and `system-test-plan` class gains `source_verdicts: true` when the key is absent.
- A slot already present, a validator the operator already wired and a `source_verdicts` value already set stay as written; only what is missing is added.
- A validator whose expert is not registered under `experts` is not added, and the answer names it in `skipped` with the class and the expert.
- The verb migrates each file alone, never creates an overlay that does not exist, never commits, and changes the stage of no document.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-plan-architect-validator --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-plan-architect-validator --check --cwd "<repo-root>"` exits 1. The check covers `.claude/lazy.settings.json` and, when it exists, `.claude/lazy.settings.local.json`. In each, every `code-plan` class, shared or product-scoped, carries the architect of its writer's domain as a validator unless that expert is not registered, and every class of the three plan kinds carries `source_verdicts`.
- Every other slot, every other key, the key order and a class of any other kind are left as written. A missing local overlay is never created.
- The JSON answer of step 2 names the changed classes in `classes_updated` and the validators left out in `skipped`, the tracked file's first and the local overlay's after them.
- Settings that cannot be read make step 2 and the check exit 2 under every flag, never 1, with the error on standard error and no file written.
