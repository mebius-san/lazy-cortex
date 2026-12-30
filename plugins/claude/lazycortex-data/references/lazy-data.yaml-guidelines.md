---
description: YAML canon for .yaml and .yml files — layout, structure, keys and values, and the rules the checker enforces.
---
# YAML Standards
<!-- when: unsure whether the YAML canon covers a file, or which phase enforces a YAML rule -->

The rules below apply to every `.yaml` and `.yml` file. Where a rule names a check in backticks (`line-length`), the `dcf` phase of `chk-data` enforces it; a rule that names a yamllint rule (`truthy`) is enforced by the `yml` phase; a rule with neither is judged in review. `lazy-data.checking-guidelines.md` lists every check and every rule.

## Philosophy
<!-- when: naming a YAML key, or about to add an unused, repeated or legacy YAML entry -->

The rules every data file follows beyond what a check proves — one way to write a thing, no entry that carries nothing, keys named for what their values are, no duplication, no compatibility leftovers — are judged in review and stated once, in the "What the review judges" list of `lazy-data.checking-guidelines.md`.

## Layout

### Indentation (`indent`, `indentation`)
<!-- when: indenting a nested YAML mapping or a YAML list under its key -->

- Two spaces per level. No tab character anywhere in leading whitespace (`indent`).
- A nested mapping is two spaces deeper than its key; the items of a sequence are indented under their key, two spaces deeper than it (`indentation`).
- How deep a line is nested is the `yml` phase's to judge; `dcf` reports only the tab.

Correct:

```yaml
# workers of the import service
workers:
  - name: orders
    threads: 4
  - name: invoices
    threads: 2
```

Wrong — the sequence sits in the column of its key:

```yaml
# workers of the import service
workers:
- name: orders
  threads: 4
```

### Line length (`line-length`)
<!-- when: a YAML line is too long, or a long YAML text needs a block scalar -->

- At most `max_line_length` characters — the limit `"${LAZYCORTEX_PYTHON:-python3}" <data-cli> config-get dcf --key max_line_length` prints (`<data-cli>` is the plugin's `bin/lazycortex-data` file under the root `"${LAZYCORTEX_PYTHON:-python3}" cli/cortex/lazy_data_locator.py root lazycortex-data` prints).
- A line whose overflow is one unbreakable token — a URL, a hash — is accepted as it is. Everything else is wrapped: a long text goes into a block scalar.
- The content of a literal or folded block scalar is the author's own layout and is not checked.

### Blank lines and whitespace (`blank-lines`, `whitespace`)
<!-- when: setting blank lines between YAML blocks, line ends or the end of a YAML file -->

- Exactly one blank line separates two logical blocks. Two blank lines in a row never occur, and the file never starts with one.
- No blank line directly before a line that closes a flow mapping or sequence.
- No trailing whitespace. The file ends with exactly one newline.
- Any line end is accepted; every finding names the line the YAML parser counts.

## Syntax (`yml`)
<!-- when: writing YAML colons, commas, hyphens, flow brackets, anchors, booleans, octals or repeated keys -->

- No space before a colon and at most one after it (`colons`); no space before a comma and exactly one after it (`commas`); at most one space after the hyphen of a sequence item (`hyphens`).
- A flow mapping or sequence has no space inside its braces or brackets: `{a: 1}`, `[1, 2]` (`braces`, `brackets`).
- A key appears once in one mapping (`key-duplicates`).
- An alias names an anchor declared above it (`anchors`).
- The only truth values are `true` and `false`, in values and keys alike; `yes`, `no`, `on`, `off` and `True` are not used (`truthy`).
- No octal number, implicit (`010`) or explicit (`0o10`); a value that must keep its leading zero is a quoted string (`octal-values`).

## File structure
<!-- when: about to write a document start or end marker in a YAML file, or to reorder YAML keys -->

- A file of one document needs no `---` at its start and no `...` at its end.
- The order of keys is the author's.

## Comments
<!-- when: about to write a comment in a YAML file -->

YAML comments follow `lazy-data.comment-guidelines.md`: a `#` comment on lines of its own, a purpose comment opening every block, markers, waivers and knowledge blocks.

- The text `yamllint disable` is not written anywhere in a file, in any form (`tool-directive`). A waiver is the only exemption.

## AI output contract
<!-- when: YAML work ends with chk-data findings left, or an edit touches a marker comment in YAML -->

- The whole project is left clean: every finding `chk-data` reports in any file is fixed, or waived with a real reason where its check allows a waiver, whether or not the change opened that file or introduced the finding. Outside a data file that code writes, a finding stays only on the operator's direct order, never on the decision of whoever does the work. A finding in a data file that code writes may stay unfixed: a hand fix is useless there, because the code rewrites the file. The work names that file and the code that writes it.
- A check is never switched off, narrowed or waived to make a finding go away. A waiver states why the data is right as written.
- Marker comments already in a file are never removed, reworded or moved.
