---
name: <protocol-short-name>
version: 1
description: <one-line summary — what this protocol governs and who its consumer is>
---
# <protocol-short-name> protocol v1

Canonical contract for jobs dispatched to experts via lazycortex-core's expert runtime queue, where the consumer is `<consumer-skill-or-cli>` (or any other consumer producing `<protocol-short-name>`-shaped jobs).

<!--
SCOPE FENCE (delete this comment before saving, but obey it).

This file is the WIRE contract: what the dispatcher writes into `request.json`,
what the expert writes into `response.json`, the per-kind contents of
`source/` / `context/` / `result/`, and the side-effect rules the expert
must respect while handling ONE request.

DO NOT include in this file:
- `lazy.settings.json` shape — no `routines:`, no `experts:`, no
  `review.classes:` JSON snippets. Consumer config is documented in the
  consumer plugin's functional spec and its configure-wizard skill.
- "How to register this expert" or "where to put this in settings"
  tutorial snippets — those are configure-skill territory.
- Lifecycle prose tied to the consumer's state machine that goes
  beyond what the expert observes per request. Cross-job transitions
  belong in the consumer's spec.

When in doubt: if an expert running this protocol does not need the
information to handle one request, it does not belong here.
-->


## Request shape (`request.json`)

```json
{
  "kind":    "<comma-separated values from the kind enum below>",
  "role":    "<free-form string from class.experts[].role; document reserved values below>",
  "request": "<protocol-specific prose composed by the consumer>",
  "source":  [{"path": "source/<file>", "description": "..."}],
  "context": [{"path": "context/<file>", "description": "..."}],
  "result":  [{"path": "result/<file>", "description": "where to write output"}]
}
```

Field notes:

- `kind` — see `## Kind enum` below.
- `role` — see `## Role vocabulary` below.
- `request` — <describe what the prose looks like; mention if the consumer renders from a template>.
- <document any protocol-specific extra fields, or write "No extra fields.">

## Response shape (`response.json`)

The response envelope — `outcome`, `result`, `error` — belongs to the expert-runtime contract and already reaches every expert through its system prompt. Do NOT restate it here, and never rename its fields: a protocol that prescribes a status field of its own makes the runtime read every failure as a success. Declare only what is yours:

- the values `outcome` takes — see `## Outcome by kind` below;
- any extra fields beyond the envelope.

`outcome=error` is reserved across all protocols — never define a `kind` or non-error `outcome` value named `error`.

<document any protocol-specific extra response fields, or write "No extra fields.">

## Kind enum

- `<kind-1>` — <one-line description of the operation>
- `<kind-2>` — <one-line description>

## Role vocabulary

Document every `role` string the expert prompt knows to handle and how each shifts behaviour. Free-form prose roles are also valid (interpreted as nuanced guidance by the expert prompt).

- `<role-1>` — <how the expert behaves under this role>
- `<role-2>` — <how the expert behaves under this role>

## Outcome by kind

| kind | valid outcomes |
|---|---|
| `<kind-1>` | <list of outcomes> |
| `<kind-2>` | <list of outcomes> |

## Per-kind contents

For each kind, describe what the consumer puts in `source/` / `context/` and what the expert writes to `result/`.

### `<kind-1>`
- **source** — <repo-relative paths the dispatcher declares as `source_paths`; the expert reads each in place from its working directory, nothing is copied. `source/` holds inline content only>
- **context** — <repo-relative paths the dispatcher declares as `context_paths`, read in place; `context/` holds inline content only>
- **result/** — <output files the expert writes>

### `<kind-2>`
- ...

## Side-effect rules

- The expert MAY: <enumerate allowed side-effects, e.g. editing a declared `source` input in place for `kind=review`>
- The expert MUST NOT: <enumerate forbidden side-effects>

## Error categories

| Category | Used when |
|---|---|
| `logical` | <when applicable, or "not used"> |
| `transient` | <when applicable, or "not used"> |
| `technical` | <when applicable, or "not used"> |

Protocols may subset to fewer categories; they may not introduce new category names.

<!--
Authoring notes (delete before saving):

- Placement: `<plugin>/references/<name>-protocol.md` for new files (suffix declares the type and triggers this template via lazy-core.scaffold).
- Versioning by filename: incompatible changes ship as a new file (e.g. `<name>-v2-protocol.md`); the old file stays until consumers migrate. The `version:` field rises by 1 with every change to what the exchange carries, compatible or not; reference strings carry no version.
- Contract source of truth: `plugins/claude/lazycortex-core/references/lazy-core.expert-protocols-contract.md`. The clauses above mirror that contract; consult it for the standard job-dir layout (request.json, READY, source/, context/, result/, response.json, DONE).
-->
