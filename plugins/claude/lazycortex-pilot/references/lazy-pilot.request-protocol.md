---
name: lazy-pilot.request-protocol
version: 1
description: Format contract for requests in pilot/requests/ — the file form and the folder form with attachments, frontmatter across the request lifecycle, the routing-block grammar, the archive an applied request moves to, the status mirror tag, and the terminal status callout.
---
# Request file format

Contract for the files in `pilot/requests/`. Its writers are few:

- The `open-request` command, run by hand, and the `lazy-pilot.request-apply` routine (deterministic Python primitives) are the sole writers of request frontmatter and of the terminal status callout.
- The `pilot.router` expert writes the `# Routing` section and nothing else.
- `lazy-pilot.create-request` writes the body-only initial file.
- What a decision changes in the spec catalog is written by the `enact-decision` verb of `lazycortex-specs`. This plugin never writes there itself.

`lazy-pilot.request-classify` and `lazy-pilot.request-find-candidates` are read-only primitives the router composes. `lazy-pilot.audit` validates request files against this contract.

## Location

`/lazy-pilot.install` and `/lazy-pilot.create-request` work with `pilot/` at the root of the repository; the `lazycortex-pilot` commands resolve paths from the nearest settings directory, the one that holds `.claude/`. Every open request of the project lives in `pilot/requests/`, in one of two forms:

- **A file** — `pilot/requests/<name>.md`.
- **A folder** — `pilot/requests/<name>/`, holding the note `<name>.md` and attachments beside it: pictures, PDFs, tables, further markdown files, in subfolders too. The note is the request; everything this contract says of a request file holds for it.

Nothing else there is a request: not the folder note `pilot/requests/requests.md`, not an attachment, not an `.md` file whose name differs from its folder's, not a note nested deeper than `pilot/requests/<name>/<name>.md`. The name is unique across both forms: a file and a folder of one name never stand side by side as two requests. Links name the note by its path, `[[pilot/requests/<name>/<name>]]` for a folder.

- **One folder for the whole project.** A request may target several products, so there is no per-product request folder.
- **Attachments belong to the operator.** An expert working from the request opens them and never edits, renames, moves or deletes one, and no routine writes to them. Hidden files (`.DS_Store`) are not attachments.
- **The attachment list.** The expert receives it as `context/request-attachments.json`: `requests`, one entry per request that has attachments, each with `request` and `attachments` as repo-relative paths, and an `instruction` when the list is not empty. It arrives on the review of the request itself and on the review of every document whose `spec_source_requests` names the request.
- **The folder note.** `/lazy-pilot.install` creates `pilot/requests/requests.md` together with the other notes of `pilot/`, so the folder is tracked before the first request is written. The command and the routine keep the request counts between its `<!-- spec:stats:start -->` and `<!-- spec:stats:end -->` markers, archived requests included; a note without the markers keeps no counts. Everything else in it is the operator's.
- **An earlier layout.** A project whose requests still lie in `<content-root>/requests/` (the `spec.vault_root` folder of `lazycortex-specs`) has them processed the same way there, with that folder's own archive. New requests always go to `pilot/requests/`.

### The archive

An applied request lives in `pilot/requests/archive/`, whatever its outcome: accepted, accepted with `reference` lines alone, or rejected. The apply step moves it there; the plugin's migration step does the same for requests of an earlier layout, and nothing else writes to the archive.

- **The name.** The request takes the name of the block's `request name=<slug>` line (§ Routing-block grammar), else keeps its own. Both forms keep their shape: `archive/<name>.md`, or `archive/<name>/<name>.md` with the attachments beside the note. A folder moves whole, and the folder and its note take the new name together. A folder without a note beside a single-file request, which holds what that request's experts returned, moves and is renamed with it.
- **A taken name.** A file or a folder of the archive that holds the name keeps it; the request takes the first free `<name>-2`, `<name>-3`, … Nothing in the archive is ever overwritten. The names `archive` and `requests` are reserved and count as taken.
- **One move, one commit.** The path changes once, before any link to the request is written, and the move rides the apply commit. A pass that fails before its commit puts the request back unchanged.
- **Links follow.** Every path-qualified wikilink to the request is rewritten in the same commit, and so is the `spec_upstream_request` of the upstream unit that raised it. Relative links that the move would break, the request's own among them, are rewritten too. Attachments of a folder request are not edited.
- **Nothing processes the archive.** `open-request` and `apply-request` answer `not-a-request` on everything in it. Experts still receive the attachments of an archived request.

## Frontmatter

### After `open-request` touches the file

```yaml
---
spec_role: request                  # static; identifies file kind
request_status: draft               # draft | accepted | rejected
request_class: unknown              # see "Class taxonomy"
review_active: true                 # the command opens the review
review_round: 1
review_approved: false
review_phase: main
review_main_done: false
tags:
  - request/draft                   # mirror of request_status
---
```

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

**Two writers, not one.** `open-request` writes only the request half — `spec_role`, `request_status`, `request_class`, `tags` — and delegates the review half to `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> start --no-commit`. The five `review_*` keys are that opener's output, and all five are required before the command treats the file as opened: a file carrying only some of them is `partial`. The opener also puts the `> [!hint] Waiting …` banner above the body.

### Inside review

The initial shape plus the keys the review dispatcher manages. They belong to the dispatcher: no request-handling skill and no authoring agent writes them.

### After the review, before apply

The review's finalize strips the transient `review_*` keys and stamps one terminal discriminator:

```yaml
---
spec_role: request
request_status: draft               # apply flips it next
request_class: unknown              # the router writes no frontmatter
review_result: approved             # or approved-with-concerns
tags:
  - request/draft
---
```

Apply takes exactly this shape: `request_status` is `draft` and `review_result` is `approved` or `approved-with-concerns`. No other routine acts on it.

### After apply

```yaml
---
spec_role: request
request_status: accepted            # or rejected
request_class: change               # the class the routing section names
review_result: approved             # kept as the record
tags:
  - request/accepted                # moves in lock-step with request_status
---
```

The body keeps the original text as the record. A status callout above the title links every target the decision reached; a `reference` target is also listed in the request's own `spec_targets`. The routing scaffold is stripped: no `# Routing` section, no separate back-link list. `# History` (what the reviews turned down or took out) survives; `# Review log` is gone with the review.

## Status mirror tag

`request_status: <value>` means `tags: [..., request/<value>, ...]`. Obsidian finds `#request/draft`, `#request/accepted` and `#request/rejected` without parsing frontmatter values, and `#request` matches all three.

- `open-request` and `apply-request` are the only writers of both the field and the tag.
- Every transition rewrites both in one edit. Every earlier `request/*` tag is removed first, then the new one is added.
- Other tags are left untouched.
- `lazy-pilot.audit` reports a tag that does not match the field.

## Applying a decision

Apply reads the routing block, composes one structured decision out of it and hands it to the `enact-decision` verb of `lazycortex-specs`. That verb owns everything on the catalog side: creating assets and products, attributing the request on existing documents and reopening their review, dropping the documents a `drop=` names, rewriting links, and the single commit that carries all of it together with the request's own move and terminal text. How the catalog does each of these is that plugin's contract, not this one's. What the request side relies on:

- **The request body is never copied into a catalog document**, whole or in sections, and no text is seeded in its place. Only the attribution lands: the target links back to the request, and the documents' writers read the request file itself in their own review jobs.
- **A refusal persists nothing.** Every target is checked before anything is removed or created. A refused decision leaves the request where it was, `draft`, with its text unchanged, and the error names the cause.
- **A repeated apply is a no-op** for everything already done.
- **An empty decision is a rejection.** A block without a single target line gives `request_status: rejected`.

**A request that names an upstream unit** (`- Unit:` with the unit's path under `pilot/upstream/`, written by `lazy-pilot.upstream-tick`) carries a `## Material` section: a Read instruction naming the unit's `source/` (current upstream state) and `processed/` (last processed snapshot) paths. The writer reads the unit from there and never guesses the layout.

### Routing-block grammar

The router's `<!-- routing-decision ... -->` comment inside the request's `# Routing` section carries one decision per line:

```
request name=<slug>
spawn <kind> <slug> [product=<key>] [path=<dir>] [targets=<path>[,<path>...]]
spawn-product key=<key> path=<spec_path> :: <description>
attach <repo-relative-folder-note-path | level-doc-path> [drop=<file>[,...]]
reference <repo-relative-folder-note-path>
```

The optional fields on a spawn line are order-independent — any, all, or none.

- **`request name=<slug>`** — the name the request takes when it moves to the archive. Lowercase latin words, digits and hyphens, no extension. The line is optional: absent, the request keeps its name. It names no target, so a block holding only this line is still a rejection. A value outside that shape is ignored: the request keeps its name and the apply run's JSON summary carries a warning. The first valid line wins.
- **`spawn <kind> <slug>`** — creates an asset of a declared type. The kind is checked against the shipped types and the ones every registered product declares. The spawn creates the folder and its status note alone; every document comes later, from the launch checkboxes on that note.
- **`product=<key>`** — the product this one target spawns into, on any spawn line, so one request can fan out across products. Absent, apply takes the first registered product key in alphabetical order: right on a project with one product, a silent wrong guess on any other, so the router states it whenever more than one product is registered. An unregistered key fails the apply.
- **`path=<dir>`** — the place the asset lands, on any spawn line. Absent, the type's `default_path` decides. A hint on write only: nothing resolves an asset's type back out of its folder.
- **`targets=<path>[,...]`** — only on a `change` spawn line. Each token is a product-relative path of any depth to an existing asset the change's design will cascade into. A token that does not resolve is left out with a warning in the apply summary, never a silent drop and never a failure of the whole pass.
- **`spawn-product key=<key> path=<spec_path> :: <description>`** — registers a new product. Both fields and the description (one or two sentences naming what the product is) are required, and any other field is refused. This is the one line whose description is read, since no document exists yet to carry the intent. There is no precondition: a request may spawn a product at any time. An unregistered key whose `path` is already occupied is refused, never merged; the exception, a plain group folder inside a registered product, is what lets products nest. The created product carries no code binding.
- **`attach <path>`** — attributes the request to an existing asset, named by its folder note, or to a system document of a product or of the catalog root (`vision.md`, `design.md`, `tech.md`, plus `use-cases.md` and `ui-design.md` at a product root). The document is reopened for review with a fresh writer round, and no gate is flipped. A halted or cancelled asset and a path that does not resolve are refused.
- **`drop=<file>[,...]`** — only on an `attach` line that names an asset. The documents to delete from it when the request is attached, as bare filenames: no path separator, no `:`, never the asset's status note or its start document. An invalid name aborts the whole apply with nothing dropped. No `drop=` means exactly "drop nothing": absence is a decision, not an omission to fill in.
- **`reference <path>`** — an existing asset that already implements the request. Apply writes the link into the request's own `spec_targets` and touches nothing on that asset. A decision made of `reference` lines alone is a full accept.
- **`attach` or a `change` spawn onto an existing asset is the operator's tick.** For every existing asset the request would modify, the routing `[!question]` offers both lines, and the ticked one is the line the block carries. The `routing-fold` verb carries the tick into the block, replacing any line the block held for that asset; apply folds a ticked routing question it still finds the same way before it reads the block.
- **An older request** may carry a trailing `:: <description>` on a `spawn` / `attach` / `reference` line, or a `docs=` or `tools=` field on a spawn line. Each is tolerated and ignored.
- **Several lines** are allowed in one block. Duplicates are dropped per `(kind, slug)` for spawn, per `key` for spawn-product and per path for attach and reference; the first occurrence wins.
- **An unrecognised or blank line** is skipped, so notes for the operator may stand between the decisions.

## Class taxonomy

`request_class` is an open set of two groups.

### Closed meta classes

They describe the shape of the request, not an asset type.

| Class | Meaning | Attach to | Spawn |
|---|---|---|---|
| `task` | One discrete action without broader design intent ("rename foo", "add endpoint") | any asset type | — |
| `spec` | The body already looks like a finished design document | feature, any operator-declared type | any declared asset type |
| `plan` | The body is an implementation plan (`## Phases` / `## Tasks`) | feature, change, any operator-declared type | any declared asset type |
| `feedback` | Opinion or observation without a concrete ask | any existing asset | — |
| `unknown` | The classifier could not decide | — | — (the router asks) |

### Asset types

The shipped types of `lazycortex-specs` — `feature`, `change`, `bug`, `content`, `research` — plus the types the registered products declare. A type's folder is its `default_path`, not its name.

| Class | Meaning | Attach and spawn place |
|---|---|---|
| `feature` | Desired new behaviour at the product level | the product root |
| `change` | Modification of existing behaviour; the body names what to change | the `changes` folder |
| `bug` | Defect: reproduction steps, observed against expected, stack trace | the `bugs` folder |
| `content`, `research` | The shipped types of those names | the type's `default_path` |
| an operator-declared type (`characters`, `scenes`, …) | An asset of that type on this product | the type's `default_path` |

A `bug` request attaches only to an existing `bug`, never to a feature: the bug describes the problem and has its own lifecycle. A `plan` request that names no existing feature or change can spawn one, on the same terms as any other spawn.

The valid set is resolved on every run by `lazy-pilot.request-classify`: the closed meta group plus the types visible on the target product, or on every registered product while the request is not pinned to one. A newly declared type is seen on the next run.

## Lifecycle invariants

- A request file is created body-only. It stays that way, and outside any review, until somebody runs `open-request` on it: no routine opens a review.
- The call is `"${LAZYCORTEX_PYTHON:-python3}" <pilot-cli> open-request <note>`, where `<pilot-cli>` is this plugin's `bin/lazycortex-pilot` file. The note is committed first. The command adds the frontmatter, opens the review and commits both under the `lazy-pilot.request-open` identity.
- `spec_role`, `request_status`, `request_class` and the `request/<value>` tag have two writers, `open-request` and `apply-request`. No skill, agent or person changes them.
- `request_status` moves `draft → accepted` or `draft → rejected`. Both are terminal: such a file is a record.
- The link between a target and its request runs forward only: the target names the request. The reverse direction is the status callout, not a body section.
- The request stays in `pilot/requests/` until it is applied, and moves once.
- `open-request` opens a request that is not under review and whose review is not over; on any other it changes nothing and says why. `lazy-pilot.request-apply` never matches a file in a terminal status. Its masks also reach attachments' `.md` files, the folder note and the single-file requests of the archive; the worker answers `not-a-request` on them and writes nothing.
