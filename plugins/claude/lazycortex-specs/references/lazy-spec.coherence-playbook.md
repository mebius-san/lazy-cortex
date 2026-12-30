---
description: Dispatching the coherence check on an approval — the `doc-transition` trigger, `promote-approved` before `coherence-dispatch`, the verb's answers, the `coherence_jobs` sidecar, what is compared and who the neighbours are. Slice of the coordination playbook chapter 19, attached to every `doc-transition` coordinator job, asset and level note alike.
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

## Nothing in `# History`

- No answer of the verb and no result of a check lands a `# History` line: conflicts are callouts in `# Gates`, a failure goes to the error ledger, and the dropped count stays in the verb's answer.

## The `coherence_jobs` sidecar

- The job is tracked in the note's own `coherence_jobs` runtime sidecar list — `{doc, expert, job_id}` per check — apart from the `active_job` marker. The wake carries on with its gates and rows at once.
- A second dispatch for a document already listed: it replaces that entry.
- A skip (`no-neighbours` or `over-budget`): it retires the entry already listed for that document, so a check of the replaced text never lands.
- On the job's `DONE`, `lazy-spec.gate-tick` runs `coherence-apply` on its own: it hangs the callouts and commits them under the `lazy-spec.coherence` bot identity, with the job named in a trailer of the commit. A result is applied at most once: a check whose commit is already in the repository is never applied again. It raises no wake; the coordinator has no part in the apply.
- A failed check or a failed apply: reported to the error ledger, nothing else changes; the next approval of the document runs the check again, and a check that lands closes the report.

## What is compared

- Every authored document with a stage takes part: `vision.md`, `use-cases.md`, `design.md`, `ui-design.md`, `tech.md`, `architecture.md`, `test-plan.md`, a research design and its report.
- Not compared: the append-only journals (`code-report.md`, `test-report.md`) and a release's own `code-plan.md`.
- A neighbour counts only when it is `approved`: a draft's own approval runs the check against everything already approved.
- A released asset's documents take part like any other.

## Who the neighbours are

- `coherence-dispatch` collects them; never read links by hand.
- The set: the wiki engine's neighbours of the document — its See-also targets and the nodes whose See-also point at it — united with the product hierarchy — the system documents of the document's own product, its parent product and its nested products — filtered to the approved documents above.
- Budget: one check sends at most 150 KB of neighbour text. Neighbours are taken in priority order — the wiki's first, then the level documents of the document's own product, then those of its parent and nested products, each group in sorted order — until the next document would exceed the budget; that document and every one after it are dropped. A document is sent whole or not at all. A neighbour split into parts is sent as its note and those of its parts the wiki links with the checked document, and only these count.
- The checker reports only the conflicts the checked document is a party to.
- No wiki scope over the catalog: only the hierarchy answers, so two neighbouring assets are never compared, and `lazy-spec.audit` reports that once as an INFO advising a wiki scope.
