---
description: Markdown shapes of the signals a spec expert leaves for its coordinator — the decision statement, the `[!asset-proposal]`, `[!question]` and `[!decision-candidate]` callouts.
routine_protocol_candidate: true
---
# Markdown: expert signals

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This part owns the shapes a spec expert writes into its own document to signal the coordinator. Callout shape, checkbox rows and the signature that ends every callout below are `lazy-core.markdown-dispatcher-callouts` (§ Agent callout signatures); `<expert name>` in the examples is the writer's registry name. Who raises a signal, when, and what the coordinator does with it belong to `lazy-spec.expert-signals-protocol.md` and the spec playbooks.

## Decision statement shape

```markdown
> [!decision] Short thesis line #spec/decision
> The reason the decision follows from, as plain prose — no label, no field name.
```

A decision that supersedes an earlier one adds a `**Supersedes.**` line naming the prior record by link:

```markdown
> **Supersedes.** [[<path>/decisions#D-007 — thesis|D-007]]
```

- **Tagged block**: the tag makes the block consumer-owned scaffolding — it is never wrapped in marker syntax (`lazy-core.markdown-edit-markers`), and is retired by plain deletion, never rewritten in place.
- **Placement**: the callout stands immediately after its owner — the bullet or paragraph that states the decided principle — never batched at the end of a section and never orphaned between chapters. A `[!decision-candidate]` stands the same way.
- **Reference form after promote**: when approval promotes a block into `decisions.md`, the promote primitive replaces the callout in place with a reference line — the record link followed by the thesis, `[[<path>/decisions#D-NNN — thesis|D-NNN]] — thesis.` — because deterministic code cannot judge which prose owns the decision.
- **Weaving the reference line**: on the document's next writer round, the writer folds that line into the owning text as a bare `[[<path>/decisions#D-NNN — thesis|D-NNN]]` reference at the end of the owning bullet or paragraph and drops the duplicated visible thesis — the owner's own words already state the decision. It is part of the writer's ordinary round, like folding an answered question.

## The `[!asset-proposal]` callout

Three forms, selected by the callout's own qualifier:

```
> [!asset-proposal] create
> category: bug
> slug: csv-export-crash
> description: Exporting more than 10k rows crashes with a stack trace in the CSV writer.
>
> — <expert name>
```

```
> [!asset-proposal] link
> category: bug
> target: bugs/csv-export-crash
> description: Same stack trace already tracked here — this run reproduces it again.
>
> — <expert name>
```

```
> [!asset-proposal] reopen
> category: bug
> target: bugs/csv-export-crash
> description: Regression — the crash returned after yesterday's release.
>
> — <expert name>
```

Fields:

- `category` — names the target product's asset TYPE (any `products[<key>].asset_types` key, or a built-in `feature` / `change` / `bug`); the field keeps its historical name, the value is a type. Open set, not closed to bugs.
- `slug` — only on `create`. A proposed slug.
- `path` — optional, only on `create`. The folder under the product root the asset lands in, the same hint `path=` carries on a spawn line; absent, the type's own `default_path` decides. `lazy-spec.asset-creation-playbook.md` passes it to `lazy-spec.create-asset` as `--path` at materialization.
- `product` — optional, the key of the product the asset belongs to; absent, the product of the document the callout stands in. On a defect of a red test run it is always written: the product whose code carries the defect on `create`, the existing bug's product on `link` / `reopen`.
- `target` — only on `link` / `reopen`. The existing asset's path token relative to the root of its product (`product`) — a bare slug at the product root.
- `link` — only on `link` / `reopen`, right after `target`. A wikilink to the existing asset's note, so the reader opens the asset from the document in one click; `target` stays the field the coordinator acts on. On a defect of a red test run it is always written, as the `link` that `bug-candidates` prints for the bug.
- `description` — a short seed draft in every form. On `create`, this becomes the materialized asset's initial draft content.

Rules:

- **`link` and `reopen`**: bug-only; every other category uses `create`.
- **A defect of a red test run**: the callout in a red run's entry of `test-report.md` carries `product` and, after the fields, `- [ ]` task lines in a fixed order, written in the report's language and left unticked by their author: three under `create`, two under `link` / `reopen`. Their order and meaning are fixed and their wording is not; what each line means is the owners' (`lazy-spec.test-job.md`, `lazy-spec.asset-creation-playbook.md`). More than one ticked: none fires.

  ```
  > [!asset-proposal] create
  > category: bug
  > product: billing
  > slug: csv-export-crash
  > description: Exporting more than 10k rows crashes with a stack trace in the CSV writer.
  > - [ ] <first line, in the report's language>
  > - [ ] <second line, in the report's language>
  > - [ ] <third line, in the report's language>
  >
  > — <expert name>
  ```

  ```
  > [!asset-proposal] link
  > category: bug
  > product: billing
  > target: bugs/csv-export-crash
  > link: [[billing/bugs/csv-export-crash/csv-export-crash]]
  > description: Same stack trace already tracked here — this run reproduces it again.
  > - [ ] <first line, in the report's language>
  > - [ ] <second line, in the report's language>
  >
  > — <expert name>
  ```

- **After materialization**: the coordinator replaces the callout in place with a `[[<path>|<display>]]` wikilink to the resulting (or linked, or reopened) asset.

## The `[!question]` callout (expert-authored)

An expert's own question is a different signal from the spec coordinator's `[!question]` (`lazy-core.markdown-dispatcher-callouts` § Where a question callout stands).

```
> [!question] Should CSV export cap at 10k rows or stream past it? #review/question
> - [ ] Cap at 10k, return a truncation notice
> - [ ] Stream unbounded, accept the memory cost
>
> — <expert name>
```

- **Place**: inside the document the expert is writing — never on a folder-note, never in a sibling doc.
- **Tag**: `#review/question` is mandatory. It is what the review gate, the landing step, and the finalize strip recognise; a `[!question]` without it is operator prose to every consumer — it never blocks Ready, its tick is never read, and it ships verbatim inside the approved document.
- **Options**: the `- [ ]` rows are mandatory — an unchecked checkbox is an ask-the-operator gesture, and this callout is one.

## The `[!decision-candidate]` callout

```
> [!decision-candidate] Used a streaming CSV writer for the full export.
> - [ ] accept
> - [ ] reject — I will decide otherwise (my decision in prose below)
>
> — <expert name>

Buffering the whole export in memory would also work, at the cost of memory growing with the export size.
```

- **Thesis**: names only the call taken ("used X"); how it differs from the alternative goes in prose under the callout, for the operator, and is never carried into a `[!decision]`.
- **Accept / reject pair**: the two checkboxes are mandatory, in this shape, with no explanation and no `★`; the signature follows them.
- **A reject with prose under the callout**: the prose is the operator's own decision, handed to the writer.
- **Ready**: an unanswered candidate blocks the document's Ready state exactly as an unanswered `[!question]` does.
- **Removal**: the landing step drops a ticked candidate the writer left behind, and the finalize step refuses a document that still carries one, ticked or not. The callout never survives into an approved document.
- **Placement**: immediately after the bullet or paragraph whose call it records (§ Decision statement shape), never batched at a section's end.
