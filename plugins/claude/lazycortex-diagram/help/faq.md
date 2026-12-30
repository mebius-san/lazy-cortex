---
chapter_type: faq
summary: "Answers to common questions about kind/format selection, scheme palettes, draw vs fix, ASCII vs mermaid, density bounds, split behaviour, direct agent invocation, and install."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-diagram.draw
  - lazy-diagram.fix
  - lazy-diagram.draw-mermaid
  - lazy-diagram.draw-ascii
  - lazy-diagram.install
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: c6aaf96dfb212422a14ad59797f64b37ab0699829e86288a7e409e79414375d2
code_sha: b57b017922bfaf422a94b99ecbda4fba8146162094b3ffe72785aa2b68dd8995
---
# Frequently asked questions

## How does the dispatcher decide what kind of diagram to produce?

`/lazy-diagram.draw` applies a keyword heuristic to your `request` text. It scans for signal words — actors exchanging messages picks `sequence`; states and lifecycle transitions picks `state`; services and data stores picks `architecture`; UI regions or page sections picks `layout`; and so on. The first matching row in the heuristic wins. If two kinds tie, the dispatcher surfaces both as candidates via a single question and waits for your choice. If no row matches at all, the run ends with `failed:no-kind-fits-request` and you can either rephrase the request or pin `kind=` explicitly.

---

## How does the dispatcher choose mermaid vs ASCII?

The dispatcher defaults to mermaid. ASCII is chosen only when the kind is one that the ASCII writer supports (`controls-scheme`, `decision-tree`, `flow`, `fs-tree`, `layout`, `tree`) AND your request explicitly uses a signal word like "ASCII", "plain text", "terminal", or asks for a directory tree (`kind=fs-tree`). If the kind exists in only one format's template library, that format wins regardless of any hint.

---

## When should I use `/lazy-diagram.draw` vs `/lazy-diagram.fix`?

Use `/lazy-diagram.draw` when the heading has no diagram yet — the skill inserts a new fence under the anchor. Use `/lazy-diagram.fix` when a fence already exists and has drifted from current standards (old palette, missing theme directive, stale labels). Fix reads the existing fence to infer `(kind, format)`, extracts the surrounding prose as the re-render request, and replaces the fence in place only when the body has actually changed. Fix will abort with `[FAIL] no fence under anchor` if there is nothing there to conform — that is the signal to use draw instead.

---

## What is a "scheme" and how do I pass a non-default one?

A scheme is a named JSON file that ships with the plugin and governs the colour palette, init directive, and layout config for every mermaid kind. To use a non-default scheme, pass `scheme=<name>` when calling `/lazy-diagram.draw` or `/lazy-diagram.fix`. The dispatcher resolves the file as `templates/diagram.mermaid/styles-<name>.json`; if the file does not exist the run aborts with `failed:scheme-not-found:<name>`. The available schemes are the ones shipped by the plugin — consumers do not author new scheme files in normal use.

---

## What happens when the dispatcher says "split-into-N"?

The drawer agent returns `split-into-N` when the request would produce a diagram that exceeds the kind's upper-bound density (for example, more than 12 distinct nodes in a flow diagram, or more than 6 participants in a sequence). Both `/lazy-diagram.draw` and `/lazy-diagram.fix` then split the section for you in the same run, without asking anything. The seam list the drawer returns becomes N part headings, inserted one level below your anchor heading, in seam order. The section's existing prose moves into the part it describes, word for word: a bullet that covers two parts is cut at a sentence boundary, and a sentence that covers two parts stays in the first. Nothing is reworded beyond spelling out a subject where a cut bullet needs it, nothing is dropped, and nothing is added. The old fence under the anchor, if there was one, is removed, and each part gets its own diagram.

Both skills report one line per part (the part heading and its outcome). `/lazy-diagram.draw` also writes a run log that names every part heading. Text under subheadings your section already held is not touched.

The same happens from `/lazy-diagram.fix` when the host-section prose has grown to span several logical diagrams since the fence was first created: fix replaces the single old fence with one fence per part.

---

## A part reported "failed:split-not-converged". What now?

After a section is split, each part is drawn once. If the drawer answers `split-into-N` again for a part, that part is not split a second time: its outcome is `failed:split-not-converged`, and its prose stays in place without a diagram. Shorten that part's prose or divide it into headings of your own, then run `/lazy-diagram.draw` on the part heading.

---

## Does the anchor heading have to be an H2?

No. Both `/lazy-diagram.draw` and `/lazy-diagram.fix` accept an `anchor_section` heading of any level, for example `## User Flow` or `### Request path`. Pass the heading text exactly as it appears in the file; if no heading with that text exists, draw stops with `[FAIL] anchor not found in target_file`. The skills place the fence under the heading they were given and add headings only when they split a section.

---

## What does "skipped-below-threshold" mean?

It means the request is too thin for the chosen kind's minimum requirements. Each kind has a lower bound — for example, a flow diagram needs at least 2 decision points or 4 distinct nodes; a sequence diagram needs at least 2 distinct participants. When the request falls below that threshold the drawer returns `skipped-below-threshold` instead of a fence, and no diagram is written. Either rephrase the request to add more substance, or accept that prose alone is the right artifact for that section.

---

## The drawer returned "failed:format-not-supported-for-kind". What does that mean?

Not every kind is available in both formats. Mermaid supports a wide set of kinds (`flow`, `sequence`, `state`, `erd`, `class`, `architecture`, `layout`, `nav`, `tree`, `controls-scheme`, `decision-tree`, `screen-scheme`, `journey`, `mindmap`, `gantt`, `timeline`). ASCII supports `controls-scheme`, `decision-tree`, `flow`, `fs-tree`, `layout`, and `tree`. If you pin a combination that has no template file — for example `kind=sequence format=ascii` — the dispatcher fails fast at Step 5 before dispatching any agent. Switch to a supported format for the kind, or omit `format=` and let the dispatcher choose.

---

## Why did `/lazy-diagram.fix` abort with "cannot infer kind from fence syntax"?

The cause differs by format, because fix reads the fence's own body to guess `(kind, format)` and some shapes are genuinely ambiguous.

For a **mermaid** fence, the `flowchart` marker is ambiguous. A `flowchart` body could represent a `flow`, `architecture`, `nav`, `tree`, or `decision-tree` diagram — the syntax is the same; only the intent differs. `controls-scheme` and `screen-scheme` diagrams are not among them: both are drawn as `block-beta`, which fix reads as `layout`, so pin `kind=` when you redraw one of those.

For an **ASCII** (`` ```text ``) fence, fix tests six shape rules in a fixed order — the most specific shape first, since a decision tree is a flow with extra structure and a controls scheme is a layout with extra structure: `fs-tree` (tree characters plus a trailing `/` or a ` ← <note>` annotation), `tree` (tree characters, no trailing `/`, no annotation), `controls-scheme` (boxes with no connectors, one outer wrapper holding sub-boxes of chrome samples like `[ Primary button ]`), `layout` (boxes with no connectors that tile one surface), `decision-tree` (connectors where every multi-branch box is a diamond-style question with labelled answers), and `flow` (the general case — connectors present and at least one plain rectangle with more than one outgoing connector). A body that matches none of the six rules, or that mixes features of two families (tree characters alongside box connectors, or chrome samples alongside labelled connectors), fails the same way rather than guessing.

Either way, when fix cannot disambiguate it lists the candidate kinds and stops. Re-run with `kind=<one>` pinned to the correct value from that list — a wrong redraw would silently rewrite the diagram as the wrong kind, so fix asks instead.

---

## What happens when `/lazy-diagram.fix` warns "no host-section prose"?

Fix uses the prose surrounding the existing fence — paragraphs between the anchor heading and the fence, plus any prose immediately after it — as the re-render request. If the section contains only the fence and no surrounding prose, fix falls back to using the fence's own node labels and edge labels as the request and continues with a `[WARN]` notice. The diagram will be re-conformed to the current scheme, but the output quality depends entirely on the label vocabulary in the existing fence. Adding prose that describes what the diagram depicts gives the drawer agent richer context and typically produces a better result on the next fix run.

---

## Why does every node label in a flow/nav/tree-shaped mermaid diagram come out wrapped in double quotes?

Mermaid reads the character right after a node's opening bracket as a shape modifier — `[/` opens a parallelogram, `[(` a cylinder, `[[` a subroutine, `{{` a hexagon — before it ever looks at your label text. A label that happens to start with a slash, such as a skill verb like `/lazy-wiki.install`, used to collide with that rule: `id[/lazy-wiki.install...]` reads as an unterminated parallelogram and the diagram silently failed to render. The mermaid writer now always quotes every node label (`id["/lazy-wiki.install"]`, `id{"text"}`, `id(("text"))`), with no exceptions, so slashes, brackets, parentheses, and `#`/`-` characters can appear in a label without breaking the shape. This is a rendering detail, not something you configure — quoting happens automatically whenever `/lazy-diagram.draw` or `/lazy-diagram.fix` produces or re-conforms a mermaid fence.

---

## Why did the mermaid drawer return "failed:wrong-kind:<...>" for a layout, screen-scheme, or controls-scheme diagram?

These three kinds render as mermaid's `block-beta` syntax, which expresses relationships through grid position rather than arrows. The drawer enforces three structural bounds on them. First, no edges (`-->`, `---`, `-.->`, `==>`) may appear anywhere in the fence — an edge in one of these kinds means the request actually needed a relationship diagram, and the drawer returns `failed:wrong-kind:<flow|architecture>`, naming the kind the request needs. The dispatcher passes the failure on to you and picks no other kind; run the skill again with that `kind=` to draw it. Second, every declared ID — including a `block:<id>` container — must carry a `class <id> <role>` line; an unstyled ID renders on the host's default plate while its styled neighbours carry plate-coloured label text, so it comes out unreadable. Third, `kind=layout` specifically forbids a composite container — a `block:<id>` that opens its own `columns` and encloses child regions before `end` (a `block:<id>:<cells>` used only to span a leaf region is still fine); nested regions belong to `screen-scheme`, so the drawer returns `failed:wrong-kind:screen-scheme` instead. Rephrase the request to drop the relationship language for a flat `layout`, or switch to the kind the failure names.

---

## Can I embed a diagram inside another skill I am writing?

Yes. Follow the Caller contract in the `lazy-diagram.draw` SKILL.md. The contract has four clauses: (1) each invocation must be its own numbered substep in the calling skill's Process — never a trailing one-liner; (2) the calling skill's preamble must declare one step-ledger entry per invocation with a title of the form `draw-diagram <file>:<anchor>:<kind|auto>`; (3) the calling skill must include a `## Verify` section that diffs its declared seam set against the run logs written by the dispatcher under `./.logs/claude/lazy-diagram.draw/` — any non-empty difference is a verify failure; (4) a section that has a declared draw seam must carry no other visual-authoring placeholder (no ASCII sketch, no boxed-text diagram) — the seam invocation is the artifact.

---

## Can I call `lazy-diagram.draw-mermaid` or `lazy-diagram.draw-ascii` directly?

Yes, when you have already decided on `(kind, format)` and do not need the dispatcher's heuristic. Supply `kind=<X>` and `request=<description>` (and `scheme=<name>` for mermaid, if you want a non-default palette). The agent returns the fence body without surrounding triple-backticks — your calling skill is responsible for placing it under the right heading and writing the file. For most situations the dispatcher (`/lazy-diagram.draw`) is the right entry point; call the writer agents directly only when you are building a skill that owns the I/O step itself.

---

## Do I need to re-run `/lazy-diagram.install` after a plugin update?

Yes. `/plugin update` refreshes the plugin cache but does not re-sync rule files into your `.claude/rules/` directory. Re-run `/lazy-diagram.install` after every plugin update to pick up any changed or new rules — otherwise your project keeps running the old rule content. The skill is idempotent, so re-running it when nothing has changed is safe and produces no side effects. If any rule was updated, the skill will prompt you to restart Claude Code so the new rule content takes effect.
