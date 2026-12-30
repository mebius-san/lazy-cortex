---
name: lazy-spec.release-owner-playbook
description: Release-owner chapter of the level playbook — which product owns releases, the `Start release` row that opens one and what holds it, the release start, the `Revise architecture` row that keeps the product's `architecture.md` current with the approved designs, and the release plan with the releases of other products it waits for. Read by `spec.catalog-coordinator` on a product note that owns releases, beside the catalog playbook.
---
# Release owner — how `spec.catalog-coordinator` opens a release

Extracted from § 3 of `lazy-spec.catalog-playbook.md`, loaded on demand: read this file on every wake of a product note that owns releases, after that playbook. Every bare "§ N" below names a section of the catalog playbook.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file, resolved as the catalog playbook's § 3 says. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## 1. Which product owns releases

Releases are owned by the outermost product in the chain whose record declares a `source`. A product nested under such an owner owns none, even when it declares a `source` of its own whose paths lie inside its parent's: that `source` only narrows the code area for `sync-with-code` and the audit. Only a nested `source` naming a path outside the parent's source paths is a configuration error, which `lazy-spec.product-config` refuses and `lazy-spec.audit` reports.

## 2. The `Start release` row

The row joins the catalog playbook's launch-checkbox table (§ 3) on this product's note, reconciled by the same discipline as every row there:

| Checkbox | Appears when | On tick |
|---|---|---|
| `Start release` | the level is a product root that owns releases AND the delta is non-empty AND no release is open (§ 5) AND the architecture is current AND no conflict is open AND the plan and the releases of other products allow it (below) | create the release from the delta, then wake its coordinator — the release start below |
| `Revise architecture` | the level is a product root that owns releases AND `architecture.md` is `approved` AND outside review AND `release-delta` reports `architecture.behind` non-empty | bring `architecture.md` up to date and open its review — § 4 below |

**What holds `Start release`.** Every fact comes from `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> release-delta <product-key>`, never from reading the tree by hand:

- **The architecture is current** when `architecture.behind` is empty: `architecture.md` is `approved`, and approved later than the start document of every asset in the delta. A product whose `# Coordinator rules` declare that it carries no architecture document is always current: call the verb there as `release-delta <product-key> --no-architecture`, which reports nothing in `architecture.behind` even while an `architecture.md` file exists. A product with no `architecture.md` file gets nothing behind without the flag.
- **No conflict is open** when `conflicted` is empty: neither the product's level notes nor the notes of the delta's assets carry an open coherence conflict. The operator closes one with `Resolve here` or `Not a conflict` (`lazy-spec.coordination-playbook.md` Chapter 19).

- **The plan and the releases of other products allow it** when `plan` is null, or when `plan.translated` is true, `waits` and `waits_pending` are empty, and no entry of `cycle` names this product with the release `plan.current` (§ 5).

While any of them holds the row down, `# Status brief` says so in plain words, and the sentence goes on the wake where the reason is gone: which approved designs the architecture does not cover yet and that `Revise architecture` waits for a tick — or `Write architecture`, when the document does not exist — which notes carry a conflict, and what § 5 names.

## 3. The release start

`Start release` is the one row whose tick is not a document: on it, run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> release-scaffold <product-key>`, which creates `releases/<NNNNN>/` with its status note, moves the finished releases still in `releases/` into `releases/archive/`, `spec_includes` filled from the delta and the version written, and then `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> coordinator-dispatch --release-start <release-note>`, which wakes the release's own coordinator once — the one downward hop a level ever makes. The version is composed of the release's own numbers, and you choose nothing (`lazy-spec.release-type.md`, "The version"); only in a product whose `release.version_scheme` is `delta` do you judge the version part over the whole delta — the asset types are a hint, not a rule — and add `--bump <part>`. A refusal creates no release: put its reason into `# Status brief`. Both are verbs, not jobs; the release coordinator hangs the release's own rows and dispatches the build on the operator's tick there (`lazy-spec.release-type.md`). The delta itself is `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> release-delta <product-key>`: read it on every wake of a product that owns releases, hang `Start release` by the rule of § 2, and name what it holds back and why in `# Status brief`.

## 4. `Revise architecture`

Ticked together with `Review architecture.md`, it fires neither: both are unticked and `# Status brief` asks for one (`lazy-spec.coordination-playbook.md`, "Ticks that contradict each other fire neither").

The architecture is the product's and is one for all its releases: it is brought up to date here, on the product note, when an approved design is not covered yet — never inside a release. The row hangs whether or not a release is open.

On the tick, read `architecture.behind` from `release-delta` and write ONE `> [!todo]` callout into `architecture.md` naming the start document of every asset listed there, telling the writer to bring the architecture up to date with those approved designs and to change nothing else. Then open the document's review at the writer round with `Skill(lazycortex-review:lazy-review.start, "<doc>")`. The review's coordinator carries the command out as the round's input (`lazy-review.doc-review-protocol.md`), and the review then runs as any other. The tick dispatches no job, and the callout is one of the three writes this coordinator ever makes into a document's body, beside the one `Resolve here` makes and the replacement of a handled proposal's callout.

The writer may leave the text as it is when the architecture already covers the designs. The approval of the review is what counts either way: it restamps the document's approval moment (`promote-approved --transitioned`, catalog playbook § 1), and `architecture.behind` reads empty from then on.

**A verdict wakes an open release.** On the `DOC_TRANSITION` that turns `architecture.md` `approved`, find the open release with `release-delta`; when one is open, wake it with `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> coordinator-dispatch --release-start <release-note>`, where `<release-note>` is a repo-relative path, so it can hang its `Rebuild` row for the designs the architecture now covers (`lazy-spec.release-type.md`, "Rebuild"). A rejected revision wakes nothing and is not rolled back: `Start release` stays held until the document is approved again.

## 5. The release plan

The operator may say which assets go into which release, in plain text, in `<spec_path>/releases/plan.md`. A product without that file works by §§ 1–4 alone: `release-delta` prints `plan: null` with empty `waits`, `waits_pending` and `cycle`, and nothing below applies.

**The text is translated once per edit.** The operator's edit of the file wakes this note. While `plan.translated` is false, read `lazy-spec.release-plan-playbook.md` and translate the plan before you act on the delta; until it is translated no new asset enters any release and `Start release` stays down. While it is true, never open the plan or that playbook: code applies the stored conditions, and an asset approved later joins its release by them.

**The delta already follows the plan.** `included` holds what ships in the current release, `plan.current`. `excluded` names the rest: `planned-later` with its `release` is not a reason for anything on this wake and holds nothing; `not-in-plan` is an asset no release of the plan takes. The documents of a later release's assets are written and reviewed as usual; only their code waits.

**An asset no release takes is asked about.** For every asset in `plan.unassigned`, raise one `[!question]` naming the asset and offering the current release, each later release of `plan.described`, and "leave outside the plan". One question may carry several assets, each with its own options. On the answer run `release-plan assign <product-key> <asset> --release <n>`, or `--outside`, then read `release-delta` again. The operator's text is never edited for it. An asset missing from `plan.unassigned` is settled and is never asked about again.

**An open release that gained an asset is told.** After a `release-plan write` or `release-plan assign` that answered `done`, read `release-delta` again. When a release is open, `included` lists an asset that is not in its `spec_includes`, and `architecture.behind` is empty, wake the release with `coordinator-dispatch --release-start <release-note>`, so it can hang its `Rebuild` row.

**A release waits for the releases it depends on.** `waits` lists what other products must release first: `asset` cannot work without the feature whose status note is `needs`, which release `release` of `product` carries, or no release yet when `release` is null. `waits_pending` lists assets whose needs are still being searched for; the search ends by itself and wakes this note with `asset-approved`. A search runs once per approved text, so a feature another product adds later is found only after the asset's start document changes and is approved again. `# Status brief` names each wait in one sentence: which asset, which feature, which release of which product. This note is woken with `release-closed` when the needed feature is released or cancelled. The waits hold only a start: an asset the plan puts in an open release joins its `Rebuild` as usual.

**A circle is the operator's to break.** When `cycle` is non-empty, the releases it lists wait for each other and none of them can start; each entry's `waits` names the assets that tie it to the next one. A circle that runs only through later releases holds nothing now, but is asked about all the same. Raise one `[!question]` per circle, naming the releases and the features behind them, and offer the ways out as options: moving a named asset to another release, or releasing without it. Apply the answer through `release-plan assign`, or, when the plan names the asset outright, say in `# Status brief` which line the operator has to change; `release-plan lines <product-key>` prints the lines. A circle the operator has already answered about is not asked about again: while it stands, only `# Status brief` names it.

**The list of planned releases.** After the last verb that changes the delta, run `release-plan render`: it writes the `# Release plan` section of `releases/releases.md`, which shows what each release holds now and what it waits for. On a wake where `plan` is null, run it once when `releases.md` still carries that section, so the section goes. After a close the released passage leaves `plan.md` by itself.
