---
chapter_type: block
summary: "How the plugin lets the wiki's domain tooling read Contract and Domain knowledge blocks out of HTML, Jinja template and CSS comments."
diagram_spec:
  anchor: "How a markup file is read"
  request: "Flow of one knowledge-blocks request: files and marker headers in, path guard, decode, parse or loose read, comment runs opened by headers, one block entry with symbol and owner digest per run, JSON answer out"
source_skills:
  - lazycortex-html
  - html_blocks.py
last_regen: 2026-12-30
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 75722c23877ff9d38619195405c2725e119203bbf28f1366e5e44b3ee8b1e07b
code_sha: c5a13c9929f089ae86dd8f89fbd03481907eeb035e0fb9b9fba672d54ebbb256
---

# Knowledge

Some of what a page or stylesheet means cannot be seen in its tags: a rule of the product a screen implements, or a promise that a test or a script builds on. You record that knowledge in a comment above the markup it describes, as a `Domain(<group>):` block or a `Contract:` block. This block of the plugin is what lets the rest of LazyCortex find those comments. The plugin acts as the language provider for HTML and CSS: it reads your markup, collects the knowledge blocks, and ties each one to the element, template block, macro or CSS rule it describes. The wiki's domain tooling then treats a template the same way it treats a Python file, without parsing markup itself.

You do not run this block by hand in everyday work. It runs when a consumer such as the wiki's domain tooling asks the plugin about a set of files.

## What's in this block

**The plugin command line.** The plugin ships one command-line entry point with six subcommands: `knowledge-blocks`, `changed-files`, `drop-settings-section`, `rewrite-overlay-stubs`, `config-get` and `exclude-spec-catalog`. Run with no arguments or with a help flag, it prints its usage text. An unknown subcommand prints that text to the error stream and exits with code 2. It is a Python file, so you run it through your interpreter and never as a bare command name: `"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> knowledge-blocks`. This block is about the first subcommand. `changed-files` and `config-get` belong to the checker side and are covered with the `checkers` block; `config-get` prints the settings the `hcf` checker runs on, read from the nearest `project.toml`, with the checker's own defaults for absent keys, so an agent reads a setting through the command instead of opening the file. Three others, `drop-settings-section`, `rewrite-overlay-stubs` and `exclude-spec-catalog`, are upkeep helpers for state an earlier plugin version left behind (an old `html` section in the project settings file, the overlay stubs an earlier install wrote, and a checker `exclude` list that does not yet name the project's spec catalog); the update and install flow runs them, so you do not call them by hand for knowledge blocks.

**The `knowledge-blocks` reader.** This is the language provider itself. It takes one request on standard input and prints one answer as a single line of JSON; an optional `--cwd` argument names a directory whose checkout root the request's paths are relative to. The request names the files to scan, as paths relative to the repository root, and the header pattern of each marker that opens a block. For every file it returns the blocks it found. The reader is standard-library Python and needs no extra install.

## How they work together

### What counts as a block

A block starts at a comment line that matches one of the requested marker headers, such as the line that reads `Domain(shop.checkout):` or `Contract:`. It continues over the comment lines directly below it. It ends at the first line that is not a comment line, or at the next line that opens another block. Three details follow from this:

- Adjacent lines of separate comments form one run, even when the comments are of different kinds. The reader recognises `<!-- -->` in a plain page, `{# #}` in a template and `/* */` in a stylesheet or a `<style>` element.
- A blank line between two comments separates two runs. This matches the canon's rule that a knowledge block is set apart from other comments by a blank line.
- Comment lines that no header opened belong to no block and are not reported.

A line counts as a comment line only when it holds nothing but comment text and whitespace. A line that a comment shares with markup or CSS is therefore not read as a block line. In a comment that runs over several lines, the other lines are still read.

### What a block describes

Where you put the comment decides which markup the block is tied to:

- Inside a named `{% block %}` or a `{% macro %}`, the block describes that whole construct, wherever in it the comment sits. When they nest, the innermost one counts.
- Outside them, it describes the next construct at the same level of nesting, such as an element, a template statement, a CSS rule or a style declaration.
- When nothing follows at that level, it describes the construct that holds it, and at the top level of the file, the whole file.

A block that spans several comments is placed by its last one.

### What each block carries

For every block the answer gives the marker it matched, the line of its header, the text of its lines, and two facts about the construct the block describes:

- **The symbol.** For a template, this is the dotted name built from the named `{% block %}` blocks and `{% macro %}` macros around the comment, outermost first. A comment inside a macro therefore has a symbol even when no `{% block %}` surrounds it. The symbol is empty for a stylesheet, for a comment outside every named block and macro, and for a file that cannot be parsed.
- **The owner digest.** A hash of the construct the block describes. The wiki's tooling uses it to notice when the described markup changed while the comment stayed as it was. The digest ignores re-indentation outside text that keeps its whitespace, comment edits, a change of line position, and edits outside the described construct. It changes when a tag, an attribute, a text, a template construct or a style declaration inside the construct changes. For a file that cannot be parsed, the digest covers the whole text.

### What happens to a file the reader cannot fully handle

One bad file never fails the request. Each requested file gets its own entry, and the entry says what state the file was in:

- **Readable and parsed.** The normal case, with blocks, symbols and per-construct digests.
- **Readable but not parsed.** A file whose markup does not parse is still read for its comments. Its blocks are reported with no symbol and with the digest of the whole text, and the entry is marked as not parsed.
- **Not readable.** A file that is missing, is not valid UTF-8, or holds null characters, as a UTF-16 file does, is reported as not readable with no blocks. When the bytes are damaged but still mostly text, the entry lists the marker headers found around the damage. When the reader cannot know what the file holds, that list is absent rather than empty, so the caller can tell a file that names nothing from one that may hold anything.
- **Outside the repository.** An absolute path, or one that climbs out of the repository root with `..`, is never opened. Its entry is reported as not readable.

Only a request that cannot be answered as a whole fails: input that is not JSON, a request that is not an object, a file list that is not a list of strings, a marker map that is not a map of strings, or a header pattern that does not compile. In that case the command exits with code 1 and the answer carries an error text in place of the files. A request that can be answered exits with code 0, whatever state each file is in.

### Where you meet it

You meet this block through its effects. After you write `Domain(…):` blocks next to your templates, with the `lazy-html.domain-writer` agent, the wiki's domain tooling can pick them up and publish them alongside the knowledge written in code. A `Contract:` block written with the `lazy-html.contract-writer` agent is read the same way. Both agents are described in the `agents` block, and the comment rules they follow are described in the `discipline` block.

To make a block readable by this provider, follow the comment canon: put it in the comment syntax the file takes, keep it on lines of its own, and set it apart with a blank line. Place it above the element, template block or CSS rule it describes, or inside the named block or macro it describes. A block in the wrong place is still found by its header, but it is tied to the wrong construct. The `hcf` phase of `chk-html` reports misplaced comments.

## Where this fits

The `discipline` block defines the knowledge-block syntax and the group names that `Domain(…):` blocks use. The `agents` block writes the blocks. This block is the reader at the other end: it is what makes those comments usable outside the file they live in. If a block you wrote never shows up in the domain tooling, check first that its header line is spelled as the canon requires and that no markup or CSS shares that line.

## How a markup file is read

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  requestIn["Files and marker headers in"]
  pathGuard{"Path allowed?"}
  rejectPath["Reject path"]
  decodeFile["Decode file"]
  parseGuard{"File parses?"}
  parseFile["Parse file"]
  looseRead["Loose read"]
  openRuns["Open comment runs at headers"]
  buildEntry["One block entry per run with symbol and owner digest"]
  jsonAnswer["JSON answer out"]

  requestIn -->|check path| pathGuard
  pathGuard -->|allowed| decodeFile
  pathGuard -->|refused| rejectPath
  decodeFile -->|decoded text| parseGuard
  parseGuard -->|parses| parseFile
  parseGuard -->|fails| looseRead
  parseFile -->|comments found| openRuns
  looseRead -->|comments found| openRuns
  openRuns -->|one run each| buildEntry
  buildEntry -->|collect entries| jsonAnswer

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class requestIn entry
  class pathGuard guard
  class parseGuard guard
  class decodeFile action
  class parseFile action
  class looseRead action
  class openRuns action
  class buildEntry action
  class jsonAnswer success
  class rejectPath error
```
