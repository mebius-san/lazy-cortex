---
description: Edit-annotation marker shape of the `html` style, read beside `lazy-core.markdown-edit-markers`.
routine_protocol_candidate: true
---
# Markdown: edit markers, `html` style

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This file draws the one marker shape of the `html` style; the rules common to every style are in `lazy-core.markdown-edit-markers`.

## Marker shape

- `html` — inline `<ins>`, `<del>`, `<mark>`, `<!-- note -->` only.

## Revising or retiring a marker across rounds

- `html` — modify the marker's payload (e.g. change `==add==` to `==revised==`) or delete the span outright. Re-emitting the marker in a later round MUST NOT regenerate a dropped proposal.
