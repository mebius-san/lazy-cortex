---
chapter_type: block
summary: "Mirror external design repos into your vault and keep a spec doc's visible source list matching its frontmatter."
last_regen: 2026-12-25
diagram_spec:
  anchor: "How an upstream unit becomes part of a spec"
  request: "flow diagram: upstream-run mirrors and diffs a unit from a foreign repo, an operator ticks its Take into work / Process update checkbox, a body-only request opens and freezes the unit to in-review, the request lands against an asset (recorded in spec_source_requests), and refresh-sources re-projects that attachment into the asset doc's visible Sources list"
source_skills:
  - lazy-spec.upstream-run
  - lazy-spec.refresh-sources
source_sha: cd5be25450dbd5c7ade3e7cc1ecf31d707a2f132
surface_sha: f3a9c657b7290b93dd20390ad8e00650d1b6a99f5661c5a6cb4754f9ab1c0b77
---

Some design material for your product doesn't start life in your spec vault — it lives in someone else's repository, updated on its own schedule. This block covers two jobs that keep your specs honest about material like that: pulling in what changed in a mirrored external source, and making sure a doc's visible list of sources actually matches what its frontmatter says it's built from.

## What's in this block

**lazy-spec.upstream-run** runs one full fetch/detect pass over every source configured under the `spec.upstream` settings section. Each configured source names a foreign git repo (URL, optional branch) and one or more mounts — a path inside that repo plus glob patterns naming which subdirectories count as "units". The pass mirrors matching unit directories under `upstream/<repo-key>/<mount>/<unit-path>/` at your repository root, beside the spec catalog rather than inside it, diffs them against what's already there, and assigns each unit a status: `new` (never seen before), `drifted` (changed since it was last processed), `processed` (unchanged), `orphaned` (vanished from the source), `excluded` (dropped by the mount's glob or `exclude` list), `invalid`, `postponed`, or `in-review` (frozen while its request is being reviewed). A unit that comes back `new` or `drifted` gets a `Take into work` / `Process update` checkbox on its own folder-note; ticking it opens a body-only request under `requests/` and freezes that unit onto `in-review` until the request's review concludes, at which point a later pass unfreezes it. One pass therefore covers all three phases of a unit's life: mirror and detect, open the request for a checkbox ticked in an earlier commit, and unfreeze a unit whose request review has concluded. Each unit's folder-note also carries a `spec_upstream_revision` — the source commit SHA its `source/` was last synced from, used to build the forge blob links on that note — and that value now only moves when the unit's own mounted subtree actually changed: an upstream repo that's busy elsewhere no longer mints a commit, and a matching revision bump, for every unit on every tick, so a unit nothing touched (and its forge links) is left exactly as it was. When a source has more units queued than the pass's `max_units_per_tick` budget covers, the pass stops partway through and picks up where it left off on the next run — manual or scheduled — instead of starting over. This skill is the manual, on-demand counterpart of the scheduled `lazy-spec.upstream-tick` routine `lazy-spec.install` registers once at least one source is configured — same underlying primitive, same result, run by hand instead of waiting for the next tick.

**lazy-spec.refresh-sources** re-projects a single authored spec doc's visible `# Sources` section — its `## Docs` and `## Requests` bullet lists — from that doc's `spec_source_docs` / `spec_source_requests` frontmatter, which is the actual source of truth. It preserves any operator gloss and the first-appearance date already on an existing bullet by matching on the wikilink target, drops bullets whose wikilink left the frontmatter, and adds a plain bullet for anything new. If the doc has no `# Sources` section yet, it creates one with both sub-sections. Only the text between each list's own marker pair is rewritten, so the `# Summary` section (the coordinator's) and everything else in the doc stay untouched. It touches exactly one file per call — nothing loops inside it — and it is idempotent: on a doc already in sync nothing is written. Its result names the doc, the bullet count per list (or `unchanged`), and the paths it touched. The doc is accepted when it is a stage-bearing authored doc: design, code plan, test plan, bug, the product-level tech doc, or any other doc type that keeps a stage, such as a vision or an architecture doc.

## How they work together

Registering a source is a one-time, hand-edited step: you add a `<repo-key>` entry (`url`, optional `branch`, one or more `mounts` each with a `source_path` and a `units` glob) under `spec.upstream` in `lazy.settings.json`. From there, `/lazy-spec.upstream-run` — or the scheduled tick, if you'd rather not run it by hand — walks every configured source (re-running `/lazy-spec.install` after adding a source wires the scheduled tick; no setup wizard exists for the source entry itself), mirrors what its `units` glob currently matches, and tells you which units are new or drifted.

A unit landing as `new` or `drifted` doesn't do anything on its own; it waits on its checkbox. Tick `Take into work` (or `Process update`) on that unit's folder-note under `upstream/<repo-key>/<mount>/<unit-path>/` and re-run the pass — or let the next scheduled tick catch it — and the unit opens a body-only request under `requests/`, freezing itself to `in-review` until that request's review concludes; a pass run after the review has concluded unfreezes the unit again. The tick opens the request for a checkbox that was ticked in an earlier commit, so a tick you have only just made is picked up by the next pass, not the one in progress. From there the request travels through the standard review pipeline on its own schedule; `/lazy-spec.upstream-run` never dispatches an expert job itself.

What the unit becomes depends on how its request ends. An accepted request settles the unit. A rejected request, or a review you stopped without a verdict, releases the unit back to `new` or `drifted`, so you can take it up again. An applied request, accepted or rejected, also moves into `requests/archive/`. It keeps its name unless its routing block gave it another one or the archive already holds that name. Path-qualified links to it in your spec catalog follow the move, and so does the request link on the unit's folder-note.

Once a request from an upstream unit lands against one of your assets, that asset's `spec_source_requests` frontmatter gains the request's wikilink — but the doc body doesn't update itself. Run `/lazy-spec.refresh-sources <doc-path>` on that asset's authored doc and the `## Requests` list under its `# Sources` section catches up: the newly attached request appears as a bullet, any bullet whose wikilink is no longer in frontmatter drops out, and everything else you or another skill wrote there stays untouched. Nothing outside that section moves: the one-line descriptions on the asset's own note and on the product root are the coordinators' to keep current, and the counts on container notes are refreshed by their own event-driven writes.

`/lazy-spec.upstream-run` never asks you a question. A source that can't be fetched is reported under errors and the other sources still run, so one unreachable repo never aborts the pass. The summary it renders shows how many units were considered, how many this pass visited, how many carry new work, and one line per status. If something inside the pass itself failed — a unit that raised while being advanced, a source whose planning or note update raised, or one of the pass's own bookkeeping writes — the run reports that the pass failed and names each one; every unit and source not named was still handled normally, and the next pass retries the failed ones. It is also idempotent — re-running it with nothing changed upstream reports every previously processed unit as `processed` again.

In practice: reach for `/lazy-spec.upstream-run` when you want to know right now what changed in a mirrored source instead of waiting on the schedule. Reach for `/lazy-spec.refresh-sources` any time you've hand-edited a doc's `spec_source_docs` / `spec_source_requests`, or after a request — upstream-derived or otherwise — has landed and you want the doc's visible Sources section to actually say so.

## Where this fits

`spec.upstream` sources are independent of the `products[<key>].source` binding that ties a product to its own code in this repository — an upstream source is a foreign *design* repo, cloned into its own runtime scratch space and tracked entirely separately. What upstream-run and refresh-sources hand off to is the same request review pipeline the requests block documents: an upstream-opened request is body-only and unclassified exactly like a request an operator files by hand, and it's routed and attached the same way from there.

## When a pass looks wrong

- **Every count is `0`.** No source is configured under `spec.upstream` yet, or a mount's `units` glob matches nothing in the source's current tree. Add a source entry or widen the glob.
- **A message appears under errors.** That source's URL or branch was unreachable, or an existing clone's origin no longer matches the configured URL (the clone is never re-pointed automatically). The other sources still ran normally, and the failing source's units stay as the last successful fetch left them.
- **The summary says the pass failed and names `writes_failed`.** The `upstream/` folder's own note or the position the next pass resumes from could not be written, usually because the disk is read-only or full; the message is listed under errors. Free the path and run the pass again: the note is seeded on the next run, and until the resume position is written every pass starts from the same unit.
- **The summary says the pass failed and names `units_failed` or `sources_failed`.** One unit or one source raised; its message under errors names it. Everything else was still handled, and the next pass retries the failed one.
- **A unit stays `new` with no checkbox.** Open its folder-note's `# Actions` section. A unit whose mirrored root note carries `spec_role: status` without `spec_released: true` is deliberately gated and gets no checkbox until the upstream asset is published.
- **`/lazy-spec.refresh-sources` refuses a doc.** It only accepts a stage-bearing authored doc (for example design, code plan, test plan, bug, or tech). A status folder-note or a code/test report carries no `spec_source_docs` and is rejected, with the reason `folder-note` for a status or level note and `no-source-docs` for a doc whose type is undeclared or has no stages. Run it on one of that folder's authored docs instead.

## How an upstream unit becomes part of a spec

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  upstreamRunMirrorsUnit["Upstream-run mirrors and diffs a unit from a foreign repo"]
  operatorTicksCheckbox["Operator ticks Take into work / Process update checkbox"]
  requestOpensAndFreezesUnit["Body-only request opens and freezes the unit to in-review"]
  requestLandsAgainstAsset["Request lands against an asset (recorded in spec_source_requests)"]
  refreshSourcesReprojects["refresh-sources re-projects the attachment"]
  sourcesListUpdated["Asset doc's visible Sources list updated"]

  upstreamRunMirrorsUnit -->|surfaces diff| operatorTicksCheckbox
  operatorTicksCheckbox -->|ticked| requestOpensAndFreezesUnit
  requestOpensAndFreezesUnit -->|opens| requestLandsAgainstAsset
  requestLandsAgainstAsset -->|recorded| refreshSourcesReprojects
  refreshSourcesReprojects -->|re-projects| sourcesListUpdated

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class upstreamRunMirrorsUnit entry
  class operatorTicksCheckbox action
  class requestOpensAndFreezesUnit action
  class requestLandsAgainstAsset action
  class refreshSourcesReprojects action
  class sourcesListUpdated success
```
