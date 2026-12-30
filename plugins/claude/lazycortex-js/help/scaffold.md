---
chapter_type: block
summary: "Canonical skeletons for JavaScript source, test and index files, so every new file Claude writes starts from the project's style."
diagram_spec:
  anchor: "Which template answers which file"
  request: "Decision tree: a new JavaScript file is about to be written. If it is named index.js, the index template applies. Otherwise, if it matches *.test.js or *.test.mjs, the test template applies. Otherwise, if it is a .js or .mjs file, the source template applies. A .cjs file has no template."
source_skills:
  - js/index-template.js
  - js/js-template.js
  - js/scaffold.entries.json
  - js/test-template.test.js.template
last_regen: 2026-12-30
source_sha: 66a521c0084cf75317c2ba71834294c340455cfd
surface_sha: 9753fdafc4bd21130e67078ece67390741b3f682365a1b01ea6ee66258484834
code_sha: c1df2b54dd5513c47a2fa8952d4899cca4a33a580717cd2bf770927165557b55
---
# Canonical JavaScript file skeletons

A new JavaScript file written from memory drifts from the project's style in small ways: the import blocks come in the wrong order, a documentation block is missing, a test lacks its purpose comments. This block removes that drift at the source. When Claude composes a new `.js` or `.mjs` file in your project, it first reads a skeleton that already follows the discipline and starts from that, instead of improvising the layout.

You do nothing to use it beyond running `/lazy-js.install`. The install copies the skeletons into your project and registers which file names each one answers; from then on a new file whose path matches gets its skeleton automatically.

## What's in this block

**The source-file template (`js-template.js`).** The skeleton for a regular source file. It lays out the five import blocks in their fixed order, after the project's copyright header when it has one: Node built-ins (with the `node:` prefix), third-party packages, project imports from other directories through their `index.js`, imports from the file's own directory, and last a single documentation comment of `@import` tags for type-only imports. Below the imports it shows a documented module-level constant, then a class with documented private fields, a constructor that takes its optional settings as a destructured options object, and a documented getter. Placeholders in angle brackets mark every sentence you have to write. The authoring comment at the top reminds you that a file defining classes carries no module documentation block, because each class documents itself.

**The test-file template (`test-template.test.js.template`).** The skeleton for a `*.test.js` or `*.test.mjs` file. It opens with the `node:assert/strict` and `node:test` imports, shows a documented helper that builds test data and registers its own cleanup through the test context, then one `describe` titled with the class under test and one `test` inside it. Every `describe` and every `test` has a comment line above it, and every assertion carries a message. The class under test is imported by its full relative specifier in a block of its own.

**The index-file template (`index-template.js`).** The skeleton for a directory's `index.js`. It opens with a module documentation block that states what the package is for without listing its members by name, followed by re-export lines and nothing else. You uncomment one re-export per submodule, core functionality first. Its authoring comment sits below the module documentation block, not above it, and the project's copyright header, when it has one, goes above that block.

**The registration list (`scaffold.entries.json`).** The small manifest that says which template answers which file names: the source template answers `**/*.js` and `**/*.mjs`, the test template answers `**/*.test.js` and `**/*.test.mjs`, and the index template answers `**/index.js`. `/lazy-js.install` reads it to register the templates; you never edit it.

## How they work together

The three templates cover the three shapes of file a JavaScript project has, and the registration list decides which one applies. A file such as `index.js` or `parser.test.js` also matches the broad source pattern, so the narrower pattern wins: an `index.js` gets the index skeleton, a `*.test.js` file gets the test skeleton, and every other `.js` or `.mjs` file gets the source skeleton.

The flow is the same each time:

1. You run `/lazy-js.install`. It copies the templates into `.claude/templates/js/` and registers them in the project's scaffold registry. Re-running the install syncs them again, so a plugin update reaches your project the same way.
2. You ask Claude for a new file, or Claude decides it needs one. Before writing, it reads the template that matches the path.
3. Claude replaces every angle-bracket placeholder with real content and deletes the authoring comment block. In the source and test skeletons that comment is at the top of the file. In the index skeleton it sits below the module documentation block, and that block stays. In a source file, Claude also removes every import line it does not need.

Each template's authoring comment names the guideline section it encodes, so the skeleton and the canon stay tied together. Your own project rules still apply on top: the skeletons are the canon's shape, and a project overlay under `docs/guidelines/js/` overrides the canon where the two disagree.

A scaffolded file is not exempt from checking. Once the placeholders are filled, the usual `chk-js` gate and the review phase judge it like any other file. Do not count on the gate to catch a leftover angle-bracket placeholder: a file is finished only when every placeholder is filled and the authoring comment is gone.

## Where this fits

- The skeletons encode the same rules the **discipline** block states: import organisation, documentation blocks, the test file pattern. The templates show the shape; the rules explain it.
- The **checkers** block verifies the result. Starting from a template makes the first run of `chk-js` cleaner, but the gate is what proves it.
- The documentation-block and test-writing agents in the **agents** block fill in the documentation and tests of a scaffolded file; the template gives them the layout to work in.

There is no template for a `.cjs` file. A CommonJS file exists only where a tool forces one, and it has no canon module structure, so a new `.cjs` file starts without a skeleton.

## Which template answers which file

```mermaid
%%{init: {'themeVariables':{'lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart TD
  isIndexFile{"Is it named index.js?"}
  isTestFile{"Does it match *.test.js or *.test.mjs?"}
  isSourceFile{"Is it a .js or .mjs file?"}

  indexTemplate["Outcome: index template"]
  testTemplate["Outcome: test template"]
  sourceTemplate["Outcome: source template"]
  noTemplate["Outcome: no template (.cjs file)"]

  isIndexFile -->|yes| indexTemplate
  isIndexFile -->|no| isTestFile
  isTestFile -->|yes| testTemplate
  isTestFile -->|no| isSourceFile
  isSourceFile -->|yes| sourceTemplate
  isSourceFile -->|no| noTemplate

  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class isIndexFile guard
  class isTestFile guard
  class isSourceFile guard
  class indexTemplate success
  class testTemplate success
  class sourceTemplate success
  class noTemplate error
```
