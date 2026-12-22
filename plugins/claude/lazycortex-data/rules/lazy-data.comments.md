---
description: Comment critical reminders for YAML, TOML, JSONC and JSON5 — comment syntax per format, purpose comments, markers, waivers, Contract and Domain knowledge blocks. Triggers on the data files that have comments.
paths:
  - "**/*.yaml"
  - "**/*.yml"
  - "**/*.toml"
  - "**/*.jsonc"
  - "**/*.json5"
---
# Data comments (LLM-read)

Critical reminders of the comment canon for any YAML, TOML, JSONC or JSON5 file. Read the canon before writing or changing a comment: `${CLAUDE_PLUGIN_ROOT}/references/lazy-data.comment-guidelines.md`. Layout, format and checking reminders live in the sibling rule `lazy-data.style.md`.

## Comment syntax

- **YAML and TOML**: `# …`.
- **JSONC and JSON5**: `// …` or `/* … */`.
- **JSON and JSON Lines have no comments**: a file that needs one is written as JSONC or JSON5.
- **A comment stands on lines of its own**, never on a line with data.
- **Comments are English**, whatever language the values hold.

## Purpose comments

- **Every block after a blank line starts with a purpose comment.** A line that closes a bracket starts no block and takes none.
- **It says what the block is for**, never restates the keys, in one line when possible, starting with a lowercase letter.
- **`waiver:` is not a purpose comment.** A block that needs both has the purpose comment first and the waiver below it. Every other marker opens a block.
- **The content of a block scalar or a multi-line string** is outside this rule.

## Markers

Every marker carries a clause after the colon; a bare marker is a finding.

- `TODO: <what is missing>` — unfinished work or a planned change.
- `TMP: <what and until when>` — temporary data that must go before the work is done.
- `DBG: <what it shows>` — diagnostic data used during development.
- `ref: <where>` — a pointer to related data or code elsewhere.
- `opt: <assumption>` — a performance-driven choice; names what outside the marked lines keeps it correct.
- `limit: <ceiling>, <upgrade path>` — a deliberate simplification correct at the current scale.
- `Decision: <chose X, not Y> — <why>` — a recorded fork; the reason continues on the following comment lines.
- `waiver: <reason>` — an intentional exception from a rule of the canon.

There is no `guard:` marker in data files: a comment starting with `guard:` is a plain comment.

## Waivers

- **Placement**: on the line directly above the line a finding names. Comment lines between the waiver and that line belong to the same comment run and do not break the reach.
- **Reach**: one line.
- **Reason**: says why the data is right as written; an empty reason grants nothing.
- **Waivable**: `duplicate-key`, `trailing-comma`, `language`, and every yamllint finding of the `yml` phase. Nothing else.
- **The only exemption mechanism**: the text `yamllint disable` is never written.

## Knowledge blocks

- **Shape**: the header line opens the block, the text follows on the comment lines below — a run of one-line comments, or one `/* */` comment in JSONC and JSON5.
- **Separation**: a blank line separates the block from the data around it and from any other comment; the start of the file and the opening line of the enclosing construct count as a separation above, the end of the file as one below.
- **Placement**: above the entry it describes — a mapping key with its value, a TOML key or `[table]`, a JSONC or JSON5 member — with one blank line between them; that entry then opens with its own purpose comment.
- **`Domain(<group>):`** — a rule of the product the data encodes. The first text line is the title, `# Title`. The text names no key, table or file.
- **The group** is lowercase with at least two dot-separated segments and comes from the project's domain-groups dictionary. A group is never invented: with no fitting group the block is written `Domain(unfiled):` and is reported until it is refiled.
- **`Contract:`** — a promise other code builds on and a plausible edit could silently break. The marker stands alone on its line; the text states what the other side may rely on, never how the data delivers it. A promise nobody builds on, or one no realistic edit can break, is not written.

```yaml
# Domain(shop.checkout):
# # Delivery cost
# Delivery is free from the threshold amount on; below it the flat fee applies.

# delivery settings
delivery:
  free_from: 50
```

## Hard prohibitions

- **Never remove, reword or move a marker already in a file** without the operator's approval.
- **Never write a `Domain(…):` block by hand — dispatch `lazy-data.domain-writer`**; for a `Contract:` block dispatch `lazy-data.contract-writer`.

## Enforcement

The `dcf` phase of `chk-data` reports `comment-placement`, `block-comment`, `marker-clause`, `spec-link`, `comment-markup`, `tool-directive` and `language`. Whether a purpose comment states a purpose, whether a waiver's reason holds and what a knowledge block says are judged in review.
