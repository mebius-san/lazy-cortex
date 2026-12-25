---
chapter_type: block
summary: "File skeletons that start every new page, Jinja template, fragment and stylesheet from the markup canon's structure."
no_diagram: false
diagram_spec:
  anchor: "Which skeleton a new file starts from"
  request: "Decision tree: a new file's path decides its skeleton. A path under partials/ gets the fragment skeleton; a template extension (.html.j2, .html.jinja, .html.jinja2) or an .html under a templates/ directory gets the Jinja skeleton; any other .html or .htm gets the page skeleton; a .css file gets the stylesheet skeleton. The more specific pattern wins."
source_skills:
  - html/fragment-template.html
  - html/jinja-template.html
  - html/markup-template.html
  - html/scaffold.entries.json
  - html/stylesheet-template.css
last_regen: 2026-12-25
source_sha: cee258d2e21ce920d5256ba991e469d7adb16d58
surface_sha: 852af9a33854c62a34ef9f3cbc96ca78a8e28472f48164fbe5fb6b0422090aa2
---
# Start new markup from the canon's skeletons

A new HTML page, Jinja template or stylesheet is easiest to get right at the first keystroke. This block gives every new file a starting skeleton that already follows the markup canon: indentation, element and template order, purpose comments, and the naming rules for classes, ids and template names. You do not pick the skeleton by hand. `/lazy-html.install` syncs the files into your project and registers them, and from then on a new file is composed from the one that matches its path.

## What's in this block

**`markup-template.html`** is a complete plain page. It carries the doctype, `<html lang>`, a `<head>` in the canon's order (charset, viewport, title, stylesheet), and a `<body>` with a header and a main area, each opened by a lowercase purpose comment. Use it for any `.html` or `.htm` page that has no template tags.

**`jinja-template.html`** is a Jinja template in the order the canon requires: `extends`, then `import`, then `set` constants, then macros, then blocks. Every `endblock` and `endmacro` names what it closes, comments use the template comment syntax so they never reach the browser, and the loop variable is named after its item. It applies to the template extensions (`.html.j2`, `.html.jinja`, `.html.jinja2`) and to any `.html` file under a `templates/` directory.

**`fragment-template.html`** is a template fragment: one root construct, no doctype, `html`, `head` or `body`. It applies to any `.html` file under a `partials/` directory. Its notes also remind you to record an id or data attribute that a script or another template relies on in a `Contract:` block above the element.

**`stylesheet-template.css`** is a stylesheet in the canon's order: the root rule with named custom properties first, then base rules, then components. Colour literals appear only in the custom-property declarations, and each group of rules opens with a purpose comment. It applies to every `.css` file.

**`scaffold.entries.json`** is the registration list that ties each skeleton to the path patterns above. You never edit it: it is how install tells `lazy-core.scaffold` which skeleton belongs to which path.

Each skeleton ends with an authoring-notes comment that summarises the rules that matter most for that file kind. The notes are marked "delete before saving" — remove them once you have read them, and keep the rest of the structure.

## How they work together

The skeletons are synced into `.claude/templates/html/` of your project when you run `/lazy-html.install`, and the registration entries are added to the scaffold registry in the same pass. Re-running install refreshes both, so a plugin update that improves a skeleton reaches you the same way. If the sync or the registration drifts, `/lazy-html.audit` reports it among its checks on the scaffold registry and names the repair, which is a re-run of install.

When you ask Claude to create a new file whose path matches a registered pattern, it reads the matching skeleton first and starts from it instead of composing the file from memory. When several patterns match one path, the most specific one wins: a `.html` file under `partials/` starts from the fragment skeleton and not from the plain page, and an `.html` file under `templates/` starts from the Jinja skeleton.

Starting from a skeleton does not replace the check. Finish the new file as you would any other: run `chk-html` on it, or let the edit hook report findings after the write, and use `/lazy-html.check-style` after a batch of edits. The skeleton gets the structure right; the checker confirms the content you added to it still follows the canon. The exception is the spec catalog in the project root (`specs/`, unless your project names another directory for it): install leaves it out of the check, so a mockup you create there still starts from a skeleton but is not checked.

The skeletons are deliberately small. Replace the placeholder titles, class names, entries and values with your own, and delete what the page does not need. Per-project additions to the canon belong in the overlay guidelines, not in the skeletons themselves.

## Where this fits

The skeletons encode the same rules the `discipline` block describes, and the `checkers` block enforces them. `install-and-audit` is what puts the skeletons into your project and verifies the registration.

## Which skeleton a new file starts from

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  underPartials{"Path under partials/?"}
  hasTemplateExt{"Extension .html.j2, .html.jinja or .html.jinja2?"}
  isHtmlUnderTemplates{"An .html under a templates/ directory?"}
  isHtmlOrHtm{"Any other .html or .htm?"}
  isCss{"A .css file?"}

  fragmentSkeleton["Outcome: fragment skeleton"]
  jinjaSkeleton["Outcome: Jinja skeleton"]
  pageSkeleton["Outcome: page skeleton"]
  stylesheetSkeleton["Outcome: stylesheet skeleton"]
  noSkeleton["Outcome: no skeleton from this rule"]

  underPartials -->|yes| fragmentSkeleton
  underPartials -->|no| hasTemplateExt
  hasTemplateExt -->|yes| jinjaSkeleton
  hasTemplateExt -->|no| isHtmlUnderTemplates
  isHtmlUnderTemplates -->|yes| jinjaSkeleton
  isHtmlUnderTemplates -->|no| isHtmlOrHtm
  isHtmlOrHtm -->|yes| pageSkeleton
  isHtmlOrHtm -->|no| isCss
  isCss -->|yes| stylesheetSkeleton
  isCss -->|no| noSkeleton

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class underPartials guard
  class hasTemplateExt guard
  class isHtmlUnderTemplates guard
  class isHtmlOrHtm guard
  class isCss guard
  class fragmentSkeleton success
  class jinjaSkeleton success
  class pageSkeleton success
  class stylesheetSkeleton success
  class noSkeleton error
```

## See also

- The `install-and-audit` block, for how install syncs and registers the skeletons.
- The `discipline` block, for the rules the skeletons follow.
- The `checkers` block, for checking a file you built from a skeleton.
