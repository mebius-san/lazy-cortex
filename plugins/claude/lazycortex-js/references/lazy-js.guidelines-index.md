---
description: Entry point for the JavaScript coding standards and conventions shipped by lazycortex-js — splits the guidelines into topic-focused sub-references.
---
# Comprehensive Coding Guidelines — Index

This document is the entry point for the JavaScript coding standards and
conventions shipped by `lazycortex-js`. They cover plain JavaScript — browser
ES modules and Node, no TypeScript sources, no bundler. The guidelines are
split into topic-focused files.

## Sub-files

| File | Purpose |
|---|---|
| `lazy-js.coding-guidelines.md` | Code style, formatting, naming, imports, class/method design, error handling, async flow, and module-specific patterns. |
| `lazy-js.documenting-guidelines.md` | Documentation-block rules (class, method, accessor, module) with their pattern galleries. |
| `lazy-js.comment-guidelines.md` | Purpose comments and guard clauses, marker comments, contract comments, and Domain comments. |
| `lazy-js.testing-guidelines.md` | Test structure, naming, assertions, coverage. |
| `lazy-js.checking-guidelines.md` | CLI tools, verification order, formatter/type-checker/linter configurations. |

## How to use

- **Writing or modifying code**: read `lazy-js.coding-guidelines.md`.
- **Writing or fixing documentation blocks**: read `lazy-js.documenting-guidelines.md`.
- **Writing comments, or a `Contract:` / `Domain(…):` / other marker block**: read `lazy-js.comment-guidelines.md`.
- **Writing or running tests**: read `lazy-js.testing-guidelines.md`.
- **Running checks and QA tools**: read `lazy-js.checking-guidelines.md`.
- **Reviewing code style**: read `lazy-js.coding-guidelines.md`, `lazy-js.documenting-guidelines.md`, and `lazy-js.comment-guidelines.md`.
- **Finding who enforces a rule**: each file says it in one place — *Checker mapping* and *Enforcement Map* in `lazy-js.coding-guidelines.md`, *Checker Mapping* in the documenting, comment and testing files. A rule those sections give to no checker is judged by the review phase.

## Project overlays

A project adds its own deltas in `docs/guidelines/js/`, one file per canon file it extends: `coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`. An overlay is read after the canon file it extends and overrides it on conflict. It carries only what is specific to the project — a deferred-import library list, an import alias, a directory whose `index.js` a page must not load whole — never a restatement of the canon. An overlay section may open with `<!-- when: … -->`, which names the case the section is needed in, and with `<!-- overrides: … -->`, which names the canon heading it changes when its own heading differs. Both markers are defined in `lazycortex-core:lazy-core.guidelines-contract`.

## Portability notes

These guidelines carry one coding style across languages: they are the
JavaScript form of the conventions `lazycortex-python` ships for Python, so
a reader of both finds the same rule in the same place. A few notes for
readers adopting them in their own project:

- **CLI tool names.** `chk-js`, `tst-js`, `prf-js` and `cfg-js` are the runners this plugin installs into a project's `cli/` folder. A project that declares its own check or test command in its settings uses that command wherever these names appear in `lazy-js.checking-guidelines.md` and `lazy-js.testing-guidelines.md`.
- **Copyright header.** The `Copyright Headers` section in `lazy-js.coding-guidelines.md` describes the shape of a standard header; adapt the owner and license text to match your project's license, or leave the header out when the project has none.
- **Marker comment system.** `TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `guard:`, `limit:`, `Decision:`, `Domain(…):`, `// Contract:`, `// waiver:` are project-wide conventions imported with the rules, spelled the same in every language. The `jscf` phase of `chk-js` checks their shape, and the plugin's `knowledge-blocks` verb hands the `Domain(…):` and `Contract:` blocks to the tooling that publishes them.
- **Type checking.** Types are written in documentation blocks and checked by `tsc` over the plain JavaScript sources; nothing is compiled, and no TypeScript source file is part of a project that follows these guidelines.
