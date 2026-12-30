---
chapter_type: block
summary: "Insert new diagrams and re-conform existing ones — dispatcher picks kind/format, writer agents render against shipped templates."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How draw and fix route a request"
  request: "Flow showing the dispatch path: user invokes draw or fix → dispatcher validates inputs and resolves kind/format → format-compatibility check (draw only; fix goes straight to the writer) → writer agent selected (mermaid or ASCII) → byte-compare → fence written or skipped. Include skipped-below-threshold as an exit branch. When the writer answers split-into-N, the dispatcher splits the anchor section into part headings, moves the prose into them, and draws one diagram per part automatically (a part that still exceeds the bound ends as failed:split-not-converged); show that as a loop back through the writer, not as a dead-end exit."
source_skills:
  - lazy-diagram.draw
  - lazy-diagram.fix
  - lazy-diagram.draw-mermaid
  - lazy-diagram.draw-ascii
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 4e932eef6d892b541764ae44a783220ae7d6389d9cf71dcd6f96b06286e4e38c
code_sha: b57b017922bfaf422a94b99ecbda4fba8146162094b3ffe72785aa2b68dd8995
---
# Insert and refresh diagrams in your documentation

The drawing block is the primary user surface of lazycortex-diagram. It lets you add a new diagram under any heading in a Markdown file, or bring an existing diagram up to the current style standard, without hand-authoring a single fence. You name the file and the heading; the dispatcher picks the diagram kind and format, hands the job to a per-format writer agent, and writes the result in place.

Two skills cover the two main operations: `/lazy-diagram.draw` creates a new fence under a heading that has none, and `/lazy-diagram.fix` re-renders an existing fence against the current templates and scheme. Behind both sits a pair of single-pass writer agents — one for Mermaid, one for ASCII — each of which returns only the fence body; the dispatcher adds the surrounding backticks and writes the file.

## What's in this block

### `/lazy-diagram.draw` — new-fence dispatcher

`/lazy-diagram.draw` takes a `target_file`, an `anchor_section` heading, and a free-form `request` describing what the diagram should depict. The heading can be of any level (`##`, `###`, and so on). It validates that both the file and the heading exist, then works through kind and format resolution before touching the file.

Kind resolution follows a ranked heuristic over your request text. Phrases about services exchanging messages resolve to a sequence diagram; state lifecycle transitions resolve to a state diagram; entity relationships with foreign keys resolve to an ERD; deployment topology with distinct components resolves to an architecture diagram; and so on across more than a dozen supported kinds. When two kinds compete, the dispatcher picks the one whose upper-bound fits the request without splitting. If the request is too thin to satisfy a kind's lower bound, the outcome is `skipped-below-threshold` and no fence is written — prose alone is the better artifact.

When the heuristic cannot settle on one confident pick — two kinds tie, or you pinned only one of `kind` / `format` and the other axis still has more than one plausible value — the dispatcher stops and asks you directly, rather than guessing: a single question naming each candidate `(kind, format)` pair, with the heuristic's top match marked as the recommended option. Your answer applies to that one draw call only — nothing is persisted, so re-running the same request later asks again unless you pin `kind=` / `format=` to skip the ambiguity outright.

Format resolution runs after kind: Mermaid is the default when a Mermaid template exists for the kind. ASCII is selected when the request explicitly asks for plain-text or terminal output, or when the kind is `fs-tree` (directory trees), or when only an ASCII template exists for that kind. The dispatcher never silently switches format — if the pinned combination has no template it fails fast with `failed:format-not-supported-for-kind`.

Once kind and format are settled, the dispatcher verifies the named style scheme is present, then dispatches the appropriate writer agent. If the writer returns a body, the dispatcher byte-compares it against any existing fence under the anchor and writes only when the bytes differ (`created` for a new fence, `replaced` for a changed one, `unchanged` when the body is identical).

You can pin `kind=`, `format=`, or `scheme=` to override any part of the resolution. Pins skip the corresponding heuristic step entirely.

### `/lazy-diagram.fix` — in-place re-conformer

`/lazy-diagram.fix` targets a heading, of any level, that already has a fence. For a Mermaid fence it infers kind and format from the syntax marker — `flowchart` maps to `flow`, `sequenceDiagram` to `sequence`, `architecture-beta` to `architecture`, and so on. One marker is not enough to go by: fix reads every `block-beta` fence as `layout`, so pin `kind=screen-scheme` or `kind=controls-scheme` when you run it on a fence of either of those kinds. A `text` (ASCII) fence carries no such marker, so fix reads the body's shape instead, testing six ordered rules from most specific to most general: tree characters with a trailing `/` or a ` ← <note>` annotation mean `fs-tree`; tree characters without either mean `tree` (a taxonomy); boxes with no connectors and a chrome-sample inventory (`[ Primary button ]`, `( Spinner ... )`) mean `controls-scheme`; boxes with no connectors that tile one surface mean `layout`; connectors where every multi-exit box is a labelled `<Question?>` diamond mean `decision-tree`; anything else with connectors is `flow`. It then reads the surrounding prose in the host section as the request and re-dispatches the same writer agent pipeline used by `/lazy-diagram.draw`.

Use fix when a diagram has drifted: the palette changed when a new scheme shipped, the init directive format evolved, or the terminology in the host prose was renamed after the fence was first drawn. Fix brings the fence back to the current contract in place. If fix cannot disambiguate kind — a plain `flowchart` marker that could be several Mermaid kinds, or an ASCII body that matches none of the six shape rules or mixes features from two of them — it surfaces the candidate list and asks you to pin `kind=` for that call rather than guess and redraw the wrong shape.

If there is no fence under the anchor yet, fix fails — it does not create a diagram for a bare heading. Use `/lazy-diagram.draw` for that. The one case where fix adds fences is a section it splits (see below): the new part headings each get their own fence.

### Per-format writer agents — the rendering layer

`lazy-diagram.draw-mermaid` and `lazy-diagram.draw-ascii` are single-pass writer agents. They are dispatched internally by draw and fix; you do not call them directly unless you have already resolved `(kind, format)` and want to bypass the dispatcher heuristic.

Each agent reads two sources: the kind's template file (structure, roles, idioms, and a style-only exemplar) and, for Mermaid, the named scheme file (`styles-<scheme>.json`). The scheme supplies the init directive, hex values per role, and text constants. The agent substitutes roles with scheme hex, emits the init directive byte-for-byte from the scheme, and returns the fence body — no surrounding backticks, no prose, no narration. The dispatcher wraps and writes.

The Mermaid agent covers flow, sequence, state, ERD, class, architecture, layout, nav, tree, controls-scheme, decision-tree, screen-scheme, journey, mindmap, Gantt, and timeline. The ASCII agent covers controls-scheme, decision-tree, flow, fs-tree, layout, and tree — kinds where character-art communicates structure more directly than a rendered graph would.

Every node label the Mermaid agent emits in a `flowchart` or `graph` diagram is quoted — `id["text"]` — even when the label looks plain. This closes a real rendering bug: Mermaid reads the character right after the opening bracket as a shape modifier, so a label starting with a slash (natural when a node is named after a slash-command, e.g. `/lazy-wiki.install`) used to produce `[/lazy-wiki.install …]`, an unterminated parallelogram that never renders. Quoting also means a label can carry parentheses, brackets, `#`, and `-` without you escaping anything. Practically: you can name a flow/architecture node after any slash-command and trust it to render.

The Mermaid agent also refuses a mismatched kind. A `layout`, `screen-scheme`, or `controls-scheme` diagram carries no arrows, and a `layout` diagram carries no nested regions. When your request needs either, the outcome is `failed:wrong-kind:<kind>`, naming the kind it needs. Neither skill switches kinds for you, so run it again with that `kind=`.

Both agents enforce density bounds. A request that maps to more nodes, participants, or states than the kind's upper bound makes the writer answer `split-into-N` with a seam list. You are not asked anything and you make no extra calls: the skill that dispatched the writer (`/lazy-diagram.draw` or `/lazy-diagram.fix`) splits the section in the same run.

- **Part headings.** One heading per seam, each titled for what that seam covers, is inserted one level below your anchor heading, directly under it and in seam order. The anchor heading itself stays.
- **Your prose moves, unchanged.** The text between the anchor heading and the next heading is distributed into the part it describes, word for word. A bullet that covers two parts is cut at a sentence boundary; a sentence about two parts stays in the first. Nothing is reworded, dropped, or added, except that a sentence left without its subject by a cut gets that subject spelled out. Text under headings you already had below the section's own body is not touched.
- **The old fence goes.** If the anchor already held a diagram, it is removed, since each part now carries its own.
- **One diagram per part.** Each part heading is drawn in turn, using the kind already resolved and the original request narrowed to that part. Each part ends with its own outcome.
- **No second split.** If a part is still too large for one diagram, it is not split again: that part ends as `failed:split-not-converged` and keeps its prose without a diagram. Shorten the part's prose or add headings of your own, then run `/lazy-diagram.draw` on it.

The overall outcome is `split-into-N`, and the report lists one line per part with that part's outcome.

## How they work together

The dispatcher is the only entry point; the writer agents have no user channel and write no files themselves. Their return value is text — the fence body — which the dispatcher inspects, compares, and writes. This separation means the rendering logic (templates, scheme binding, density checks) can evolve inside the agents without touching the I/O or idempotence logic in the skills.

Kind and format detection from prose context means you can describe what you want in plain language — "show how the three services talk to each other when a request comes in" — and get an appropriate diagram without declaring a kind. The `scheme` parameter lets you switch from the default palette to any named scheme in `${CLAUDE_PLUGIN_ROOT}/templates/diagram.mermaid/styles-*.json`; non-default palettes are useful when a plugin ships a branded colour set or when a document targets a dark-mode host. ASCII format is chosen automatically for directory trees, and on demand when the request names terminal or plain-text output.

If you are authoring your own skill and want it to draw a diagram at a fixed point in its own process, `/lazy-diagram.draw` is meant to be called from inside that skill rather than only from a chat prompt. The calling skill declares the invocation as its own numbered substep (never a trailing mention), carries one step-ledger entry per declared invocation whose outcome word is this skill's return value (`created` / `replaced` / `unchanged` / `skipped-below-threshold` / `failed:<reason>` / `split-into-N`), and includes a `## Verify` section diffing its declared seams against what actually got logged. When a draw splits a section, the run log names every part heading, so the caller's Verify step finds a logged seam for each part. A section with a declared draw seam must not also carry an ASCII sketch or any other hand-authored visual placeholder — the seam invocation is the artifact.

The shipped template and scheme files are the contract: every fence drawn by this block is traceable back to a template (structure reference), and every Mermaid fence also to a scheme (colour source). ASCII fences have no scheme and no colours. No hex is invented by the agent; no style is hand-composed. When the contract changes — a new scheme ships, an init directive format updates — running `/lazy-diagram.fix` across affected files brings them current without you editing any fence by hand.

## What you need

- lazycortex-diagram installed in your project (run `/lazy-diagram.install` first if you have not already).
- A Markdown file with the target heading (any level) already present. Both `/lazy-diagram.draw` and `/lazy-diagram.fix` require the `anchor_section` heading to exist before they run.
- For `/lazy-diagram.fix`: a fence must already exist under the heading.

## How draw and fix route a request


```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  userInvokesCommand["User invokes draw or fix"]
  resolveKindFormat["Dispatcher validates inputs and resolves kind/format"]
  checkCompatibility["Format-compatibility check"]
  selectWriter["Writer agent selected (mermaid or ASCII)"]
  writerAnswer{"Writer answer?"}
  splitSection["Split anchor section into part headings and move prose"]
  byteCompare{"Byte-compare"}
  fenceWritten["Fence written"]
  fenceSkipped["Fence skipped"]
  belowThreshold["skipped-below-threshold"]
  splitNotConverged["failed:split-not-converged"]

  userInvokesCommand -->|dispatch| resolveKindFormat
  resolveKindFormat -->|draw| checkCompatibility
  resolveKindFormat -->|fix| selectWriter
  checkCompatibility -->|pass| selectWriter
  selectWriter -->|request diagram| writerAnswer
  writerAnswer -->|diagram body| byteCompare
  writerAnswer -->|skipped-below-threshold| belowThreshold
  writerAnswer -->|split-into-N| splitSection
  splitSection -->|draw one diagram per part| selectWriter
  writerAnswer -->|part still exceeds bound| splitNotConverged
  byteCompare -->|differs| fenceWritten
  byteCompare -->|identical| fenceSkipped

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class userInvokesCommand entry
  class writerAnswer,byteCompare guard
  class resolveKindFormat,checkCompatibility,selectWriter,splitSection action
  class fenceWritten,fenceSkipped,belowThreshold success
  class splitNotConverged error
```
<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->
