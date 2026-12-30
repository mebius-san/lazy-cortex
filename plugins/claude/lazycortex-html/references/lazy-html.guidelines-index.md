---
description: Entry point for the markup standards shipped by lazycortex-html — HTML, Jinja templates and CSS — split into topic-focused sub-references.
---
# Markup Guidelines — Index

This document is the entry point for the markup standards shipped by `lazycortex-html`. One canon covers a complete HTML page, a Jinja template and a template fragment alike: a page with no template tags is a template that happens to use none. CSS is part of the canon, whether it sits in a `<style>` element or in a file of its own.

## Sub-files

| File | Purpose |
|---|---|
| `lazy-html.markup-guidelines.md` | Layout, structure, naming and the rules of HTML elements and Jinja template tags. |
| `lazy-html.css-guidelines.md` | Layout, structure, naming and the rules of CSS. |
| `lazy-html.comment-guidelines.md` | Purpose comments, marker comments, waivers, and `Contract:` / `Domain(…):` knowledge blocks in markup and CSS comments. |
| `lazy-html.checking-guidelines.md` | The `chk-html` runner, its phases, the verification order, configuration and waivers. |

## How to use

- **Writing or changing an HTML page, a template or a fragment**: read `lazy-html.markup-guidelines.md` and `lazy-html.comment-guidelines.md`.
- **Writing or changing CSS**: read `lazy-html.css-guidelines.md` and `lazy-html.comment-guidelines.md`.
- **Running checks**: read `lazy-html.checking-guidelines.md`.
- **Reviewing markup**: read the first three files.

## Project overlays

A project refines the canon in `docs/guidelines/html/markup_guidelines.md` and `docs/guidelines/html/css_guidelines.md`. An overlay is read after the canon file it refines and overrides it on conflict. An overlay never switches a check off: that is configuration, and it needs the operator's approval (see `lazy-html.checking-guidelines.md`). An overlay section may open with `<!-- when: … -->`, which names the case the section is needed in, and with `<!-- overrides: … -->`, which names the canon heading it changes when its own heading differs. Both markers are defined in `lazycortex-core:lazy-core.guidelines-contract`.

## Boundaries

- The code inside a `<script>` element is JavaScript and follows the JavaScript canon of the project, not this one. This canon governs only where the element sits and how it is indented.
- Visible text and attribute values are data. The canon governs names, structure and comments, never the wording a page shows.
