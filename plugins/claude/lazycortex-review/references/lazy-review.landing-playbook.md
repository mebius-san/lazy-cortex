---
description: The rare landings of the review coordinator — a `collect-job` call that left jobs unfinished or unconsumed, an attachment over a file git cannot give back, a job the daemon's sandbox blocked, and a landing the postman made before the wake. Slice of the coordination playbook Chapter 4, read on demand when `collect-job` or `job_markers` shows one of these cases, and attached to a job whose request carries `landing`.
---
# Rare landings — conditional slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md` Chapter 4. Read this file when `collect-job` exits non-zero or its summary carries `unfinished`, `unconsumed`, `oversize` or `failed`, when `parse-note`'s `job_markers.active_job` names a job in a terminal state, or when the wake's request carries `landing`. Every "Chapter N" and "§ N" below names a chapter of that common playbook.

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed for this repository or the user, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## A landing the postman made

- The finished job's next move follows from the class and the frontmatter alone — the next main writer, the operator's turn after the last one, the automatic approve, a clean validator barrier — and nobody but the review wrote to the document since its last commit: the postman lands it, makes the move and commits it itself, and wakes no coordinator.
- The summary carries `oversize`: a file the writer returned is above its size limit, and that writer was not told so yet. The landing is complete. Dispatch the same main writer once more, keep `review_round` and `review_main_done` as they are, and offer no approval before it lands; the next request names the file by itself.
- The wake's request carries `landing`: the postman has already landed and committed the finished jobs. `landing` is that landing's summary and names the jobs under `jobs`, `collect-job` finds nothing, and the move is decided from it by the ladder (Chapter 3).
- `landing` carries `failed`: decide each such job's turn as "A landing that could not finish" and "A stale main answer" below say.
- `landing` carries `dispatched`: each listed job (`<expert>/<job id>`) is a writer the postman queued before it handed the turn over, and the frontmatter already counts the landing that led to it; its turn is in flight ("Waiting", Chapter 4).
- A clean barrier the postman finalizes itself writes no line: it does so only when `# Review log` already holds one.

## A landing that could not finish

- `collect-job` consumes only through the core queue, which can refuse. For a job whose result can be applied, its result is in the document if and only if the job is consumed; a job whose result cannot be applied is consumed and named under `failed`, nothing of it in the document.
- A refused consume: the verb takes the unconsumed jobs' results back out, exits 1, prints the reason on stderr and on stdout the summary of what did land.
- A non-zero exit: never commit the landing as complete. Read the stderr line and the summary, report the reason in the decision trace (never in `# Review log`), commit only what the summary says landed — the document and each `landed` path — and leave the rest to the next wake, which the still-finished jobs raise.
- A finished job whose result cannot be applied (a payload with broken frontmatter, a response of the wrong shape): `collect-job` retires it under `failed` with the reason. Decide its turn the three ways of a stuck job ("The stuck marker", Chapter 4) — re-dispatch the same turn, escalate to the operator, or drop the turn — and report the reason in the decision trace, never in `# Review log`.
- A document that is not UTF-8 text raises no wake: the sweep reports its jobs as a routine error on every sweep until the document is fixed.

## A part the operator edited during the job

- The summary of `collect-job` carries `stale_parts`, a list of repo-relative paths: the files of the document the operator changed or deleted after the main writer was asked, the note among them when the operator changed it. A file is listed whether or not the answer brought it.
- The answer landed everywhere else. In the listed files the operator's text stands, and a deleted part stays deleted even when the answer returned it.
- Action: dispatch the main writer again in the same wake, before any approval is offered: the answer was written without the operator's text.

## A stale main answer

- A main writer's dispatch records the document's newest commit. `collect-job` compares the document's history with it before landing that writer's answer.
- The operator committed to the document after the dispatch: nothing of the answer is written, the job is consumed, and its `failed` entry carries `stale: true`. The operator's text is untouched.
- The answer returned parts of a split document: its parts land, the text of the document itself is left out, and `stale_parts` names the document. A part that only this left-out text lists is not made.
- Action: open the round again and dispatch the main writer on the document as it now stands, in the same wake. Never escalate and never drop the turn for a `stale` entry: the answer was discarded, not broken. Report it in the decision trace, never in `# Review log`.
- Only the review system's own commits, or commits marked `Lazy-Watch: skip` (the document's move into its own folder), after the dispatch: the answer lands as any other.
- A section writer's answer is not judged this way; "The operator wins over an in-flight pass" (Chapter 4) stays yours to apply to it.

## The first attachments of a spec document

- A spec document with no other file is one file. Its main writer's answer brings the first attachments: before your wake the postman turns the document into the note of its own folder, `<name>/<name>.md`, and the wake names it by that path. The attachments land in that folder; the round, the stage and the approval state do not change.
- `collect-job` meets such an answer on a document that is still a lone file: the answer is held back, with one stderr line saying so. It stays finished and unconsumed, and it is named under neither `failed` nor `unfinished`.
- Action: end the wake. Never move the document yourself, never dispatch the writer again and never treat the answer as lost: the next sweep moves the document and wakes you with the answer on its new path.

## A job the verb could not undo

- The summary carries `unfinished`: each listed job (`<expert>/<job id>`) is a finished job the verb left unconsumed in this call, because one of its attachments could not be put back to its earlier state — after an attachment write that failed part-way, or after a refused consume. The verb exits 1 and names the attachment on stderr; the listed jobs are still finished.
- Action: commit nothing for this document and end the wake reporting the reason. An attachment left in the wrong state may carry a name a consumed job of the same call also landed, so `landed` no longer says what is safe to commit.
- What follows, with no move of yours: the uncommitted changes stop the daemon on its working-tree check, its discard puts the working tree back, and the jobs then land again.

## An attachment over a file git cannot give back

- Before writing anything, `collect-job` asks git about every file an attachment would replace; the file must be tracked and unmodified, so git can give its earlier version back.
- A job's attachment would replace an untracked, ignored, modified, staged or deleted file: nothing of that job is written, it is retired and named under `failed`, and its reason names each such path. The other finished jobs of the document still land.
- Such a `failed` job: decide its turn as for any `failed` job ("A landing that could not finish", above) and report the reason in the decision trace, never in `# Review log`. A file git ignores beside the document is the usual cause; it stays until the operator removes or tracks it.
- Git itself cannot be asked: the verb writes nothing, consumes nothing, exits 1 with `{"collected": 0}` and names the failure in one stderr line. Journal the reason and end the wake; the jobs stay finished.

## A landing the verb could not take back

- The summary carries `unconsumed`: the verb could not take the listed jobs' results back out — the document holds results of jobs that are not consumed, and their attachments are still beside it.
- Action: commit nothing for this document and end the wake reporting the reason. The uncommitted document then stops the daemon on its working-tree check, which is how the operator learns of it.
- Never revert the document: that also drops the results of the jobs that were consumed.

## A job the sandbox blocked is the operator's, never re-dispatched by you

- Before deciding the turn of a failed or stuck job ("The stuck marker", Chapter 4): read its reason under `failed` in the `collect-job` summary, or its `response.json`.
- `outcome: error` with `error.category: sandbox_denied`: the runtime closed the job as blocked — the daemon's sandbox refused a check of it, and `error.message` starts with `blocked:` and names the refused paths and the check. The same turn meets the same refusal until the operator grants the path, so of the three decisions only escalation is yours:
  - clear the marker with `mark-job <file> writer --clear`;
  - write a `[!question] #review/question` callout in the document's language that quotes the refused paths and the check from `error.message` and says that the operator grants a project path by adding it to `.claude/lazy.settings.local.json` of the daemon's checkout — to `sandbox.filesystem.allowRead` for a path the job only reads, to `allowWrite` for one it writes; a tool cache is the plugin wrapper's to move, never a grant;
  - give it exactly two options, in the same language, meaning: the path is granted, run the turn again; drop the turn;
  - sign it as every callout of yours: a blank quoted line `>`, then `> — review.coordinator` (Chapter 1, "What the coordinator's own pen writes").
- What later wakes do with this question — re-dispatch only on the first option's tick, nothing while it stands unanswered — is in "The stuck marker", Chapter 4.
- A running autorun: it stops on this question as on any question (`review_autorun: question`).
- `# Review log` gets no line, because nothing landed; the wake's `commit-doc --subject` names the blocked job.
