---
description: "Run when the operator asks what lazycortex-specs can do, which verb creates or advances a spec, or how the readiness gates work — lists the spec-vault surface grouped by phase: product bootstrap, asset authoring, gates and per-doc stages, request intake and routing, code sync and doctor, plus the resolver primitives other skills call."
execution-discipline-waiver: "help command — static text, no multi-step logic"
---
Output the block below verbatim to the user. Do not summarize, rephrase, or add commentary. Do not invoke any tools. Do not log this run.

---

**lazycortex-specs** — specification and design skills for Claude Code.

Authors product / feature / change / bug (and operator-defined) specs as Markdown notes in an Obsidian-friendly vault, scaffolds a gate-driven folder structure, and keeps the spec aligned with the product's code in the same repository. Product config lives in `lazy.settings.json[products]`; asset state is five flat boolean gates per asset folder-note.

## Bootstrap

- `lazy-spec.install` — Ensure consumer spec dirs exist, register the `lazy-spec.gate-tick` routine, report whether a product is registered (registration is `lazy-spec.product-config`). Idempotent.
- `lazy-spec.product-config` — Wizard to create or edit a product record in `lazy.settings.json[products]`; scaffolds folder-notes with icons and built-in review classes; auto-detects deps.
- `lazy-spec.add-asset-type` — Declare a new asset type on a product (icon, start document and default path) and settle its playbook; review coverage is inherited from the shared behavior-keyed classes.
- `lazy-spec.create-from-code` — Generate product- or feature-level spec from an existing codebase via parallel Explore agents (code-bound products only).

## Authoring

- `lazy-spec.create-asset` — Universal: scaffold an asset of any category (built-in or operator-defined) — folder-note + authored docs + behavioral diagram(s); `--empty` for a bare scaffold.
- `lazy-spec.create-feature` / `lazy-spec.create-change` / `lazy-spec.create-bug` — Thin wrappers that pin the category and delegate to `lazy-spec.create-asset`.
- `lazy-spec.create-request` — Capture a raw idea into the product's `requests/` inbox as a body-only file; the request subsystem adds frontmatter and routes it during review.
- `lazy-spec.record-decision` — Interactive wrapper over the `decide` CLI primitive (`add` / `supersede <id>` / `obsolete <id>` / `promote <living-doc>`) for an asset's or product's `decisions.md` registry.

## Gates & lifecycle

- `lazy-spec.flip-gate` — The single channel for flipping one asset gate (`spec_design_done` … `spec_released`); flips unconditionally once confirmed (refuses only a cancelled asset) — interactive confirm, or `--auto`.
- `lazy-spec.gate-tick` (worker) — Script-only md-scan worker: polls an asset's active expert job for a terminal marker and structurally checks the folder-note. Dispatched by the `lazy-spec.gate-tick` routine.
- `spec.asset-coordinator` (agent, `lazy-spec.asset-coordinator-watch` and `lazy-spec.asset-coordinator-deletes` git-watch routines) — Decides gate readiness, promotes doc stages, and dispatches launch-checkbox / cascade jobs, woken on a commit that reaches the daemon's own checkout; see `lazy-spec.coordination-playbook.md`.
- `releases/plan.md` (`lazy-spec.release-plan-watch` git-watch routine) — The operator's own plain-text plan of which assets go into which release of a product. Its edit wakes `spec.catalog-coordinator`, which translates it once into stored conditions; `release-delta` applies them, and `releases/releases.md` shows what each planned release holds and which releases of other products it waits for.
- `spec.coherence-checker` (agent, dispatched by the coordinators through `coherence-dispatch`, and by the coordinator watch once a feature of a product with a release plan is approved) — In the second case it names the features of other products the approved one cannot work without. After every approval or re-approval, compares the approved document with its approved neighbours and returns the contradictions it finds; `lazy-spec.gate-tick` hangs each one as a `[!warning] Conflict with …` callout in the `## Conflicts` group of `# Gates` with two boxes, `Resolve here` (send that document back to its writer) and `Not a conflict` (take that conflict down; it is not raised again until a re-approval). An open conflict holds `Start release` on the product note, blocks nothing else, and paints the folder fuchsia.
- `lazy-spec.set-stage` — Change one authored doc's `spec_stage` (`empty | draft | approved | rejected | cancelled | deferred`), mirror the `spec/<stage>` tag, and log to the folder-note `# History` section.

## Request processing

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

- `spec.catalog-coordinator` (agent) — Routing mode, woken at the terminal group of a request's own review cycle: classifies, finds candidates, writes the `# Routing` section as a per-target description + structured decision block (surfaces the routing decision as a `[!question]`, folds the answer to prose). Composes the two read-only primitives below.
- `lazy-spec.request-apply` (worker) — Post-finalize executor (Python primitive at `bin/apply_request.py`): reads the resolved routing prose, calls `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> scaffold-asset` for spawns, seeds each entity's primary doc with the coordinator's per-target description (never the request body — the doc's own main writer pulls the request from `context/` on its review round), opens review cycles, stamps the terminal `request_status`. No LLM dispatch; attach and spawn are both branches inside this one primitive.
- `lazy-spec.request-classify` — Primitive: body → `request_class` (open set: closed meta classes plus the product's asset types).
- `lazy-spec.request-find-candidates` — Primitive: body + class → ranked existing-entity matches.

## Sync & validation

- `lazy-spec.sync-with-code` — Diff source-repo commits against the last synced commit and propagate relevant changes into a product spec; propose gate flips.
- `lazy-spec.upstream-run` — Manual, no-daemon counterpart of the `lazy-spec.upstream-tick` routine: mirrors every configured external design source, derives each unit's status, opens a request for a ticked unit, and unfreezes an `in-review` unit whose linked request concluded.
- `lazy-spec.audit` — Audit a product spec for staleness, broken links, role/gate/stage inconsistencies; report-only, naming the repair route per finding.
- `lazy-spec.coverage` — Gap-scan a product's structure map and domain groups against its spec-asset tree; report uncovered capabilities with a proposed category + slug for a retro-spec.
- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> pins` (CLI, no skill wrapper) — One-shot backfill: add `wiki_pinned_topics` to every role-bearing spec doc missing it (pre-dates the pin landing in its template, or was scaffolded from an unrefreshed per-product/per-category override). Idempotent, repeatable — `lazy-spec.audit` reports missing pins but never writes them.

## Primitives (called by other skills)

- `lazy-spec.resolve-dependency` — Resolve a product's `dependencies` entry (`product` or `external`) to concrete links (spec wikilink, plus the source URL of an external tool).
- `lazy-spec.source-url` — Build a root link (`[<basename>](/<path>)`) to one file of the product's code in this repository; a folder comes back as a backticked path.
- `lazy-spec.refresh-sources` — Re-project a doc's body `# Sources` sub-sections (`## Requests`, `## Docs`) from its `spec_source_requests` / `spec_source_docs` frontmatter, preserving operator-authored glosses.
- `lazy-spec.lookup` — Bounded research slice of the spec tree around a product or asset: a question or token plus an optional anchor, returning matching paths with short excerpts, never whole documents.

See `${CLAUDE_PLUGIN_ROOT}/references/` for the protocol contracts each skill respects (config files, folder structure, per-file stages, gate semantics). The plugin's first rule, `spec.decisions` (mirrored into `.claude/rules/` by `lazy-spec.install`), holds the two decisions-registry duties every spec-catalog edit is bound by: read the accumulated decisions before the first edit, and reserve a decision statement for a genuine fork.

<!-- help-block:start -->
**Documentation:**

- [asset-to-release](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-specs/help/walkthroughs/asset-to-release.md) — Take one spec asset from a blank slate through its approved design to its publication in a product release.
- [new-product-from-code](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-specs/help/walkthroughs/new-product-from-code.md) — Register a product bound to existing code, generate vision/design/tech docs from source, then gap-scan for anything missed.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-specs/help/troubleshooting.md) — Common failure modes across lazycortex-specs skills — symptoms, likely causes, and targeted fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-specs/help/faq.md) — FAQ on products, assets, design docs, gates, release plans, build and test rules, requests, decisions, and lookups.

Offline copy at `~/.claude/plugins/cache/.../plugins/claude/lazycortex-specs/help/`.
<!-- help-block:end -->
