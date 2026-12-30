---
description: Entry point for the data-file standards shipped by lazycortex-data — YAML, JSON, JSONC, JSON5, JSON Lines and TOML — split into topic-focused sub-references.
---
# Data File Guidelines — Index

This document is the entry point for the data-file standards shipped by `lazycortex-data`. One canon covers every data file a project keeps: YAML (`.yaml`, `.yml`), JSON (`.json`), JSONC (`.jsonc`), JSON5 (`.json5`), JSON Lines (`.jsonl`) and TOML (`.toml`). A `.json` file is strict JSON; a file that needs comments is written as JSONC or JSON5 and carries that extension.

## Sub-files

| File | Purpose |
|---|---|
| `lazy-data.yaml-guidelines.md` | Layout, structure and the rules of YAML files. |
| `lazy-data.json-guidelines.md` | Layout, structure and the rules of JSON, JSONC, JSON5 and JSON Lines files. |
| `lazy-data.toml-guidelines.md` | Layout, structure and the rules of TOML files. |
| `lazy-data.comment-guidelines.md` | Purpose comments, marker comments, waivers, and `Contract:` / `Domain(…):` knowledge blocks in the formats that have comments. |
| `lazy-data.checking-guidelines.md` | The `chk-data` runner, its phases, the verification order, configuration and waivers. |

## How to use

- **Writing or changing a YAML file**: read `lazy-data.yaml-guidelines.md` and `lazy-data.comment-guidelines.md`.
- **Writing or changing a JSON, JSONC, JSON5 or JSON Lines file**: read `lazy-data.json-guidelines.md`; for JSONC and JSON5 also `lazy-data.comment-guidelines.md`.
- **Writing or changing a TOML file**: read `lazy-data.toml-guidelines.md` and `lazy-data.comment-guidelines.md`.
- **Running checks**: read `lazy-data.checking-guidelines.md`.
- **Reviewing data files**: read the first four files.

## Project overlays

A project refines the canon in `docs/guidelines/data/yaml_guidelines.md`, `docs/guidelines/data/json_guidelines.md` and `docs/guidelines/data/toml_guidelines.md`. An overlay is read after the canon file it refines and overrides it on conflict. An overlay never switches a check off: that is configuration, and it needs the operator's approval (see `lazy-data.checking-guidelines.md`). An overlay section may open with `<!-- when: … -->`, which names the case the section is needed in, and with `<!-- overrides: … -->`, which names the canon heading it changes when its own heading differs. Both markers are defined in `lazycortex-core:lazy-core.guidelines-contract`.

## Boundaries

- Values are data. The canon governs layout, structure, comments and the names of keys, never what a value says.
- What a key means and which keys a file must hold belong to the program that reads the file and to its schema, not to this canon.
