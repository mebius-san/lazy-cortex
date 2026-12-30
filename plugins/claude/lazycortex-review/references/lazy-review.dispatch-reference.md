---
description: How the review system recognises the coordinator's own commits, and what the `dispatch-writer` verb does inside — its refusal checks, the job marker, the protocols, the per-section dedup key, and the payload every expert job receives with its guideline, decision-registry, frontmatter and verb context. Slice of the coordination playbook Chapters 1 and 4, read on demand.
---
# Commit recognition and `dispatch-writer` internals — conditional slice of the coordination playbook

Extracted from `lazy-review.coordination-playbook.md` Chapter 1 ("The coordinator's own commits must be recognisable") and Chapter 4 (the work of `dispatch-writer`). Read this file when `dispatch-writer` refuses or answers `warnings` you need to understand, when you need what a dispatched job receives, or when you need how the system's own commits are recognised. Every "Chapter N" and "§ N" below names a chapter of that common playbook.

`<review-cli>` stands for the review plugin's `bin/lazycortex-review` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-review/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed for this repository or the user, or `plugins/claude/lazycortex-review/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <review-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## 1. The coordinator's own commits must be recognisable (from Chapter 1)

- A precondition, not an afterthought: unless its commits are recognisable on purpose, every `# Review log` line the coordinator writes reads back as an operator edit and wakes a fresh coordinator job on itself, forever.
- What makes them recognisable: `review.coordinator@bot.invalid` registered as an identity the recogniser knows — an `experts` entry whose `git_author.email` is that address, seeded at install time. The registration is the installer's obligation; a checkout where it is missing loops on the coordinator's first write.
- Every commit also carries the `Doc-Review-Phase` trailer as an audit trail (the `commit-doc` verb appends it — one more reason raw `git commit` is forbidden); no reader decides anything by it.
- A foreign bot whose identity is registered nowhere also reads as an operator. For the request-opener of `lazycortex-pilot` that is harmless (the review-entry trigger it needs fires regardless of author); for a bot that touches documents already under review it means spurious operator-edit wakes.
- So the recogniser reads both registries `lazy.settings.json` keeps an identity in, `experts` and `routines` alike: a deterministic routine that commits under its own `git_author` (the obsidian repaint bot `lazy-obsidian.repaint@bot.invalid` is one) is known from its routine entry, and needs no duplicate parked in the experts table — where, naming no agent, it would fail the runtime's expert preflight.

## 4. `dispatch-writer` internals (from Chapter 4)

### What the verb checks first

The verb refuses before it writes anything when:

- the document is missing or is not markdown;
- its frontmatter does not parse, it is not `review_active`, or `review_round` is not an integer;
- no review class matches it;
- the expert is in none of the class's chains (a non-blank `review_expert` replaces the class's main list here too);
- the expert is a section writer and `--section-id` is absent, names a section the class does not declare, or names a section another expert owns;
- `--section` or `--position` comes without `--section-id`;
- `--repair` comes with a section flag;
- a `--context` path does not exist or lies outside the repository;
- on a main writer dispatch, the class's `context_from_frontmatter` is not a list of key names;
- on a main or barrier (`validation` / `terminal`) writer dispatch, a verb of the class's `context_from_verbs` cannot be found, cannot start, exits non-zero, runs past its time limit or answers nothing ("Verb context", below);
- two inline context files — a verb answer or a repair's defect report — share a name, because those land flat in the job's `context/` by name; repository files never clash, since each is named by its own path.

A refusal prints `{"error": …}`, exits 2, and leaves no marker and no job. With `--repair` the frontmatter, `review_active`, `review_round`, class and chain checks do not apply, because the document being repaired may not parse.

### Marker, then job

After the checks the verb writes the `active_job` marker (the same write as `mark-job <file> writer <id>`) and only then queues the job. The marker is what makes the job's completion wake the coordinator; a dispatch without it lands silently and the turn is lost. When the queue refuses the job, the verb restores the marker to its previous value, prints `{"error": …}` and exits 1. The marker write touches no document and lands no commit, so nothing about it appears in the review's history.

### Protocols

The verb attaches the bundle's `protocols` explicitly — nothing attaches one from inside the coordinator's own job. It builds the list the same way on every dispatch, from three sources, all read, never invented:

- `lazycortex-review:lazy-review.doc-review-protocol` — the wire contract (Chapter 8), this plugin's own;
- everything in `review.protocols` — the section-level default list the install seeds with the markdown canon; a consumer that wants a different canon edits that key, never the playbook;
- whatever the document's own class entry declares under `review.classes[].protocols` — an optional list of plugin-namespaced references a sibling plugin seeds onto its classes (the spec plugin puts its expert-signals protocol there).

A source left out would leave the writer without that contract, silently, which is why the verb reads all three every time.

### One job per section

Section-writer jobs are keyed by `(document, section)`: the verb gives each one dedup key, `<absolute document path>#<section-id>`, so there is one job however many wakes ask for it. A dispatch under a key that already has a live job is not a second job: the verb answers `already-queued` with that job's id and points the marker at it. A job under the key that finished with an `error` outcome is not live: the verb retires it and queues a new job in the same call, so re-dispatching a failed section turn works. Main-writer and repair dispatches carry no dedup key, yet hold the turn the same way: while a job of the same expert on the same document, with no section, is in flight or finished and not yet collected (any outcome but `error`), the verb refuses before writing anything, exits 2, and adds `held_job` (that job's id) and `held_status` (`pending` or `done`) to the `error`. A consumed, dead or cancelled job, and a finished job that reported `error`, hold nothing.

### The dispatch payload

The `payload` object the verb builds becomes the job's `request.json` **verbatim** — the runtime adds only its own `_dedup_key`.

- A file the job reads from the working tree is named twice: in the bundle's `source` / `context` list as a `{"path": "<repo-relative path>"}` object, so the pump checks at claim that it still exists and fails the job when it does not, and in the payload as a `{"path": "<repo-relative path>", "root": "repo"}` entry, which the expert reads in place from its working directory. Nothing is copied, at dispatch or at claim.
- Content that exists in no file goes in `source_inline` / `context_inline` instead, each entry naming the file it becomes under the job's `source/` / `context/` and carrying its text; its payload entry is job-relative, without `root`. Every writer's source takes this door — a barrier writer's `strip-markup` view and a main writer's `strip-frontmatter` view alike.
- `doc_doctor`'s repair source is the reviewed document itself, named by its repo-relative path with `root: repo`: the doctor reads the broken document in place and never edits it there.
- `result` is one `{"path": "result/<file>"}` object, the file created empty at dispatch.

The expert's own name is no payload field: the runtime's prompt carries it on the `- expert name:` line, and the writer signs every callout it writes with it (doc-review protocol, § mode == "main").

The verb fills every field below; nothing else fills one in, and a field left out is a field the expert never sees and the postman never reads. Field names are exactly the ones `collect-job` looks for and the doc-review protocol declares.

Every job, whatever its mode, receives:

| Field | Value |
|---|---|
| `_target_file` | Absolute path of the reviewed document. |
| `mode` | `main`, `validation`, `terminal`, or `repair` — the structural mode, from the writer's bucket in the class config; `repair` under `--repair`. |
| `role` | The free-form role string on that writer's config entry, transported to the agent as its own self-label. An entry with no role gets the mode's name; a repair gets `repair`. |
| `round` | The document's current `review_round`; `0` on a repair whose frontmatter does not yield one. |
| `source` | One entry: `[{"path": "source/<file>"}]` for a writer, naming the file its `source_inline` entry lands under; `[{"path": "<repo-relative path>", "root": "repo"}]` for a repair, the reviewed document read in place. |
| `context` | One entry per context file, the repository files first as `{"path": "<repo-relative path>", "root": "repo"}`, then the inline ones as `{"path": "context/<file>"}`; omit the field entirely when there are none. |
| `result` | `[{"path": "result/<file>"}]` — the empty file the expert writes its output into. |
| `edit_marker_style` | The document's pinned `review_marker_style` frontmatter; only when the pin is absent, `review.edit_marker_style` from settings (default `simple`). The pin is seeded at review entry so a settings change mid-cycle never reaches an open review. |

### Guidelines context

On every main or barrier (`validation` / `terminal`) writer dispatch — never on `doc_doctor`'s repair dispatch — the verb collects what `guidelines-context <file> <expert>` prints for the expert being dispatched: `{paths, warnings}`.

- The list is what core's `guidelines-resolve` answers for the expert's role (the expert key's part after the first dot) — see `lazy-core.guidelines-contract.md`: first the canon every plugin enabled in the repository declares for that role in its manifest's `provides_guidelines`, then the guideline files the owning product declares for the role, for the asset's type, and for every role, in that order, catalog-wide first and enclosing products before the owning one.
- The plugin canon depends on the role alone, so it reaches the writer on any document; the product part is empty outside a registered product.
- A canon entry is an absolute path into a plugin tree, every other entry a repo-relative path.
- The verb puts every path, in order, into the payload's `guidelines`. Core cuts the files into pieces when it queues the job, joins a project overlay to the canon section it changes, and embeds the list of the pieces into the expert's first message (`lazy-core.guidelines-contract.md` § 4). The queued request keeps in `guidelines` only a file that could not be cut.
- A warning names a declared path or key with no file behind it, an enabled plugin that cannot be located or whose manifest is unreadable, a refused `spec.vault_root` that left the product guidelines uncollected, a guideline file core could not cut into pieces, which the expert then reads whole, or a core verb that could not run — then the product's existing repo-relative guidelines still go out and only the plugin canon is missing. The verb returns it in `warnings`, and the coordinator reports it in the decision trace, never in `# Review log`, and never drops it silently.
- This is the same fold-in a launch-checkbox job gets from the spec coordinator, so a design's author reads the guidelines its product declares exactly as an implementer does.

### Decisions-registry context

On every main or barrier (`validation` / `terminal`) writer dispatch — never on `doc_doctor`'s repair dispatch — the verb resolves the registries `decisions-context <file>` reads and names them in the payload's `decisions` field: a list of repo-relative paths, the asset's own `decisions.md` first, the owning product's second.

- The reviewed document sits inside a spec asset folder: the list holds whichever of the two exists. A missing `decisions.md` is normal — it is created lazily by the first decision recorded into it — and is omitted silently, never a warning.
- Outside a spec asset folder and outside a product root: the field is absent.
- A refused `spec.vault_root` leaves the owning product's root unknown, so the product registry is located without it; the verb returns that warning in `warnings`, and the coordinator reports it in the decision trace, never in `# Review log`, and never drops it silently.

On the same dispatches the verb names the document's separate history file in the payload's `history` field when the document is split into parts and `history.md` exists beside it. A document of one file carries its `# History` in its own text, and the field is absent.
- The registries are not in the `context` list: a registry is a living file other jobs keep writing to, and the payload's own field carries the order that tells the two apart. The expert opens each path in the working tree when it runs.

### Extra context

Each `--context <repo-relative path>` the coordinator passes is named in the bundle's `context` list as a `{"path": "<repo-relative path>"}` object, which the pump checks at claim, with its `{"path": "<repo-relative path>", "root": "repo"}` entry in the payload. On a repair dispatch the verb also computes the document's structural defect report — the JSON `repair-structure --check` prints — and attaches it as `context/structure-defects.json` through `context_inline`.

### Frontmatter context

On a main writer dispatch the verb also reads the class's `context_from_frontmatter` — a list of frontmatter keys of the document, such as `spec_source_requests` — and resolves every value under those keys, a `[[wikilink]]` (alias and anchor dropped, `.md` added when missing) or a repo-relative path, against the repository root first, then against the spec content root (`spec.vault_root`, `specs` by default), so a link written without the content-root folder, such as `[[requests/<name>]]`, resolves.

- Each file found is named in `context` and in the payload like a `--context` file, by path and never copied.
- A value that names no file adds one entry to the verb's `warnings` and does not stop the dispatch; a field that is not a list of key names refuses it.
- Section writers and the repair dispatch never read the key.

### Verb context

On every main or barrier (`validation` / `terminal`) writer dispatch — never on `doc_doctor`'s repair dispatch — the verb also runs the class's `context_from_verbs`, a list of entries `{"name": "<file name>", "command": ["<plugin-cli>", "<arg>", …]}`, such as `{"name": "specialists.json", "command": ["lazycortex-specs", "resolve-product", "specialists-by-path", "{doc}"]}`.

- `command[0]` is a bare `lazycortex-<x>` CLI name, found through `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling tree, then the install the registry records for this repository or the user — never another project's. The repository's own `plugins/claude/<x>/` tree is never a stage of its own.
- The CLI runs under the verb's own interpreter, from the repository root, with `{doc}` in an argument replaced by the document's repo-relative path, and gets 60 seconds.
- Its stdout is a computed answer that exists in no file, so it travels through `context_inline` and reaches the writer as `context/<name>`, with its payload entry like any context file.
- An answer that is a JSON object may name repository files under `embed`, a list of repo-relative paths. The job gets each of them like a `--context` file: a split document's note as text, its parts by path. A path that names no file of the repository is left out.
- Any failure refuses the dispatch before the job marker is written: a malformed entry, a CLI no stage finds, a non-zero exit, a timeout, an empty answer, or a name shared with another inline context file.
- A non-zero exit's refusal names the entry's file name and command, the exit code and the verb's own `error` — read from its stdout answer when that is a JSON object carrying a non-empty one, else from its stderr, else from a stdout that is no JSON object, and stated as no reason given when none of these holds one — and the coordinator escalates it ("A refused dispatch", Chapter 4).
- On a successful run every non-empty line the verb printed on stderr — the specialists verb names a declared guideline path with no file this way — becomes one entry of the dispatch's `warnings`, naming the verb's file name, and is journaled like every other warning.
- A class without the field runs nothing. The repair dispatch never runs the verbs, so a failing verb never blocks a repair.

### Section writer and main writer fields

A **section writer** (`mode` `validation` or `terminal`) receives more fields, because the payload is the only place the owned section is named:

- `expert` — the dispatch name of the section-owning writer, always present;
- `section_id` — the owned section's id, always present, taken from `--section-id`;
- `section` — the section's H1 title, from `--section` or else the class entry, and derived from `section_id` at landing when neither gives one;
- `position` — `top` or `bottom`, from `--position` or else the class entry, and `bottom` at landing when neither gives one.

A **main writer** receives `concerns` instead, and only when at least one validation section currently holds non-empty content (Chapter 3's validator decision); the verb reads those sections out of the document itself.

### `_target_file` is what makes a job collectable, and its absence stalls the document

Both `collect-job` and the `collect-tick` sweep find a job by reading `request.json` and matching this field against the document's path — there is no other index from document to job. The verb writes it on every dispatch, whatever the mode. A job queued any other way, without it, runs to `DONE` and is then invisible: the payload never lands, `review_active_job` never clears, no job-done wake is generated, and the turn is lost until an operator command wakes the document by hand.

### `source[0]` for a main writer is the committed body; for a validation / terminal writer it is the markup-resolved body; neither carries the frontmatter

- A main writer reads whatever the reviewed file's body holds — banner, the review's journals, foreign owned sections, gesture checkboxes, unresolved edit markup — because the markup is its own working material, so the verb gives it the body `strip-frontmatter <file>` prints.
- A validation or terminal writer judges the document's **final state**, so the verb gives it the body `strip-markup <file>` prints — the same body with every edit annotation folded to the text it proposes (the view degrades to the raw body on an unknown configured style).
- The frontmatter stays out of every writer's view because it is machine state: review keys, wiki summaries and spec keys each have their own owner, no writer's reply can change them, and a writer that sees them judges values no round can close — a validator flagging a wiki summary the wiki plugin refreshes only after finalize keeps the review circling.
- Only `doc_doctor`'s repair dispatch reads the whole file, because the fence it repairs is part of it.
- The protocol's mode rules still say which bytes come *back*, and `reapply` still restores everything outside the mode's footprint, so the expert's obligation is unchanged; only the assumption that it receives a content-only view is gone.

### Example requests

The request a main writer receives:

```json
{
  "_target_file": "/repo/specs/proposal.md",
  "mode": "main",
  "role": "test-designer",
  "round": 3,
  "source": [{"path": "source/proposal.md"}],
  "result": [{"path": "result/proposal.md"}],
  "edit_marker_style": "simple",
  "concerns": [
    {
      "group": "review_notes",
      "writer": "review.validator",
      "section_h1_title": "Review notes",
      "content": "- The failure path is undefined for a partial write."
    }
  ]
}
```

The request a section writer receives (`terminal`; a `validation` one is identical but for `mode`):

```json
{
  "_target_file": "/repo/specs/proposal.md",
  "mode": "terminal",
  "role": "router",
  "round": 3,
  "expert": "spec.asset-coordinator",
  "section_id": "routing",
  "section": "Routing",
  "position": "bottom",
  "source": [{"path": "source/proposal.md"}],
  "result": [{"path": "result/routing.md"}],
  "edit_marker_style": "simple"
}
```
