---
name: lazy-wiki.query
description: "Use when a question needs material the wiki curates — 'why is it built this way', 'where is X described', 'what relates to Y', or any request whose answer lives in files a wiki scope covers. Run it BEFORE grepping or opening files in a covered scope. A research skill: it hands back a bounded matched slice of the wiki graph, so the topic index never enters the calling context."
research: true
allowed-tools: Read, Grep, Agent, Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(ls *), Bash(date -u *), Bash(git rev-parse *), Bash(mkdir -p *), Write
---
# lazy-wiki.query

Answer a question by traversing the wiki graph — without loading the large `topics.md` or the traversed node bodies into a context worth protecting. This skill runs in one of two modes, chosen by the executing agent before Phase 1:

- **Dispatcher mode** — the executing agent has the `Agent` tool (the main session, or any subagent whose own tool list carries it). Asks a `lazy-wiki.seeker` subagent (one per scope) to pick entry points from each scope's `topics.md`, validates those paths, then hands them to a single `lazy-wiki.gatherer` subagent that walks See-also and synthesises the answer. Only the chosen entry points and the final answer enter this context.
- **Agentless mode** — the executing agent has no `Agent` tool: a one-shot context (an expert job, or a subagent dispatched without further fan-out capability) with no downstream context to protect. The executing agent reads the relevant scope's `topics.md` directly, picks entry points itself, and walks glossed See-also links itself — the same traversal the seeker/gatherer perform, done here because there is nowhere else to put it.

Invocation: `/lazy-wiki.query "<question>"`

Prerequisites: `/lazy-wiki.install` has run. Without a `wiki.scopes` entry the wiki is off and the skill says so.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps, run in either mode. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 1 — Load wiki config`
   - `Phase 2 — Resolve entry points`
   - `Phase 3 — Gather answer`
   - `Phase 4 — Present answer and seed`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means the step's logic ran AND an outcome word was produced. No-ops must emit an explicit outcome (`no-scopes`, `no-entry-points`, …).
3. **Do not reach the Log step until the ledger shows every prior task `completed`.**
4. **The Log step is a structural verifier.** Its output MUST contain one line per task above.

## Phase 1 — Load wiki config

Resolve `<settings-root>`, the directory whose settings declare the scopes, via `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/wiki_locator.py" settings-root)` — the nearest directory holding `.claude/lazy.settings.json` from the working directory upward within its checkout, the checkout's root when none is nearer.

Resolve `<core-cli>`, the core plugin's `bin/lazycortex-core` file, with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli --repo <settings-root>)` (exit 1 with an `error:` line means core is not installed — stop and say so), then run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --key scopes --cwd <settings-root>)`. It prints `wiki.scopes` — the map of scope-id → config (each carries `topics_index`).

If the file is absent or `wiki.scopes` is empty, the wiki is turned off in this project: answer *"The wiki is turned off in this project: no wiki scopes are configured."*, recommend nothing, mark Phases 2–4 `skipped-wiki-off`, and stop. Answer the question from the sources directly afterwards when the caller still needs it.

For each scope, the index's absolute path is `<settings-root>/<topics_index>`.

Resolve the answer's language once, here: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" resolve-language --repo <settings-root>)`. Carry the returned code into every seeker and gatherer dispatch prompt as `language=<code>` — a dispatched subagent cannot read the settings for itself — and write your own Phase 4 prose in it.

Outcome: `loaded` (or `no-scopes`).

## Phase 2 — Resolve entry points

### Dispatcher mode (Agent tool available)

For each scope whose `topics_index` exists on disk (`Bash(ls -d <abs-index-path>)` lists it; a failure with "No such file or directory" means it does not), dispatch a seeker — **in parallel** (issue the `Agent` calls in a single message):

```
Agent(subagent_type: "lazycortex-wiki:lazy-wiki.seeker",
      prompt: "question=<the question verbatim>, scope_id=<id>, topics_index_abs_path=<abs-index-path>, repo_root=<settings-root>. Read only that index; return the entry-points block per your contract.")
```

If no scope has a `topics_index` on disk, skip to Phase 4 with an empty entry-point set and note it.

Collect each seeker's `### selected` lines into one merged list, tagging each with its `scope_id`. **Validate every path on disk AND rebase it to repo-relative** before passing it on. The seeker returns each `<rel-link>` *verbatim from the index*, i.e. relative to the index file's directory — NOT relative to the repo root (the two differ whenever `topics_index` is not at the repo root). So: the index dir is `<settings-root>/<dirname(topics_index)>`; the node is at `<settings-root>/<dirname(topics_index)>/<rel-link>`. `Bash(ls -d <that absolute path>)` — the node is on disk when the command lists it, missing when it fails with "No such file or directory". The **repo-relative** path to carry forward is `<dirname(topics_index)>/<rel-link>` (drop a leading `./`). This is what the gatherer receives, so its `repo_root`-based resolution is correct.

Drop any path that fails the test and record it as `dropped: <path> (not on disk)`.

If the merged-and-validated set is empty, proceed to Phase 4 noting `no-entry-points`.

### Agentless mode (no Agent tool)

For each scope whose `topics_index` exists on disk (`Bash(ls -d <abs-index-path>)` lists it; a failure with "No such file or directory" means it does not), `Read` the index yourself — this is the one context in which reading `topics.md` directly is correct (per `lazy-wiki.navigation` § When to query). Pick the entry points a seeker would: the node paths whose gloss addresses the question, tagged with their `scope_id`. Paths come from the index verbatim, so they're already on disk; no separate validation pass is needed. An index entry may carry `[<key>: <value>]` badges between the link and the gloss, such as `[spec_stage: draft]`; keep them with the gloss of each entry point you pick, exactly as a seeker copies them.

If no scope has a `topics_index` on disk, proceed to Phase 4 with an empty entry-point set.

Outcome: `seeded (<n> entry points)` in dispatcher mode, `seeded` in agentless mode, or `no-entry-points`.

## Phase 3 — Gather answer

### Dispatcher mode (Agent tool available)

Dispatch exactly one gatherer with the question and the merged, validated entry points:

```
Agent(subagent_type: "lazycortex-wiki:lazy-wiki.gatherer",
      prompt: "question=<the question verbatim>. entry_points=<JSON array of {scope_id, path, gloss}>. repo_root=<settings-root>. Traverse from these entry points per your contract and return the answer block.")
```

If Phase 2 produced no entry points, skip the dispatch and carry an empty answer into Phase 4.

### Agentless mode (no Agent tool)

Do what the gatherer would, in this same context: `Read` each Phase-2 entry point's body, follow its `# See also` (`#protected/wiki/see-also`) glossed links that bear on the question, `Read` those in turn — bounded to what the question needs, not an exhaustive walk. Fall back to `Grep` for the node's repo-relative path across the scope only when the entry points and their forward links don't answer it (backlinks). Synthesise the same shape the gatherer returns: `## answer` plus `## sources` (the paths actually read). When an entry point's gloss carried badges, repeat them after the link in its `## sources` line, as `- <path-actually-read> [spec_stage: draft] — <one-line what it contributed>`, exactly as the gatherer does, so both modes return the same shape.

If Phase 2 produced no entry points, skip straight to Phase 4 with an empty answer.

Outcome: `gathered` | `skipped-no-entry-points`.

## Phase 4 — Present answer and seed

Present to the user:

1. The synthesised `## answer` and `## sources` verbatim — from the gatherer in dispatcher mode, from your own Phase 3 walk in agentless mode — or, when there were no entry points, the no-results message. Do not write that message yourself — ask for it. `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" text query-no-results --lang <code from Phase 1>)` prints it, and a language with no text of its own is answered in English.
2. A short **Entry points** list showing the seed the answer worked from (path + gloss per scope), plus any `dropped:` lines from Phase 2 — so the seed is visible and debuggable.

Dispatcher mode: do not re-read node bodies or the index into this context — relay the subagents' results. Agentless mode: no such caller to relay to — this context already holds what it read.

Outcome: `presented`.

