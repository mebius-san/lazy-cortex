---
description: Comment canon for YAML, TOML, JSONC and JSON5 — which comment syntax to use, purpose comments, marker comments, waivers, and Contract and Domain knowledge blocks.
---
# Comment Standards
<!-- when: unsure whether a data comment rule is enforced by chk-data or judged in review -->

The comment system is the one the project's other languages use, written in the comment syntax of each data format. Where a rule names a check in backticks (`block-comment`), the `dcf` phase of `chk-data` enforces it; a rule without one is judged in review.

## Which comment syntax
<!-- when: adding a comment to a data file: which syntax, on which line, and what JSON allows -->

| Format | Syntax |
|---|---|
| YAML | `# …` |
| TOML | `# …` |
| JSONC, JSON5 | `// …` or `/* … */` |
| JSON, JSON Lines | none |

JSON and JSON Lines have no comments: nothing in them is commented, waived or annotated, and none of the rules below applies to them. A data file that needs a comment is written as YAML, TOML, JSONC or JSON5.

A comment stands on lines of its own. A comment that shares its line with data, such as one written after a value, is not used (`comment-placement`).

## Purpose comments (`block-comment`)
<!-- when: starting a block of entries after a blank line, or wording the comment that opens it -->

- Every logical block starts with a purpose comment. A block is any run of entries that follows a blank line.
- The comment says what the block is for, in one line when possible. It starts with a lowercase letter; a marker and the text of a knowledge block keep their own capitals.
- It explains the role of the block in the file, never restates the keys: `# retry policy of the upload queue`, not `# keys retries and delay`.
- A line that closes a bracket is not the start of a block and takes no comment.
- A `waiver:` line is not a purpose comment: it exempts a line from a rule and says nothing about the block. A block that needs both has the purpose comment first and the waiver below it. Every other marker — `TODO:`, a knowledge block — is a comment and opens a block.
- The check proves the comment is there. Whether it states a real purpose is judged in review.

```yaml
# connection to the order database
database:
  host: db.internal
  port: 5432

# retry policy of the upload queue
uploads:
  retries: 3
  delay_seconds: 10
```

The content of a YAML block scalar, of a TOML multi-line string and of a JSON5 string continued over a line break is outside this rule.

## Marker comments (`marker-clause`)
<!-- when: writing TODO, TMP, DBG, ref, opt, limit or Decision, or editing near an existing marker -->

A marker is a comment whose text starts with a fixed prefix. The register of the prefix encodes its category: CAPS markers are temporary, Capitalized markers open standalone knowledge blocks, lowercase markers are one-line annotations. A marker already in a file is never removed, reworded or moved without the operator's approval; the review reads the diff for it.

| Marker | Meaning |
|---|---|
| `TODO: <what is missing>` | Unfinished work or a planned change. |
| `TMP: <what and until when>` | Temporary data that must go before the work is done. |
| `DBG: <what it shows>` | Diagnostic data used during development. |
| `ref: <where>` | A pointer to related data or code elsewhere. |
| `opt: <assumption>` | A performance-driven choice; the clause names what outside the marked lines keeps it correct. |
| `limit: <ceiling>, <upgrade path>` | A deliberate simplification that is correct at the current scale. |
| `Decision: <chose X, not Y> — <why>` | A recorded fork; the reason continues on the following comment lines. |
| `waiver: <reason>` | An intentional exception from a rule of this canon. |

- Every marker carries a clause after the colon. A bare marker is a finding.
- The clause keeps the shape the table gives it: a `limit:` names the ceiling, a comma, then the upgrade path; a `Decision:` names the choice, a dash, then the reason — an em dash, or a hyphen with whitespace before it and whitespace or the end of the line after it. `marker-clause` checks the shape; what the clause says is judged in review.
- A data file has no condition to protect, so the canon has no `guard:` marker: a comment that starts with `guard:` is a plain comment.

```toml
# limit: one mirror per region, a list of mirrors once a region needs a fallback
mirror = "https://eu.example.org"
```

## Spec paths and inline code (`spec-link`, `comment-markup`)
<!-- when: a data comment mentions a spec file or puts a name in backticks -->

- A comment never points at a spec file by its path (`<spec-dir>/<name>-design.md`). A spec is renamed, split or deleted while the path in the data stays, and the pointer carries the history of a decision into the file instead of the rule itself: state the rule. A `Decision:` marker's `<path>#D-NNN` token is the one allowed link, because it names a decision record (check `spec-link`, on only when the `dcf` setting `spec_link_paths`, printed by `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key spec_link_paths`, names the project's spec directories; `<data-cli>` is the plugin's `bin/lazycortex-data` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_data_locator.py root lazycortex-data` prints).
- Inline code references in comments and knowledge blocks are wrapped in a single backtick, never the double-backtick pair reStructuredText uses. A run of exactly two backticks in a comment is the wrong flavour, while a full triple-backtick fence is a different construct and is allowed (check `comment-markup`). Keys and string values are data, not prose, and are never judged by this rule.

## Waivers
<!-- when: writing a waiver comment in a data file, or tempted by yamllint disable -->

- A waiver is a `waiver: <reason>` comment on the line directly above the line a finding names. Comment lines between the waiver and that line belong to the same comment run and do not break the reach; a blank line or a line of data does.
- The reason says why the data is right as written. An empty reason grants nothing.
- A waiver covers one line.
- The same waiver silences a finding of either phase: of `dcf`, and of yamllint in the `yml` phase.
- Parsing, indentation, line length, blank lines, whitespace, the layout of JSON and TOML, purpose comments, comment placement, marker clauses, spec paths, double backticks and tool directives are never waivable: they have no legitimate exception. Of the `dcf` checks only `duplicate-key`, `trailing-comma` and `language` are.
- Tool directives such as `yamllint disable` are not used (`tool-directive`). The waiver is the only exemption mechanism, so every exemption carries its reason.

```jsonc
{
  // queues the importer drains, one per line
  "queues": [
    "orders",
    // waiver: a script appends one queue per line, comma included, and never rewrites the line above
    "invoices",
  ]
}
```

## Knowledge blocks
<!-- when: placing blank lines around a Contract or Domain block in a data file -->

A knowledge block is a standalone comment block that records what the data alone cannot say. It is separated by a blank line from the data around it and from any other comment (`marker-clause`). The start of the file counts as a separation above, and so does the opening line of the construct that holds the block when the block is indented deeper than that line: a line that opens a bracket, a mapping key or a sequence item whose value is nested below it. A TOML table header holds the unindented lines below it and counts as a separation above whatever their column. The end of the file counts as a separation below. The project's wiki tooling collects these blocks from every language, so their wording is published prose.

### Format
<!-- when: looking for a sample of a well-formed Domain or Contract block in YAML or JSONC -->

The header line opens the block; the comment lines directly below it are its text, up to the next header. Both shapes are valid in JSONC and JSON5; YAML and TOML have the run of one-line comments only:

```yaml
# Domain(shop.checkout):
# # Delivery cost
# Delivery is free from the threshold amount on; below it the flat fee applies,
# whatever the weight of the order.
```

```jsonc
/*
  Contract:
  The key "endpoint" is read by the deploy script as the base URL of every
  call, so it never ends with a slash.
*/
```

### `Domain(<group>):`
<!-- when: recording a product rule that a setting encodes, or picking its domain group -->

- Describes a rule of the product the data encodes: what a setting means for the product, which values it may take, in which order entries apply, under which condition.
- The group is lowercase with at least two dot-separated segments — the subject area, then the topic, each a lowercase letter followed by lowercase letters, digits and hyphens — and comes from the project's domain-groups dictionary. The shape is checked by `marker-clause`; membership in the dictionary is judged in review. A group is never invented; a block whose group is not in the dictionary yet is written `Domain(unfiled):` and reported until `/lazy-wiki.knowledge-sweep` adds the group and refiles the block.
- The first line of the text is the title, written `# Title`.
- The text names no key, table or file: it describes the product, never the data. Judged in review.

### `Contract:`
<!-- when: a program, loader or test relies on a key or value and an edit could break it -->

- Records a promise other code builds on and a plausible edit could silently break: a key a program reads by name, the shape of a value a loader expects, an entry a test pins.
- `Contract:` stands alone on its line; the promise follows on the next lines.
- The text states what the other side may rely on, never how the data delivers it. Judged in review.
- A promise nobody builds on, or one no realistic edit can break, is not written. Judged in review.

### Where a block sits
<!-- when: choosing the entry or TOML table a Contract or Domain block goes above -->

- A block sits above the entry it describes: the mapping key with its value, the TOML key or `[table]` with its keys, the JSONC or JSON5 member directly below it. One blank line separates the block from that entry, which then opens with its own purpose comment. The separation is checked by `marker-clause`; whether the next entry is the one described is judged in review.

```toml
# Domain(billing.invoices):
# # Payment term
# An invoice is due thirty days after it is issued; a reminder goes out on the
# day it falls due.

# invoice terms
[invoices]
due_days = 30
```

## Language (`language`)
<!-- when: the values or project documents are not in English and a data comment is being written -->

Comments are English, whatever language the values hold and whatever language the project's documents use. The generated documentation is translated from the blocks; the source stays English.
