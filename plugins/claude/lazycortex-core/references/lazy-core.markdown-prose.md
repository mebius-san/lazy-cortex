---
description: Markdown prose conventions for any document a writer produces — template section comments, bare `#` tokens, hard-wraps, figures, term links, formulas, headings, links.
routine_protocol_candidate: true
---
# Markdown: prose

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This part owns the prose of any markdown document a writer produces, human-driven skill or dispatched expert.

## Template section comments

**Template section comments are documentation, not text.** A shipped document template explains each section with an HTML comment (`<!-- … -->`) directly under its heading. Those comments are never rendered as text, never rewritten, and never deleted — a writer composes the section's content on the lines below the comment and leaves it standing; a section holding only its comment reads as empty. A comment that opens with `Optional.` marks a section the writer may drop whole — heading and comment together — when the document has nothing to say there; a section without that word stays in the document, empty or filled.

## Bare `#` tokens

Any `#` followed by letters, digits, `_`, `-`, or `/` is indexed as a tag by the vault and appears in its tag pane. Write incidental ones in backticks — hex colours (`` `#93c5fd` ``), issue and commit numbers (`` `#5` ``), a tag literal quoted inside prose (`` `#review/ready` ``), reference codes. A run of consecutive numbers is wrapped whole (`` `#10/#11/#12` ``), not one by one — per-token backticks shred the line. Markdown headings and `#` inside fences are unaffected.

Angle-bracket placeholders go in backticks for the same reason: markdown passes raw HTML through, so `<slug>` or `<test name>` written bare is read as an opening tag — the text disappears in reading view and renders as markup in the editor. Inside fenced blocks it is already inert.

An intentional tag is written bare. This rule is about accidental tokens — a `#` that reached the text as part of a number, a colour, a code, a quotation. When the author does mean a tag in that spot, they write it as is and it indexes. Backticks say "this is not a tag"; their absence says "this is one".

## Hard-wraps in prose

Do not hard-wrap paragraph prose at any character width. One paragraph is one line. Obsidian (and every common markdown renderer) soft-wraps by viewport. Hard-wraps inside paragraphs do nothing useful and pollute diffs.

This applies to:
- Authored doc bodies (design.md, plan.md, tech.md, bug.md, request files, …).
- History entries.
- Callout bodies.
- Any other markdown prose the expert writes.

Lists, code blocks, frontmatter, and headings follow normal markdown rules (line breaks are syntactically meaningful there).

## Figures

How a diagram gets into a markdown document — one mechanism for every writer, human-driven skill or dispatched expert. When a section deserves a picture and what it shows belong to whoever writes it; this section owns only the HOW.

- **Drawing goes through `lazycortex-diagram:lazy-diagram.draw`** (the `Skill` tool), never by composing a mermaid or ASCII fence by hand. Required parameters: `target_file` (the document being written — for a dispatched expert that writes into `result/`, that result copy is the target; the applied file arrives with the fence), `anchor_section` (an EXISTING `##`/`###` heading — the drawer never invents headings), `kind`, `format="mermaid"`, and `request=` one sentence of what the picture depicts followed by `facts:` naming the actors, steps, and decision points the host section's prose just established.
- **Re-conforming an existing fence** is `lazycortex-diagram:lazy-diagram.fix`, not a redraw and never a hand edit. A drawer fence is recognisable by the init directive on its first line; a fence without one was composed by hand and should be redrawn through the skill.
- **When the skill is absent** (the diagram plugin is not installed, or the drawing skill is not in the listing): write prose and say nothing about it — the absence is a configuration fact for install/doctor tooling, never something a document reports or works around by hand-drawing a fence.

## Terms

How a term of the repository's terms dictionary appears in a markdown document — one mechanism for every writer of a document's prose, human-driven skill or dispatched expert. Which word names a concept belongs to whoever writes; this section owns only how that word is written once it is a term.

- **A term is a link on every use.** Each use of a dictionary term in the document's prose is a wikilink to the term's file, `[[<dir>/<stem>|<text>]]`, where `<dir>/<stem>` is the file's path without `.md` and `<text>` is the term in the form the sentence needs (§ Links) — the first use and every later one alike. `<dir>` is the dictionary directory exactly as its scope names it, from the repository root and without a trailing `/` — never an absolute path and never a path relative to the document: only a target that starts with that `<dir>/` is recognised as a term link. Inside a table cell the separator is escaped, `[[<dir>/<stem>\|<text>]]`, so the link does not split the cell. A link stands on one line; a term broken across a line break is written whole on one line first.
- **The target comes from `lazycortex-wiki:lazy-wiki.terms`** (the `Skill` tool), never from guessing a file name: it returns a term's link target, and given the document's path it lists every term of the scope that serves the document with its target. A term the dictionary does not carry yet has no file; its target is `<dir>/<stem>` with the stem built from the term by the dictionary's file-name rule: bring the term to its composed Unicode form (NFC); replace each of `/ \ : * ? " < > | # ^ [ ]` and each control character below U+0020 that is not whitespace, together with the whitespace around it, by one hyphen; shrink every whitespace run to one space; cut dots, hyphens and spaces from both ends; when the part before the first dot, trailing spaces aside, is a Windows device name (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, in any letter case), append `-term` to that part. `Lazy-Watch: skip` becomes `Lazy-Watch-skip`, `.logs/tokens.jsonl` becomes `logs-tokens.jsonl`.
- **A new term is linked from its first use.** A concept the document introduces links to the term's future file from its first use on, every later use alike. Such a link stays unresolved until the dictionary's curator enters the term — an unresolved term link is that mark, not a broken link, and is never removed to make the document look clean.
- **The document carries no section of term definitions.** No glossary and no `## Terms` list: a definition lives in the term's file, and the document links to it.
- **Where a term link is never placed** — a heading and the title line of a callout, whose text is the anchor a `[[document#Heading]]` link points at; a checkbox line, where a changed line reads as a fresh tick; inline code and fenced blocks; HTML comments; the text of a markdown link, the inside of another wikilink, and a bare URL; the frontmatter; and a section owned by a `#protected/<owner>/<region>` tag. A term there stays plain text. Nor is a link placed on a part of a hyphenated compound, joined by a hyphen in any of its forms, a soft hyphen included: in `runtime-daemon` the word `daemon` stays plain, while a term whose own name carries the hyphen is linked whole. A dash (en dash, em dash, minus sign) is not a join.
- **Documents that take no term links at all.** A folder note — a note whose file name equals its folder's name and whose frontmatter has no `spec_doc_type` — carries none: it stands for its folder. A document the dictionary's scope keeps verbatim carries none either, an operator's request being the usual case: the lookup skill, asked about such a document, answers that it takes no term links and returns no link target. Whoever writes or edits either of the two writes terms as plain text there, and the next rule does not apply to it. A spec document in a folder of its own name carries a `spec_doc_type`, so it is no folder note and takes links as usual.
- **Whoever writes or edits a document's prose brings every term use in it to this form**, text the edit did not change included; a link placed or retargeted that way earns no edit marker (`lazy-core.markdown-edit-markers` § No link-only markers). An agent that owns only one block of a document — a See-also section, a history line — writes its own block and is not bound for the rest of the document.
- **When the lookup skill is absent** (the wiki plugin is not installed, or the skill is not in the listing) **or answers that no dictionary serves the document**: write terms as plain text and place no term link. The document is not defective for it — the absence is a configuration fact for install/doctor tooling, never something a document reports or works around by guessing targets.

## Formulas

Mathematical formulas in markdown documents are written in Obsidian-compatible LaTeX — `$...$` inline, `$$...$$` for display blocks (e.g. `$P = 1 / (1 + \exp(-x))$`, `$r \in [-1, 1]$`). Plain-text math in prose is the fallback only where a formula is a passing mention, not the content. This is the markdown-side half of a split convention: source code bans LaTeX in docstrings and comments outright — plain prose with backticked identifiers there; the markdown layer is where math renders, so it is where math markup belongs.

## Headings

- The doc's H1 is its title — at most one per file, at the top of the body (after frontmatter).
- Section headings use H2 (`##`); sub-sections H3; nesting deeper than H3 is allowed when the parent section's structure demands it.
- No trailing punctuation on headings.

## Links

Wikilinks (`[[target|display]]`) for vault-internal references — they survive moves. Regular markdown links (`[text](url)`) for external URLs.

A link's display text is the target's own name, untranslated (`[[…/vision|vision]]`, `[[…/decisions#D-007 — thesis|D-007]]`), in the grammatical form the sentence needs: where the language inflects, the name takes the case and number its place in the sentence asks for. Never a translated word and never a sentence fragment — the display text is the name and nothing around it. The rule holds for every link, a term link (§ Terms) included.
