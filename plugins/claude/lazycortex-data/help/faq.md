---
chapter_type: faq
summary: "Short answers about how lazycortex-data checks YAML, JSON and TOML files, what runs automatically, and which agent or command to reach for."
no_diagram: true
source_skills:
  - lazy-data.install
  - lazy-data.audit
  - lazy-data.check-style
  - lazy-data.help
  - lazy-data.code-reviewer
  - lazy-data.domain-writer
  - lazy-data.contract-writer
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: ae029c0cef2f44b2135155c212beb6ebf41ef3831da717bffd72188a5e38eb5b
code_sha: 149513a1492122fa156d8f2777f5411507f85c4d8ccba04a5fff056090613681
---

# Frequently asked questions

## Which files does the plugin check?

Files that end in `.yaml`, `.yml`, `.json`, `.webmanifest`, `.jsonc`, `.json5`, `.jsonl` or `.toml`; a `.webmanifest` file is checked as JSON. Files that programs write are skipped: everything inside a folder whose name starts with a dot (except `.claude-plugin` and `.github`), everything inside `node_modules` or `vendor`, and every `package-lock.json` and `.obsidian.manifest.json`. An `include` glob in the `[data.dcf]` table of `project.toml` brings skipped files back, but never anything inside `.git/` or a file git ignores. Files git ignores are also left out when a folder is walked. `/lazy-data.install` also writes `exclude = ["tests/**", "specs/**"]` into the `[data.dcf]` table of `project.toml`, so test fixtures and the spec catalog in the project root stay out of directory walks. A `specs` directory deeper in the tree is still checked, and so is an excluded file you name explicitly, unless it is one of the skipped files above. A project that already has its own `exclude` list gets the catalog entry when you run `/lazy-core.setup` after the update; that step adds the directory `spec.vault_root` names, or `specs` when it names none. If it cannot extend your list in place, its report names the entry for you to add by hand.

## How do I set the plugin up, and is it safe to run again?

Run `/lazy-data.install` in the project. It asks you nothing and is safe to re-run after every plugin update. Files that belong to the plugin (the rule mirrors, the `chk-data` wrapper, the scaffold templates) are refreshed from the shipped source. Files that belong to you (the overlay stubs, `project.toml`, `.claude/lazy.settings.json`) only get what is missing; values you set stay as they are.

## How do I run the checks by hand?

Run `bash ./cli/chk-data all -q` from the project root, or pass a file or directory instead of the whole project. Naming a skipped file that no `include` glob brings back stops the run with an error. The wrapper carries no exec bit, so it is started through `bash`. After `/lazy-data.install` the `chk-data` launcher in `~/.local/bin` does the same from any directory below the project, provided `~/.local/bin` is on your `PATH`.

## What is the difference between `/lazy-data.check-style` and `chk-data`?

`chk-data` is the checker: it proves the form of a file (parsing, duplicate keys, layout, comments, YAML structure). `/lazy-data.check-style` is the guided pass for a batch of edits before a commit: it reads the changed files against the canon, runs `chk-data`, runs the guideline review and fixes what it finds. Use the command for a quick look after one edit and the skill before you commit.

## Do I need to run anything after Claude edits a data file?

No. A hook runs the `dcf` phase of the checker on each data file Claude writes or edits and hands any findings back as context for the next turn. It passes over files that programs write (unless `include` brings them back) and files under `exclude`. It prints nothing for a clean file and never blocks an edit. It does not run yamllint or the guideline review, so run `chk-data all -q` or `/lazy-data.check-style` before you commit.

## Why did `chk-data all` stop partway with "FAILED at"?

`all` runs the `dcf` phase, then the `yml` phase, and the first phase that exits non-zero ends the run. The message names the phases that did not run, so their findings are still unknown. Fix what stopped the run and run it again before calling a file clean.

## Do I need yamllint installed?

Only for YAML structure checks (the `yml` phase). `/lazy-data.install` installs the pinned version with `uv` when it is missing; without it, `chk-data` runs yamllint through `uvx`. With neither, the `yml` phase stops with one line naming the pinned version and both install routes, while the `dcf` phase and the hook keep working. Run the checks through `chk-data` rather than calling yamllint yourself: its own defaults are a different rule set and its findings ignore waivers.

## Can I use my own `.yamllint` file?

It is not read. The `yml` phase runs yamllint with the canon's own rule set whatever yamllint configuration the project or your user account keeps, so every project is judged the same way. Your project's additions to the canon go into the overlay instead (see the next answer).

## Where do I put rules that are specific to my project?

In the overlay files `yaml_guidelines.md`, `json_guidelines.md` and `toml_guidelines.md` under `docs/guidelines/data/`, which `/lazy-data.install` scaffolds as stubs. They are read after the canon and override it on conflict. Install never overwrites a stub that already exists.

## How do I silence a finding?

Put a `waiver: <reason>` comment on the line directly above the line the finding names, in the comment syntax of the format. Only `duplicate-key`, `trailing-comma` and `language` can be waived among the `dcf` checks, and nearly every yamllint finding can be. JSON and JSON Lines have no comments, so nothing in them (`.webmanifest` files included) can be waived. The reason must make the data right as written, not explain why a fix was skipped. Where the data can simply be fixed, fix it.

## Can I exclude a folder or loosen a limit to make a check pass?

The `[data.dcf]` table of `project.toml` holds `exclude`, `include`, `allowed_languages`, `max_line_length` and `spec_link_paths` (the spec directories whose files a comment may not name by path; empty turns that check off). Changing `exclude`, `allowed_languages`, `max_line_length` or `spec_link_paths` to get a check through needs your explicit approval for that exact change. The same goes for an extra waiver where the data could be fixed, a project yamllint configuration and a tool directive inside a file. The reviewer flags a diff that weakens the pipeline, and `/lazy-data.check-style` never edits the settings itself. A file you name explicitly on the command line is checked even when an `exclude` glob matches it. The exception is a file that programs write: there `exclude` wins over `include`, even when you name the file. The edit hook stays silent on every excluded path.

## Why does `chk-data review` exit 2?

Exit 2 means the review is pending: the command wrote a manifest under `.runtime/lazy-data/review/` and named the `lazy-data.code-reviewer` agent, which has not judged it yet. Dispatch that agent, then run `chk-data review --render <findings.json>` to print its findings; that exits 1 when a `FAIL` is among them. The review is not part of `all`, because one dispatch carries the whole canon and belongs at the end of a unit of work.

## What does the code-reviewer agent actually judge?

The rules that depend on meaning and that a checker cannot prove: whether a purpose comment states a purpose, whether a key says what its value is, whether an entry carries anything, whether two files doing the same job are written the same way. It reports findings as `FAIL`, `WARN` or `INFO` and never edits the files it reviews. The prompt only sets the scope; a focus or a list of "already closed" findings is ignored so each run judges the current files from scratch.

## When do I use the domain-writer and when the contract-writer?

Use `lazy-data.domain-writer` when the knowledge is a rule of your product that the data encodes: what a setting means, in which order entries apply, under which condition. Use `lazy-data.contract-writer` when the knowledge is a promise other code builds on, such as a key a program reads or a value other files must keep. Dispatching the wrong one is safe: the contract-writer declines a product rule and names the domain destination, and the domain-writer rejects layout technique.

## Why was my Domain or Contract block not written into a JSON file?

Both writers write only into YAML, TOML, JSONC and JSON5, the formats that hold comments. JSON and JSON Lines hold none, so the writer reports the item as declined with the reason `no-comments` and writes it nowhere else.

## What is `Domain(unfiled):` and how do I get rid of it?

When no group in your project's domain-groups dictionary fits a rule, the domain-writer parks the block under `Domain(unfiled):` and reports a candidate group name with a one-line gloss, rather than inventing a permanent group. Add the group to the dictionary if it should exist, then refile the parked blocks: `/lazy-wiki.knowledge-sweep` does it, or you can dispatch the domain-writer yourself with `refile=true`. A refile changes the group in the header line and nothing else.

## In which language are Domain and Contract blocks written?

English, whatever language the file's values, your documents or the dispatch prompt use. A dispatch asking for another language still gets English, and the report says so.

## How do I check that everything is wired up correctly?

Run `/lazy-data.audit`. It is read-only and prints one line per check with a severity of `PASS`, `INFO`, `WARN` or `FAIL`, and the repair route when a finding asks for an action. One of its checks reads the `[data.dcf]` table the way `chk-data` does and verifies every key: `exclude`, `include`, `allowed_languages` and `spec_link_paths` must be lists of strings, every language must be a known one and `max_line_length` a positive integer. A missing file, table or key is valid and means the default. Another check warns about a stale `<!-- overrides: <heading> -->` marker in your overlays under `docs/guidelines/data/`: each marker must name exactly one heading of the canon file the overlay refines. Most findings route to a re-run of `/lazy-data.install`. A few need something else: an incomplete plugin tree is fixed by updating the plugin, and a file holding your own text, such as an overlay with the wrong header or a stale marker, or a `project.toml` the checker refuses, is fixed by hand.

## What does `/lazy-data.help` do?

It is the one-screen reminder of what the plugin enforces, how data files are checked in this repository and which command runs the checks. The chapters under `help/` cover each block in full.

## Does the plugin work without lazycortex-core?

No. `lazycortex-core` must be installed and enabled: scaffold sync, agent model tiers and the expert registry go through it. The plugin also needs Python 3.12 or newer for the checker and the hook, and `git` for the review scope.
