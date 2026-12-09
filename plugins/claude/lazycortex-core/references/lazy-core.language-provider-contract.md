---
description: "Meta-spec for a language plugin: the `provides_languages` field of its manifest, the `language-providers` core verb that lists the enabled ones, and the `knowledge-blocks` verb every language plugin answers so that no other plugin parses source code."
---
# Language provider contract

A language plugin owns everything that depends on the syntax of one programming or markup language: which files are written in it, where its comments are, which construct a comment belongs to, and how that construct is fingerprinted. Every other plugin stays language-neutral and asks. Language plugin authors implement the declaration and the verb defined here; a consumer plugin (the wiki's domain scanner is the first) finds the providers through one core verb and calls each provider's CLI as a subprocess. Both sides rely on one manifest field, one routing rule and one wire shape, all defined here.

---

## 1. What a language provider is

A language provider is a plugin whose manifest carries the `provides_languages` field:

```
<plugin>/.claude-plugin/plugin.json
```

and whose CLI answers the `knowledge-blocks` verb:

```
<plugin>/bin/<plugin>
```

The CLI file is named after the plugin (`lazycortex-python/bin/lazycortex-python`), is written in Python like every lazycortex CLI, and runs through the interpreter: `"${LAZYCORTEX_PYTHON:-python3}" <plugin root>/bin/<plugin> <verb>`. A provider whose language needs a parser Python does not ship may call an external tool from inside the verb; the caller never learns of it.

A plugin without the field is not a provider, and a consumer never calls it.

---

## 2. Required structure

### 2.1 The declaration

`provides_languages` maps a language name to the file extensions the plugin claims for it. A language name is a lowercase word (`python`, `javascript`, `html`). An extension starts with a dot and is matched against the end of the file name, case-insensitively, so a compound extension (`.html.j2`) is allowed. One plugin may declare several languages.

### 2.2 Routing a file to a provider

A file belongs to the provider that claims the longest extension matching its name. When two enabled plugins claim the same extension, the plugin that comes first in name order takes it and the other claim is reported as a warning. A file no provider claims has no provider: the consumer reports it and treats what the file holds as unknown, never as empty, and never falls back to a parser of its own. The same holds for a file whose provider call failed or returned no entry for it. To bound what such a file may hold, a consumer may search its raw text for its own marker patterns anywhere on a line: that search knows no syntax, so it may name too much and never too little.

### 2.3 What the provider knows and what it does not

The provider knows the language. It does not know what a marker means: the consumer passes the marker headers as patterns, and the provider only finds the comment blocks those patterns open. A provider never hardcodes a marker name, a group name or any other vocabulary of a consumer.

### 2.4 Comment text

The provider returns each comment line as its content: the language's comment decoration is removed (`#`, `//`, the `/*` and `*/` fences, the leading `*` of a block-comment line, `<!--` and `-->`, a template engine's comment fence) together with at most one space after it, and trailing whitespace is dropped. Inside a multi-line comment construct whose inner lines carry no decoration of their own (`<!-- … -->`, `{# … #}`, a `/* … */` without leading stars), the indentation shared by its non-empty inner lines is layout, not content, and is removed as well; a line indented deeper than that keeps the difference. Everything else on the line stays verbatim, including a second-level mark the author wrote on purpose (`# Title` inside a comment stays `# Title`).

Text that merely looks like a comment — inside a string literal, a docstring, a template expression — is not a comment and is never returned.

### 2.5 Blocks

A comment line is a source line that holds a comment and nothing else; a comment that follows code on its line opens no block and extends none. A block is a run of adjacent comment lines opened by a line whose content matches one of the request's marker patterns. It continues while the following lines are comment lines and ends at the first line that is not one, or at the next line that matches any marker pattern. A multi-line comment construct (`/* … */`, `<!-- … -->`) counts as one comment line per source line it spans. A blank line between two comments separates two runs.

### 2.6 The owner of a block

Every block has an owner: the construct of the language the comment describes. The provider decides it by the language's own nesting rules, with these fixed points:

- inside a function, method or class body the owner is the innermost such construct holding the block;
- outside any such construct the owner is the top-level statement or element that holds the block or, since a comment describes what follows it, the one right after it;
- when nothing follows, and for a file the provider cannot parse, the owner is the whole file.

The provider returns two facts about the owner:

- `symbol` — the dotted qualified name of the innermost named construct holding the block (`Class.method`), or `null` when none holds it;
- `owner_digest` — a hex sha256 of the owner's canonical form. The digest changes when the owner's code changes and stays the same under reformatting, comment edits, documentation-comment edits, a change of line position and edits outside the owner. For a file the provider cannot parse it is the digest of the whole text.

The canonical form is the provider's private matter, but it is stable: the same code yields the same digest on every supported version of the provider's own tooling. Changing it is an incompatible change (§ 4).

### 2.7 Agents that write knowledge blocks

A language plugin that ships agents writing knowledge blocks in its language names them `<namespace>.domain-writer` and `<namespace>.contract-writer`, where `<namespace>` is the plugin's own (`lazy-python.domain-writer`). A consumer that has a file and needs its writer finds the file's plugin through `language-providers` and looks for agents of that plugin with these two name endings; a plugin that ships neither has no writer, and the consumer says so instead of substituting another language's agent.

---

## 3. Schema

### 3.1 Manifest field

```json
"provides_languages": {
  "<language>": {
    "extensions": [ ".<ext>" ]
  }
}
```

The field is an object; each key is a language name made of lowercase ASCII letters and digits, starting with a letter; each value is an object whose `extensions` is a non-empty list of strings, every one a dot followed by at least one character. Any other shape makes the manifest unusable for this purpose (§ 3.2), and the plugin then provides no language at all.

One plugin may claim the same extension for two of its own languages: both entries keep it, and a consumer still reaches the one CLI.

### 3.2 The `language-providers` core verb

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> language-providers [--cwd DIR]
```

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the `installPath` that `~/.claude/plugins/installed_plugins.json` records for `lazycortex-core`, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin.

- `--cwd` — the directory the repository is found from; absent means the process cwd.
- stdout — one JSON line, exit 0:

```json
{
  "providers": [
    {
      "language": "<language>",
      "plugin": "<plugin>",
      "root": "<absolute plugin root>",
      "cli": "<absolute path of bin/<plugin>>",
      "extensions": [ ".<ext>" ]
    }
  ],
  "warnings": [ "<warning>" ]
}
```

Resolution follows the rules of `lazy-core.guidelines-contract.md` § 3.3: a plugin takes part when the repository's own `enabledPlugins` switches it on, and its root comes from the same lookup that finds its manifest. `providers` is ordered by plugin name, then language name. Extensions are compared without regard to case and listed as declared. An extension lost under § 2.2 is absent from the losing entry, which stays listed even when no extension is left to it. A plugin that produces a warning below, other than the last one, is not listed and claims no extension. Each problem is one warning and the rest still resolves:

- `language plugin not found: <plugin>` — an enabled plugin no stage locates;
- `language manifest unreadable: <plugin>` — a manifest that does not parse, or a `provides_languages` of the wrong shape;
- `language cli not found: <plugin>` — a declared provider with no `bin/<plugin>` file;
- `language extension claimed twice: <ext> (<winner>, <loser>)` — two enabled plugins claim one extension; `<ext>` is spelled as the losing plugin declares it.

### 3.3 The `knowledge-blocks` provider verb

```
"${LAZYCORTEX_PYTHON:-python3}" <cli> knowledge-blocks --cwd <repo root>
```

- `--cwd` — the repository root the request's paths are relative to.
- A consumer waits a bounded time for the answer (`lazycortex-wiki`: 60 seconds for the whole request). A provider that has not answered by then is read as a failed call, exactly as one that could not start.
- stdin — one JSON object:

```json
{
  "files": [ "<repo-relative POSIX path>" ],
  "markers": {
    "<marker id>": "<pattern>"
  }
}
```

`files` holds only files routed to this provider. A path that is not valid UTF-8 is never sent; the consumer treats that file as one no provider answered for (§ 2.2). A marker pattern is a Python `re` pattern applied with `re.match` to a comment line's content (§ 2.4); the id is the consumer's own label and comes back unchanged.

- stdout — one JSON line, exit 0:

```json
{
  "files": {
    "<repo-relative POSIX path>": {
      "readable": true,
      "parsed": true,
      "blocks": [
        {
          "marker": "<marker id>",
          "line": 12,
          "lines": [ "<header content>", "<body content>" ],
          "symbol": "<Class.method>",
          "owner_digest": "<hex sha256>"
        }
      ]
    }
  }
}
```

- Every requested file has an entry; a consumer reads an entry that lacks a required key as no entry. `line` is the 1-based line of the block's header, counted the way an editor and git count it: a line ends at `\n`, a `\r\n` pair is one line end, and no other character ends a line, whatever the language's own grammar calls a line terminator; `lines` is the header followed by the body, one item per comment line; `blocks` is in file order.
- `parsed` is `false` for a file the provider reads but cannot parse. Its blocks are still returned, found by the provider's best reading of the comments, each with `symbol` `null` and the whole-text digest.
- A requested path that is absolute, or that leaves the repository root through `..`, is never read: its entry is `readable: false` with `headers: null`.
- `readable` is `false` for a file that cannot be opened or is not valid UTF-8. Its entry carries `blocks: []` and one more key, `headers`: the content of every line a lossy read finds matching a marker pattern, as `[ { "marker": "<marker id>", "line": <n>, "content": "<header content>" } ]`, or `null` when the file cannot be opened at all. A file whose bytes a lossy UTF-8 read cannot turn into line text at all, such as a UTF-16 file, is `null` too: nothing is known about it. `null` is never replaced by an empty list: a consumer must tell a file that names nothing from one that may hold anything.
- A request the provider cannot answer as a whole — stdin that is not this object, a pattern that does not compile — prints `{ "files": null, "error": "<why>" }` and exits 1. A single bad file never fails the request.

---

## 4. Versioning

The field and both verbs are versioned with `lazycortex-core`'s `plugin.json`. Adding a language or an extension to a declaration, and adding a key to a block, are backward compatible: a consumer ignores keys it does not know. Changing the routing rule, the wire shape, the comment-content rule of § 2.4 or the block rule of § 2.5 is incompatible: it ships as a new verb name, and the old one stays until every consumer has moved.

A provider that changes the canonical form behind `owner_digest` changes every digest it ever returned, and every consumer reads that as every owner having changed. Such a change is a MAJOR bump of the provider and names the consumer-side cost in its release notes.

---

## 5. Validation expectations

No audit checks a declaration statically yet. `language-providers` reports every declaration problem when it is called, as the warnings of § 3.2, and a consumer passes them on to the place it already reports a skipped file. A provider pins its own `knowledge-blocks` behaviour with tests in its authoring repository; the conformance cases every provider covers are the fixed points of §§ 2.4–2.6 and the three file states of § 3.3 (`parsed` true, `parsed` false, `readable` false).
