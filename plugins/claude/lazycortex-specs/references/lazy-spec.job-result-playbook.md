---
description: Opening review on a job's result — the landed document, the `submit` call on a job-done wake, the `code-report.md` implementer and a failed build. Slice of the coordination playbook chapter 6, attached to every `job-done` coordinator job.
---
# Opening review on a job's result — the `job-done` slice of the coordination playbook

Extracted from `lazy-spec.coordination-playbook.md` chapter 6; the coordinator dispatch attaches this file to every coordinator job whose trigger is `job-done`. Every "Chapter N" below names a chapter of that common playbook; every rule of it holds on this wake, and the clauses below add to it.

## The document is already landed

- A job never writes into the asset folder. It returns its result document as the first entry of its response's `result` array and every attachment after it.
- On the job's `DONE`, `lazy-spec.gate-tick` runs the `land-result` collector: the document goes to its target path, each attachment under its own basename into the document's own folder (`lazy-spec.file-roles-protocol.md` § Attachments), and exactly those paths are committed under the collector's bot identity. Only then is the `job-done` wake raised.
- A document that got its first attachment has moved into its folder, `<name>/<name>.md`, in a commit of its own right before the landing, its links with it. The path to submit is the first one in the collector's `landed` list, or the document's current place.
- The document you submit is therefore already tracked.
- A job whose `result/` delivered nothing landed nothing: mark it undelivered and open no review.

## Opening the review

- On the `DONE` of any job that WROTE a document, before evaluating any gate: call `Skill(lazycortex-review:lazy-review.submit, "<result doc>")` on that document. `submit`, because the writing round already happened and only the review round is missing (the verb-choice criterion is Chapter 6 of the common playbook).
- A release's `code-report.md`: submit it with `--expert <implementer>`, the release implementer of the owning product, so the build's own implementer discusses its report (`lazy-spec.release-type.md`, "The acceptance cycle").
- This call is the ONLY path a freshly written document — a report included — takes into review. No md-scan sieve discovers a new document; a skipped call strands the document at `spec_stage: draft` with no `review_active` and no forward path.

## Every task of the plan is answered for

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file, resolved and run as `lazy-spec.lifecycle-protocol.md` Part 2 describes.

On the `DONE` of a `Build` with `outcome: edited`, a continuation included, before its report is submitted: run `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> build-gaps <release-note>` and act on `action`.

- `review`: submit the report as above.
- `continue`: do not submit. Dispatch the continuation from `job-input <release-note> --label Build --continuation --gaps`, `mark-job` it, and write `spec_build_continued` with the answer's `build` through `note-set-key`, after the dispatch. The build number and the branch stay; nothing asks the operator.
- `unfinished`: run the same verb with `--record`. It writes the missing tasks into the build's entry as unfinished, each with its box, and gives a build the report never mentioned an entry of its own; commit the paths under `touched`, then submit the report.

## A DONE that opens no review

- `last_job` names a `Build` job with `outcome: error` (a failed release build): the collector has landed `code-report.md` with the failed run's entry, but do not open its review. `# Status brief` names the failure; the failed build is a `Rebuild` reason (`lazy-spec.release-type.md`, "The build").
- Only a build's first job closes its registry record `failed`. A failed continuation — a `Build` job reworking a report sent back — leaves the record `open`, because its branch holds the only copy of the reviewed code; the `Rebuild` that follows rejects the build instead (`lazy-spec.release-type.md`, "A report sent back").
