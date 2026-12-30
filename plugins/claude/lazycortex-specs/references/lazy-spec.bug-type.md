---
name: lazy-spec.bug-type
description: Type playbook for bug assets — the bug-typed primary document written by a tester, no architecture document ever, and the two design-only gates of a defect whose fix ships in a product release.
---
# Bug type playbook — from reproduction to an approved defect

This file is the law of the wake on which `spec.asset-coordinator` works an asset whose status folder-note carries `spec_asset_type: bug`. It covers the whole flow of the asset, which is design-only: what defines the asset, what closes `spec_design_done`, which checkboxes hang on the note, and how the fix reaches a product release. The build and its verification happen inside the release and are declared by `lazy-spec.release-type.md` — their labels are not duplicated here.

## What this type is

`spec_asset_type: bug` — the asset describes a defect: observed behaviour diverges from behaviour that is already approved or plainly implied.

- **Primary document** — `bug.md`, `spec_doc_type: bug` (the type declaration names it as `start_doc: "bug.md:bug"`). Nothing seeds it at spawn — spawn lands only the asset folder and its status folder-note (with its `## Source requests` section), and `bug.md` launches later through the `Write bug` checkbox on that note. A tester writes it — the role, not whoever sits at the keyboard; the sections are the template's. A bug never carries a design document: `design` is a document about what is being built, and a bug speaks about what is already broken.
- **Location is not a fact of the type.** The declaration's `default_path` drops new bugs into the bug subfolder, but a bug is legal anywhere in the catalog: alongside the product's other bugs, or nested inside the folder of the feature it concerns. The asset boundary stays the folder whose folder-note carries `spec_role: status`; a nested bug is its own asset with its own status note, not a part of its parent. Type resolution reads `spec_asset_type`, never a path.
- **Design-only.** The bug's own ladder ends at the approval of `bug.md`: that approval closes `spec_design_done`, and the fix ships in a product release — closing the release that carries the bug in its `spec_includes` closes the bug's `spec_released`. That release may belong to another product: a red run of another product's release that finds the defect in this bug's code may list the bug there (`lazy-spec.asset-creation-playbook.md`, "A defect of a red test run waits for the operator's choice"), and while it is listed there no release of this bug's own product takes it in. The status note carries three gates, `spec_design_done`, `spec_released` and `spec_cancelled`; no plan, develop, tests or built gate exists on it.
- **Documents.** Exactly one is mandatory — `bug.md`; `cancelled` is refused on it on its own (the asset is abandoned as a whole through `spec_cancelled`, never through its primary document; that cancel moves `bug.md` to `cancelled` together with its asset). `test-plan.md` may stand beside it — the test cases hung through `Write test-plan` below. Plans and reports belong to the release that ships the fix; the `decisions` registry is opt-in and written only by the `lazy-spec.record-decision` primitive.

## There is no architecture step

The `Write architecture` checkbox never hangs on a bug — not on a code-bearing judgment, not on an expert's request, not on a large defect. A bug never has an architecture document: an architecture document describes the shape of code an asset introduces, and a bug introduces nothing — it returns the system to a shape already approved. The product's `architecture.md` is brought up to date with the approved `bug.md` on the product note, by the `Revise architecture` row (`lazy-spec.release-owner-playbook.md` § 4), never inside a release build. When the fix does require changing the approved shape, it is not a bug: the coordinator raises an `[!asset-proposal]` for a `change` (or `feature`) asset that names the bug as its source, while the bug itself stays a description of the defect.

Accordingly, no block with that label ever appears in a bug's `# Gates`.

## The gates

The bug carries `spec_design_done`, `spec_released` and `spec_cancelled`; what closes and reopens each is `lazy-spec.gate-rules.md` § 3. Here the start document is `bug.md`, so its approval closes `spec_design_done`. `spec_released` is never this coordinator's to close: it closes when the operator closes the release that carries the bug in its `spec_includes`. Between the two the bug reads `awaiting-release`, and `in-release` once an open release's `spec_includes` carries it. A released or cancelled bug lies in `released/` or `cancelled/` beside the open ones (`lazy-spec.layout-protocol.md` Part 1, "A finished bug or change leaves the ones in work").

## The checkboxes

The coordinator reconciles this set on every relevant wake: it hangs the ones whose condition now holds and takes down the ones whose condition stopped holding. `spec_halted: true` overrides everything — a halted asset carries no checkbox at all.

| Checkbox | Appears when |
|---|---|
| `Write bug` | the asset exists and `bug.md` does not exist yet. |
| `Write test-plan` | `spec_design_done` is true and `test-plan.md` does not exist yet. |

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

No `Write` row's tick is a writer job. For `Write bug` the coordinator seeds the document with `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> seed-doc <product> <folder-note-path> --doc bug.md:bug` — the type's template chain, stage `empty`, the folder-note's `spec_source_requests` copied onto the doc — moves it to `draft` with `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> set-stage bug.md draft`, because a writer is about to work on it and `empty` means nobody has — and then opens its review immediately with `Skill(lazycortex-review:lazy-review.start, "bug.md")`, whether or not the folder-note carries any `## Source requests` entry. The class's main writer works round 1 from whatever exists: the request(s) `context_from_frontmatter` resolves from the doc's own attribution, when there are any, and the documents its research aspect obliges it to read every time — the asset's own approved siblings and the system documents of the product chain. With neither a request nor an approved document above it, the writer starts from the asset's folder-note and raises what it cannot ground as in-document `[!question]` callouts. The coordinator never waits for the operator to write a first draft; an operator who edits the document does so during the review, as an ordinary operator edit.

**A parked document hangs no `Write` row.** Every row of this table reads "the document doesn't exist", and a document at `spec_stage: deferred` exists — so its row stays down and nothing seeds a replacement beside it, ever. The row that hangs for it instead is the review-launch `Review <doc>` row, whose deferred-document case (`${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.coordination-playbook.md` Chapter 5) unparks and resubmits the document in one commit when the operator ticks it.

Callout shape in `# Gates` (`lazy-spec.coordination-playbook.md` Chapter 5):

```
> [!gate] Write
> - [ ] Write test-plan
>
> tick to create the document and open its review
```

The tick is an operator gesture; on its next wake the coordinator enacts it — the seed-then-start flow above, for `Write bug` and `Write test-plan` alike — and removes the row's checkbox line.

`Write test-plan` rides the same flow with its own document: the coordinator seeds it with `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> seed-doc <product> <folder-note-path> --doc test-plan.md:test-plan` and branches on `## Source requests` exactly as above; the class's main writer works round 1 inside the review loop, where `bug.md` plays exactly the source role that a design document plays on other types. `test-plan.md` is a definition document with test cases, not a plan of work: it goes through review and approval like `bug.md`, takes part in no gate of the asset, and the tester of the release that ships the fix later composes the release test plan from the product's standing test instructions, these cases and the regression. The row stays open while `test-plan.md` does not exist, including while the bug is already in an open release's `spec_includes`. A new or re-approved `test-plan.md` of an included bug hangs `Rebuild` on the release note, which pulls it into the next build.

The two rows above are the only ones a bug note ever carries. Every implementation and verification row — `Write code-plan`, the release's own `Write test-plan` (the composed release test plan, a different document from the bug's `test-plan.md`), `Build`, `Test`, `Rebuild` and `Close release` — hangs on the release note and is declared by `lazy-spec.release-type.md`; none of them ever hangs on a bug.

## Duplicates and regressions

A new bug is often not new. A tester who notices this while writing `bug.md` does not decide alone: they record a three-way proposal in the document's body —

1. **create** — the defect stands on its own and the resemblance is superficial;
2. **link** — the defect is separate but follows from a known one; the bug wikilinks the known asset;
3. **reopen** — this is the same defect, closed earlier: work continues in the existing asset, whose `spec_released` the coordinator turns off through `flip-gate --off` (there is no `spec_tests_passing` on the note), and no new asset is created. The flip moves the bug back among the open ones and names the folder as `moved_to`; every later step uses that path.

The coordinator re-checks the proposal itself — reading the named candidate asset in full, not its title — and executes its own conclusion, not the submitted one. A divergence between the tester's reading and its own is never resolved silently: `[!question]`, naming the candidate and both readings. Reopening an asset the operator explicitly closed as "will not be fixed" always goes through a question.

A regression arriving from a release's test run is the same mechanism: a red run yields a proposal to open a bug, and the coordinator decides whether that is a new asset or a reopening of an old one. Once the bug is raised for a regression, the coordinator tells the operator with an `[!attention]` notice on the asset the regression broke, naming that target and linking the raised bug (shape: `lazy-core.markdown-dispatcher-callouts` § Coordinator, "Notice to the operator").

## Attach before a release

When an incoming request attaches to a bug no release has picked up yet and is about to rewrite its reproduction, whatever was already written against the old version has to come down. The drop list for the `attach` line is **`test-plan.md`, when it exists** — its test cases describe the reproduction the request revises. No architecture document and no release plan appear in that list and none can: a bug never creates the former, and the latter belong to the release.

Attach order (`lazy-spec.attach-drop-playbook.md`): stop review on `test-plan.md` when it is being dropped, unlink it from the worktree, then stamp the request's attribution onto `bug.md` (`spec_source_requests`) and return it to review through a fresh writer round — the writer reads the request itself through `context_from_frontmatter`; no delta text is written into the document. No gate is flipped: an attach leaves every gate on the note as it is.

Whether a request attaches to an asset a release already carries in `spec_includes`, or to a released one, or becomes a separate change, is the operator's tick at routing; an attach there takes this same path, and the release's own `Rebuild` is how the re-approved design reaches the build.
