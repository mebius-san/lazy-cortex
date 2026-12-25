---
description: Dispatching the coherence check on an approval — the `doc-transition` trigger, `promote-approved` before `coherence-dispatch`, the verb's answers, the `over-budget` History line, the `coherence_jobs` sidecar, what is compared and who the neighbours are. Slice of the coordination playbook chapter 19, attached to every `doc-transition` coordinator job, asset and level note alike.
---
# Dispatching the coherence check — the `doc-transition` slice of the coordination playbook

Extracted from `lazy-spec.coordination-playbook.md` chapter 19 ("Who runs it", "What is compared", "Who the neighbours are"); the coordinator dispatch attaches this file to every coordinator job whose trigger is `doc-transition`, on an asset's status note and on a level note. Every "Chapter N" below names a chapter of that common playbook; every rule of it holds on this wake, Chapter 19's conflict callouts and their two boxes included, and the clauses below add to it.

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file, resolved and run as `lazy-spec.lifecycle-protocol.md` Part 2 describes. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`.

## Who runs it

- Runner: the coordinator of the note whose document just turned `approved` — `spec.asset-coordinator` for an asset's document, `spec.catalog-coordinator` for a system document of a level.
- Trigger: a `CoordinatorTrigger.DOC_TRANSITION` whose `review_result` turned approved — a first approval or a re-approval alike.
- A document still at `draft`: promote it to `approved` first (Chapter 4).
- A document already at `approved` (a re-approval): the same `promote-approved` call restamps it, its basename passed as `--transitioned`, so the approval moment the check compares is this one. No separate `set-stage` restamp follows.
- Then run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> coherence-dispatch <doc>` once. It collects the neighbours and dispatches one job to the `spec.coherence-checker` expert. The verb never writes the folder-note.

## What the verb answers

Each answer is an ordinary outcome, not a finding:

- `{"checked", "neighbours", "job_id"}`, with `"dropped": <n>` added when neighbours were left out over the size budget — the check is queued.
- `{"checked", "status": "skipped", "reason": "no-neighbours"}` — the document has none.
- `{"checked", "status": "skipped", "reason": "over-budget", "dropped": <n>}` — not even the first neighbour fits the budget.

## The `# History` lines

- `over-budget` skip: append the drop to `# History` yourself through `note-history`, as part of your wake commit. The line is a fixed text of the plugin, never composed or translated by hand: `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> lockit-text history.coherence-trimmed --note <note>` prints it in the note's language; put the document's name in place of `{doc}` and the dropped count in place of `{count}`.
- Queued check: the dropped count travels with its `coherence_jobs` entry, and the `# History` line written when the result lands names it: `coherence check of <doc> (job <job_id>): <c> conflict(s), <n> neighbour(s) dropped over the size budget`.

## The `coherence_jobs` sidecar

- The job is tracked in the note's own `coherence_jobs` runtime sidecar list — `{doc, expert, job_id}` per check, plus the optional `dropped` (the count of neighbours left out over the size budget) and the optional `history` (the `# History` line a check that already landed still waits to have recorded) — apart from the `active_job` marker. The wake carries on with its gates and rows at once.
- A second dispatch for a document already listed: it replaces that entry.
- A skip (`no-neighbours` or `over-budget`): it retires the entry already listed for that document, so a check of the replaced text never lands.
- An entry carrying `history`: neither replaced nor retired — its check has landed, and it stays until `lazy-spec.gate-tick` commits that line.
- On the job's `DONE`, `lazy-spec.gate-tick` runs `coherence-apply` on its own: it hangs the callouts, journals one `# History` line naming the document, the job and the number of conflicts, and commits both together under the `lazy-spec.coherence` bot identity. A result is applied at most once: a check whose line is already in `# History` is never applied again. It raises no wake; the coordinator has no part in the apply.
- A failed apply: logged in `# History`, nothing else changes; the next approval of the document runs the check again.

## What is compared

- Every authored document with a stage takes part: `vision.md`, `use-cases.md`, `design.md`, `ui-design.md`, `tech.md`, `architecture.md`, `test-plan.md`, a research design and its report.
- Not compared: the append-only journals (`code-report.md`, `test-report.md`) and a release's own `code-plan.md`.
- A neighbour counts only when it is `approved`: a draft's own approval runs the check against everything already approved.
- A released asset's documents take part like any other.

## Who the neighbours are

- `coherence-dispatch` collects them; never read links by hand.
- The set: the wiki engine's neighbours of the document — its See-also targets and the nodes whose See-also point at it — united with the product hierarchy — the system documents of the document's own product, its parent product and its nested products — filtered to the approved documents above.
- Budget: one check sends at most 150 KB of neighbour text. Neighbours are taken in priority order — the wiki's first, then the level documents of the document's own product, then those of its parent and nested products, each group in sorted order — until the next document would exceed the budget; that document and every one after it are dropped. A document is sent whole or not at all.
- The checker reports only the conflicts the checked document is a party to.
- No wiki scope over the catalog: only the hierarchy answers, so two neighbouring assets are never compared, and `lazy-spec.audit` reports that once as an INFO advising a wiki scope.
