---
chapter_type: block
summary: "Build root links from spec documents to the product's code files and resolve product dependencies, so every spec link opens the file it names."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the two skills compose"
  request: "Show how lazy-spec.source-url and lazy-spec.resolve-dependency work: lazy-spec.source-url takes a repo-relative path, returns a root link [name](/path) for a file or the backticked path for a folder; lazy-spec.resolve-dependency classifies an entry as product or external, reads the product record from lazy.settings.json[products] for a product entry and returns a spec wikilink, and returns the spec_url and dev_url of an external entry as-is. Output is a link or a dep record."
source_skills:
  - lazy-spec.resolve-dependency
  - lazy-spec.source-url
source_sha: d675387891318f645dbfcd564820d3d8c2053507
surface_sha: fbacc766d14ab45991b66e74896152a2ba4258a163a6533201b6488bd477f0e1
code_sha: ef42d30cf0937e011d528e59134ef16c0d49db024eed89805a9337b45e3d7803
---
# Source links — root links and dependencies

A product's code lives in the same repository as its spec catalog, so a spec document links to code with a plain in-repo link written from the repository root: `[flip_gate.py](/plugins/claude/lazycortex-specs/bin/flip_gate.py)`. Obsidian opens such a link to a code or markdown file directly. The source-links block keeps every emitter on that one form through two small primitives.

`/lazy-spec.source-url` builds the link: give it a repo-relative path without a leading slash (a path ending in `/`, or one that is a directory in the working tree, counts as a folder) and it returns `[<basename>](/<path>)` for a file, or the path in backticks for a folder. `/lazy-spec.resolve-dependency` turns one entry of a product's `dependencies` array — another product, or an external tool — into a record with a spec link and, for an external tool, its source URL.

Neither skill is meant to be typed on its own. Every `spec.*` skill and agent that writes a code link calls `/lazy-spec.source-url`, and `/lazy-spec.product-config` calls `/lazy-spec.resolve-dependency` when its import scan finds a dependency on another product. You meet their output in your spec documents and in the wizard's questions.

## When you'd use this

- A spec document carries a code link that opens nothing, or a folder link that made Obsidian create an empty note, and you want to know what the right form is.
- `/lazy-spec.audit` reports a root link to a folder, a root link to a missing file, or a link with a line fragment, and you want to fix it by hand. The audit does not report forge links into this repository: the catalog migration rewrites those into root links.
- `/lazy-spec.audit` reports a source link in a document that may not carry one, and you want to know where it belongs.
- You're running `/lazy-spec.product-config` and it asks about dependencies. Knowing the two entry shapes (`product:`, `external:`) helps you answer accurately.

## How it fits together

`/lazy-spec.source-url` is the only place that writes a code link. A link always starts with `/` and is relative to the repository root, never to the document holding it. It points at a file, never at a folder: Obsidian reads a link to a folder as a new note and creates it, so the skill hands back a folder as `` `path/to/folder/` `` text instead. The link always opens the file in the current tree — there is no branch in it and nothing to rewrite after a branch merges. A spec mirror in another repository carries the link as written, and there it does not resolve, because the code is not copied along.

Source links belong in `tech.md` (a product's or the project-wide one), in `code-plan.md` and `test-plan.md`, in the `## Related code / logs` section of a `bug.md`, and in a research report's `## Sources` section or beside the finding that cites the file. Design, vision, use-cases, ui-design and architecture documents describe behaviour and shape and carry no code links.

`/lazy-spec.resolve-dependency` handles the dependency side. A product's `dependencies` array in `lazy.settings.json` accepts two entry shapes. A `product:` entry names another product by compound key; the skill looks it up and returns a wikilink to its design doc — that product's code is in this repository too, so the wikilink is all the navigation the record carries. The record also lists the product's own code locations as `code_paths`, each one a backticked path and never a link, because a link to a folder makes Obsidian create a note there; a design-only product has no `source` and so no `code_paths`. An `external:` entry already has `spec_url` and `dev_url` spelled out — the skill validates that all three fields (`name`, `spec_url`, `dev_url`) are present and returns them as-is, with the spec link as a plain markdown link. The output is always `{kind, spec_link, dev_link?, local_spec_path?, code_paths?}`, with `dev_link` present only for an external tool and `code_paths` present only for a product that has a `source`.

## Common adjustments

**Linking to a file by hand** — write `[<name>](/<repo-relative path>)`. Any display text works; the target must start with `/` and name a file. Do not append a line fragment such as `#L42`, and if the path contains spaces, encode them yourself — the skill passes the path through verbatim and never encodes it.

**Naming a folder** — write its path in backticks, `` `src/chapter/` ``, without a link.

**Adding or editing a product dependency** — run `/lazy-spec.product-config` in edit mode to extend the `dependencies` array. For a product with source code, the wizard scans its imports and asks you `add` or `skip` for each dependency it finds. It adds what you accept to the existing list and removes nothing. It lists third-party packages but does not add them by default. A design-only product gets no scan. A dependency on code of this repository is a `product:` entry naming the product that owns that code. You do not edit the `products` section by hand.

## When resolution stops

- **Malformed dependency entry, or product not found** — each `dependencies` entry must match exactly one of the two shapes, and a `product:` key must be registered. Correct the entry or register the missing product through `/lazy-spec.product-config`. Entries are resolved one per call; the primitive never fetches the links it returns.
- **`lazycortex-core` is not installed** — resolving a `product:` entry needs it, so the skill stops and says so. Install `lazycortex-core`, then run `/lazy-spec.product-config` again.

`/lazy-spec.source-url` refuses nothing and does not check that a file exists; `/lazy-spec.audit` reports a link whose target is missing.

## How the two skills compose

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  callerSourceUrl[lazy-spec.source-url]
  pathKind{File or folder?}
  returnLink[Return root link]
  returnBackticked[Return backticked path]
  callerResolveDep[lazy-spec.resolve-dependency]
  entryType{Entry type?}
  readProducts[Read lazy.settings.json products]
  returnDepRecord[Return dep record]

  callerSourceUrl -->|classifies| pathKind
  pathKind -->|file| returnLink
  pathKind -->|folder| returnBackticked
  callerResolveDep -->|classifies| entryType
  entryType -->|product| readProducts
  readProducts -->|spec wikilink| returnDepRecord
  entryType -->|external| returnDepRecord

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef store fill:#5f3a1e,stroke:#e2904a,color:#fff

  class callerSourceUrl entry
  class callerResolveDep entry
  class pathKind guard
  class entryType guard
  class readProducts store
  class returnLink success
  class returnBackticked success
  class returnDepRecord success
```

## See also

- [install-and-audit](install-and-audit.md) — register products via `/lazy-spec.product-config`, the only writer for the settings this block reads, and run `/lazy-spec.audit`, which reports broken code links.
- [code-sync](code-sync.md) — `/lazy-spec.sync-with-code` is the primary caller of `/lazy-spec.source-url` in normal operation.
- [asset-to-release](walkthroughs/asset-to-release.md) — walkthrough that exercises source-link generation as part of the full gate journey.
