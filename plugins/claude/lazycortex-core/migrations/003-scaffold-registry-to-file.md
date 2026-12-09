---
since: 15.0.0
supersedes: []
applies_when:
  - {file_contains: {glob: ".claude/rules/lazy-core.scaffold.md", pattern: "^## Registry\\s*$"}}
writes:
  - ".claude/scaffold.registry.json"
  - ".claude/rules/lazy-core.scaffold.md"
---
## Why

The scaffold registry no longer lives as a `## Registry` block inside the rule `.claude/rules/lazy-core.scaffold.md`. It is the tracked file `.claude/scaffold.registry.json`, read by the `scaffold lookup`, `scaffold list` and `scaffold validate` verbs, and the rule is a short text that carries no registry. A consumer whose rule still holds the block has no registry file: `scaffold lookup` finds no template for any new file, and the next copy of the shipped rule would erase the block together with the operator's `_local` entries.

`/lazy-core.install` moves the block itself before it copies the rule. This step does the same move for a `/lazy-core.migrate` run that no install preceded.

The move keeps every key of the block, `_local` included. Entries the registry file already holds win: the block adds only the keys and templates the file lacks. A key the block writes twice is read as one key. The rule is then replaced by the shipped one.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold migrate-block --scope project --cwd "<repo-root>"`

## Done when

- Step 1 prints one JSON object with `"status": "migrated"`; `"unchanged"` means the rule carried no block.
- `"<repo-root>/.claude/rules/lazy-core.scaffold.md"` has no `## Registry` line and `"<repo-root>/.claude/scaffold.registry.json"` exists.
- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold list --scope project --cwd "<repo-root>"` prints every key and template the block held.
- `"status": "error"` with exit 1 means the block or the registry file does not parse; nothing was written: repair the file `message` names and run step 1 again.
