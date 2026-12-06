---
description: Opening review on a job's result — the landed document, the `submit` call on a job-done wake, the `code-report.md` implementer, a `blocked` DONE and a failed build. Slice of the coordination playbook chapter 6, attached to every `job-done` coordinator job.
---
# Opening review on a job's result — the `job-done` slice of the coordination playbook

Extracted from `lazy-spec.coordination-playbook.md` chapter 6; the coordinator dispatch attaches this file to every coordinator job whose trigger is `job-done`. Every "Chapter N" below names a chapter of that common playbook; every rule of it holds on this wake, and the clauses below add to it.

## The document is already landed

- A job never writes into the asset folder. It returns its result document as the first entry of its response's `result` array and every attachment after it.
- On the job's `DONE`, `lazy-spec.gate-tick` runs the `land-result` collector: the document goes to its target path, each attachment beside it under its own basename, and exactly those paths are committed under the collector's bot identity. Only then is the `job-done` wake raised.
- The document you submit is therefore already tracked.
- A job whose `result/` delivered nothing landed nothing: mark it undelivered and open no review.

## Opening the review

- On the `DONE` of any job that WROTE a document, before evaluating any gate: call `Skill(lazycortex-review:lazy-review.submit, "<result doc>")` on that document. `submit`, because the writing round already happened and only the review round is missing (the verb-choice criterion is Chapter 6 of the common playbook).
- A release's `code-report.md`: submit it with `--expert <implementer>`, the release implementer of the owning product, so the build's own implementer discusses its report (`lazy-spec.release-type.md`, "The acceptance cycle").
- This call is the ONLY path a freshly written document — a report included — takes into review. No md-scan sieve discovers a new document; a skipped call strands the document at `spec_stage: draft` with no `review_active` and no forward path.

## A DONE that opens no review

- `response.json` carries a `blocked` field: the job wrote no document; submit nothing; Chapter 14's ladders apply.
- `last_job` names a `Build` job with `outcome: error` (a failed release build): the collector has landed `code-report.md` with the failed run's entry, but do not open its review. `# Status brief` names the failure; the failed build is a `Rebuild` reason (`lazy-spec.release-type.md`, "The build").
- Only a build's first job closes its registry record `failed`. A failed continuation — a `Build` job reworking a report sent back — leaves the record `open`, because its branch holds the only copy of the reviewed code; the `Rebuild` that follows rejects the build instead (`lazy-spec.release-type.md`, "A report sent back").
