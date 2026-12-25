---
name: lazy-spec.release-plan-playbook
description: Release-plan chapter of the level playbook — how the operator's plain-text `releases/plan.md` is translated into conditions, stored with the `release-plan write` verb, and what is asked when the text does not settle it. Read by `spec.catalog-coordinator` only on a wake where `release-delta` reports `plan.translated` false.
---
# Release plan — how `spec.catalog-coordinator` translates `releases/plan.md`

Read this file on a wake of a product that owns releases, and only when `release-delta` prints a `plan` object whose `translated` is false: the operator has edited `<spec_path>/releases/plan.md` since it was last read. On any other wake the stored conditions already answer every question.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file, resolved as the catalog playbook's § 3 says. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`.

## 1. What the plan is

The operator writes the plan in plain text: a section per release under its own heading, as the template of a new plan lays it out, or simply a paragraph per release; the active release on top, the next ones below. Both are read the same way. A section names assets in the operator's own words and describes kinds of assets. The text is the operator's. You never edit it, and you never ask the operator to rewrite it as links, keys or tables. The file's frontmatter holds its icon and is no part of the plan.

## 2. Read the text

`Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> release-plan lines <product-key>)` prints `{"digest", "current", "lines"}`: the digest `write` takes, the number of the current release, and the plan's non-empty lines by number. Work from these lines, never from a separate read of the file, because `write` refuses a text that has changed since.

## 3. Translate it into conditions

Write one object per release the text describes, in the order of the text:

```json
[
  {"release": 10, "lines": [1, 2], "rules": [{"type": "bug"}]},
  {"release": 11, "lines": [3], "rules": [{"asset": "chat"}]}
]
```

- `release` — the release's number as the operator wrote it. "The next one" after 10 is 11.
- `lines` — the numbers of every line that describes this release, its heading included. A line that describes two releases stands in both lists. A line leaves the plan when the last release it describes is published, so a line about the plan as a whole belongs to no list.
- `rules` — what goes into the release. An asset enters when any one rule takes it. The keys of one rule hold together:
  - `asset` — one asset, by its folder path relative to the product, when the text names a concrete asset. Find the folder by the operator's words among the product's assets, reading summaries where a name alone does not settle it.
  - `type` — a kind of asset: "all bugs" is `{"type": "bug"}`. Never list today's bugs instead: a bug approved tomorrow has to join by the same rule.
  - `under` — every asset inside one folder of the product.
  - `all` — `true`, for a text that says everything ready goes in.
  - `except` — a list of asset paths the rule never takes, beside at least one key above.

An asset named outright beats a kind, and the release standing higher in the text wins between equals, so a kind needs no `except` for an asset another release names. A release the text only mentions with nothing in it gets an empty `rules` list.

A paragraph about a release already published is translated like any other: `write` removes it from the text.

## 4. Store it

`Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> release-plan write <product-key> --digest <digest> --conditions '<json>')`

The verb commits its own files; they never ride in `commit-note`. It answers `{"status": "done"}`, or `{"status": "refused", "reason"}` with nothing stored:

- the plan has changed since — start again from § 2;
- no such asset, folder or type — correct the name; when the text means something the product does not have, go to § 5;
- any other reason names the malformed part — correct it.

After `done`, run `release-delta` again and carry on with the wake from the fresh answer; an open release that gained an asset is woken as `lazy-spec.release-owner-playbook.md` § 5 says.

## 5. When the text does not settle it

Raise a `[!question]` on the product note, never a guess, when two readings of a line put an asset into different releases, or when a line names something you cannot match to one asset. Quote the operator's words, offer the readings as `- [ ]` options, and store nothing until the answer comes: until then no new asset joins a release, and `# Status brief` says the plan waits for the answer.

After the answer, repeat §§ 2–4 with the reading the operator ticked. An answer that says the asset does not exist yet leaves the line without a rule; `# Status brief` names it.
