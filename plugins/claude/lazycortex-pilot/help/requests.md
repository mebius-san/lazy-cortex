---
chapter_type: block
summary: "Write down what you want, approve its text, pick a route where asked, and the request is applied to your spec catalog."
diagram_spec:
  anchor: "How a request travels"
  request: "Flow diagram of a request's life: the user writes it (through /lazy-pilot.create-request or by hand in pilot/requests/) and commits it; it is opened for review; the user answers questions and approves the text; a class is chosen and existing assets are searched; the router writes a # Routing section, asking the user to tick an option where an existing asset would be modified or the choice is unclear; the approved request is applied to the spec catalog; it moves to pilot/requests/archive/ as accepted, or as rejected when the decision names no target."
source_skills:
  - lazy-pilot.create-request
  - lazy-pilot.router
  - lazy-pilot.request-classify
  - lazy-pilot.request-find-candidates
last_regen: 2026-12-30
source_sha: a90645226138608409d90c6acca79b419bb60614
surface_sha: a2de292b4d0a5d0ac8173d0b017b868a71f7fcb0439ce18533d0de91a723d02d
code_sha: 99f11ce5f39bddc7f37be62207e08a83dd66bc9c81c60f9012549760a692fac0
---
# Requests: from an idea to your spec catalog

A spec catalog needs its input in a certain shape: a product, an asset type and a place in the tree. An idea arrives with none of that. A request lets you write down what you want in your own words. You then approve the text, choose the route where the choice is yours, and the result is applied to the catalog.

You need `lazycortex-pilot` set up in the repository with `/lazy-pilot.install`. It works together with `lazycortex-review` for the review and `lazycortex-specs` for the catalog. The automatic steps run in the `lazycortex-core` daemon; without a daemon, `/lazy-runtime.tick` runs them by hand.

## What's in this block

**`/lazy-pilot.create-request`** writes a raw idea down as a request. Give it the idea, or let it ask for one. It proposes a short file name for you to confirm, then asks three to five questions, one at a time, about things such as scope, the expected outcome or known constraints. Your original words stay verbatim, and your answers appear as short paragraphs under `## Clarified`. If you hand it a structured text, such as a design, a plan or a bug report with steps, the structure is kept.

**The router** (`pilot.router`) decides what an approved request becomes. It starts no work of its own and you do not call it. It writes a `# Routing` section into the request, with its reasons in plain sentences, and asks you wherever the choice is yours.

**Request classification** (`lazy-pilot.request-classify`) labels the request for the router. A label is either an asset type, such as `feature`, `change`, `bug`, `content`, `research` or a type your products declare, or one of these descriptions of the request's shape:

1. `task` is one action without a wider design.
2. `spec` is a text that already reads like a finished design.
3. `plan` is an implementation plan.
4. `feedback` is an opinion with no concrete ask.
5. `unknown` means the text is too short or too ambiguous, and you get a question.

**Candidate search** (`lazy-pilot.request-find-candidates`) looks through the spec catalog for existing assets that the request could concern. It keeps up to five of the closest matches, so the router can offer them to you instead of creating a duplicate.

The last two are used by the router. They change nothing, and you do not call them yourself.

## How they work together

### Write the request

Every open request lives in `pilot/requests/` at the root of the repository. There is one folder for the whole project, and one request may concern several products. A request takes one of two forms:

1. A single file, `pilot/requests/<name>.md`.
2. A folder, `pilot/requests/<name>/`, holding the note `<name>.md` with attachments such as pictures, PDFs or tables beside it.

You can use `/lazy-pilot.create-request` or create the file yourself. In both cases write the body only; the frontmatter is added for you. The skill does not commit. Commit the file, and push it if your daemon works in its own checkout. The review opens after that.

Attachments stay yours. Experts read them but do not edit, rename or delete them.

### Review the text

Once opened, the request goes through a review like any other document. Answer the questions in the note and approve the text. If an interpreter expert is registered, for example through `lazycortex-experts`, it works the raw text into a clearer one. Without one, the text is reviewed as you wrote it.

### Choose the route

After you approve the text, the router adds its `# Routing` section. A request can lead to any of these, and one request can combine several:

1. New assets, such as a feature, a change or a bug.
2. A new product.
3. A revision of an existing asset, or of a system document such as `vision.md`, `design.md` or `tech.md`.
4. A reference to an asset that already implements what you asked, with the evidence spelled out.
5. Nothing, which rejects the request.

Before proposing anything new, the router checks whether the behaviour already exists in your specs or code. When the evidence is only partial, it asks you.

For every existing asset the request would modify, you get a question with two options:

1. `attach` revises the asset's own documents from your request. The option may name documents to delete, so read it before you tick.
2. `spawn change` creates a separate change that carries the request. The asset's documents stay as they are until that change's design is approved.

The router may recommend one with a `★`, but it never chooses for you. Tick one option for each asset. If you tick two options for the same asset, neither is applied: the boxes are cleared, and you are asked to tick one. A question is asked once, and it waits until you answer.

### See the result

An approved request is applied in a single commit. It moves to `pilot/requests/archive/`, and a callout above its title shows the outcome:

1. **Accepted** links everything the request led to. A request that only references existing assets is accepted too.
2. **Rejected** means the routing named no target. The callout says how to open the request again.

The request may move under a clearer name than the one you gave it, and links to it are updated. Nothing in the archive is overwritten. Your text stays in the request as the record; it is not copied into catalog documents. New assets start with their status note only, and you launch their documents from that note.

If a decision cannot be applied, for instance because it targets a halted or cancelled asset, nothing changes and the request stays in `pilot/requests/`. Resolve the cause that the error names.

## Where this fits

Designs that other teams keep in their own git repositories reach the catalog through requests too. See `/lazy-pilot.upstream-run`. To check why a request is never opened or applied, run `/lazy-pilot.audit`.

## How a request travels

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  writeRequest["User writes request: /lazy-pilot.create-request or by hand in pilot/requests/"]
  commitRequest["User commits request"]
  openReview["Request opened for review"]
  approveText["User answers questions and approves text"]
  classifyRequest["Class chosen and existing assets searched"]
  writeRouting["Router writes # Routing section"]
  needsTick{"Existing asset modified or choice unclear?"}
  tickOption["User ticks an option"]
  applyRequest["Approved request applied to spec catalog"]
  namesTarget{"Decision names a target?"}
  archiveAccepted["Moved to pilot/requests/archive/ as accepted"]
  archiveRejected["Moved to pilot/requests/archive/ as rejected"]

  writeRequest -->|commit| commitRequest
  commitRequest -->|open| openReview
  openReview -->|answer and approve| approveText
  approveText -->|classify and search| classifyRequest
  classifyRequest -->|route| writeRouting
  writeRouting -->|check| needsTick
  needsTick -->|yes| tickOption
  needsTick -->|no| applyRequest
  tickOption -->|apply| applyRequest
  applyRequest -->|check target| namesTarget
  namesTarget -->|yes| archiveAccepted
  namesTarget -->|no| archiveRejected

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class writeRequest entry
  class needsTick,namesTarget guard
  class commitRequest,openReview,approveText,classifyRequest,writeRouting,tickOption,applyRequest action
  class archiveAccepted success
  class archiveRejected error
```

