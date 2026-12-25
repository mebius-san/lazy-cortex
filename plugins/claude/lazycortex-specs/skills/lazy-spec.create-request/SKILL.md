---
name: lazy-spec.create-request
description: "Use when the user has a raw idea, complaint, or ask they want written down into the vault's `requests/` inbox rather than acted on now — 'note this down', 'file a request for X', 'I want this somewhere so it does not get lost'. Runs a 3-5 question wizard first, then writes a body-only file; the request-handling routines add frontmatter and route it from there."
---
# Create Request

Capture a raw user idea into the vault-wide `requests/` inbox. The output is a body-only markdown file at `<vault-root>/requests/<slug>.md` — no frontmatter. When the operator hands over files with the idea (pictures, PDFs, tables), the output is the folder `<vault-root>/requests/<slug>/`: the same body-only file as `<slug>.md` inside it, the files beside it. The `lazy-spec.request-open` routine adds frontmatter on the next md-scan tick (per the new contract in `${CLAUDE_PLUGIN_ROOT}/references/lazy-spec.request-protocol.md` → "Lifecycle invariants" — the request-handling subsystem is the sole writer of frontmatter).

This skill is the human-facing intake helper. It wraps a 3–5 question wizard around the raw input so the saved body is clearer than the user's first phrasing. The agent then takes over (classify, find candidates, route via either clear-path action or ambiguous-path review cycle).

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

The user provides:

- **Raw idea text** — one or more sentences describing what they want. May be vague.
- **Optional title hint** — short label they want as the H1.
- **Optional files** — paths of files the request comes with. Their presence picks the folder form; without them the request is a single file. Never ask for files that were not offered.

## Process

**Language first.** Before composing any prose into the request file, run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-specs" resolve-language <request relpath>)` and write the title, the body, and every section heading you author in the code it returns — the operator's own seed text is kept verbatim in whatever language they typed it. Frontmatter keys and values, the slug, and canonical headings are never translated.

### 0. Confirm intent + collect raw idea

If the raw idea was not supplied with the invocation, ask via `AskUserQuestion`:

```
Context (print before asking):
- Where: /lazy-spec.create-request · Step 0 — Confirm intent + collect raw idea; target <vault-root>/requests/
- Found: the invocation carried no idea text <and no title hint>
- Why asking: a request is the operator's own words — nothing on disk supplies them
- Answers: free text via `Other` — becomes the verbatim first paragraph of the request body; no answer aborts (cannot create an empty request)
AskUserQuestion: header "Request", question "What is the request for the <vault-root>/requests/ inbox? Briefly state the idea in your own words.", one `Other` free-text input.
```

Accept whatever the user types as the seed input — including vague text. Refinement happens in Step 2.

### 1. Resolve slug

Generate a kebab-case slug from the raw idea (3–6 words, lowercase, hyphen-separated). Confirm with the user via `AskUserQuestion`:

```
Context (print before asking):
- Where: /lazy-spec.create-request · Step 1 — Resolve slug; target <vault-root>/requests/<slug>.md
- Found: raw idea "<first line>"; generated slug <slug>; <no request of that name yet | <slug>.md or <slug>/ exists, a numeric suffix will be appended>
- Why asking: the slug is the file's permanent identity and the wording is the operator's
- Answers: `<slug>` — used as generated; `<shorter>` / `<longer>` — that variant becomes the filename; `let me type one` — free text via `Other`. Fixed at write, never re-asked
AskUserQuestion: header "Slug", question "Which filename should the request '<first line>' take under requests/?", options: the generated slug, a shorter variant, a longer variant, `let me type one` (Other), each with a description.
```

The name is taken when `<vault-root>/requests/` holds the file `<slug>.md` or the folder `<slug>/`; `archive` and `requests` are reserved and always taken. When the confirmed slug is taken, append `-2`, `-3`, … until unique. Slug is the file's identity until the request is applied: the move to `requests/archive/` may rename it.

### 2. Wizard refinement (3–5 questions)

Ask 3–5 targeted questions via `AskUserQuestion` (one tool call per question, never batched, per global wizard rule). Every question prints its context first: where (`/lazy-spec.create-request · Step 2 — Wizard refinement`, target `<vault-root>/requests/<slug>.md`), found (the raw idea and the answers collected so far, quoted), why asking (the body must be clearer than the first phrasing and this topic is still open), answers (each option's one-line reading — the answer becomes a short paragraph under `## Clarified`; never re-asked); `question` names the request and the topic, `header` is the topic. Pick from the question pool below per relevance to the raw idea — do NOT ask all of them mechanically:

- **Scope**: which part of the system / product does this touch?
- **Outcome**: what will the user see or be able to do that they cannot today?
- **Trigger**: when does this matter — what user action / system event raises the need?
- **Known constraints**: any compatibility / data-migration / timing / dependency concerns?
- **Existing work**: is this related to / extending an existing feature/change/bug? (free text — the agent's `find-candidates` primitive will search regardless)
- **Class hint** (optional): "Is this a feature / change / bug / task / plan / spec?" Skip this question if the raw idea makes the class obvious — the agent's classifier is authoritative.

Each answer is appended to the body as a short prose paragraph. Keep it tight — this is intake, not full design.

### 3. Write the body-only file

**With files**: `Bash(mkdir -p <vault-root>/requests/<slug>)`, then copy each file into it under its own name with one `Bash(cp <file> <vault-root>/requests/<slug>/)` per file, and write the request as `<vault-root>/requests/<slug>/<slug>.md`. Two files of one name, or a file named `<slug>.md`, get a `-2` suffix before the extension. The originals stay where they were. **Without files**: write `<vault-root>/requests/<slug>.md`. Write the note last, so the request is opened with its attachments already in place.

The note takes the following body shape (NO frontmatter — the agent owns frontmatter):

```markdown
# <title>

<original raw idea text, verbatim>

## Clarified

<one short paragraph per wizard answer, in narrative form>
```

If the user gave structured content (e.g. pasted a complete design doc, a `superpowers:writing-plans` output, a bug report with repro steps), preserve the structure as-is — the agent's body-distribution rules use whole-doc detection (per `lazy-spec.request-protocol.md` → "Body distribution rules") and benefit from preserved sections like `## Plan`, `## Design`, `## Repro`. Do NOT flatten or paraphrase structured content into prose paragraphs.

## Failure modes

- **`<vault-root>/requests/` does not exist** — create it. The vault-wide inbox is the agent's only location convention.
- **No raw idea provided AND user provides no input** — abort with a clear message; cannot create an empty request.

## Key Rules

- **Body-only output.** This skill writes NO frontmatter. The request-handling subsystem (`lazy-spec.request-open` routine at open; `lazy-spec.request-apply` at apply) is the sole writer of `spec_role`, `request_status`, `request_class`, and the `request/<value>` mirror tag. (`spec.asset-coordinator` runs during the review loop but writes only the body of its routing section, never frontmatter.) Adding frontmatter here would create a write-conflict.
- **Vault-wide inbox.** Files live at `<vault-root>/requests/`, NOT per-product `<spec_path>/requests/`. A request may target multiple products and per-product placement would require duplication.
- **One `AskUserQuestion` per decision.** Slug confirmation and each wizard question are separate calls.
- **Preserve structure.** When the user pastes structured content (plan / design / bug report), keep it intact — the agent's whole-doc detection benefits from it.
- **Never classify.** This skill never sets `request_class`. The `lazy-spec.request-classify` primitive runs during the review loop (consumed in memory by `spec.asset-coordinator`); the apply gate writes the field to frontmatter post-finalize, derived from the routing section the coordinator settled.
- **Never call `lazy-review.start`.** That is the agent's choice during the ambiguous path. This skill just writes the file and exits.
