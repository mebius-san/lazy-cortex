---
description: Contract for the scaffold registry — the registry file and its schema, per-plugin manifest SOT, the scaffold primitive with its lookup, install via the scaffold sync-plugin verb, the registry-file write discipline, precedence, and audit invariants.
---
# Scaffold registry contract

The scaffold registry is one JSON file per scope: `<repo-root>/.claude/scaffold.registry.json` for a project, `~/.claude/scaffold.registry.json` for the user. The file is tracked by git. The always-loaded rule `lazy-core.scaffold` carries no registry: it sends the author of a new file to the `scaffold lookup` verb, which reads the files of both scopes. The structure is:

```
plugin-name → (template-path → [globs])
```

Plugin ownership is structural: each plugin owns its own top-level key (the plugin directory name); the reserved key `_local` carries customer-authored entries. There are no comment markers, no out-of-band annotations — the data structure IS the ownership boundary.

## Schema

```json
{
  "<plugin-dir-name | _local>": {
    "<template-path>": ["<glob>", "<glob>"],
    "<template-path>": ["<glob>"]
  }
}
```

- **Top-level key**: either an installed plugin's directory name (e.g. `lazycortex-core`, `lazycortex-diagram`) or the reserved key `_local`. Mixed-case allowed; match the plugin directory name verbatim.
- **Second-level key (template path)**: relative to consumer scope — `.claude/templates/<group>/<artifact>-template.md` (project) or `~/.claude/templates/<group>/...` (user). Never `${CLAUDE_PLUGIN_ROOT}/...` (the variable doesn't resolve outside plugin trees).
- **Third-level value (glob list)**: zero or more strings. Empty list is legal but pointless.

## File layout

The primitive writes the file whole, in one layout: two spaces per nesting level, one key per line, a glob list on its template's line while the line fits the `max_line_length` the repository's `project.toml` sets under `[data.dcf]` (117 when unset) and one glob per line beyond it. Keys and template paths keep their order; a file checked out with CRLF keeps CRLF. Equal content gives equal bytes, so a repeated install leaves the file untouched.

## Template path scheme

- Plugins copy their templates into the consumer's `.claude/templates/<group>/` during install. The plugin's source-tree path (`plugins/claude/<plugin>/templates/<group>/`) is the canonical seed; the consumer copy is what the registry points at.
- `<group>` is plugin-chosen (e.g. `core`, `diagram`, `obsidian`, `specs`). Two plugins SHOULD NOT share a group name — collision means one plugin's templates overwrite the other's during install.

## Manifest — source of truth

Each plugin declares its registry entries in a per-group manifest `plugins/claude/<plugin>/templates/<group>/scaffold.entries.json` (`{ "version": 1, "templates": { "<consumer-path>": [globs] } }`). This is the plugin-side SOT; `group` is derived from the directory, not stored. Full shape: `scaffold.entries-schema.md`. The manifest is read in place at install — never copied to the consumer — and is the input to the primitive's upsert. `lazycortex-core` itself uses a manifest (`templates/core/scaffold.entries.json`) like every other plugin; a scope has no registry file until the first install writes one.

## The primitive

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-core/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

The registry file is owned exclusively by the `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold` CLI (`bin/scaffold_registry.py`). No verb takes a path to the file: every verb takes `--cwd <repo-root>` (default: the checkout the command runs in), and every verb but `lookup` takes `--scope <project|user>` (default `project`; required on `sync-plugin`), from which it derives the file:

- `scaffold upsert --plugin <n> --entries <@file|json>`
- `scaffold remove --plugin <n>`
- `scaffold set-entry --plugin <n> --template <path> --glob <g>...` — one template's globs under one key, written through `upsert`; status `registered`, `unchanged`, `created-and-registered`.
- `scaffold drop-entry --plugin <n> --template <path>` — one template out of one key, the key itself once empty; status `removed-entry`, `removed-plugin`, `not-found` (exit 1).
- `scaffold list` — prints `{"status": "ok", "registry": {…}}`; a scope without the file lists an empty registry; a file that does not parse gives `status: error` with `message`, exit 1.
- `scaffold validate` — prints `{"status": "ok", "findings": […]}`, exit 0.
- `scaffold lookup <path>` — prints the path of the template a new file at `<path>` starts from, or nothing when none applies; exit 0 either way. It reads the registries of both scopes and applies § Precedence in code. A registry that cannot be read and an entry of the wrong shape are passed over; a winning entry whose template file is missing prints nothing, never a less specific glob's template.
- `scaffold sync-plugin --plugin <n> --install-path <path> --scope <project|user>` — the whole install-side sync described in § Install-skill responsibilities.
- `scaffold migrate-block` — moves the `## Registry` block an earlier version kept inside `lazy-core.scaffold.md` into the registry file and replaces the rule with the shipped one. Status `migrated`, `unchanged` (no rule, or a rule without a block), or `error` (the block or the file does not parse — nothing is written). The file wins over the block: the block adds only the keys and templates the file lacks. `lazy-core.install` Step 3 runs it before the rule copy.

Registry writes (`upsert` / `remove` / `set-entry` / `drop-entry` / `sync-plugin`) replace the target key's value and nothing else — every other top-level key (`_local`, sibling plugins) keeps its value and its place, and a new key joins after the others. `upsert` of identical entries is `unchanged`; a missing registry file is created. `_local` is an ordinary key to the primitive — no special-casing.

## Install-skill responsibilities

Every plugin that contributes templates to the registry MUST run the `scaffold sync-plugin` verb from its install skill: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold sync-plugin --plugin <name> --install-path <path> --scope <project|user>`. The verb copies the plugin's templates into the consumer, merges its manifests and upserts its key, and its JSON reply names every copy state and the registry `status` (`registered`, `unchanged`, `created-and-registered`, `none`, `collision`, `error`). Two properties hold because the verb enforces them, not by convention:

1. **A plugin writes only its own files.** A path the registry lists under `_local` is reported `protected` and never compared or overwritten; a shipped namesake confers no claim on it — name equality is not ownership.
2. **Touches no other key** — `_local` and sibling-plugin keys are out of bounds, enforced by the primitive's per-key write.

Install skills MUST NOT hand-roll the upsert (parse / replace / serialize) or write the registry file themselves — that logic lives once, in the primitive. Uninstall skills (when they exist) drop their own key via `scaffold remove --plugin <name> --scope <project|user>` and delete the template files the manifest referenced.

## Customer-authored entries

The reserved top-level key `_local` (underscore prefix) holds customer-authored entries. Install skills MUST NOT touch `_local` (or any non-plugin key the customer adds). The recommended structure:

```json
{
  "_local": {
    ".claude/templates/recipes/recipe-template.md": ["prompts/recipes/*.md"],
    ".claude/templates/runbooks/runbook-template.md": ["docs/runbooks/*.md"]
  }
}
```

A customer may also use any other top-level key that doesn't collide with an installed plugin directory name. `_local` is the conventional landing spot. The shipped `lazy-core.scaffold-local` skill is the safe path to add/remove `_local` entries without hand-editing the file (it has no manifest — `_local` is its own SOT, with the template authored in place).

**A `_local` template gets a group of its own.** `lazy-core.scaffold-local` collects the groups the installed plugins supply — the parent directory of every template path under a non-`_local` key — and refuses an `add` that names one of them, because that directory is re-synced on every install of the plugin that owns it. The refusal names the occupied group and asks for another; it never picks a substitute. `remove` is exempt, so an entry already filed in an occupied group stays removable. The `protected` handling in § Install-skill responsibilities is the safety net behind this refusal, not a licence to skip it.

## Registry-file write discipline (§5a)

- **Any write to the registry file**: only through the `scaffold` verbs (`upsert`, `remove`, `set-entry`, `drop-entry`, `sync-plugin`, `migrate-block`); no skill, agent or other plugin edits the file.
- **Any read by another plugin or a skill**: through `scaffold list`, `scaffold validate` or `scaffold lookup`; an agent without `Bash` reads the file directly, as the rule `lazy-core.scaffold` says.
- **File absent**: the first write creates it.
- **File present but not a JSON object, or carrying a `FAIL` finding**: the write verbs report `error` and leave the file as it is.
- **The rule `lazy-core.scaffold.md`**: an ordinary install-managed mirror, copied like every other rule.

## Precedence & collisions (§7)

When globs from coexisting keys match the same path, resolution (applied by `scaffold lookup`; by the reader itself only when it has no `Bash`) is: **most-specific glob wins** — within a key and across keys, and across the two scopes.

Specificity is a **total order of four steps**, walked in sequence and stopping at the first that separates the two globs:

1. **Wildcard-free path segments** — count the `/`-separated segments that contain no `*` or `?`. More wins. `.claude/rules/*.md` (2) beats `plugins/claude/*/rules/*.md` (1).
2. **Literal characters outside the wildcards** — on a tie, count the characters of the glob that are not `*` or `?`. More wins. `.claude/references/*-schema.md` beats `.claude/references/*.md`.
3. **`_local` over a plugin key** — on a tie, the customer-authored key wins.
4. **The project registry over the user registry** — on a tie, the repository's entry wins.

A `~/`-prefixed glob matches files under the operator's home; any other glob matches files of the repository; a file outside both is reached only by a glob that starts with `**/`.

Globs still equal after step 4 are one glob registered twice under one kind of key; the first in file order wins.

`scaffold validate` reports cross-key glob overlaps as `WARN` (silent shadowing made visible); a plugin-vs-plugin overlap is the stronger signal (types should not collide).

## Validation

`lazy-core.audit` runs `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold validate` against each in-scope registry and maps its findings into the audit glossary. The primitive's deterministic parse enforces:

- **The file parses as a JSON object** — anything else is `parse_error` / `[FAIL]`.
- **Shape** — every top-level value is an object and every template's value is a list; anything else is `bad_shape` / `[FAIL]`.
- **No path drift** — every template-key path must resolve from the registry's containing scope (`.claude/templates/<group>/...` exists; `~/.claude/templates/<group>/...` for global registries). A path that is missing or unreadable on disk surfaces as `missing_template` / `[WARN]`. It never blocks: an author whose file matches that entry's globs writes freely, and no neighbouring template is substituted for the missing one. The check runs only when the caller names the consumer scope, so the in-process validation before a registry write is unaffected.
- **No `${CLAUDE_PLUGIN_ROOT}/...`** in a template path (`plugin_root_var` / `[FAIL]`) — fails because the variable doesn't resolve outside plugin trees.
- **Plugin keys match an installed plugin** — top-level keys other than `_local` SHOULD correspond to a plugin in `~/.claude/plugins/installed_plugins.json`. Orphan keys (plugin uninstalled but registry entry remains) surface as `orphan_key` / `[WARN]` for cleanup. The check runs only when the caller supplies the installed set, and an unreadable installed-plugin record skips it rather than reporting every key as orphaned.
- **No cross-key glob overlap** — two top-level keys matching the same glob surface as `[WARN]` (silent shadowing); see §7 precedence.

Findings surface in `lazy-core.doctor` Phase 3 alongside the rest of the rule-writing-compliance scan.
