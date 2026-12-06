---
since: 14.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-core, markdown-style-split, --check]}
writes:
  - ".claude/lazy.settings.json"
  - ".claude/lazy.settings.local.json"
---
## Why

The core reference `lazy-core.markdown-style` is split into parts by reader and removed: `lazy-core.markdown-dispatcher-callouts` (the operator <-> dispatcher channel), `lazy-core.markdown-expert-signals` (the spec experts' signals), `lazy-core.markdown-prose` (document prose), `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry` (read by audits, attached to no job). A `protocols` list that still names `lazycortex-core:lazy-core.markdown-style` no longer resolves, and the job of that routine or review class fails when it is queued.

This step rewrites every `protocols` list of `.claude/lazy.settings.json` and of `.claude/lazy.settings.local.json`, each file on its own; a missing local overlay is not created. The old name is replaced in place, the order of the other entries and every other key stay as they were, and a name the list already holds is not added again:

- `review.protocols` gets `lazycortex-core:lazy-core.markdown-dispatcher-callouts` and `lazycortex-core:lazy-core.markdown-prose`.
- The routines `lazy-review.coordinator-watch`, `lazy-spec.coordinator-watch` and `lazy-spec.coordinator-deletes` lose the old name with no replacement: the dispatch code now puts `lazy-core.markdown-dispatcher-callouts` into every coordinator job, whichever routine queues it.
- The routines `lazy-wiki.scan`, `lazy-wiki.relink-weekly`, `lazy-wiki.domain-scan` and `lazy-wiki.domain-full` get `lazycortex-core:lazy-core.markdown-prose`.
- Any other list — an operator's own routine, a review class — gets the four parts `lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose` and `lazy-core.markdown-edit-markers`, so its job loses no rule.
- A list that names `lazycortex-specs:lazy-spec.expert-signals-protocol` also gets `lazycortex-core:lazy-core.markdown-expert-signals` right after it, when it lacks the part: the spec review classes' writers read the signal shapes from that part.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> markdown-style-split --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> markdown-style-split --check --cwd "<repo-root>"` exits 1: no `protocols` list names the old protocol, and every list naming `lazy-spec.expert-signals-protocol` carries `lazy-core.markdown-expert-signals`.
- Step 1 prints one JSON object mapping each settings file it rewrote to the lists it changed (`review.protocols`, `routines.<name>.protocols`, `review.classes[<class>].protocols`); `{}` means nothing needed a change.
- An exit 2 with one line on standard error means a settings file could not be read as one JSON object; nothing was written: repair the file the line names and run step 1 again.
