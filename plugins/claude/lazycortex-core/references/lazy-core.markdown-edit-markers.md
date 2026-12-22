---
description: Edit-annotation markers for prose mutations, the part common to every style — when a change is marked, what is never marked, tagged callouts, finalize.
routine_protocol_candidate: true
---
# Markdown: edit markers

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This part owns the marker rules common to every style; the job also carries the one file of the style it writes in.

## Edit-annotation markers for prose mutations

When an expert revises existing body prose — typo fix, clause swap, paragraph rewrite — the change is rendered with edit-annotation markup so the operator sees what changed before finalize. The consumer chooses the style and passes its name to the expert via a configuration field (e.g. `edit_marker_style`). Four styles are recognised:

```
simple        ~~del~~        ==add==        %%note%%
diff          fenced ```diff``` blocks with line prefixes -  +  !  (two-space context)
criticmarkup  {++add++}      {--del--}      {~~old~>new~~}    {>>note<<}    {==hi==}
html          <ins>…</ins>   <del>…</del>   <mark>…</mark>    <!-- note -->
```

Markers apply to **mutations of existing body prose** only. Plain unmarked replacement of body prose is a protocol violation regardless of size.

**Per-style hard contract.** Each style has exactly one accepted marker shape, drawn in its own file: `lazy-core.markdown-edit-markers-simple`, `lazy-core.markdown-edit-markers-diff`, `lazy-core.markdown-edit-markers-criticmarkup`, `lazy-core.markdown-edit-markers-html`. Bare changes outside that shape are INVALID — the consumer's finalize-time strip targets the shape verbatim and any drift leaves the markers in the final document.

When a consumer dispatches an expert under one of these styles, the expert reads its `edit_marker_style` from `request.json` and reads the file of that style (`lazy-core.markdown-edit-markers-<style>`), attached to the job beside this one. These files are the single source of truth for marker shape — no per-request template duplicates it. The expert MUST follow the rules of the named block verbatim.

**No reflow-only markers.** Whitespace-only changes (unwrapping a hard-wrapped paragraph, collapsing blank lines, fixing trailing space) do not earn a marker — they are not a content mutation. Emit the paragraph in its target form raw, without a `` ```diff `` fence or any inline marker. Consumers also defensively strip whitespace-only diff fences before reassembly, so a stray fence is dropped silently — but the rule is "do not emit it in the first place". Touching only the prose you actually mean to change is the discipline; if a paragraph reads correctly as-is, leave its line wrapping alone.

**No link-only markers.** A change that only turns an existing word into its term link (`lazy-core.markdown-prose` § Terms), or only changes the target of a term link, while the visible text of the line is identical before and after, is a markup change, not a content mutation, and earns no marker. Emit the line in its new form raw. A change that also alters any visible word of the line is a body-prose mutation and is marked as usual.

**Tagged callouts are never wrapped in markers.** A callout carrying a tag in any `#<namespace>/<x>` form (`#review/<x>`, `#spec/<x>`, any future consumer's namespace) is consumer-owned scaffolding — the tag itself is the signal "this block is not yours to mark up". Regardless of what edit happens to it (insertion, retention, retirement) and regardless of the configured `edit_marker_style`, a tagged callout is never wrapped in a `` ```diff `` fence, never carries inline `~~del~~` / `{--del--}` / `<del>` markup, never gets any other edit-annotation applied to its block.

Concretely:

- **Inserting a new tagged callout** (e.g. a fresh `[!question] … #review/question` the expert is authoring this round, signed per `lazy-core.markdown-dispatcher-callouts` § Agent callout signatures) — written bare. The checkboxes render live, the tag is visible to the consumer's gating predicates, the operator can tick options inside.
- **Keeping an existing tagged callout** — the block stays byte-for-byte where it was. Don't touch.
- **Retiring a tagged callout** (e.g. a resolved `[!question]` whose answer was folded into prose) — the whole block is plain-deleted. No marker, no fence. The accompanying prose change that captured the answer goes through `edit_marker_style` markers as a normal body-prose mutation.

**A marker annotates a change to existing text; where there is no existing text, none is emitted.** Two cases fall under this and are written bare, so live content downstream parses:

- **A wholly new section** — an H1 or H2 heading added where nothing existed before, together with its body.
- **The first content of an empty section** — a section whose body holds only its template comment (or nothing at all) is empty; the writer fills it with plain prose. A later round mutating that prose marks its mutation as usual.

At finalize time the consumer strips all markers from the chosen style and the prose lands as final text.

### Revising or retiring a marker across rounds

A marker a prior round emitted persists until the operator, or a later round replacing it (cross-fence cancellation, `lazy-core.markdown-edit-markers-diff`), changes it — silently collapsing an old marker into clean prose is a violation regardless of how the result reads. The shape of a rejection or revision is in each style's file.
