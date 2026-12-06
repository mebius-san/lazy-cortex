---
description: Edit-annotation marker shape of the `diff` style, read beside `lazy-core.markdown-edit-markers`.
routine_protocol_candidate: true
---
# Markdown: edit markers, `diff` style

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This file draws the one marker shape of the `diff` style; the rules common to every style are in `lazy-core.markdown-edit-markers`.

## Marker shape

- `diff` — every mutation MUST live inside a fenced block:

  ```diff
  - old line
  + new line
  ```

  Bare `-` or `+` lines at the start of a body line OUTSIDE a `` ```diff `` fence are INVALID — they render as list items in the rendered view and survive finalize unchanged.

## Revising or retiring a marker across rounds

- `diff` — overwrite the `+` line(s) with the desired final text, or delete the fence entirely (drops the proposed change). Re-emitting the fence in a later round MUST NOT regenerate a dropped proposal.

## Cross-fence `+` / `-` cancellation (`diff` style)

When a later round wants to **replace** prose a prior round introduced with a `+` line, it emits a NEW `diff` fence pairing `- <prior-content>` with `+ <revision>` rather than editing the prior fence in place. The `- <prior-content>` line MUST be byte-for-byte equal to the prior `+` content — no rewrap, no whitespace tidy — exact match is the only cancellation key a consumer's finalize-time resolution recognises. Matching is exact-content only: a writer revising prose whose wording is also slightly reflowed MUST copy the prior content verbatim into its `-` line, or accept that both versions ship as near-duplicates. Matching is also one-shot per `-` line — retracting two prior insertions of the same line takes two separate `-` entries, not one.
