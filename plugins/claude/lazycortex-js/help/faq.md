---
chapter_type: faq
summary: "Short answers to common questions about setting up, checking and documenting JavaScript with lazycortex-js."
source_skills:
  - lazy-js.audit
  - lazy-js.bug-hunter
  - lazy-js.check-style
  - lazy-js.code-reviewer
  - lazy-js.contract-writer
  - lazy-js.docblock-writer
  - lazy-js.domain-writer
  - lazy-js.help
  - lazy-js.install
  - lazy-js.test-writer
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: bbdfc166a98950d3f2905a8e9f4f6d15349746540771e73d1fb3a020a6f59336
code_sha: 145c0fd0c8ce52cb93b5c913d5efe3d14d2c7fd2d9906d7e612298faf3a0f76e
---

# lazycortex-js FAQ

## How do I set the plugin up in a repo?

Run `/lazy-js.install`. It asks almost nothing: it mirrors the four plugin rules into `.claude/rules/`, plants the `cfg-js`, `chk-js`, `tst-js` and `prf-js` wrappers and the shared ESLint and TypeScript base configs under `cli/`, creates or completes `package.json`, `eslint.config.mjs` and `tsconfig.json`, scaffolds the overlay stubs under `docs/guidelines/js/`, syncs the file templates, registers the `js.code-reviewer` expert, and brings `node_modules` up to date. The only question it can ever raise is which script to record as `js.env_source`, and only when several candidate scripts exist.

## Is it safe to re-run the install?

Yes, and you should after every plugin update. Plugin-owned files (the rule mirrors, the wrappers, the base configs, the templates) are refreshed from the shipped source without asking. Files you own (`package.json`, `eslint.config.mjs`, `tsconfig.json`, the overlay files, `.gitignore`) only gain what they lack; a value you set is never changed, and an existing `eslint.config.mjs`, `tsconfig.json` or overlay is never rewritten.

## The install reported `kept-local` or `manual-edit` for `package.json`. What does that mean?

`kept-local` means you pinned a checker tool at a different version than the one the plugin ships. Your pin stands, and the report shows both versions so you can see the difference. `manual-edit` means the install could not complete a file without guessing at its layout, for example a `package.json` that is not a valid JSON object. Nothing was written there; make the edit the report names, then run `/lazy-js.install` again.

## Does the install edit my CLAUDE.md or register the hook in my settings?

No to both. The plugin rules load from `.claude/rules/` regardless of any pointer, so the install never touches `CLAUDE.md`. The PostToolUse check-style hook registers itself from the plugin's own manifest when the plugin is enabled, so there is no install step for it.

## Why does `chk-js` fail on a missing or unusable `node_modules`?

`chk-js` and `tst-js` verify `node_modules` before every run. Usable means it carries the checker tools and what is installed meets every requirement `package.json` declares. A missing or unusable one is installed the way `cfg-js` does it; a usable one is used as it is. In protected mode (`LAZYCORTEX_PROTECTED=1`) nothing installs and the runner stops with an error telling you to run `cfg-js` from an interactive session. Run `cfg-js` there, or re-run `/lazy-js.install`, which also brings `node_modules` up to date.

## What does `/lazy-js.audit` check, and does it change anything?

It is read-only. It walks 20 checks over what the plugin ships and what the install puts in place: rule mirrors, references, plugin artifacts, wrappers and config mirrors, project config, JetBrains `inspect.sh`, overlay headers, the scaffold registry, the CLAUDE.md pointer, the hook manifest, the `node_modules` state, job worktrees reaching `node_modules`, the registered expert, agent model tiers, the `.gitignore` line, the `js.env_source` script, the Node requirement, the seeded checker settings, the per-user wrappers and the overlay links to canon sections. The checks are numbered 1 to 11, 14, 16 to 22 and 24, so gaps in the numbering are expected. Every finding names its own repair route, and most of them are a re-run of `/lazy-js.install`. The report ends with one verdict line, `PASS`, `WARN` or `FAIL`, with the number of findings.

## The audit reports `WARN` for `inspect.sh`. Do I have to fix it?

No. `inspect.sh` belongs to a WebStorm or PyCharm installation and powers only `chk-js pch`, the offline JetBrains inspections. Without it that step stays skipped while `jscf`, `cmp`, `tsc`, `eslint` and the tests run as usual. No skill in this plugin installs the IDE; the install turns `pch` on by itself on a later run once it finds one.

## The audit says `js.env_source` names a file that does not exist. What now?

That is a `FAIL` worth fixing first, because the runners abort before any checker or test when the key names no file. The key points at a shell script that `chk-js`, `tst-js` and `prf-js` source before running. An absent key is fine, since nothing is sourced then; it is a key naming a missing path that stops every run. The install records the key itself, only when it is not already set and never overwriting a value, so restore the script the key names (or the file it was renamed from) and re-run `/lazy-js.audit` to confirm.

## Are the files in my spec catalog checked?

No. The project's spec catalog holds documents and their attachments, such as mockups and data samples, so the JavaScript checks leave it out. Only the catalog in the project root is excluded; a `specs` directory deeper in the tree is still checked. A project installed before this behaviour gets the entry when you run `/lazy-core.setup`, which adds the catalog to the `jscf` and `pch` exclude lists in `package.json` and to `exclude` in `tsconfig.json`, and keeps everything else in them. The catalog is the directory your spec settings name, or `specs` when they name none. If a list cannot be extended in place, the report names it so you can add the entry by hand. Re-running `/lazy-js.install` does not change a list you already have.

## How do I profile a slow script or test?

Run `prf-js <script> [arg ...]`. It runs the program under the Node CPU profiler at low priority, then prints the 30 functions with the largest total time, with one table for each worker thread or forked process. Everything after the script name goes to your program unchanged, and no profile file is left in your working directory. It needs only Node, not `node_modules`. Because low priority stretches wall-clock time on a busy machine, compare functions within one run rather than times between runs.

## What is the difference between `/lazy-js.check-style` and `chk-js all`?

`chk-js all` is the automated four-step gate: `jscf` (format), `cmp` (syntax), `tsc` (types read from documentation blocks) and `eslint`. `/lazy-js.check-style` is a six-step review of the JavaScript files you changed. It reads the canon and your overlay, walks the manual inspection categories the checkers cannot judge (documentation-block quality, contract consistency, guard and purpose comments, marker clauses, comment preservation), runs `chk-js` and `tst-js`, fixes what remains and re-verifies. Run it after a batch of edits and before committing.

## `chk-js` printed notes but exited 0. Is the code clean?

Not necessarily. `jscf` prints its findings as `note:` lines and still exits 0, so read the output rather than only the exit code. The flag `-q` is accepted and changes nothing.

## `/lazy-js.check-style` asked me whether to edit a test. Why?

Only some test edits stop and ask. A fix under `tests/` that strengthens a test, or that leaves its behaviour identical, is applied directly. A fix that weakens a test is applied only when the `lazy-js.failing-tests` rule names a ground for it, and the report names that ground beside the fix. It stops and asks you, naming the test file, in two cases: a weakening with no ground, and any change to what a test marked `DO NOT RELAX` or `INSTANT FAIL` asserts. A silently adjusted test can turn a real regression green, and bending correct code to an outdated test hides a change made on purpose, so in those cases which side is wrong is your call. Answer `edit-test` to apply the change once, or `keep-test` to leave the test alone.

## What is `chk-js review`, and why is it not part of `chk-js all`?

The guideline review runs on its own cadence. It resolves its scope (the current diff plus untracked files, explicit paths, or `--base <ref>`), writes a manifest and names the `lazy-js.code-reviewer` agent to run against it. By default the command calls no model and exits with code 2 while the review is pending. With `CHK_REVIEW=headless` set, it starts the reviewer itself through the `claude` CLI and prints the findings in one pass. The reviewer judges the guideline clauses no syntax check can prove and writes findings; it never edits the code under review. Without headless mode, you render the findings with `chk-js review --render` on the findings file.

## Which agent do I use for what?

Pick by the job. `lazy-js.docblock-writer` adds or fixes JSDoc documentation blocks. `lazy-js.test-writer` writes `node:test` files and never modifies production code. `lazy-js.domain-writer` writes `Domain(…):` blocks for domain rules, mechanics and formulas. `lazy-js.contract-writer` writes `Contract:` blocks for caller-visible promises of public or protected members, never for a `#private` helper. `lazy-js.code-reviewer` reports guideline findings without editing. `lazy-js.bug-hunter` is a free bug hunt as a task of its own. Use the domain-writer when the knowledge is a domain rule and the contract-writer when it is a promise to callers.

## What does the bug hunter do, and what will it not touch?

You give it files or directories to hunt in, and optionally directions such as classes of defects to try. It invents inputs and scenarios, writes a test for each, and treats a suspicion as a bug only when its test fails for the predicted cause. Then it fixes the production code minimally and verifies through `chk-js` and `tst-js`. It never changes, weakens or skips an existing test; a fix that turns an existing test red is undone and the bug is reported as unresolved. A suspicion that a unit test cannot reach, such as code needing a DOM, is reported as unresolved rather than fixed. Without a named scope it stops immediately.

## What is a `Domain(unfiled):` block?

When the domain-writer finds no fitting group in the project's domain-groups dictionary, it does not invent one. It writes the block under the reserved group `unfiled` and reports the candidate group name. The format checker flags every `unfiled` block until the group is added to the dictionary and the block is renamed. The dictionary is a language-neutral project registry owned by the wiki plugin, not by this plugin. Dispatching the domain-writer with `refile=true` re-picks groups for already parked blocks, changing only the group name in the header.

## How do I add project-specific rules on top of the canon?

Put them in the overlay files under `docs/guidelines/js/` (`coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md`, `checking_guidelines.md`). The install scaffolds them as stubs. The writer agents and the reviewer read the canon first and then your overlay, and the overlay wins on conflict. Keep the `# Project additions to <topic>` header on the first line of each file, or the audit warns about it. When an overlay entry carries an `<!-- overrides: <heading> -->` marker, the marker must name exactly one heading of the matching canon file. The audit warns about a heading the canon lacks or repeats. Correct the marker by hand, and write a repeated heading with its enclosing headings, as `A > B`.

## Why is there no template for `.cjs` files?

The scaffold ships templates for a regular source file, a `*.test.js` test file and a directory's `index.js`. A CommonJS file exists only where a tool forces one and has no canon module structure to start from, so no template answers it.

## Do the plugin's checks cover TypeScript, JSX or a bundler setup?

No. The plugin targets plain JavaScript: browser ES modules and Node, no TypeScript sources, no bundler. Types are written in documentation blocks and checked by `tsc` over the plain sources. A `.js` file that uses syntax outside standard ECMAScript, such as decorators, JSX or type annotations, cannot be parsed for knowledge blocks: its blocks are still found, but without a symbol and with a digest of the whole file.

## Which versions of Node and Python do I need?

Node 24 or newer with npm for the runners, the format checker and the tests, and Python 3.12 or newer for the install, audit and review tooling, as in every lazycortex plugin. `/lazy-core.install` resolves the Python interpreter, so this plugin does not re-probe it.

## Why do daemon jobs fail on `node_modules`?

A job that runs in an isolated git worktree holds only tracked files, so the gitignored `node_modules` is missing there. The install lists `node_modules` in the core worktree-links setting so job worktrees carry it, and `/lazy-js.audit` check 14 warns when an expert with `workspace: branch` exists and nothing makes the modules reach it. The modules count as reaching the worktree when `node_modules` is in the worktree-links setting, or when a worktree bootstrap command builds it there. Only a bootstrap command kept in the local overlay `.claude/lazy.settings.local.json` counts: the daemon ignores one in the tracked settings file, so the audit ignores it too. Re-run `/lazy-js.install` to fix it. A job never repairs its own environment, so `node_modules` must be current beforehand; the install does that for your checkout and for the checkout the daemon on this host runs in.

## Where do I get a quick reminder of what the plugin does?

Run `/lazy-js.help`. It prints a static summary of the skills, agents, rules and the hook, and does not run anything else.
