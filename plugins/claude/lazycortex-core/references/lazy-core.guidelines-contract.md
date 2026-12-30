---
description: "Meta-spec for the `provides_guidelines` field of a plugin manifest and the `guidelines-resolve` verb that turns a job role into the guideline files the job reads, and for the cutting of those files into the pieces and the table of contents a job receives."
---
# Guidelines contract

A plugin may declare, in its own manifest, the guideline files each expert role reads in every repository that enables the plugin: a language plugin declares its canon this way, so the canon reaches every job with no per-repository setting. Plugin authors write the declaration; the guideline collectors of other plugins (the spec dispatchers, the review writer dispatch) read it at dispatch time through one core verb, `guidelines-resolve`, which merges the declarations of every enabled plugin with the entries the caller's own settings declare. Both sides rely on one resolution order, one entry grammar and one warning vocabulary, all defined here.

---

## 1. What a guideline declaration is

A declaration is the optional `provides_guidelines` field of a plugin manifest:

```
<plugin>/.claude-plugin/plugin.json
```

It maps a role name to an ordered list of entries. A role is the free-form label a collector derives for a job (`architect`, `developer`, `reviewer`, …); the field names only the roles the plugin has canon for. A plugin without the field, or without a key for the job's role, contributes nothing and produces no warning.

The same entry grammar applies to the `guidelines` lists a caller reads from its own settings (`spec.guidelines`, `products.<key>.guidelines`, `asset_types.<type>.guidelines`), so a settings list may name a plugin's canon by key.

---

## 2. Required structure

### 2.1 Entries

An entry is a string of one of two forms:

- **Reference key** — `<plugin>:<name>`, with exactly one `:`, no `/`, and both halves non-empty. It names `<plugin root>/references/<name>.md` and resolves to that absolute path. The plugin root comes from `plugin_locator.plugin_root(<plugin>, start = <repo>)`, the same four-stage lookup that finds the declaring manifest, so the manifest and the files it names always come from one tree.
- **Repo-relative path** — anything else. A path an enabled plugin provides is checked against the repository root; a path the caller declares is checked against `--base` (the repository root when absent). It stays as written in the answer.

`reference_resolver.resolve` is not used for keys: it has only the env and registry stages, so in a development checkout outside the daemon it would answer from the cached install while the manifest came from the checkout.

### 2.2 Overlay order

A plugin lists each canon file right before the project overlay that refines it: a path entry that directly follows a reference key in a role's list is the overlay of that key's file. The overlay is read after the canon and overrides it on conflict. An overlay path names a file the plugin's install scaffolds in the consumer repository.

### 2.3 Section markers

A guideline file stays whole on disk; a job receives it in pieces, one per section (§ 4). Two optional HTML comments in a section steer the cutting. Each stands on a line of its own, after the section's heading and before its first text.

- `<!-- when: <case> -->` — the case in which the section is needed, in the words of the work and not of the rule: `a function signature does not fit on one line`, not `Multi-line Wrapping`. The table of contents shows it. A section without one is listed by its heading.
- `<!-- overrides: <heading> -->` — in an overlay only: the canon section this overlay section changes, for a section whose own heading differs from the canon's. Where the canon repeats a heading, the link names the enclosing headings too, outermost first, joined by ` > `: `<!-- overrides: Classes > General Rules -->`.

Every section of a canon file that has text of its own carries a `when` marker. A section over about 4 KB is divided by subheadings in the same file, each with its own marker.

---

## 3. Schema

### 3.1 Manifest field

```json
"provides_guidelines": {
  "<role>": [ "<plugin>:<name>", "<repo-relative path>" ]
}
```

The field is an object; each value is a list of strings. Any other shape makes the manifest unusable for this purpose (§ 3.3).

### 3.2 The `guidelines-resolve` verb

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> guidelines-resolve --role <role> [--cwd DIR] [--base DIR]
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> guidelines-resolve --declared-only [--cwd DIR] [--base DIR]
```

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the `installPath` that `~/.claude/plugins/installed_plugins.json` records for `lazycortex-core`, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter: the file carries no exec bit and is not on `PATH`.

- `--cwd` — the directory the job's repository is found from; the repository root is `plugin_locator.query_repo_root(--cwd)`.
- `--base` — the directory the caller's declared paths are relative to, such as a nested settings root; absent means the repository root.
- `--declared-only` — resolve the caller's `declared` entries alone: no enabled plugin's `provides_guidelines` is read, so the answer carries no plugin canon and no `guideline plugin not found` / `guideline manifest unreadable` warning, and `--role` is not needed (ignored when given). A caller uses it for a list whose answer belongs to something other than a role, such as `asset_types.<type>.guidelines`, where a key and a path still resolve under § 2.1.
- stdin — one JSON object carrying the caller's entries in the caller's order:

```json
{
  "declared": [ "<entry>" ]
}
```

- stdout — one JSON line, exit 0:

```json
{
  "paths": [ "<absolute canon path or repo-relative path>" ],
  "warnings": [ "<warning>" ]
}
```

- A missing or empty `--role` without `--declared-only`, or stdin that is not an object whose `declared` is a list of strings, prints the error answer and exits 1:

```json
{
  "paths": null,
  "warnings": [],
  "error": "<why>"
}
```

The Python entry point is `guideline_resolver.resolve_guidelines(repo, role, declared, *, base = None, canon = True)`, returning `(paths, warnings)`; `canon = False` is the `--declared-only` mode, with `role` ignored.

### 3.3 Resolution rules

- **Enablement** — a plugin takes part when the repository's own `enabledPlugins` (`.claude/settings.json`, overridden by `.claude/settings.local.json`) switches it on (`lazy_setup.read_enabled_plugins`). The install registry says where a plugin lives, never whether the repository wants it.
- **Order** — the `provides_guidelines[<role>]` entries of the enabled plugins come first, plugins in name order, then the caller's `declared` entries; with `--declared-only` the `declared` entries alone.
- **No repeats** — an entry listed more than once is kept once, at its first position; an entry both a plugin and the caller declare sits at the plugin's position.
- **Existing files only** — `paths` holds only entries that resolve to an existing file.
- **Warnings, never an abort** — each problem is one warning and the rest still resolves:
  - `guideline not found: <entry>` — a path with no file, a key whose reference file is absent, or a key whose plugin no stage locates;
  - `guideline plugin not found: <plugin>` — an enabled plugin no stage locates;
  - `guideline manifest unreadable: <plugin>` — an enabled plugin whose manifest does not parse, or whose `provides_guidelines` (or its entry list for the role) has the wrong shape.

A caller passes every warning on to the place it already reports a missing guideline path (a dispatch result, a `# History` line).

---

## 4. The pieces a job receives

`dispatch-job` cuts the files named in the payload's `guidelines` while it writes the job directory. Live sessions and the language plugins' own agents read the whole files; nothing here concerns them.

### 4.1 How a file is cut

- A section is a heading of any level with its text up to the next heading of any level. A `#` line inside a code fence or an HTML comment is not a heading. The file's frontmatter belongs to no section.
- A heading with no text of its own and with subheadings gives no piece; its title is named in the pieces under it.
- Text before the first heading is a section of its own when it holds anything but comments. A file without headings is one piece, and so is a file that is not Markdown (`.md`, `.markdown`), such as a schema: its `#` lines are comments, not headings.
- A file with at most one heading and no text besides comments, such as an untouched overlay stub, gives no piece and no line in the table of contents.
- Every section with text of its own lands in exactly one piece.

### 4.2 How an overlay joins its canon

- An overlay section joins the canon section its `overrides` marker names, else the canon section of the same heading. Headings are compared without case, backticks, repeated spaces and a final period. Of several canon sections with that heading, the one whose enclosing headings match the overlay section's closest is taken; no single closest one means no pair.
- An overlay section with no pair of its own follows its enclosing overlay section into that section's piece, unless the canon section there is a first-level one. A section whose own `overrides` marker failed follows nothing. The marker of the text before the first heading holds for that text alone.
- A joined piece holds the canon text, then the project's text under a line saying that the project's text wins on conflict. The pieces of the canon's subsections name the joined piece of the enclosing section.
- Any other overlay section is a piece of its own, marked as the project's. A marker that names no canon section, or several, never loses the section.
- An overlay whose canon is not among the job's guidelines, and any project guideline that is no overlay, is cut the same way, each piece marked as the project's.

### 4.3 What lies in the job

```
<job-dir>/guidelines/index.md          the table of contents
<job-dir>/guidelines/<group>/<NNN>.md  one piece each
```

- `<group>` is the canon's or the project file's name without its `lazy-` prefix and its `guidelines` ending; a repeated name gets a `-2`, `-3` ending.
- `index.md` opens with the instruction on how to use the pieces and names its own absolute path. Under one heading per group it holds one line per piece: the case, or the heading of a section without one, and the path of the piece.
- `request.json` lists `index.md` in `_inputs` under the kind `guidelines`, and the pump puts its text into the expert's first message.
- A job whose guidelines gave no piece carries no `guidelines` directory and no such link.

### 4.4 A file that cannot be cut

- A file that cannot be read as UTF-8 text stays in the payload's `guidelines` by its path, and the dispatch answer carries the warning `guideline not cut: <entry>: <reason>` in `warnings`. When the pieces themselves cannot be written, every entry stays that way.
- The payload's `guidelines` of a queued job holds only such entries; the key is absent when there are none.
- The dispatch goes out in every case. A caller reports `warnings` of the dispatch answer where it reports the warnings of § 3.3; the answer has no `warnings` key when there is nothing to report.

### 4.5 The `guidelines-overlay-check` verb

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> guidelines-overlay-check --plugin <plugin> [--cwd DIR]
```

It answers which `overrides` markers in the overlays of one plugin's canon do not name exactly one canon section; the audits of the language plugins report them. stdout holds one JSON line, exit 0:

```json
{
  "stale": [ { "overlay": "<repo-relative path>", "heading": "<overlay heading>", "names": "<marker text>", "canon": "<plugin>:<name>" } ],
  "warnings": [ "<warning>" ]
}
```

`warnings` names an overlay or a canon file that could not be read, and a plugin or manifest that could not be used, in the wording of § 3.3 or § 4.4. A missing overlay is no finding.

---

## 5. Versioning

The field, the verbs, the markers and the layout of the pieces are versioned with `lazycortex-core`'s `plugin.json`. Adding a role or an entry to a plugin's declaration is backward compatible. Changing the entry grammar, the order, the wire shape or a warning's wording is incompatible: it ships as a new verb or a new field name, and the old one stays until every collector has moved.

---

## 6. Validation expectations

The resolver itself reports every declaration problem at dispatch time, as the warnings in § 3.3. The audits of the language plugins check the `overrides` markers of their overlays through the verb of § 4.5; no audit checks declarations statically yet. The verb's behaviour is pinned by `tests/core/guidelines/test_guideline_resolver.py`, the cutting by `tests/core/guidelines/test_guideline_pieces.py`, both in the authoring repository.
