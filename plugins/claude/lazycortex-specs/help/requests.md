---
chapter_type: block
summary: "Ingest free-form requests and route them into the spec tree: classify, find candidates, attach, spawn, or link via a deterministic worker."
last_regen: 2026-12-25
diagram_spec:
  anchor: "How the block flows"
  request: "Flow diagram showing the requests block pipeline: the catalog-root routing coordinator orchestrates — it calls lazy-spec.request-classify (returns a class token), then lazy-spec.request-find-candidates (returns a ranked candidate list), then writes only structural routing fields (verb, kind, slug, product/path/targets/drop) into the routing decision — no per-target prose. Show an operator confirmation step whose \"different routing\" answer re-opens the review and loops back to the routing coordinator for a new round, then a single lazy-spec.request-apply node that branches internally into attach (folds the request onto an existing entity's primary doc) or spawn (scaffolds a new entity's folder and status note only, documents seeded later per launch checkbox) — both paths converge into 'doc's own writer builds from source in its review job'."
source_skills:
  - lazy-spec.asset-coordinator
  - lazy-spec.catalog-coordinator
  - lazy-spec.request-classify
  - lazy-spec.request-find-candidates
source_sha: 0007c75cde8be241660986ccf7a59f312283c7fd
surface_sha: 84e85a5c23f0472d3a1020bf002f060fae059db0df7a19af22d39babd2888f70
---
# Requests

When you or a collaborator have an idea, bug report, or design brief that doesn't yet have a home in the spec tree, the requests block handles the journey from raw text to a properly-attributed entry in the right asset. You drop a request into the content root's `requests/` inbox, the block works out what it is and where it belongs, and the result is either a new entity scaffolded from the request — its documents created later, one at a time, as you tick its own launch checkboxes — a new product registered outright when the request describes something bigger than a single asset, an existing entity (or an existing system document) whose relevant content is attributed to the request and sent straight into review, or — when the code already does what the request asks — a link pointing at the entity that already covers it. Every document a request ever populates, whether immediately or later, opens a review cycle in which its own writer reads the full request from that cycle's job context and builds the real prose from it.

None of the block's members is something you invoke directly. The routing decision itself is made by a sibling coordinator that runs on the catalog root — the level note sitting above every registered product — rather than on the request's own asset, because only from there is every product visible at once; a request that could land in any of several products needs that wider view before it can be classified and matched. That routing coordinator wakes once a request reaches the terminal group of its own review cycle and orchestrates the two primitives this block ships: `lazy-spec.request-classify` (the classifier primitive) and `lazy-spec.request-find-candidates` (the vault search primitive). `spec.asset-coordinator` — the persona that owns each individual asset's own status folder-note — never receives that routing wake and never writes into a request's `# Routing` section; its part in this pipeline is downstream, described under "Enact the decision" below, where a spawned or attached asset's own folder-note wakes it for the ordinary reconciliation that turns a routing decision into a live launch checkbox. A request only reaches routing once it sits in the vault-wide `requests/` inbox: either `/lazy-spec.create-request` — the authoring block's own intake skill — has captured it there, or another repository delivered it through the incoming folder (see "A request from another repository" below). The routing members never capture a request themselves, they only route one that already exists. Enacting the routing decision — attaching to an existing entity, spawning a new one, spawning a whole new product, or simply linking to one that already covers it — is not a skill you invoke either: it is `lazy-spec.request-apply`, a deterministic Python worker that fires on its own once you confirm.

The routing coordinator is the same agent, `spec.catalog-coordinator`, that looks after the system documents of the catalog root and of every product (`vision.md`, `design.md`, `tech.md`, plus `use-cases.md` and `ui-design.md` on a product). Routing is one of its modes and it applies to the catalog root only; a product's own level note never receives a routing wake. The agent's other modes — walking the level ladder, running operator commands, handling your answers, finishing a ticked row that was still standing when an earlier run ended, starting the coherence check when a system document is approved, and, on a product that owns releases, re-evaluating what the next release would carry when an asset is approved or cancelled or a release is published — are covered under [gates](gates.md) and [authoring](authoring.md), not here. Like every other note it owns, the root note carries its status brief and the callouts it raises for you, and every callout it writes — a question or a plain notice alike — is signed `spec.catalog-coordinator`, so your tick on one of its questions wakes it back.

## When you'd use this

- You received a customer request in plain text and want it tracked against the right feature without manually deciding where it belongs.
- A collaborator filed a bug description in the inbox and you need it classified, matched to the right bug asset (or a new one created), and opened for review — without manually copying prose into three docs.
- You have a rough design brief you typed quickly and want it attached to the relevant feature so its next review round folds the brief straight into `design.md`, with the full brief still available to whoever writes the real prose.
- You're processing a batch of requests after a sprint and need each one classified, routed, and attributed before the retro.
- Another repository needs to send this catalog a request, and you want it to arrive and open for review without anyone copying it in by hand.

## A request as a file or a folder

A request is either a single file, `requests/<name>.md`, or a folder, `requests/<name>/`, that holds the note `<name>.md` with its attachments beside it: pictures, PDFs, tables, further markdown files, in subfolders too. Hand `/lazy-spec.create-request` your files together with the idea and it builds the folder form, copying the files in and leaving your originals where they were. Without files you get the single file.

In the folder form the note is the request, and everything said about a request file in this chapter applies to it. Nothing else in the folder counts as a request of its own, and a link to a folder request points at the note, `[[<content-root>/requests/<name>/<name>]]`. A file and a folder of the same name never stand side by side as two requests.

The attachments stay yours. The experts who work from the request open them, both during the request's own review and during the review of every document whose `spec_source_requests` names it, and they never edit, rename, move or delete one. Hidden files such as `.DS_Store` are not treated as attachments.

## A request from another repository

A sender outside this repository never writes into `requests/`, because an uncommitted file appearing there halts the runtime. It leaves a folder in the incoming folder instead, which git ignores. That folder is `<content-root>/requests/.incoming` unless the `spec.request_incoming_dir` setting names another place, which may be outside the repository. It can never be `requests/` itself, a folder around it, or a place in the archive. Nothing waiting there counts as a request yet.

`/lazy-spec.install` prepares the folder and registers the `lazy-spec.request-incoming` routine that watches it. Run it again after updating the plugin or changing the setting. `/lazy-spec.audit` reports a folder that is missing, not ignored by git, or out of step with the routine.

**What the sender leaves** is a folder `<name>/` directly in the incoming folder:

- **The note**, `<name>/<name>.md`, in UTF-8 with frontmatter. `request_id` is required: the sender's own id, unique per delivery and unchanged when the same delivery is sent again. `request_supplement_to` is added when the delivery supplements an earlier request, and holds that request's `request_id`.
- **Attachments** beside the note, in subfolders too. Hidden files are not carried over, and a symlink or a git repository inside the folder is refused.
- **The manifest**, `<name>/.folder-manifest.json`, written last. It lists every other file of the folder as `{"files": [{"path", "size", "sha256"}]}`. Nothing takes the folder until it matches its manifest.

**What becomes of a complete delivery:**

- **A new `request_id`** turns the folder into `requests/<name>/`, or the first free `<name>-2`, `<name>-3`, and so on, and its review opens by itself. The sender's `request_status`, `request_class`, `spec_*`, `review_*` and `request/*` tags are replaced by the catalog's own.
- **A `request_id` the catalog already holds**, applied requests included, creates nothing, and the delivered folder is removed.
- **A supplement to a request not applied yet** joins its attachments under `requests/<request>/<name>/`, and the request's own note stays as it is.
- **A supplement to an applied request** becomes a new request with a link to the applied one under its title.
- **A supplement to a request still waiting in the incoming folder** waits there too.
- **Anything that cannot be taken** leaves the catalog as it was. That covers a missing note or `request_id`, an unknown or circular supplement, a supplement to a single-file request, a file git ignores, and a failed review or commit. The folder moves to `_quarantine/errors/` inside the incoming folder, and an incident carries the reason. The incident closes once the folder leaves the quarantine: delete it, or repair it and move it back.

## Where an applied request goes

Once a request is applied, it moves to `requests/archive/`, whatever the outcome: accepted, accepted with links to existing assets alone, or rejected. So `requests/` shows what still waits for work, and the archive shows what has been dealt with.

- **The name.** The routing proposal can carry a `request name=<slug>` line, a short name saying what the request is about, and the request takes that name as it moves. The line is left out when the current name already says it. You can change the slug in the `routing-decision` block before you confirm: lowercase latin words, digits and hyphens. Without the line the request keeps its name.
- **A taken name.** Nothing in the archive is overwritten. The request takes the first free `<name>-2`, `<name>-3`, and so on.
- **A folder moves whole.** The attachments travel with the note, and the folder and note take the new name together.
- **Links follow.** Path-qualified wikilinks to the request under the content root are rewritten in the same commit as the move.

Nothing processes the archive again. Its requests still count in the inbox statistics, and experts still receive their attachments.

## How it fits together

The pipeline starts before the routing block fires. You create a request file with `/lazy-spec.create-request`, which captures the raw body into the content root's `requests/` inbox as a plain markdown note, inside its own folder when you attach files. A daemon routine adds the `request_class`, `request_status`, and `request/<value>` mirror tag on the next tick — the create skill writes body only. A request delivered from another repository gets the same frontmatter and an open review as it is accepted. The inbox note itself (`requests/requests.md`) carries no description of its own, only a running count of what's inside — it's a shared shelf, not a document with a subject that could change, so there's nothing for any coordinator to write a summary of. A re-approved document never drafts a request of its own: contradictions between documents are caught by the coherence check and hang as conflicts on the folder-notes involved (see the [gates](gates.md) chapter).

Once the review cycle on the request file closes, the request reaches the terminal group of its own review, and the catalog-root coordinator fires its routing mode there. It works in two sub-skill calls, then surfaces its proposal for your confirmation.

**Classify.** The routing coordinator calls `/lazy-spec.request-classify` to determine what kind of work the request represents. The classifier reads the body and resolves the valid class set dynamically from `lazy.settings.json`: the closed meta classes (`task` / `spec` / `plan` / `feedback` / `unknown`) plus the asset types visible on the target product — the plugin's shipped `feature` / `change` / `bug` / `content` / `research` with the product's own `asset_types` merged over them key-by-key, so a type declared via `/lazy-spec.add-asset-type` (`characters`, `scenes`, …) shows up alongside them. The classifier applies a priority rubric — first match wins, in the order `bug`, `change`, the product's own declared types, `plan`, `spec`, `task`, `feature`, `feedback`, with `unknown` as the terminal fallback — and returns one lowercase token. The routing coordinator uses that value verbatim; it never invents a label outside the resolved set. If the class comes back `unknown`, it surfaces a `[!question]` callout asking you to clarify before candidate search proceeds.

**Find candidates.** With the class in hand, the routing coordinator calls `/lazy-spec.request-find-candidates`, which searches the content root for existing entities that could be attach targets. Search scope is filtered by class — a `bug` request searches only the product's bugs folder; a `task` request searches across features, changes, and bugs. Each candidate is scored by term overlap against the entity's primary doc, title overlap against the entity's folder name and heading, and whether the entity already lists a related request in its `## Source requests` block (a strong "continuation" signal). The routing coordinator receives a ranked list of up to five candidates with a one-sentence rationale per entry.

**Check for "already built" before proposing a new asset.** Before it proposes a spawn, the routing coordinator checks whether the request describes something the code already does — the same research routes an expert's own research pass uses against the target product (`lazy-wiki.structure` query mode, `/lazy-wiki.domains`, `lazy-spec.lookup`). A request whose body names an upstream design-mirror unit runs this check unconditionally, before any spawn decision, plus a `lazy-spec.coverage` gap-scan against the target product's code — a freshly-mirrored source routinely turns out to already be built. Anything the check finds already implemented gets proposed as a **reference** to that existing asset rather than a new one (see "No per-target description" below); an ambiguous overlap goes to you as a `[!question]` rather than a guess either way.

**No per-target description.** A routing line carries only its verb, target, and structural fields — never prose describing what the target is or what changes. Nothing is seeded from a description at apply time, on any of spawn, spawn-product, or attach: every downstream writer resolves the originating request(s) itself, through the target's `spec_source_requests` frontmatter and the review dispatcher's `context_from_frontmatter`, and reads the real request body from its own job context — never a re-telling the routing coordinator wrote in its place. A `reference` line is the one exception that still carries prose — not a target description, but the coordinator's own rationale for the call, written loud in the routing section's plain text: which existing asset covers the request and what evidence backs that call. It is written loud on purpose: a wrong `reference` is invisible — nobody notices a request that quietly got marked "already done" while nothing gets built — where a wrong new-asset spawn is at least visible and easy to merge away.

**Surface for confirmation.** The routing coordinator writes its proposal into the request file's `# Routing` section. The block's first line can also name the request itself (`request name=<slug>`, see "Where an applied request goes" above); a block holding only that line is still a rejection. The section carries three things on every round: a short plain-language summary of the routing decision; a `[!question] Confirm the routing?` callout with two checkboxes — "Apply the routing-decision block as written" or "I want a different routing — re-open the review so I can describe it" — plus, for every existing asset the request would modify, a choice between attaching to it and spawning a change that names it (see "Attach or change: your choice" below); and a machine-readable `<!-- routing-decision ... -->` comment block at the end, listing one decision per line under one of four verbs — `spawn <asset-type> <slug> [product=<key>] [path=<dir>] [targets=<path>,...]`, `spawn-product key=<key> path=<spec_path> :: <description>`, `attach <repo-relative-path> [drop=<file>[,...]]`, or `reference <repo-relative-path>`. A spawn line names no documents. `product=` names which registered product a spawn lands in, stated explicitly whenever the vault holds more than one; `path=` is an optional override, and a routing decision names no tools (a leftover `tools=` field on an old request is tolerated at parse time and ignored); `targets=` only applies to a `change`-kind spawn, feeding its design cascade — each token is a product-relative path of any depth: a bare slug for an asset at the product root, or `<folder>/<slug>` for one nested under a group folder; `drop=` on an attach line names which of the target's existing documents the attach removes — leaving it out means dropping nothing at all. An `attach` line can also name a system document loose at a product root or at the content root — `vision.md`, `design.md`, `ui-design.md`, or `tech.md` — instead of an asset's folder-note; see "Attach a request to a system document" below. `spawn-product` is the odd one out: its `:: <description>` IS read rather than ignored, because no target document exists yet to carry the intent; it has no precondition, so a request may register a new product at any time, whatever state the root's own ladder is in. `key=`, `path=` and the description are all required, and the line carries no other field — any extra field is refused and the apply run persists nothing (the retired `experts=` field is one such; `/lazy-spec.product-config` and `/lazy-review.configure` are where a product's experts and review classes are settled afterwards). The apply worker reads only the comment block; the prose and callout are for you. You tick one checkbox to confirm. Until you do, the request stays at action-needed. You can also edit the `routing-decision` block in place before ticking — the routing coordinator reads back whatever you typed on the next round, including every named field. (A `docs=` field or a trailing `:: <description>` on a `spawn` / `attach` / `reference` line, left over from an older request, is tolerated at parse time and simply ignored — nothing seeds from either.)

**Contradicting ticks answer nothing.** When the routing question covers several existing assets, you tick one option per asset. If you tick two options that settle the same asset (say, both `attach` and the change-spawn for it), neither fires: the routing coordinator clears every tick on that question, adds a line under its options saying that several options were ticked and none was applied, keeps the question, and records nothing in the history. Tick one option per asset again to answer.

The routing coordinator never enacts the routing itself. That is `lazy-spec.request-apply`'s job once the review closes.

**Without the daemon.** When no daemon is running, `/lazy-spec.drive` runs the same coordinators synchronously inside your own session instead of waiting for a wake. They read the same rules and decide the same way; ticking a confirmation or a launch checkbox is still your decision, and `/lazy-spec.drive` only translates your spoken word into the tick on your behalf, never on its own initiative.

**Enact the decision.** Once you confirm, `lazy-spec.request-apply` — a deterministic Python worker, not an LLM-dispatched skill — reads the resolved `# Routing` section and enacts every spawn, spawn-product, attach, and reference line in it. It then stamps the request accepted or rejected, puts a status callout with links to the targets above the title, and moves the request to the archive in the same commit:

- **Spawn** — the worker scaffolds the asset folder and its status folder-note alone, through the same primitive `lazy-spec.create-asset` uses for an empty scaffold — no document is written and no review opens yet. The request is recorded on the new folder-note's `## Source requests` list. Every document the asset eventually needs, `design.md` included, is created later, one at a time: ticking a `Write <doc>` launch checkbox on the folder-note dispatches `seed-doc`, which seeds that one doc at stage `empty` and copies the folder-note's accumulated `spec_source_requests` onto it, moves it to `draft` because a writer is about to work on it, then opens the writer round via `lazy-review.start` at once, whether or not the folder-note carries a source-request entry — the class's main writer works its first round from the request(s) when there are any, and from the approved documents above it otherwise, never from a placeholder. Reconciling that launch checkbox and dispatching `seed-doc` once you tick it is `spec.asset-coordinator`'s ordinary job on the asset's own folder-note — its first wake after a spawn is a plain transition, not a routing decision. It hangs the checkbox but never ticks it: ticking a launch checkbox is always your own gesture.
- **Spawn a product** — a `spawn-product` line registers a whole new product rather than one asset inside an existing one: the worker records the product with the given path and no code binding yet (add one later, in edit mode, with `/lazy-spec.product-config`), scaffolds the product's own folder and level note, seeds its `vision.md` at stage `empty` with the request already attributed to it, and opens that document's review — the product's own vision starts from the request, the same way a spawned asset's first document does. No review classes are wired for the new product — the vault's shared classes cover its documents, and product-specific reviewers are added later through `/lazy-review.configure`. A key whose path is already occupied is refused rather than merged, except where the path is a plain group folder inside a registered product, which is how a product nests.
- **Attach** — the target's primary doc (`design.md` for feature/change, `bug.md` for bug) gets the request added to its `spec_source_requests` frontmatter and its `## Requests` projection under `# Sources` refreshed to match; the target's own folder-note gets a `## Source requests` bullet too. The apply worker never rewrites the doc's existing content itself — instead it opens review on the doc directly: always at the writer round (`lazy-review.start`), so the class's writer folds the newly attached request into the design on its own next pass. An attach never flips a gate: the asset's `spec_design_done` and `spec_released` keep their values. An attach line naming a system document instead of an asset skips the folder-note step entirely — see "Attach a request to a system document" below.
- **Reference** — the worker touches nothing on the linked asset: no doc edit, no attribution, no review reopened. It only records the link on the request's own frontmatter (`spec_targets`). A request routed entirely through reference lines still finishes as a full accept — it just added no new asset, because the routing coordinator judged one already exists.

No document's prose is ever assembled from the routing decision itself. What actually lands in a doc comes from its own writer, once dispatched — an attach target's writer immediately, a spawned asset's writer later, on its own launch checkbox — reading the real request through `spec_source_requests` → `context_from_frontmatter` and building content from it. The seeded frontmatter is a pointer to start from, never a stand-in for the source.

**Attach or change: your choice.** The routing coordinator never decides on its own whether a request attaches to an existing asset or travels through a new change. For every existing asset the request would modify, the routing `[!question]` offers you both options, each with a one-line consequence: `attach` — the asset's own documents are revised from the request: the documents `drop=` names are deleted, the design goes through review again, and no gate is flipped; or `spawn change … targets=<asset>` — a separate change asset carries the request and cascades into that asset once its own design is approved. The coordinator may say which one it recommends and why, but it always offers both, and the option you tick is the one apply runs. Until you tick, the `routing-decision` block holds no line for that asset at all, not even the recommendation: it carries only settled lines. When you tick, your option's line moves into the block and replaces whatever line the block held for that asset, and the answered question is retired; if the request reaches apply with a ticked question still standing, apply folds the tick in the same way before it reads the block. Apply does not refuse an attach because the asset looks implemented: under the release ladder, implementation lives in the product's release, never in the asset.

**An attach drops the documents you name, and nothing more.** When you attach to an asset that already holds documents written against the design the request revises (a `test-plan.md`, say), the routing coordinator names which of them to remove via the attach line's `drop=` field — drawn from the target type's own playbook, and left absent means dropping nothing at all. When `drop=` names documents, the worker cancels the target's active job, stops review on the named documents, deletes them, and only then applies the attach; the deletions land in the same commit as the attach. No gate is flipped, for any asset type — a released asset's `spec_released` turns off only later, when its re-reviewed design is approved again.

**Attach a request to a system document.** When a request is really feedback on a product's overall direction rather than on one specific feature or bug — a note about the product's `vision.md`, `use-cases.md`, `design.md`, `ui-design.md`, or `tech.md`, or about the catalog root's own `vision.md`, `design.md`, or `tech.md` — the routing coordinator writes an `attach` line naming that document's path directly instead of an asset's folder-note. Apply stamps `spec_source_requests` onto the document itself and reopens its review; there is no folder-note in between to record the source request on, since a level document's home note carries no `## Source requests` section of its own. `drop=` has no meaning on a line like this — a level's system documents are never dropped the way an asset's documents are. `ui-design.md` exists only at a product root — the catalog root has no copy of it, so an attach line naming that filename always resolves under a product's own `spec_path`, never at the content root.

## How the two primitives behave at the edges

**Classifier.** The same body and the same product configuration give the same class. A body with no readable content after the frontmatter is classified `unknown`, which the routing coordinator turns into a request for more content. A body that fits both an operator-declared type and a shipped one (for example a software request mentioning a UI character widget in a vault that also declares a `characters` type) goes to the shipped `feature` or `change`; declared types are content domains, not aliases for software work. If `lazy.settings.json` cannot be read, the classifier falls back to the closed meta classes plus the shipped asset types and still returns a token. A declared type added mid-life of a request may be returned on the next round; that is expected, and the routing section shows the change.

**Candidate search.** The search refuses a class of `unknown`; classification has to finish first. Only status folder-notes count as candidates — a nested product's own level note is never offered. A match needs a score of at least 0.3. The routing coordinator reads the ranked list this way: a top score of 0.7 or more with a gap of 0.2 to the runner-up is a clear attach candidate, which the routing `[!question]` still puts to you as attach or change; several candidates at 0.5 or more are ambiguous and are put to you as a multi-select; nothing above 0.3 means a spawn when the class allows one, or a `[!question]` when the class can only attach (`task`, `plan`, `feedback`). These are heuristics the coordinator may adjust, not fixed rules. Naming a product that is not registered is refused, with the list of configured products.

## Common adjustments

**Scope to a product.** When the classifier is handed a request file that sits under a product's folder, it takes the product from the path. When it is handed bare text and the vault holds multiple products, the asset-type half of the valid set is the union across every configured product unless `--product <key>` is passed to `/lazy-spec.request-classify` — then it is scoped to that product's visible `asset_types`.

**Correct a wrong class.** There's no pre-set frontmatter shortcut — `request_class` stays `unknown` in the file until the apply worker stamps it post-finalize, and the routing coordinator always calls the classifier itself. If the proposed class is wrong, edit the routing prose in place before ticking the confirm callout's "Apply" option, or tick "I want a different routing" to re-open review and describe the correct class in prose for the next round.

**Override the spawn slug or any of the named fields.** The routing coordinator derives a slug from the request title. If you want it — or `path=`, `product=`, `targets=`, or `drop=` — different, edit the `routing-decision` block before confirming; the apply worker reads back whatever you left there.

**A re-opened request starts clean.** An applied request sits in `requests/archive/`, where nothing picks it up. To re-open a rejected one, follow the hint in its status callout: move it back to `requests/`, set `request_status: draft` and delete `review_result`. The review then opens again, and the request carries the draft mirror tag alone: the accepted or rejected tag it held before is dropped, so it is never marked with two states at once.

**Disagree with a proposed link.** If the routing coordinator proposes `reference` and you think the request genuinely needs new work, tick "I want a different routing" to re-open review rather than confirming the link — the same mechanism that corrects a wrong class or a wrong target.

**Declare a new asset type.** If none of the shipped classes fit a request for a non-software product, run `/lazy-spec.add-asset-type` first to declare the type (e.g. `chapters`). On the next classifier dispatch, the new type appears in the resolved valid set automatically — the declaration alone is enough, and no folder has to exist for it yet.

## How the block flows

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  catalogRootCoordinator["Catalog-root routing coordinator"]
  requestClassify["lazy-spec.request-classify"]
  requestFindCandidates["lazy-spec.request-find-candidates"]
  writeRoutingDecision["Write structural routing fields into the routing decision: verb, kind, slug, product/path/targets/drop - no per-target prose"]
  operatorConfirm{"Operator confirms?"}
  reopenReview["Review re-opened: operator describes a different routing"]
  requestApply["lazy-spec.request-apply"]
  attachPath["attach: fold the request onto an existing entity's primary doc"]
  spawnPath["spawn: scaffold a new entity's folder and status note only, documents seeded later per launch checkbox"]
  docWriterBuilds["doc's own writer builds from source in its review job"]

  catalogRootCoordinator -->|calls| requestClassify
  requestClassify -->|returns class token| requestFindCandidates
  requestFindCandidates -->|returns ranked candidate list| writeRoutingDecision
  writeRoutingDecision -->|asks| operatorConfirm
  operatorConfirm -->|different routing| reopenReview
  reopenReview -->|next round| catalogRootCoordinator
  operatorConfirm -->|confirmed| requestApply
  requestApply -->|attach| attachPath
  requestApply -->|spawn| spawnPath
  attachPath -->|hands off| docWriterBuilds
  spawnPath -->|hands off| docWriterBuilds

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class catalogRootCoordinator entry
  class requestClassify sub
  class requestFindCandidates sub
  class writeRoutingDecision action
  class operatorConfirm guard
  class reopenReview guard
  class requestApply action
  class attachPath action
  class spawnPath action
  class docWriterBuilds success
```

## See also

- [authoring](authoring.md) — create and scaffold spec assets that requests route into
- [gates](gates.md) — drive an asset's readiness gates once a request has been attached and the review cycle advances
