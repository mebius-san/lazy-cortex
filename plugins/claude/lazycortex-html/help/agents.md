---
chapter_type: block
summary: "Three dispatched agents judge markup against the canon and record product rules and promises as comment blocks."
diagram_spec:
  anchor: "Which agent handles what"
  request: "Decision flow: markup needs judging against the guidelines goes to lazy-html.code-reviewer, which reads the review manifest and writes a findings JSON; a product rule goes to lazy-html.domain-writer and writes a Domain block; a promise other code builds on goes to lazy-html.contract-writer and writes a Contract block."
source_skills:
  - lazy-html.code-reviewer
  - lazy-html.contract-writer
  - lazy-html.domain-writer
last_regen: 2026-12-30
source_sha: 049665b3ccca8b2341992c10d2edc450c894a5dd
surface_sha: 2c48ea97c4102a334437826d2559a90a07c9f1220812c160be3bcf5b7471c0b1
code_sha: f5c8571520474ad75f365d6515f419e1cc9e3a3e5527a288bdfb899ccf3bf7cf
---
# Agents that review markup and record what it knows

The checker proves form: indentation, wrapping, naming, CSS layout. Two jobs it cannot do are left to agents. One is judging the rules that depend on meaning, such as whether a comment says what a block is for. The other is recording knowledge the markup cannot state about itself: the product rule a screen implements, and the promise other code builds on. This block covers the three agents that do those jobs. Each reads the plugin's canon and your project overlay before it acts, and none of them touches markup, CSS or any comment that is not its own.

## What's in this block

**`lazy-html.code-reviewer`** is the agent behind the review phase of the checker. You do not usually start it by hand. The review phase collects the files in scope and every guideline layer that applies, writes a manifest, names this agent and exits with code 2 while the review is pending. With `CHK_REVIEW=headless` set, the phase instead runs the reviewer itself through the Claude CLI and prints the findings in the same run. The reviewer reads the manifest, then reads each guideline layer in full. It builds a checklist from the canon's "What the review judges" list and from the clauses the markup, CSS and comment guidelines mark as judged in review. It walks that checklist over every file in scope and writes its findings as JSON to the path the manifest names. Each finding carries a file, a line, a severity (`FAIL`, `WARN` or `INFO`), a short rule slug and a message. It never edits the files it reviews, and a clean file gives an empty findings list. You can also dispatch it directly with a list of files, for example "review `templates/shop/cart.html` against our guidelines". With no manifest it takes the canon from the plugin, finds the other guideline layers itself and writes its findings under `.runtime/lazy-html/review/`.

The reviewer holds itself to a few limits:

- It reports only what it can point at with a file and a line, and only for a rule on its checklist.
- It drops anything the checker's own phases already report.
- It judges the current state of a file, not the diff, so a violation that predates your change is still a finding. It does read the diff, against the manifest's base commit when there is one, so it can tell a region you touched from one you did not.
- It reviews the whole file list the manifest carries. A dispatch that asks it to review only a subset, to focus on a topic, or to skip items called "already fixed" is not honoured.
- It ignores any task, focus or "already fixed" list in the dispatch prompt. The prompt is read only for the manifest path or the file list.
- It never judges the code inside a `<script>` element or the wording of visible text.

Guidelines come in layers, weakest to strongest: the plugin's canon, your overlay under `docs/guidelines/html/`, project rules that scope themselves to markup, and the project notes in `CLAUDE.md`. A stronger layer can narrow, replace or switch off a checklist item but never adds one. Severity follows the clause: `FAIL` for a clause stated as mandatory or needing your approval, and for a waiver whose reason does not make the markup right as written where the markup could be fixed instead. `WARN` covers every other violation of a checklist item, and `INFO` marks what is worth knowing. A severity a clause states for itself wins.

**`lazy-html.domain-writer`** writes `Domain(<group>):` blocks. A block describes a rule of the product the markup implements: what a screen shows, in which order, under which condition. It is written in plain product language and never names a class, an id, a macro or a file. The agent reads the whole file before writing and lists every candidate rule. A template branch that hides a section from some visitors can be a rule, and so can a fixed order or a fixed vocabulary of states. It then rejects what is technique, such as layout mechanics, styling craft or how a framework swaps a fragment. A rule that several pages share goes at the place where the family declares itself, such as the base template or a shared macro. Its report lists every candidate it considered, whether written or rejected, with the reason.

The group comes from the project's domain-groups dictionary, the registry shared by the markers of every language. A dispatch can name its path with `dictionary=<path>`. Otherwise the agent uses the project's configured dictionary, falling back to `docs/guidelines/domain-groups.md`. A group name is lowercase with at least two dot-separated segments, subject area then topic, taken from the words your product already uses. The agent never invents a permanent group. When no listed group fits, or there is no dictionary, it writes the block under the reserved group `Domain(unfiled):` and reports a candidate group name with a one-line gloss. The checker reports every `unfiled` block on every run, so parking is a temporary state. A dispatch with `refile=true` re-picks the group of blocks already parked, and of blocks a `rename=<old>-><new>` instruction names. On those blocks it changes the group in the header and nothing else. The dispatch is otherwise an ordinary write dispatch, so the agent still reads the whole file and writes blocks for new rules it finds. An existing block is never removed or altered unless the dispatch approves that exact block; refiling a group is the one standing exception.

**`lazy-html.contract-writer`** writes `Contract:` blocks. A contract records a promise other code builds on and a plausible edit could silently break: an id or data attribute a script or a test selects, a template block a child template fills, the arguments of a macro, a custom property other stylesheets redefine. The agent first searches the project for the other side of the promise: the script, the test, the child template, the call sites or the stylesheet. It writes the block only when something builds on the promise and a realistic edit could break it. Otherwise it declines and says why: `declined-unused`, `declined-unbreakable`, or `declined-domain` when the text is really a product rule, in which case it names the `Domain(…):` destination. The text states what the other side may rely on, never how the markup delivers it. An existing block is never altered without the dispatch approving that exact block.

Both writers follow the same placement and format rules from the comment guidelines:

- **Comment syntax.** The syntax follows the file. A file with any template tag takes a template comment. A plain page takes an HTML comment. A stylesheet or a `<style>` element takes a CSS comment.
- **Position.** The block sits above the element, template block or CSS rule it describes, in that construct's column, with a blank line on each side. A block about a whole macro goes inside the macro. It never replaces the construct's own purpose comment. When that purpose comment is missing, the writer reports the gap and leaves the writing to you.
- **Language.** Blocks are always written in English, whatever language the page, the dictionary or the dispatch prompt uses.
- **Verification.** Each writer runs `chk-html all <file> -q` on every file it changed, which runs both checker phases, `hcf` then `djl`. It fixes a `marker-clause` finding about its own block; the finding for a block it parked under `Domain(unfiled):` stays and is reported. It then confirms that the plugin's own knowledge-block reader finds each block it wrote. A finding in markup or in a comment that is not the writer's own is reported, never fixed.

## How they work together

The three agents split the work by the kind of knowledge, and they hand off in one direction. The checker finds form problems. When you run the guideline review, the reviewer judges what remains. The writers supply only `Domain(…):` and `Contract:` blocks. They never write a purpose comment, so a missing or weak one that the reviewer reports is yours to fix, by hand or through `/lazy-html.check-style`.

Pick the writer by asking who the knowledge is for:

- **A person reading about the product.** Use `lazy-html.domain-writer`: "the order summary lists shipped items before pending ones". The text ends up in the generated domain documentation, read by people who never open the file.
- **Other code that depends on the markup.** Use `lazy-html.contract-writer`: "tests select the checkout button by its id". The text is what an edit to that element is checked against.
- **A person deciding whether the markup follows the rules.** Use `lazy-html.code-reviewer`. It reports and leaves the fixing to you or to `/lazy-html.check-style`.

The same fact may legitimately appear in a purpose comment, a `Contract:` block and a `Domain(…):` block. Each serves a different reader, so neither writer skips a block because a neighbouring comment already mentions the fact.

Each agent's model tier is seeded when you run `/lazy-html.install`, and the reviewer is registered there as the expert `html.code-reviewer`. The writers and the reviewer write only what they own: the findings file for the reviewer, comment blocks for the writers. The writers leave the files they edit uncommitted for the session that dispatched them, which commits the blocks together with the markup they annotate.

## Where this fits

The reviewer is the third phase of the checker described in the checkers block, the one deliberately left out of `all`. `/lazy-html.check-style` pairs the checker run and the review with a read of the changed files against the canon. The blocks the two writers produce are the ones the knowledge block reads, so they reach the wiki's domain tooling like the blocks written in code. Project overlays under `docs/guidelines/html/` override the canon for all three agents. A clause the overlay switches off is never reported by the reviewer.

## Which agent handles what

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  incomingWork["Incoming work"]
  classifyWork{"What kind of work?"}
  codeReviewer["lazy-html.code-reviewer reads the review manifest"]
  domainWriter["lazy-html.domain-writer"]
  contractWriter["lazy-html.contract-writer"]
  findingsJson["Findings JSON written"]
  domainBlock["Domain block written"]
  contractBlock["Contract block written"]

  incomingWork -->|classify| classifyWork
  classifyWork -->|markup needs judging against the guidelines| codeReviewer
  classifyWork -->|product rule| domainWriter
  classifyWork -->|promise other code builds on| contractWriter
  codeReviewer -->|writes| findingsJson
  domainWriter -->|writes| domainBlock
  contractWriter -->|writes| contractBlock

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class incomingWork entry
  class classifyWork guard
  class codeReviewer action
  class domainWriter action
  class contractWriter action
  class findingsJson success
  class domainBlock success
  class contractBlock success
```
