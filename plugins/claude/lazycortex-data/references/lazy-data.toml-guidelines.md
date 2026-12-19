---
description: TOML canon for .toml files — layout, tables, key-value pairs, and the rules the checker enforces.
---
# TOML Standards

The rules below apply to every `.toml` file. Where a rule names a check in backticks (`toml-layout`), the `dcf` phase of `chk-data` enforces it; a rule without one is judged in review. `lazy-data.checking-guidelines.md` lists every check.

## Philosophy

The rules every data file follows beyond what a check proves — one way to write a thing, no entry that carries nothing, keys named for what their values are, no duplication, no compatibility leftovers — are judged in review and stated once, in the "What the review judges" list of `lazy-data.checking-guidelines.md`.

## Parsing (`parse`)

- A file that does not parse — a key defined twice, a table defined twice, a value TOML does not know — gets one `parse` finding and no other: fix it first.

## Layout

### Key-value pairs and tables (`toml-layout`)

- The `=` of every key-value pair has exactly one space on each side, inside an inline table too: `port = 5432`, `server = { host = "db", port = 5432 }`.
- Every table header and array-of-tables header but the first of the file is separated from what stands above it by a blank line. A run of comment lines directly above a header belongs to it, so the blank line stands above that run.

Correct:

```toml
# connection to the order database
[database]
host = "db.internal"
port = 5432

# retry policy of the upload queue
[uploads]
retries = 3
```

Wrong — no space around `=`, no blank line above the second header:

```toml
[database]
host="db.internal"
[uploads]
retries = 3
```

### Indentation (`indent`)

- No tab character anywhere in leading whitespace.
- A line inside an array or an inline table written over several lines is indented two spaces for every bracket open at its start, one level fewer when it starts by closing a bracket, counted from the line the outermost bracket opened on. Lines outside brackets are not placed.

```toml
# hosts the importer reads from
sources = [
  "https://eu.example.org",
  "https://us.example.org",
]
```

### Line length, blank lines, whitespace (`line-length`, `blank-lines`, `whitespace`)

- At most `max_line_length` characters — the limit `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key max_line_length` prints (`<data-cli>` is the plugin's `bin/lazycortex-data` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_data_locator.py root lazycortex-data` prints); a line whose overflow is one unbreakable token is accepted.
- Exactly one blank line separates two logical blocks. Two blank lines in a row never occur, the file never starts with one, and none stands directly before a line that closes a bracket.
- No trailing whitespace. The file ends with exactly one newline.
- The content of a multi-line string is the author's own layout and is not checked.

## Comments

TOML comments follow `lazy-data.comment-guidelines.md`: a `#` comment on lines of its own, a purpose comment opening every block, markers, waivers and knowledge blocks.

- The text `yamllint disable` is not written anywhere in a file, in any form (`tool-directive`).

## AI output contract

- The whole project is left clean: every finding `chk-data` reports in any file is fixed, or waived with a real reason where its check allows a waiver, whether or not the change opened that file or introduced the finding. Outside a data file that code writes, a finding stays only on the operator's direct order, never on the decision of whoever does the work. A finding in a data file that code writes may stay unfixed: a hand fix is useless there, because the code rewrites the file. The work names that file and the code that writes it.
- A check is never switched off, narrowed or waived to make a finding go away. A waiver states why the data is right as written.
- Marker comments already in a file are never removed, reworded or moved.
