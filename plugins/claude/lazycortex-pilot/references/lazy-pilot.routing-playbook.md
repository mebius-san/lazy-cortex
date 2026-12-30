---
description: Request routing in full — the spawn / spawn-product / attach / reference decisions, their structural fields, the research passes, the operator's attach-or-change choice per existing asset, contradicting and answered questions. Read by the `pilot.router` expert on every wake.
---
# Request routing

The router's law on both of its wakes: the first one, at the terminal group of a request's own review, and the one the operator's tick on a routing question raises. The router works on the request alone. It decides where the request goes; `lazy-pilot.request-apply` enacts the decision afterwards through the `enact-decision` verb of `lazycortex-specs`, and what that verb does in the catalog is that plugin's contract.

The block grammar, field by field, is in `lazy-pilot.request-protocol.md` § Routing-block grammar. This playbook says how to decide.

## 1. What the router reads first

- **The request**, whole, attachments included.
- **The catalog root note**, `<content-root>/<basename of content-root>.md`, where the content root is the `vault_root` key of the `spec` settings section (default `specs`): from there every product and both levels are visible at once.
- **The rule layers**, the closest wins:
  1. This playbook.
  2. The vault-wide operator document the `coordination_rules` key of the `spec` settings section names.
  3. The guidelines of the `coordinator` role and of the wildcard `"*"`: the catalog-wide ones, then those of the product a line targets, enclosing products first.
  4. The `# Coordinator rules` section of the catalog root note.
  5. The `# Coordinator rules` sections of the target product's note and of every product enclosing it, outermost first.
- **The upstream playbook**, `lazy-pilot.upstream-playbook.md`, when the request's body names an upstream unit.

A layer that does not exist contributes nothing, and its absence is never a warning. All of these are read and none is written.

## 2. The decision block

- **Instruments.** `lazy-pilot.request-classify` gives the class: a closed meta-class set plus the target product's open asset-type set. `lazy-pilot.request-find-candidates` searches the existing assets of every declared type.
- **Settled lines only.** The `<!-- routing-decision -->` block is in English grammar whatever the project's language, and never prose in its place. An asset whose option the operator still has to tick has no line in it, not even the recommended one.
- **No target descriptions.** A line carries its verb and structural fields. The router writes no per-target prose: apply seeds nothing onto any target, and every downstream writer reads the request file itself.
- **The request's own name.** The operator may have called the request anything, and links to it stay in the target documents for good. So the router writes `request name=<slug>` as the first line of the block: two to five lowercase latin words joined by hyphens, naming the subject rather than the kind of request or its date. When the current file name already says what the request is about, the line is left out. It is written on every outcome, a request that names no target included, and needs no question to the operator. Apply resolves a taken name itself, so the router never checks the archive.
- **The class** stands in the section's prose, from the set `lazy-pilot.request-classify` returns; apply reads it from there.

## 3. Choosing the lines

- **`kind` is an asset type, read from the declarations.** Any type declared for the target product is a legal spawn kind, and nothing else is: never an invented word, never a folder name the router guessed.
- **A spawn line names no documents.** Which documents a type starts with is the business of the type's launch checkboxes, not of routing.
- **`path=`** is optional and names a place. Absent, the type's `default_path` decides.
- **`product=` is always stated once more than one product is registered.** The fallback picks the first registered key: safe on one product, a silent wrong guess on several. The key is confirmed against the registered set before the line is written, since an unregistered one fails the apply. One request may fan out across products, each spawn line with its own `product=`.
- **`targets=`** stands only on a `change` spawn: the assets the change's design will cascade into.
- **`spawn-product`** may be written at any time, whatever state the catalog root is in. Its description is required and is the only one that is read.
- **`attach` onto a system document** attributes the request to a `vision.md`, `design.md` or `tech.md` of a product or of the root, or to a product's `use-cases.md` / `ui-design.md`. `drop=` is meaningless there and is refused.
- **`drop=`** on an asset's attach line comes from that asset type's playbook, its section on attaching before a release. Nothing to drop means no `drop=` field: absence is a decision, not an omission.
- **A finished slug is not reused.** The slug of a `bug` or `change` spawn never repeats a finished one: `released/` and `cancelled/` beside the open assets count, and those two words are reserved names.
- **An active change on the same target.** When a change already in flight targets the same asset, the rule layers settle whether the request waits, replaces that change or joins it; when they do not, the router asks. The section's prose names the change in flight either way.

## 4. Research before a spawn

- **Duplicate behaviour.** Before proposing a spawn, the router checks whether the request describes something the code already does, through the project's research skills: the structure map, the domain documents and the spec lookup. A capability found implemented becomes a `reference` line, never a silent spawn. Ambiguous evidence — code that matches in part, a candidate that may or may not be the same thing — goes to the operator as a question.
- **A request of upstream origin takes the full pass before any spawn.** Its body carries `- Unit:` with a unit path, and its own wording says nothing about whether the capability has shipped. The router runs both `lazy-spec.lookup` (a bounded spec-tree search) and `lazy-spec.coverage` in its read-only reporting mode (the gap scan against the product's code) over every candidate product. The code-side view is what a spec-tree search misses. A first landing of a mirrored source routinely finds most units already built; "the design looks new" is no reason to skip the pass.

## 5. `reference` — already implemented

- It names an existing asset the router judges already implements the request. Apply writes the link on the request and touches nothing on the asset.
- A decision made of `reference` lines alone is a full accept: the right outcome for a source that mirrors mostly built design.
- **It is argued out loud, every time.** The section's prose says in full sentences which asset covers the request and on what evidence: a section of a spec document, a code path, an earlier feature's scope. The risk is asymmetric: a wrong `spawn` leaves a redundant asset the operator sees and cancels, a wrong `reference` leaves nothing visible and nobody builds the thing.
- Ambiguous evidence is never resolved with `reference` "to be safe"; it is a question.

## 6. Attach or change — the operator's choice, per existing asset

For every existing asset the request would modify, the routing `[!question]` offers both options, each with a one-line consequence:

- `attach <folder-note-path> [drop=<file>[,...]]` — the asset's own documents are revised from the request: the documents `drop=` names are deleted, the start document re-enters review through a fresh writer round, and no gate is flipped.
- `spawn change <slug> targets=<asset>` — a separate change asset carries the request and cascades into the asset once the change's own design is approved; until then the asset's documents stay as they are.

What holds for the question:

- The router may say which option it recommends and why. It never removes either one and never chooses between them, whatever state the asset is in.
- Each option line carries its routing line in backticks, verbatim, then ` — ` and the consequence. The consequence is written in the request's language; `routing-fold` and apply read the backticked line.
- A recommended option may open with the mark `★ ` before its backticked line; the mark changes nothing about how the tick counts.
- The callout ends with `> — pilot.router` as its last quoted line. A question without that signature is no routing question: its tick is never folded.
- The question is written once per choice. A settled choice is never asked again.

## 7. The operator's answer

- **One tick per asset is one answer.** `routing-fold` moves each ticked line into the block, replaces any line the block held for that asset or that the question offered, retires the answered question and writes the whole section. Apply runs the same fold on a ticked question it still finds.
- **Contradicting ticks answer nothing.** Two ticks that settle the same asset exclude each other, so neither is applied. The question stays in place with every box cleared, and one line under its options says, in the request's language, that several options were ticked, none was applied, and one should be ticked.
- **An option whose line is no routing line** — an answer to a question of another shape — is recognised by its meaning, in any language. The router applies the branch it names, writes the resulting lines into the block and removes the answered question from the section.
- **After the answer** the router continues the decision the question belonged to: other open choices are asked, settled ones are written.

## 8. When to ask instead

- A decision that does not follow from this playbook and the rule layers is a `[!question]` with concrete `- [ ]` options, never a guess.
- The class came back `unknown`, or no candidate fits a class that cannot spawn (`task`, `feedback`): the router asks what the request is about or proposes to reject it.
- **The same routing again.** The router is about to repeat a decision an earlier attempt already failed with, and nothing has changed since: it does not repeat it, and asks with the repetition named.
