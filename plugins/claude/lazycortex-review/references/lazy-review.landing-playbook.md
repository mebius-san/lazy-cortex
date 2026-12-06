---
description: The rare landings of the review coordinator — a `collect-job` call that left jobs unfinished or unconsumed, an attachment over a file git cannot give back, and a job the daemon's sandbox blocked. Slice of the coordination playbook Chapter 4, read on demand when `collect-job` or `job_markers` shows one of these cases.
---
# Rare landings — conditional slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md` Chapter 4. Read this file when `collect-job` exits non-zero or its summary carries `unfinished`, `unconsumed` or `failed`, or when `parse-note`'s `job_markers.active_job` names a job in a terminal state. Every "Chapter N" and "§ N" below names a chapter of that common playbook.

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed for this repository or the user, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## A job the verb could not undo

- The summary carries `unfinished`: each listed job (`<expert>/<job id>`) is a finished job the verb left unconsumed in this call, because one of its attachments could not be put back to its earlier state — after an attachment write that failed part-way, or after a refused consume. The verb exits 1 and names the attachment on stderr; the listed jobs are still finished.
- Action: commit nothing for this document and end the wake reporting the reason. An attachment left in the wrong state may carry a name a consumed job of the same call also landed, so `landed` no longer says what is safe to commit.
- What follows, with no move of yours: the uncommitted changes stop the daemon on its working-tree check, its discard puts the working tree back, and the jobs then land again.

## An attachment over a file git cannot give back

- Before writing anything, `collect-job` asks git about every file an attachment would replace; the file must be tracked and unmodified, so git can give its earlier version back.
- A job's attachment would replace an untracked, ignored, modified, staged or deleted file: nothing of that job is written, it is retired and named under `failed`, and its reason names each such path. The other finished jobs of the document still land.
- Such a `failed` job: decide its turn as for any `failed` job ("The stuck marker", Chapter 4) and journal the reason in `# History`. A file git ignores beside the document is the usual cause; it stays until the operator removes or tracks it.
- Git itself cannot be asked: the verb writes nothing, consumes nothing, exits 1 with `{"collected": 0}` and names the failure in one stderr line. Journal the reason and end the wake; the jobs stay finished.

## A landing the verb could not take back

- The summary carries `unconsumed`: the verb could not take the listed jobs' results back out — the document holds results of jobs that are not consumed, and their attachments are still beside it.
- Action: commit nothing for this document and end the wake reporting the reason. The uncommitted document then stops the daemon on its working-tree check, which is how the operator learns of it.
- Never revert the document: that also drops the results of the jobs that were consumed.

## A job the sandbox blocked is the operator's, never re-dispatched by you

- Before deciding a stuck job's turn ("The stuck marker", Chapter 4): read its `response.json`.
- `outcome: error` with `error.category: sandbox_denied`: the runtime closed the job as blocked — the daemon's sandbox refused a check of it, and `error.message` starts with `blocked:` and names the refused paths and the check. The same turn meets the same refusal until the operator grants the path, so of the three decisions only escalation is yours:
  - clear the marker with `mark-job <file> writer --clear`;
  - write a `[!question] #review/question` callout in the document's language that quotes the refused paths and the check from `error.message` and says where a project path is granted — `sandbox.filesystem.allowRead` for a path the job only reads, `allowWrite` for one it writes, in `.claude/lazy.settings.local.json` of the daemon's checkout; a tool cache is the plugin wrapper's to move, never a grant;
  - give it exactly two options, in the same language, meaning: the path is granted, run the turn again; drop the turn.
- What later wakes do with this question — re-dispatch only on the first option's tick, nothing while it stands unanswered — is in "The stuck marker", Chapter 4.
- A running autorun: it stops on this question as on any question (`review_autorun: question`).
- `# History` gets no line, because nothing landed; the wake's `commit-doc --subject` names the blocked job.
