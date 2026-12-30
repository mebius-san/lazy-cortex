---
chapter_type: walkthrough
summary: "Take one document through a full review cycle from opt-in to finalize."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the review loop flows"
  request: "Sequence diagram with operator, document in git, runtime daemon with review coordinator, and experts: operator runs /lazy-review.start, which commits review_active and the Waiting banner; the daemon wakes on the commit and dispatches main writers one at a time, each landing as a commit; the banner hands the document to the operator, who edits, answers questions or ticks an approve box in the top banner and commits; validators (if the class has them) run together after approve, and concerns send the document back to the main writers; then terminal writers (if any) run; the loop finalizes on its own, with /lazy-review.finalize only as the manual fallback; /lazy-review.status is a read-only check available at any time"
  kind_hint: sequence
source_skills:
  - lazy-review.start
  - lazy-review.status
  - lazy-review.finalize
source_sha: fc4ee0a2298f18bad99e847d478264e23ecfe0e0
surface_sha: f3eec4b92d6f7e8058d181eb6ef5513093b99a1f70679206884e55f807f0e261
code_sha: fc835fff23955598960ebcef69319ffd0909eecb1d77bb7b80fde3d82a09f2c8
---
# Run a document through the review loop

You have a markdown document, such as a spec, RFC, or design doc, that needs structured feedback from several expert lenses. This walkthrough takes you from opting that document in, through the review rounds, to a clean finalized commit. `/lazy-review.start` opens the loop, `/lazy-review.status` tells you where things stand at any point, and `/lazy-review.finalize` seals an approved document by hand when the loop has not done it itself.

## Outcome

Your document has been written or reworked by the writers of its review class, checked by its validators if it has any, and approved by you. It reads as an ordinary markdown file again, carries `review_result` in its frontmatter, and every step of the way is a commit in `git log`.

## What you need

- `lazycortex-review` installed in the repo. Run `/lazy-review.install` if you haven't yet.
- `lazycortex-core` installed and its runtime daemon running, because experts are dispatched through its queue. With the daemon off, the loop moves only when you run `/lazy-runtime.tick` yourself.
- A review class that matches your document's path. Run `/lazy-review.configure` to set one up for a new repo or a new file location.
- A git repository. If the daemon runs in another checkout, your commits have to reach it, and you have to pull its commits back.

## The journey

### Step 1 — Opt the document in

Run `/lazy-review.start <file>` with the path to your markdown document. It opens the review at the writing round, so the writers draft first. If the content is already written and only needs reviewing, use `/lazy-review.submit` instead. Pass `--expert <name>` to replace the class's main writers with one expert for this document.

The command does the following and records it in one commit under your git identity:

- Sets `review_active: true` in the frontmatter.
- Seeds `review_round: 1`, `review_approved: false`, `review_phase: main`, an empty `review_main_done`, and the `review_marker_style` pin, each only where it is missing.
- Clears what an earlier cycle left behind: `review_result`, the final status callout, and the `review_skip_validation` and autorun choices.
- Puts a Waiting banner above the first H1.
- Adds an empty `# Review log` section at the end of the body. A `# History` section from an earlier review stays above it.

The commit carries only your document, including any edits to it that you had not committed yet.

The `review_marker_style` pin fixes how writers' edits are marked for the whole cycle. It is read from your repo's `edit_marker_style` review setting, or `simple` when unset. Changing the setting later does not affect a review that is already open.

On a document that is already under review and has nothing left to seed or clear, no commit is made and the output ends with `(changed=False)`. On a document that `/lazy-review.stop` parked, the command resumes at the round and phase where you stopped.

If you see `split first: <file>`, no review was opened yet. The document belongs to a spec catalog and has outgrown its size limit. The catalog splits it into parts and then opens the review itself, so don't run the command again.

### Step 2 — Wait for the writers

The daemon sees the commit and dispatches the class's main writers one at a time, in the order the class lists them. You don't need to do anything. Each writer's result lands as its own commit, with its changes to your text shown as edit markers. The banner says the document is being worked on until the loop hands it back to you.

### Step 3 — Check the current state

Run `/lazy-review.status <file>` at any point. It only reads, and returns a JSON object with:

- `file` — the path of the document.
- `review_active` — whether the loop is running.
- `review_round` — the current round number. It goes up each time a main writer's result lands.
- `review_approved` — whether you have approved.
- `banner` — what the document is waiting for: `in-process` (agents are working), `action-needed` (answer a question), `ready` (your approval), `finalizing`, or `null` when there is no banner.
- `owners[]` — the H1 sections that belong to a particular expert, each with its owner.

### Step 4 — Take your turn

Open the document. The banner at the top tells you what is expected. Every move you make counts only once you commit it.

- **Change something** — edit the text and commit, or write an instruction in a `[!todo]` callout. Either way the writers get another round.
- **Answer a question** — when the banner reads "Action needed", tick one option under each `[!question]`, or accept or reject each decision candidate, then commit. Ticking several options applies none of them.
- **Approve** — when the banner reads "Ready to approve", tick the box in the banner and commit. You approve the whole document there; sections have no checkboxes of their own.

Before validators have run, the banner usually offers one box. After a validation round it can offer three, and you tick one:

- **approve this and previous rounds** — sends the document to the validators.
- **approve and run to the end without stops** — lets writer rounds and validator checks follow each other without you. The run hands the document back when the validators have no concerns after at least one automatic approval, when an expert asks a question, or when it reaches the class's cycle limit (7 unless the class sets another).
- **approve without further validation** — skips another validation round.

The banner's wording follows your vault's language. Your approval folds the edit markers into plain text.

### Step 5 — Let the checks run

What follows your approval depends on the class. Its validators run together. If any of them raises a concern, your approval is withdrawn and the document goes back to the main writers, so you return to Step 4 with the updated text. If a concern would change text you wrote yourself, you get a question first: keep your text, or withdraw it.

When the validators are clean, the class's terminal writers run, if it has any. A question from one of them is yours to answer before the loop can close. Every move of the loop is a commit with a `Doc-Review-Phase` trailer, so `git log` is a full audit trail.

### Step 6 — Finalize the document

Normally the loop finalizes the document on its own once it is approved and nothing is pending. If that never happened, or you want to close an approved document by hand, run `/lazy-review.finalize <file>`.

Check first with `/lazy-review.status` that `review_approved` is `true`. The command does not check this for you. On an unapproved document it still strips the review markup, unanswered questions included, and takes the document out of review without a verdict.

The command:

- Folds any remaining edit markers into the text, using the style pinned at Step 1.
- Removes the banner, the checkboxes, the review callouts, and expert-owned sections. Terminal writers' sections stay.
- Removes `# Review log`. Its records of what was turned down or taken out move to `# History`, or to `history.md` beside a document split into parts.
- Removes every `review_*` key from the frontmatter except `review_result`, so no `review_active` remains.
- Stamps `review_result` as `approved` and adds a matching status callout above the first H1. The verdict is `approved-with-concerns` when you skipped validation and a validator's concern is still open; that validator's section is then kept.
- Commits under the review bot's identity and reports `finalized: <file> (<short-sha>)`.

It refuses with `refused: unfolded operator callouts remain in <file>`, naming each line, and writes nothing when the body still holds:

- A `[!decision-candidate]`, ticked or not. An unticked one is waiting for your answer. A ticked one is waiting for a writer to work it into the text.
- A `[!todo]` callout with a non-empty body, which is an instruction still to be carried out.
- A ticked question in a terminal section, which its writer has not worked in yet.

Don't delete a callout to get past the refusal; your answer or instruction would be lost. Commit your answers and let the loop run the writer.

It also refuses when an older journal in the document has lines that the review has not sorted yet. The review sorts them on its next wake.

If it reports `already finalized: <file>`, there is nothing left to do.

## After you're done

The finalized document stays at the same path with no review scaffolding. A `# History` section, where there is one, records what was turned down or taken out and why. It is maintained automatically, so don't edit it by hand.

To review the document again, run `/lazy-review.start <file>`. A finalized document starts a new cycle at `review_round: 1`, keeps its `# History`, and takes the edit-marker style from your current setting. To pause a review before approval, use `/lazy-review.stop`, then `/lazy-review.start` to resume it.

Two kinds of document can close differently. A report ends with a choice between accepting it as it is and fixing it by your remarks. A document listing open problems as `#review/send-back` task lines can be returned to its producer by ticking them, which ends the review with `review_result: sent-back`.

## How the review loop flows

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as Operator
  participant document as Document in git
  participant daemon as Runtime daemon with review coordinator
  participant experts as Experts

  operator->>document: /lazy-review.start commits review_active and the Waiting banner
  document--)daemon: daemon wakes on the commit
  loop main writers, one at a time
    daemon->>experts: dispatch main writer
    experts-->>document: commit
  end
  document-->>operator: banner hands the document to the operator
  operator->>document: edit, answer questions or tick approve box, then commit
  document--)daemon: daemon wakes on the commit
  opt validators, if the class has them, after approve
    daemon->>experts: run validators together
    experts-->>document: validator results
    opt concerns
      daemon->>experts: send the document back to the main writers
    end
  end
  opt terminal writers, if any
    daemon->>experts: run terminal writers
    experts-->>document: commit
  end
  daemon->>document: loop finalizes on its own
  opt manual fallback only
    operator->>document: /lazy-review.finalize
  end
  Note over operator,document: /lazy-review.status is available at any time
  operator->>document: /lazy-review.status read-only check
```
