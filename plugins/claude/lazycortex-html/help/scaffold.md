---
chapter_type: block
summary: "File skeletons that start every new page, Jinja template, fragment and stylesheet from the markup canon's structure."
no_diagram: false
diagram_spec:
  anchor: "Which skeleton a new file starts from"
  request: "Decision tree: a new file's path alone decides its skeleton, never its contents. Check in this order. An .html under a templates/ directory gets the Jinja skeleton, even when it is also under partials/. Any other .html under a partials/ directory gets the fragment skeleton. A file ending .html.j2, .html.jinja or .html.jinja2 gets the Jinja skeleton, even under partials/. Any other .html or .htm, including an .htm under partials/, gets the page skeleton. A .css file, including one under partials/, gets the stylesheet skeleton. The partials/ directory matters only for files ending .html."
source_skills:
  - html/fragment-template.html
  - html/jinja-template.html
  - html/markup-template.html
  - html/scaffold.entries.json
  - html/stylesheet-template.css
last_regen: 2026-12-30
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 852af9a33854c62a34ef9f3cbc96ca78a8e28472f48164fbe5fb6b0422090aa2
code_sha: 37b10f89f1e4a562df9d4a92c28c898e71269f4028f19a853254c828396720bd
---
# Start new markup from the canon's skeletons

A new HTML page, Jinja template or stylesheet is easiest to get right at the first keystroke. This block gives every new file a starting skeleton that already follows the markup canon: indentation, element and template order, purpose comments, and the naming rules for classes, ids and template names. You do not pick the skeleton by hand. `/lazy-html.install` syncs the files into a `.claude/` directory and registers them, and from then on a new file is composed from the one that matches its path.

## What's in this block

**`markup-template.html`** is a complete plain page. It carries the doctype, `<html lang>`, a `<head>` in the canon's order (charset, viewport, title, stylesheet), and a `<body>` with a header and a main area, each opened by a lowercase purpose comment. It applies to every `.htm` file and to every `.html` file that no other pattern claims. The path alone decides this, so a page that contains template tags still starts from this skeleton when it sits outside `templates/` and `partials/`.

**`jinja-template.html`** is a Jinja template in the order the canon requires: `extends`, then `import`, then `set` constants, then macros, then blocks. Every `endblock` and `endmacro` names what it closes, comments use the template comment syntax so they never reach the browser, and the loop variable is named after its item. It applies to the template extensions (`.html.j2`, `.html.jinja`, `.html.jinja2`) and to any `.html` file under a `templates/` directory.

**`fragment-template.html`** is a template fragment: one root construct, no doctype, `html`, `head` or `body`. It applies to `.html` files under a `partials/` directory, except those that are also under a `templates/` directory. Other file types under `partials/` keep the skeleton of their own extension. Its notes also remind you to record an id or data attribute that a script or another template relies on in a `Contract:` block above the element.

**`stylesheet-template.css`** is a stylesheet in the canon's order: the root rule with named custom properties first, then base rules, then components. Colour literals appear only in the custom-property declarations, and each group of rules opens with a purpose comment. It applies to every `.css` file.

**`scaffold.entries.json`** is the registration list that ties each skeleton to the path patterns above. You never edit it: it is how install tells `lazy-core.scaffold` which skeleton belongs to which path.

Each skeleton ends with an authoring-notes comment that summarises the rules that matter most for that file kind. The notes are marked "delete before saving" — remove them once you have read them, and keep the rest of the structure.

## How they work together

When you run `/lazy-html.install`, the skeletons are synced into `.claude/templates/html/` and the registration entries are added to the scaffold registry in the same pass. Where they land follows where the plugin is enabled: in your project's `.claude/` at project scope, and in the `.claude/` of your home directory at user scope. Re-running install refreshes both, so a plugin update that improves a skeleton reaches you the same way. `/lazy-html.audit` checks the registry and the skeleton files in your project's `.claude/`, not the ones in your home directory. When something is missing there, it reports it and names the repair.

When you ask Claude to create a new file whose path matches a registered pattern, it reads the matching skeleton first and starts from it instead of composing the file from memory. When several patterns match one path, the most specific one wins:

1. An `.html` file under `partials/` starts from the fragment skeleton and not from the plain page.
2. An `.html` file under `templates/` starts from the Jinja skeleton, even when it also sits under `partials/`.
3. A `.css`, `.htm`, `.html.j2`, `.html.jinja` or `.html.jinja2` file under `partials/` starts from the stylesheet, page or Jinja skeleton that its extension calls for.

Starting from a skeleton does not replace the check. Finish the new file as you would any other: run `chk-html` on it, or let the edit hook report findings after the write, and use `/lazy-html.check-style` after a batch of edits. The skeleton gets the structure right; the checker confirms the content you added to it still follows the canon.

The spec catalog in the project root is the usual exception. A mockup you create there still starts from a skeleton, but the whole-project check and the edit hook skip the files that the `exclude` list of `[html.hcf]` in `project.toml` covers. Install adds that list with the fixed entry `specs/**`, and only when the list is missing. It does not add a catalog that your project keeps under another name, and it does not extend a list you already have. The `exclude-spec-catalog` migration step, run through `/lazy-core.migrate`, does both: it adds the directory that `spec.vault_root` names, or `specs` when it names none.

The skeletons are deliberately small. Replace the placeholder titles, class names, entries and values with your own, and delete what the page does not need. Per-project additions to the canon belong in the overlay guidelines, not in the skeletons themselves.

## Where this fits

The skeletons encode the same rules the `discipline` block describes, and the `checkers` block enforces them. `install-and-audit` is what puts the skeletons in place and verifies the registration.

## Which skeleton a new file starts from

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  newFilePath["New file path, contents never read"]
  htmlUnderTemplates{".html under templates/, even under partials/ too?"}
  htmlUnderPartials{"Other .html under partials/?"}
  jinjaSuffix{"Ends .html.j2, .html.jinja or .html.jinja2, even under partials/?"}
  remainingExtension{"Which other extension?"}
  jinjaSkeleton["Jinja skeleton"]
  fragmentSkeleton["Fragment skeleton"]
  pageSkeleton["Page skeleton"]
  stylesheetSkeleton["Stylesheet skeleton"]

  newFilePath -->|check first| htmlUnderTemplates
  htmlUnderTemplates -->|yes| jinjaSkeleton
  htmlUnderTemplates -->|no| htmlUnderPartials
  htmlUnderPartials -->|yes| fragmentSkeleton
  htmlUnderPartials -->|no| jinjaSuffix
  jinjaSuffix -->|yes| jinjaSkeleton
  jinjaSuffix -->|no| remainingExtension
  remainingExtension -->|.html or .htm, including .htm under partials/| pageSkeleton
  remainingExtension -->|.css, including under partials/| stylesheetSkeleton

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class newFilePath entry
  class htmlUnderTemplates,htmlUnderPartials,jinjaSuffix,remainingExtension guard
  class jinjaSkeleton,fragmentSkeleton,pageSkeleton,stylesheetSkeleton success
```

## See also

- The `install-and-audit` block, for how install syncs and registers the skeletons.
- The `discipline` block, for the rules the skeletons follow.
- The `checkers` block, for checking a file you built from a skeleton.
