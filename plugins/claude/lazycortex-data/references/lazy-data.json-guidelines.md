---
description: JSON canon for .json, .jsonc, .json5 and .jsonl files — which variant to use, layout, objects and arrays, and the rules the checker enforces.
---
# JSON Standards
<!-- when: unsure whether the JSON canon covers a file, or which tool enforces a JSON rule -->

The rules below apply to every file of the JSON family: JSON (`.json`), JSONC (`.jsonc`), JSON5 (`.json5`) and JSON Lines (`.jsonl`). Where a rule names a check in backticks (`json-layout`), the `dcf` phase of `chk-data` enforces it; a rule without one is judged in review. `lazy-data.checking-guidelines.md` lists every check.

## Philosophy
<!-- when: naming a JSON key, or about to add an unused, repeated or legacy JSON entry -->

The rules every data file follows beyond what a check proves — one way to write a thing, no entry that carries nothing, keys named for what their values are, no duplication, no compatibility leftovers — are judged in review and stated once, in the "What the review judges" list of `lazy-data.checking-guidelines.md`.

## Variants (`parse`)
<!-- when: choosing between .json, .jsonc, .json5 and .jsonl, or a JSON file does not parse -->

| Extension | Variant | What it accepts beyond strict JSON |
|---|---|---|
| `.json` | strict JSON (RFC 8259) | nothing |
| `.webmanifest` | strict JSON (a Web App Manifest) | nothing |
| `.jsonc` | JSON with comments | `//` and `/* */` comments, a trailing comma |
| `.json5` | JSON5 | comments, a trailing comma, unquoted keys, single-quoted strings and the rest of JSON5 |
| `.jsonl` | JSON Lines | one strict JSON value per line |

- A `.json` file is strict JSON, whatever the program that reads it tolerates: no comment, no trailing comma, no `NaN` or `Infinity`, no control character inside a string, nothing after the top-level value. A file that needs comments takes the `.jsonc` or `.json5` extension.
- A JSON Lines file holds one JSON value on every line and no blank line.
- A file that does not parse gets one `parse` finding and no other: fix it first.

## Layout

### Indentation (`indent`)
<!-- when: indenting nested objects and arrays in JSON, or starting a JSON Lines line -->

- Two spaces per level. No tab character anywhere in leading whitespace.
- A line that starts with a value, a key, a comment or a closing bracket is indented two spaces for every bracket open at its start, one level fewer when it starts by closing a bracket.
- Every line of a JSON Lines file starts in the first column.

### Objects (`json-layout`, `duplicate-key`)
<!-- when: writing the members of a JSON object: lines, colon spacing, repeated keys -->

- An object written over several lines holds one member per line.
- No space before the colon of a member and exactly one after it, in every object: one written over several lines, one on one line, and a JSON Lines line alike.
- A key appears once in one object (`duplicate-key`): a repeated key silently replaces the earlier value.

Correct:

```json
{
  "name": "orders",
  "retries": 3,
  "regions": ["eu", "us"]
}
```

Wrong — two members on one line, a space before a colon:

```json
{
  "name": "orders", "retries" : 3
}
```

### Arrays (`json-layout`)
<!-- when: deciding whether a JSON array goes on one line or several -->

- An array of values that hold no other value — strings, numbers, `true`, `false`, `null` — stays on one line when it fits the line limit there.
- An empty array, and one that holds an object or another array, holds a comment, or has an item written over several lines, keeps the layout its author gave it.

### Trailing commas (`trailing-comma`)
<!-- when: ending the last member of a JSON object or the last item of a JSON array -->

- No comma after the last member of an object or the last item of an array. In JSONC and JSON5 it is a `trailing-comma` finding; in strict JSON and JSON Lines it is a `parse` finding.

### Line length, blank lines, whitespace (`line-length`, `blank-lines`, `whitespace`)
<!-- when: a JSON line is too long, or blank lines and the end of a JSON file need setting -->

- At most `max_line_length` characters — the limit `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key max_line_length` prints (`<data-cli>` is the plugin's `bin/lazycortex-data` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_data_locator.py root lazycortex-data` prints); a line whose overflow is one unbreakable token is accepted.
- In JSON, JSONC and JSON Lines a line that holds one string value and nothing else — an optional `"key": `, the string, an optional comma — is accepted at any length: JSON cannot wrap a string. A line with a second value, a bracket or a comment is measured as usual. JSON5 gets no such exception, because it can continue a string over a line break.
- Exactly one blank line separates two logical blocks. Two blank lines in a row never occur, the file never starts with one, and none stands directly before a line that closes a bracket.
- No trailing whitespace. The file ends with exactly one newline.
- The content of a JSON5 string continued over a line break is the author's own layout and is not checked.

## Comments
<!-- when: about to write a comment in a JSON, JSONC or JSON5 file -->

JSON and JSON Lines have no comments. JSONC and JSON5 comments follow `lazy-data.comment-guidelines.md`: a `//` or `/* */` comment on lines of its own, a purpose comment opening every block, markers, waivers and knowledge blocks.

- The text `yamllint disable` is not written anywhere in a file, in any form (`tool-directive`).

## AI output contract
<!-- when: JSON work ends with chk-data findings left, or an edit touches a marker comment in JSON -->

- The whole project is left clean: every finding `chk-data` reports in any file is fixed, or waived with a real reason where its check allows a waiver, whether or not the change opened that file or introduced the finding. Outside a data file that code writes, a finding stays only on the operator's direct order, never on the decision of whoever does the work. A finding in a data file that code writes may stay unfixed: a hand fix is useless there, because the code rewrites the file. The work names that file and the code that writes it.
- A check is never switched off, narrowed or waived to make a finding go away. A waiver states why the data is right as written.
- Marker comments already in a file are never removed, reworded or moved.
