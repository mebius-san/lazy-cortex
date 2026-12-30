---
name: lazy-spec.split-job
version: 1
description: Split-job protocol for the main writer of a spec document that outgrew its size limit — the request and result contract of the one job queued to divide it, before its next edit opens or after its review closed. The writer chooses the parts; the script moves the text.
---
# lazy-spec.split-job v1

Canonical contract of the job that chooses how one large document is divided into parts. The consumer is the `lazycortex-specs` verb `split-before-edit`, called before an edit of the document, or `split-approved`, called after its review closed; the expert is the main writer of the document's review class. An edit that waits for this job opens when the split is made. How the consumer applies the result is out of scope for this contract.

## Request shape (`request.json`)

```json
{
  "kind":   "split",
  "role":   "<free-form string transported from the expert's config>",
  "doc":    "<repo-relative path of the document>",
  "then":   "start | submit, or null",
  "expert": "<main-writer override of the waiting edit, or null>",
  "result": [{"path": "result/split-plan.json"}]
}
```

- The consumer writes no `request` prose: this contract is the whole instruction.
- `doc` — the document to divide. The expert reads it from the working tree. It is over its size limit, so it is read in portions until its end.
- `then` and `expert` — the consumer's own record of the edit that waits, `then` being null when none does. The expert ignores both.

## Kind enum

- `split` — choose the parts of `doc` and return the plan.

## Outcome by kind

| kind | valid outcomes |
|---|---|
| `split` | `done`, `error` |

`outcome=error` is reserved across all protocols. The envelope — `outcome`, `result`, `error` — belongs to the expert-runtime contract.

## How the parts are chosen

1. What the parts of each document type are is stated in `lazy-spec.expert-signals-protocol.md` § A document too large for one file. One part holds everything one reader needs to do one piece of work. Sections that are read together and change together go to one part, wherever they stand in the document.
2. The document itself stays the entry: it keeps what every reader needs, such as the goal, the overall shape and the rules that hold for all parts. A section that is short and general stays.
3. Each part and what stays in the document fit the size limit with room to grow. A part that would itself be over the limit is divided into two parts by meaning, never at an arbitrary place.
4. The fewest parts that satisfy the points above are chosen. A part with a few lines is not a part.
5. A section already moved by an earlier split stays where it is: the plan names only sections that stand in `doc`. The names of the parts in the document's `# Parts` section are taken.
6. The section `# Parts` and every section whose first line is a `#protected/…` tag are never named in the plan.

The consumer copies the link and footnote definitions a moved section uses into its part, so a definition is never a reason to keep sections together.

The expert changes no wording. An edit that seems needed is made in the waiting review, not here.

## Result format (`result/split-plan.json`)

```json
{
  "parts": [
    {
      "name": "<file name without the extension>",
      "summary": "<one line: what the part holds>",
      "sections": [ "<heading path>", [ "<heading>", "<heading>" ] ]
    }
  ]
}
```

- `parts` — a non-empty list, in the reading order.
- `name` — letters, digits, `-` and `_`, starting with a letter or a digit. It is unique in the plan, and it is none of the name of the document, `history` and `archive`. Names that differ only in letter case count as one name. It follows the naming language of the document's own folder.
- `summary` — one line telling the reader when to open the part, in the effective language of `doc`: the expert resolves it with the `resolve-language` verb, as `lazy-spec.expert-signals-protocol.md` § Language describes.
- `sections` — each entry names one section with everything under it, by its headings from the first level down. A string joins them with ` / `; a list is used when a heading itself contains `/`. The headings are copied as the document spells them, without the `#` signs. A section inside another named section is not named again.

When the document cannot be divided by meaning, the outcome is `error` with the category `logical` and one sentence of the reason. The edit then opens on the whole document.

## Side-effect rules

- The expert MAY write `result/split-plan.json` and `response.json` inside its job dir.
- The expert MUST NOT edit `doc` or any other tracked file, creates no part and makes no commit.

## Attachments

This channel permits no attachments. The whole output is `result/split-plan.json`.

## Error categories

| Category | Used when |
|---|---|
| `logical` | The document is missing or empty, or no division by meaning exists. |
| `transient` | The Claude subprocess crashed or timed out — the runner should retry. |
| `technical` | not used |
