---
name: lazy-pilot.create-request
description: "Use when the user has a raw idea, complaint, or ask they want written down as a request in `pilot/requests/` rather than acted on now — 'note this down', 'file a request for X', 'I want this somewhere so it does not get lost'. Runs a 3-5 question wizard first, then writes a body-only file and names the command that opens its review."
dirty-tree-waiver: "writes one new request file and leaves the commit to the operator — the report of Step 3 says that the request is committed before its review is opened"
---
# Create Request

Capture a raw user idea as a request. The output is a body-only markdown file `pilot/requests/<slug>.md` — no frontmatter. When the operator hands over files with the idea (pictures, PDFs, tables), the output is the folder `pilot/requests/<slug>/`: the same body-only file as `<slug>.md` inside it, the files beside it. The request then waits: nothing opens its review by itself. Once the file is committed, the `open-request` command, run by hand, adds the frontmatter and opens the review (`${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.request-protocol.md` § Lifecycle invariants).

The wizard asks 3–5 questions around the raw input so the saved body is clearer than the user's first phrasing. The review, the route and its application are not this skill's work.

`pilot/` lies at the root of the repository: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" toplevel)` prints it, as `<repo-root>`. Every `pilot/` path of this skill starts from `<repo-root>/`.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step.

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical list:
   - `Step 0 — Confirm intent + collect raw idea`
   - `Step 1 — Resolve slug`
   - `Step 2 — Wizard refinement (3-5 questions)`
   - `Step 3 — Write body-only file`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.**
3. **Do not finalise until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**

## Input

- **Raw idea text** — one or more sentences describing what the user wants. May be vague.
- **A title hint**, when given — the short label they want as the H1.
- **Files**, when given — paths of files the request comes with. Their presence picks the folder form; without them the request is a single file. Never ask for files that were not offered.

**Language first.** Before composing any prose, resolve the language of the request file and write the title, the body and every section heading you author in it; the operator's own text is kept verbatim in whatever language they typed it. The slug and canonical headings are never translated. The verb belongs to the specs plugin: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" root lazycortex-specs)` prints its root, `<specs-cli>` is the `bin/lazycortex-specs` file under it, and `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> resolve-language <repo-root>/pilot/requests/<slug>.md)` prints the language code.

## Step 0 — Confirm intent + collect raw idea

If the raw idea was not supplied with the invocation, ask via `AskUserQuestion`:

```
Context (print before asking):
- Where: /lazy-pilot.create-request · Step 0 — Confirm intent + collect raw idea; target pilot/requests/
- Found: the invocation carried no idea text <and no title hint>
- Why asking: a request is the operator's own words — nothing on disk supplies them
- Answers: free text via `Other` — becomes the verbatim first paragraph of the request body; no answer aborts (cannot create an empty request)
AskUserQuestion: header "Request", question "What is the request for pilot/requests/? Briefly state the idea in your own words.", one `Other` free-text input.
```

Accept whatever the user types as the seed input, vague text included. Refinement happens in Step 2.

Outcome: `collected` / `aborted`.

## Step 1 — Resolve slug

Generate a kebab-case slug from the raw idea (3–6 words, lowercase, hyphen-separated). Confirm it via `AskUserQuestion`:

```
Context (print before asking):
- Where: /lazy-pilot.create-request · Step 1 — Resolve slug; target pilot/requests/<slug>.md
- Found: raw idea "<first line>"; generated slug <slug>; <no request of that name yet | <slug>.md or <slug>/ exists, a numeric suffix will be appended>
- Why asking: the slug names the request until it is applied and the wording is the operator's
- Answers: `<slug>` — used as generated; `<shorter>` / `<longer>` — that variant becomes the filename; `let me type one` — free text via `Other`. Fixed at write, never re-asked
AskUserQuestion: header "Slug", question "Which filename should the request '<first line>' take under pilot/requests/?", options: the generated slug, a shorter variant, a longer variant, `let me type one` (Other), each with a description.
```

The name is taken when `pilot/requests/` holds the file `<slug>.md` or the folder `<slug>/`; `archive` and `requests` are reserved and always taken. When the confirmed slug is taken, append `-2`, `-3`, … until unique. The slug holds until the request is applied: the move to `pilot/requests/archive/` may rename it.

Outcome: `slug:<slug>`.

## Step 2 — Wizard refinement (3-5 questions)

Ask 3–5 targeted questions via `AskUserQuestion`, one call per question, never batched. Every question prints its context first: where (`/lazy-pilot.create-request · Step 2 — Wizard refinement`, target `pilot/requests/<slug>.md`), found (the raw idea and the answers collected so far, quoted), why asking (the body must be clearer than the first phrasing and this topic is still open), answers (each option's one-line reading — the answer becomes a short paragraph under `## Clarified`; never re-asked). `question` names the request and the topic, `header` is the topic. Pick by relevance to the raw idea, never all of them mechanically:

- **Scope**: which part of the system or product does this touch?
- **Outcome**: what will the user see or be able to do that they cannot today?
- **Trigger**: when does this matter — what user action or system event raises the need?
- **Known constraints**: any compatibility, data-migration, timing or dependency concerns?
- **Existing work**: is this related to an existing feature, change or bug? (free text; the router searches regardless)
- **Class hint**: is this a feature, a change, a bug, a task, a plan or a spec? Skip it when the raw idea makes the class obvious; the classifier decides either way.

Each answer becomes a short prose paragraph of the body. Keep it tight: this is intake, not design.

Outcome: `refined:<n>`.

## Step 3 — Write body-only file

- **With files**: `Bash(mkdir -p <repo-root>/pilot/requests/<slug>)`, then copy each file into it under its own name with one `Bash(cp <file> <repo-root>/pilot/requests/<slug>/)` per file, and write the request as `<repo-root>/pilot/requests/<slug>/<slug>.md`. Two files of one name, or a file named `<slug>.md`, get a `-2` suffix before the extension. The originals stay where they were.
- **Without files**: write `<repo-root>/pilot/requests/<slug>.md`.

Write the note last, so it never stands without its attachments. The body:

```markdown
# <title>

<original raw idea text, verbatim>

## Clarified

<one short paragraph per wizard answer, in narrative form>
```

If the user gave structured content (a complete design document, an implementation plan, a bug report with steps), keep its structure as is, sections like `## Plan`, `## Design`, `## Repro` included. Never flatten or paraphrase it: the classifier and the documents' writers read that structure.

Then tell the operator that the request is written but not committed, and that its review does not open by itself. After committing, they start it with the `open-request` command: print `"${LAZYCORTEX_PYTHON:-python3}" <pilot-cli> open-request <repo-root>/<path of the note>` with every placeholder filled in, where `<pilot-cli>` is the absolute path of `${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot`. The command commits the opened request; when the daemon works in a checkout of its own, that commit has to be pushed. List every path to commit, attachments included. Never commit it yourself.

Outcome: `written:<path>`.

## Failure modes

- **`pilot/requests/` does not exist** — the plugin was not installed in this project → create the folder and go on, and tell the operator to run `/lazy-pilot.install`, since a request is neither reviewed nor applied until the review class and the apply routine are registered.
- **No raw idea and no answer** — nothing to write → abort with a clear message; an empty request cannot be created.

## Key Rules

- **Body-only output.** The `open-request` and `apply-request` commands are the only writers of `spec_role`, `request_status`, `request_class` and the `request/<value>` tag, so this skill writes no frontmatter.
- **One folder for the whole project**, never one per product: a request may target several products.
- **One `AskUserQuestion` per decision.**
- **Never classify and never route.** Both are the router's, during the review.
- **Never start a review.** Name the `open-request` command and leave the choice of when to run it to the operator.
