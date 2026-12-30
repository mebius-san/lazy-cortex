---
chapter_type: block
summary: "The language provider for YAML, JSON and TOML — the knowledge-blocks verb finds Contract and Domain blocks in data-file comments and ties each to the entry it describes."
no_diagram: true
source_skills:
  - lazycortex-data
  - data_blocks.py
last_regen: 2026-12-30
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 933ae393c58def73f1127317e26a07e833954ec691ab342fecac28725e9d4b55
code_sha: c0ab10e80e36350b398357221316d435de0621507f43c85be3565a7c65f8b240
---

# Knowledge blocks in data files

Code is not the only place a project keeps knowledge worth recording. A setting in a YAML pipeline, a key in a TOML file or an entry in a JSONC config often encodes a product rule or a promise another program relies on. `lazycortex-data` lets that knowledge live in the file's own comments and reach the wiki's domain tooling, the same way knowledge written in code comments does. This block is the part of the plugin that makes it work: the language provider for YAML, JSON and TOML.

You rarely call it yourself. The wiki's domain tooling calls it when it reads your data files, and the two writer agents' output is what it finds. This chapter explains what it does, so you know which comments are picked up and why.

## What's in this block

**The `knowledge-blocks` verb of the plugin CLI** is the one entry point of the provider. Given a list of files and the comment headers that open a block, it reads each file and answers, per file, which blocks it holds and what each block describes. It finds `Contract:` and `Domain(...):` blocks written in `#` comments, in `//` comments and in `/* */` comments, so it covers every file type the plugin claims: `.yaml` and `.yml`, `.json` (and `.webmanifest`, which is read as JSON), `.jsonc`, `.json5`, `.jsonl` and `.toml`. Plain JSON has no comments, so in practice the blocks come from YAML, TOML, JSONC and JSON5 files.

**`data_blocks.py`** is the module behind the verb. It does the reading: it finds each marked block, works out which entry the block describes, and computes a fingerprint of that entry so a later reader can tell whether the entry changed since the block was written. Its answer is plain data, so the wiki's domain tooling never has to parse YAML, JSON or TOML itself.

### What counts as a block

A block is a run of adjacent comment lines that opens with a header line the request names, such as a `Contract:` line or a `Domain(group):` line. The block runs while the next line is a comment line too. It ends at the first line that is not a comment, or at the next header, which opens a block of its own.

- A comment line is a line that holds comments and nothing else. A comment that shares its line with data, a trailing comment, never opens a block and never extends one.
- A blank line between two comments ends the run. The comment lines after it form a new block only if one of them matches a requested header.
- A blank line inside a `/* */` comment is an empty comment line, so it splits nothing.
- When the first or last line of a multi-line `/* */` comment also holds data, only that line is not a comment line.
- Comment lines that no header opened belong to no block.
- Adjacent comment lines of different comment kinds still form one run.

### Which entry a block describes

A comment describes what follows it, so a block belongs to the next entry at its own level of nesting.

- In YAML the entries are the keys of block mappings with their values, and the items of block sequences.
- In TOML they are the tables, the elements of arrays of tables, and the key-value pairs at the top level and inside a table.
- In JSONC and JSON5 they are the value the file holds, every member of an object and every item of an array.

A block with nothing after it at its level describes the entry that holds it. At the top level with nothing after it, it describes the whole file. A block that spans several comment lines is placed by its last line. Each entry is named by the keys that lead to it, joined with dots; sequences and arrays add no name, so an item is named like the key that holds its sequence.

A TOML table runs from its header to its last pair, so a comment after that last pair stands at the top level and describes the next header, not the table above it.

### The fingerprint of an entry

Every block comes back with a digest of the entry it describes. The digest is built so that harmless edits leave it alone and meaningful edits change it:

- For a TOML, JSONC or JSON5 entry that parses, the digest comes from the parsed value. Reformatting, comment edits, moving the entry, reordering the keys of an object and another spelling of an equal scalar do not change it. Any change to a key or value inside the entry does.
- For a YAML entry the digest comes from the text of the entry. Re-indentation that keeps the nesting, comment edits, blank lines and moving the entry do not change it. Any change to a key or value text, a re-quoted scalar, or a collection switched between block and flow style does.
- Edits outside the entry never change its digest.
- A file that does not parse, and a block that describes the whole file, are digested from the whole text.

### What it does with a file it cannot read

The verb never fails a request because of one bad file. Each requested file gets its own entry in the answer:

- A file that reads and parses carries its blocks.
- A file that reads but does not parse, or a YAML file whose structure the reader cannot follow, is marked as not parsed and still carries its blocks, each with no entry name and the digest of the whole text.
- A file that cannot be opened, is not valid UTF-8, or sits outside the repository (an absolute path, or one that leaves the repository root through `..`) is marked unreadable and carries no blocks. A path outside the repository is never opened at all.
- For a file that is not valid text but is mostly lines of text, the answer also lists the headers it could still read around the damage. For a file that cannot be opened, or one in a wide encoding such as UTF-16, the header list is absent, and an absent list is never the same as an empty one: it means the file may hold anything.

A request that cannot be answered as a whole, for example one that is not the expected JSON object or carries a header pattern that does not compile, ends with exit code 1 and an error text. An answered request ends with exit code 0.

### Calling the verb

The request is one JSON object on standard input: the list of files, relative to the repository root, and a map from a marker name to the pattern of its header line. The answer is printed as one JSON line. The optional `--cwd` argument names a directory inside the checkout the paths are relative to. The call goes through the interpreter:

```
"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> knowledge-blocks --cwd <directory>
```

The CLI file carries no exec bit and is not on `PATH`, so it is always run through an interpreter. The same CLI also serves other verbs, which belong to the checking and setup sides of the plugin and are not part of this provider. Each file's entry holds whether it was readable and parsed and its list of blocks. A block carries its marker name, the editor line of its header, the comment lines, the name of the entry it describes and the entry's digest. Lines are counted the way an editor and git count them: only a line feed ends a line.

## How they work together

The verb and its module are one unit: the CLI routes `knowledge-blocks` to `data_blocks.py`, and the module does all the reading. The block then fits into a longer flow across the plugin:

1. The `lazy-data.domain-writer` and `lazy-data.contract-writer` agents (see the agents chapter) place a `Domain(<group>):` or `Contract:` block above the entry it describes.
2. The `dcf` phase of `chk-data` keeps those comments within the canon: syntax, purpose comments, markers and waivers.
3. The wiki's domain tooling asks the `knowledge-blocks` verb which blocks a data file holds, which entry each describes and whether that entry has changed since, and builds its domain documents from the answer.

Reach for the verb directly only when you are building or debugging something that consumes these blocks, for example to see why a comment is or is not picked up. To see why, check against the rules above. The header line must match a pattern the request names, and it must be a comment line, not a comment that trails data. The lines that follow belong to the block only while each is a comment line and none matches another header. A blank line between comments ends the run, but a blank line inside a `/* */` comment does not.

## Where this fits

- The comment syntax, markers and the `Contract:` and `Domain(...):` conventions themselves are part of the discipline block (the `lazy-data.comments` rule). This block only reads what that canon says to write.
- The writers that produce these blocks belong to the agents block.
- The `dcf` phase in the checkers block is what holds the comments to the canon, so a block that is malformed is reported there before it reaches the wiki.
- The provider needs no install step of its own: it ships with the plugin and is found through the plugin CLI once `lazycortex-data` is enabled alongside `lazycortex-core`.
