# lazycortex-review

Coordinator-driven markdown document review loop: a closed set of Python primitive verbs (parse-note / set-key / paint-banner / collect-job), an LLM coordinator that owns every decision from a prose playbook, and a git-watch wake plus an interval postman that carry commits and finished expert jobs back into the loop.

## Why this plugin

Reviewing a long markdown document with several expert lenses gets messy fast: whose turn it is, which sections are still pending, what an approve should do to the body, what to do when the file comes back half-broken. Doing it by hand in Claude Code means re-pasting the doc, re-running each expert, and re-tracking approval state in your head.

`lazycortex-review` puts one markdown file into an unattended review loop. You opt the doc in, define a class (paths + expert chain + section assignments), and from then on every decision that is not mechanical belongs to `review.coordinator` — an LLM persona that wakes on a commit, reads the document and its own prose playbook, and makes the single move that wake calls for. It acts only through a closed set of Python verbs: `parse-note` reads the structure, `set-key` is its one door for writing a frontmatter key, `paint-banner` repaints the gesture banner, `collect-job` lands a finished expert payload. Past the mechanical moves there is no state machine — a new edge case is a new paragraph in the playbook, not a code change.

The split is deliberate: judgement in prose, mechanics in Python. Python decides only the mechanical moves, and the coordinator never hand-edits the markup a verb owns.

## Who it's for

- **Spec / RFC authors** who want a multi-pass review (a designer reads structure, a developer reads implementability, a security lens reads threats) without copy-pasting each pass.
- **Engineering managers** running async doc-review loops — every transition is one commit, and the document carries its own state in frontmatter.
- **Plugin authors** who need a document to travel a review loop and come out with a machine-readable verdict a downstream routine can act on.

## How the loop turns

Nothing polls the document. The loop turns on exactly four triggers: a commit turning `review_active` true (review entry, from any author — another plugin's bot opening a doc counts), an expert job finishing, a `> [!todo]` callout with a non-empty body, and a commit by an identity outside the review system's own (an operator edit — a ticked option under a `[!question] #review/question` callout arrives exactly this way, and is not a trigger of its own). Three of the four are resolved by the `lazy-review.coordinator-watch` git-watch routine from the commit that just landed; the job-done wake is raised in the runtime marker sidecar and queues the coordinator directly.

The second routine, `lazy-review.collect`, is the postman: on its own interval it sweeps finished expert jobs, and it lands nothing and commits nothing unless the next move is mechanical and it makes that move itself. Otherwise, for a job whose outcome `collect-job` consumes it clears the runtime `active_job` marker, raises the job-done wake in its place, and dispatches the coordinator — the payload is still sitting in the job queue when the wake arrives, so the coordinator's own first move is `collect-job`, and one commit carries the landed payload together with everything else the wake wrote. The postman carries no scheduling judgement of its own — a dead job is left exactly as found, and a writer's job that ended in an error is handed to the coordinator to decide about, unless a later job already replaced it. On the same pass it wakes the coordinator once for a document the loop's own last commit left with nothing in flight and no operator turn on the banner; it wakes that document again only after the operator has touched it. The third, `lazy-review.sanitize`, is a daily deterministic sweep that repairs the loop's stuck-state cases: a lost writer wake, an orphaned review, markers left behind on a document that no longer exists.

## Scenarios

- *"This RFC needs three pairs of eyes — designer, developer, security."* — `/lazy-review.configure` defines a class for `docs/specs/*.md` with three writers, then `/lazy-review.start <file>` opts the file in; the watch worker reads the entry commit and dispatches the first writer round.
- *"What state is this document in?"* — `/lazy-review.status <file>` prints JSON with the round, the approval flags, the per-section owners, and the current banner state.
- *"The reviewer left a broken markdown block."* — the coordinator runs `repair-structure` on mechanical damage and dispatches the `lazy-review.doc_doctor` agent for what that leaves unrepaired; for anything it cannot repair with confidence it writes a `[!question]` with concrete options instead of guessing.
- *"Redo the last round against my rewrite."* — drop the instruction into a `> [!todo]` callout. The coordinator unfolds it into a numbered mini-plan in the same callout, works through it, and removes the finished block, leaving one line in `# Review log`.
- *"Round four was final — close it out."* — `/lazy-review.finalize` folds every edit-annotation marker into the final text, strips the banner, gesture checkboxes, and system callouts, and stamps `review_result` so a downstream apply gate can read the verdict.

## Blocks

- **review-cycle** — Run a multi-expert document review from opt-in to close-out: start a file, submit pre-authored content, check state, stop a cycle, and finalize the approved document. Members: lazy-review.start, lazy-review.submit, lazy-review.status, lazy-review.stop, lazy-review.finalize.
- **install-and-audit** — Bootstrap the plugin in a repo, define review classes and their expert chains, and audit the review config. Members: lazy-review.install, lazy-review.configure, lazy-review.audit.

## Walkthroughs

- **run-a-document-review** — Take one document through a full review cycle from opt-in to finalize. Path: lazy-review.start → lazy-review.status → lazy-review.finalize.

## Requirements

- **Claude Code** with plugin support.
- **`lazycortex-core`** installed and configured — the expert runtime, the job queue, the routine daemon, and the `lazy.settings.json` schema all live there. Hard dependency, declared in `plugin.json`.
- **A running core daemon** — all three routines are daemon-driven; with the daemon off the loop wakes only when you run `/lazy-runtime.tick` by hand.
- **git** — every transition is one commit, and a commit is how each operator move reaches the loop.
- **Python 3.12+** — the verbs are pure Python and follow the marketplace's tech-stack floor.

## Quick start

1. Install and configure `lazycortex-core` first (`/lazy-core.install`), and make sure its runtime daemon is running.
2. Run `/lazy-review.install` inside the repo. Seeds the `review` settings block, the coordinator's own expert identity, and the `lazy-review.collect` + `lazy-review.coordinator-watch` + `lazy-review.sanitize` routine trio; creates `.experts/.jobs/` and the log tree; installs the review callout styling into the vault when there is one.
3. Run `/lazy-review.configure` to define your first review class — the paths glob, the main-writer chain, any validation or terminal section owners, and the edit-marker style.
4. Run `/lazy-review.start <file>` to opt one doc in. On the next watch tick the entry commit gets the first writer dispatched.
5. Read what the writers propose, answer questions by ticking an option, tick approve when the document is right. When the post-approve barriers have run, `/lazy-review.finalize` seals it.

Day-to-day commands once configured:

```
/lazy-review.start    # opt a doc in (opens at the writing round)
/lazy-review.submit   # opt a doc in whose content is already written
/lazy-review.status   # current state as JSON
/lazy-review.stop     # opt a doc out (preserves round + history)
/lazy-review.audit    # validate the review block in lazy.settings.json
/lazy-review.finalize # strip the review markup, stamp the verdict, commit
```

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

## Skills

| Skill | Description |
|---|---|
| `lazy-review.audit` | Run when the operator asks whether the review setup is sane, or when review misbehaves in a way that smells like config — a document never enters the loop, a class points at an expert that was never registered, commits land under the wrong identity. Read-only; fixes come from `/lazy-review.configure` or `/lazy-review.install`. |
| `lazy-review.configure` | Run when the operator wants a new kind of document to go through review, wants to change which paths a review class matches, or wants to reassign who writes / validates / closes out / narrates it. Requires `/lazy-review.install` to have run first. |
| `lazy-review.finalize` | Use when a document is already approved but still looks like a review artefact — banner, approve checkbox, edit markers, system callouts — and the operator wants it closed out by hand: 'finalize this', 'clean up the review markup', or the automatic finalize never fired. Not for an unapproved doc — that is `/lazy-review.stop`. |
| `lazy-review.install` | Run when the operator asks to set up document review in this repo, after a lazycortex-review update, or when review skills fail because `lazy.settings.json` has no `review` section, the `.experts/.jobs/` queue is missing, or the coordinator routines were never registered. Per-repo bootstrap only — wiring the first document class is `/lazy-review.configure`. Idempotent and quiet on re-run. |
| `lazy-review.start` | Use when a markdown document is NOT yet in the review loop and the operator wants it to be — 'put this under review', 'start the review on X', or resuming a document `/lazy-review.stop` parked. A fresh review opens at the writing round; use `/lazy-review.submit` instead when the content is already written and only needs reviewing. |
| `lazy-review.status` | Use when the operator asks where a document stands in the review — is it still active, which round it is on, whether it is approved, what the banner is currently waiting for, which expert owns which section. Also the cheap way to check state before deciding between `/lazy-review.start`, `/lazy-review.stop`, and `/lazy-review.finalize`. Read-only; emits one line of JSON. |
| `lazy-review.stop` | Use when a document is currently in the review loop and the operator wants the experts to stop touching it before it is approved — 'pause the review', 'take this out of review for now', or a churning doc that needs parking. `/lazy-review.start` resumes it; for a document that IS approved and just needs closing out, use `/lazy-review.finalize`. |
| `lazy-review.submit` | Use when a document is NOT yet in the review loop, its content is already written, and the operator wants it reviewed rather than drafted — 'submit this for review', 'I've made the edits, get it reviewed'. Use `/lazy-review.start` instead when the experts should write the document first. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [run-a-document-review](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-review/help/walkthroughs/run-a-document-review.md) — Take one document through a full review cycle from opt-in to finalize.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-review/help/troubleshooting.md) — Common failure modes across lazycortex-review skills — symptoms, likely causes, and fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-review/help/faq.md) — Answers to common questions about installing, configuring, and running the lazycortex-review document-review loop.

## Agents

| Agent | Description |
|---|---|
| `lazy-review.coordinator` | Dispatched by the review runtime on each wake of a document under review; not for direct use. |
| `lazy-review.doc_doctor` | Dispatched by lazy-review.coordinator when a document under review still does not parse after `repair-structure`; not for direct use. |

## Commands

| Command | Description |
|---|---|
| `lazy-review.help` | Run when the operator asks what lazycortex-review does, how a document gets into or out of the unattended review loop, or where its state and logs land — lists the review loop's surface: the start / submit / stop / status / finalize verbs, the install → configure → audit setup order, the two routines that wake the coordinator, and the job-queue and log paths. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-review@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-review:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-review.audit
/lazy-review.configure
/lazy-review.finalize
/lazy-review.install
/lazy-review.start
/lazy-review.status
/lazy-review.stop
/lazy-review.submit
```
