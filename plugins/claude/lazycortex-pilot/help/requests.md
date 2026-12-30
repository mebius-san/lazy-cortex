---
chapter_type: block
summary: "Write down what you want, open its review, approve the text, pick a route where asked, and it is applied to your spec catalog."
diagram_spec:
  anchor: "How a request travels"
  request: "Flow diagram of a request's life: the user writes it (through /lazy-pilot.create-request or by hand in pilot/requests/) and commits it; nothing opens it automatically, so the user runs the open-request command on it by hand (a manual step after the commit), and only then is it under review; the user answers questions and approves the text; a class is chosen and existing assets are searched; the router writes a # Routing section, asking the user to tick an option where an existing asset would be modified or the choice is unclear; the approved request is applied to the spec catalog; it moves to pilot/requests/archive/ as accepted, or as rejected when the decision names no target."
source_skills:
  - lazy-pilot.create-request
  - lazy-pilot.router
  - lazy-pilot.request-classify
  - lazy-pilot.request-find-candidates
last_regen: 2026-12-30
source_sha: 609b202da14ee0f1cb5e7624d24385d1a1834a0d
surface_sha: 1ccd257f8e337ec59c84df860f087bfad8cb4848c7bad45ca40ff0de8cc2ccc9
code_sha: 1a74d720c584b4625cc2fcc0d702264bdd7bd4c921c0b5b71c062cad3726350e
---
# Requests: from an idea to your spec catalog

A spec catalog needs its input in a certain shape: a product, an asset type and a place in the tree. An idea arrives with none of that. A request lets you write down what you want in your own words. You then open its review, approve the text, choose the route where the choice is yours, and the result is applied to the catalog.

You need `lazycortex-pilot` set up in the repository with `/lazy-pilot.install`. It works together with `lazycortex-review` for the review and `lazycortex-specs` for the catalog. Opening a request's review is your own step. The automatic steps that follow it run in the `lazycortex-core` daemon; without a daemon, `/lazy-runtime.tick` runs them by hand.

## What's in this block

**`/lazy-pilot.create-request`** writes a raw idea down as a request. Give it the idea, or let it ask for one. It proposes a short file name for you to confirm, then asks three to five questions, one at a time, about things such as scope, the expected outcome or known constraints. Your original words stay verbatim, and your answers appear as short paragraphs under `## Clarified`. If you hand it a structured text, such as a design, a plan or a bug report with steps, the structure is kept. It ends by printing the exact command that opens the review of the new request.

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

You can use `/lazy-pilot.create-request` or create the file yourself. In both cases write the body only, without frontmatter. The skill does not commit.

### Open the review

A new request stays outside review until you open it. No routine does this for you, so you decide which request is taken up, and when.

1. Commit the request, together with its attachments.
2. Run the `open-request` command of `lazycortex-pilot` on the request note. `/lazy-pilot.create-request` prints the command with every value filled in. For a file you wrote yourself, ask Claude to run it, or use this form:

```
"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request <note>
```

The command adds the frontmatter, opens the review and commits the opened request. If your daemon works in its own checkout, push that commit. If the opening fails, the request is left as it was, and you can run the command again.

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

Designs that other teams keep in their own git repositories reach the catalog through requests too. See `/lazy-pilot.upstream-run`. A request that has not entered review is waiting for you to run `open-request` on it. To check why a request is never applied, run `/lazy-pilot.audit`.

## How a request travels

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  userWritesRequest["User writes request via /lazy-pilot.create-request or by hand in pilot/requests/"]
  userCommitsRequest["User commits request"]
  userRunsOpenRequest["User runs open-request command by hand"]
  reviewRequest["Under review: user answers questions and approves the text"]
  classifyRequest["Class is chosen and existing assets are searched"]
  writeRouting["Router writes # Routing section"]
  tickNeeded{"Existing asset modified or choice unclear?"}
  tickOption["User ticks an option"]
  targetNamed{"Decision names a target?"}
  applyToCatalog["Approved request is applied to spec catalog"]
  archiveAccepted["Moved to pilot/requests/archive/ as accepted"]
  archiveRejected["Moved to pilot/requests/archive/ as rejected"]

  userWritesRequest -->|commit| userCommitsRequest
  userCommitsRequest -->|manual step, nothing opens it automatically| userRunsOpenRequest
  userRunsOpenRequest -->|opens review| reviewRequest
  reviewRequest -->|approve| classifyRequest
  classifyRequest -->|route| writeRouting
  writeRouting -->|check choice| tickNeeded
  tickNeeded -->|yes, ask user| tickOption
  tickNeeded -->|no| targetNamed
  tickOption -->|decide| targetNamed
  targetNamed -->|yes| applyToCatalog
  targetNamed -->|no| archiveRejected
  applyToCatalog -->|archive| archiveAccepted

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class userWritesRequest entry
  class tickNeeded,targetNamed guard
  class userCommitsRequest,userRunsOpenRequest,reviewRequest,classifyRequest,writeRouting,tickOption,applyToCatalog action
  class archiveAccepted success
  class archiveRejected error
```

