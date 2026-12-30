---
chapter_type: faq
summary: "Quick answers about setting up, running and understanding markup checks with lazycortex-html."
no_diagram: true
source_skills:
  - lazy-html.audit
  - lazy-html.check-style
  - lazy-html.code-reviewer
  - lazy-html.contract-writer
  - lazy-html.domain-writer
  - lazy-html.help
  - lazy-html.install
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: 0bbfe10929db1337a2a7fe92e127c8a1da38fc230cac9d16e48a12f667ead3de
code_sha: f2fc0592f3a8685f4a2154820a41f151058883748ab77472fd5fd95d6d0677c2
---
# Frequently asked questions

## Which files does the plugin check?

Files that end in `.html`, `.htm`, `.html.j2`, `.html.jinja`, `.html.jinja2` or `.css`. Minified `*.min.css` files, `node_modules/`, `.venv/`, `vendor/`, `.obsidian/` and every file git ignores are left out. `/lazy-html.install` also writes `exclude = ["specs/**"]` into the `[html.hcf]` table of `project.toml`, so the spec catalog in the project root, with its mockups, stays out of the check. A `specs` directory deeper in the tree is still checked, and so is a file you name explicitly on the command line. A project that already has its own `exclude` list gets the catalog entry when you run `/lazy-core.setup` after the update; that step adds the directory `spec.vault_root` names, or `specs` when it names none. If it cannot extend your list in place, its report names the entry for you to add by hand.

---

## How do I set up markup checking in a project?

Run `/lazy-html.install` once in the project. It mirrors the plugin's two rules into `.claude/rules/`, puts the `chk-html` wrapper into `cli/`, installs a `chk-html` launcher into `~/.local/bin`, scaffolds overlay stubs under `docs/guidelines/html/`, syncs the file templates, installs the pinned djLint, seeds the model tiers of the plugin's agents, registers the reviewer as the expert `html.code-reviewer` and adds the plugin's checker settings to the `[html.hcf]` table of `project.toml`. It asks you nothing. Then run `bash ./cli/chk-html all -q` to see every finding in the project's markup.

---

## Is it safe to run `/lazy-html.install` again?

Yes. Re-run it after every plugin update. Files the plugin owns (the rules, the wrapper, the launcher, the file templates) are refreshed from the shipped copy when they differ. Files that are yours stay as they are: an overlay stub that already exists is never touched, in `.claude/lazy.settings.json` only the reviewer entry is added or kept current, and in `project.toml` only the `[html.hcf]` keys that are missing are added, so a value you set, every other table and every comment stay as they are.

---

## How do I know whether the setup is healthy?

Run `/lazy-html.audit`. It is read-only and runs fourteen checks: the rule mirror, the references the rules name, the plugin's own files, the wrappers, the overlay headers, the scaffold registry, the edit hook manifest, djLint, the reviewer expert, the agent model tiers, the presence of the seeded checker settings, the per-user `chk-html` launcher, the validity of the checker settings and the links from your overlay files to sections of the canon. Each finding that asks for an action names its repair route, often a re-run of `/lazy-html.install`. It never changes anything.

---

## Which command should I run after editing markup: `chk-html` or `/lazy-html.check-style`?

Use `bash ./cli/chk-html all <path> -q` for a quick pass over a file, a directory or, with no path, the whole project. Use `/lazy-html.check-style` before you commit a batch of edits. It does more: it reads the canon and your overlay, reviews what no checker can prove (purpose comments, names, repeated markup, waiver reasons), runs `chk-html`, runs the guideline review, fixes what it finds and re-verifies.

---

## What is the difference between the `hcf` and `djl` phases?

`chk-html all` runs both. The `hcf` phase ships with the plugin and checks layout, comments, naming and the CSS rules. The `djl` phase runs djLint at the version the plugin pins, with the canon's rule set. Both report findings in one format and both accept the same `waiver:` comment. Only `djl` needs djLint; `hcf` works without it.

---

## Why does `chk-html` pass while `/lazy-html.check-style` still finds problems?

The checker proves form, not meaning. Whether a purpose comment says what a block is for, whether a name describes what an element is and not how it looks, and whether a waiver reason really makes the markup right are judged by reading the file. `/lazy-html.check-style` does that reading, so its manual findings stand even when the checker is clean.

---

## Why is the guideline review not part of `chk-html all`?

The review phase judges rules that depend on meaning, and a person or an agent has to read the files to apply them. `bash ./cli/chk-html review` collects the scope and the guideline layers into a manifest and exits 2 while the review is pending; the `lazy-html.code-reviewer` agent then writes its findings, and `bash ./cli/chk-html review --render <findings.json>` prints them and exits 1 on a `FAIL`. `/lazy-html.check-style` drives this whole round for you. If you set `CHK_REVIEW=headless`, the `review` command runs the reviewer itself through the Claude CLI and prints the findings in the same run.

---

## Where do the checker settings live, and what if they are invalid?

`chk-html` reads its settings from the `[html.hcf]` table of the nearest `project.toml`, for example `exclude`, `allowed_languages` and `max_line_length`. `/lazy-html.install` creates the file when it is absent and adds every key the table lacks with the shipped value. If the file is not valid TOML, or holds `html` or `html.hcf` in a form a key cannot be added to, install leaves it untouched and reports a manual edit. A key with a wrong type or an unknown language makes `chk-html` exit 2 on every run, and `/lazy-html.audit` names the key at fault.

---

## Can `/lazy-html.check-style` change the checker settings to make a finding go away?

No. It fixes the markup, and it never adds or changes a key of `[html.hcf]` in `project.toml`. A finding is silenced only by a `waiver:` comment written for markup that is right as written.

---

## How do I move a parked `Domain(unfiled):` block into a real group?

Add the group to the project's domain-groups dictionary, then dispatch `lazy-html.domain-writer` with `refile=true`. In that mode it re-picks the group of blocks already parked under `unfiled`, and of blocks the dispatch renames from one group to another, and changes only the group name in the header line. Text and blocks already filed under a listed group stay as they are. A block that still matches no group stays parked.

---

## What does the code-reviewer agent do, and can it change my files?

`lazy-html.code-reviewer` judges the files in scope against the canon and your project overlay and reports findings as `FAIL`, `WARN` or `INFO`, each with a file, a line and the rule it violates. It never edits the files it reviews; its only write is the findings document. Anything a `chk-html` phase already reports is left out of its findings. How many review rounds run follows the rule of the session or the job that drives the check.

---

## Does `/lazy-html.check-style` fix the `WARN` and `INFO` findings too?

Not on its own. It fixes the issues from its manual pass, the checker findings and the review findings that the rule of the session or the job calls to fix. The review findings left over are reported as a `WARN` and `INFO` count per file, and it asks you whether they should be fixed too. Nothing of those is fixed before you answer.

---

## How do I silence a finding I disagree with?

Write a `waiver: <reason>` comment on the line above the markup. The reason has to explain why the markup is right as written, not why the fix was skipped. `/lazy-html.check-style` never switches a check off or narrows it to make a finding go away, and it writes a waiver only when the markup really is right as written.

---

## What is the edit hook, and do I need to set it up?

The hook is registered automatically when the plugin is enabled, with no install step. After every `Edit` or `Write` of a file with one of the plugin's extensions, it runs the `hcf` phase on that file and hands the findings back to Claude as context for the next turn. It never blocks an edit and says nothing about a clean file, or about a file that an `exclude` glob in `[html.hcf]` matches. `/lazy-html.audit` checks that its manifest is intact.

---

## What are the overlay files for?

`docs/guidelines/html/markup_guidelines.md` and `css_guidelines.md` hold your project's additions to the canon. They are read after the canon and win on conflict. Install creates them as stubs and never overwrites them, so what you write there stays.

A section of an overlay may carry two optional HTML comments under its heading. `<!-- when: <case> -->` names the case in which the section is needed. `<!-- overrides: <heading> -->` names the canon section it changes, when your heading differs from the canon's. Where the canon repeats a heading, write the enclosing headings too, joined by ` > `. `/lazy-html.audit` reports an `overrides` marker that does not name exactly one canon heading.

---

## What do the Domain and Contract writer agents do?

They write knowledge blocks into the comments of your markup, in the comment syntax the file takes (an HTML comment, a template comment or a CSS comment), and never touch the markup itself. `lazy-html.domain-writer` records a rule of the product a page implements, such as what a screen shows, in which order and under which condition, in product language that names no class, id or macro. `lazy-html.contract-writer` records a promise other code builds on, such as an id a script or test selects, a block a child template fills, a macro's arguments or a custom property other stylesheets redefine. Pick the first for a product rule and the second for a promise to other code. Both write in English.

---

## What happens when the domain writer finds no fitting group?

It never invents a permanent group. Groups come from your project's domain-groups dictionary. When none fits, or there is no dictionary, the block is written under `Domain(unfiled):` and the report proposes a candidate group name with a one-line gloss. `chk-html` reports every `unfiled` block on each run, so parked blocks stay visible until they are refiled under a listed group.

---

## Why does the contract writer sometimes decline a promise?

It writes a contract only when something actually builds on the promise and a realistic edit could silently break it. It searches the project for the other side first. If nothing uses the promise, or no realistic edit could break it, nothing is written and the report says which. If the text turns out to be a product rule, it points you to a `Domain(…):` block instead.

---

## Does the plugin need djLint installed?

Only the `djl` phase does. `/lazy-html.install` installs the pinned version with `uv` when it is not already on `PATH`, except in protected mode, where it only reports. If no pinned djLint is on `PATH` but `uvx` is, `chk-html` fetches it on demand. If neither is available, the `djl` phase stops while `hcf` still runs; install `uv` and re-run `/lazy-html.install`.

---

## Do I need to type `bash ./cli/chk-html`, or can I just type `chk-html`?

Both work. Install deploys a `chk-html` launcher into `~/.local/bin` that walks up from the current directory to the nearest `cli/chk-html` and runs it. If `~/.local/bin` is not on your `PATH`, install reports a path warning and the `bash ./cli/chk-html` form keeps working from the repo root.

---

## Does the plugin check the JavaScript inside a `<script>` element?

No. Code inside a `<script>` element is left as it is, and the wording of visible text is outside the canon too. The guidelines cover markup, Jinja templates, fragments and CSS, including the CSS of a `<style>` element.

---

## Where do I get a quick reminder of what the plugin enforces?

Run `/lazy-html.help`. It prints a fixed one-screen summary of the skills, agents, checker commands, hook, rules, references and file templates, and it makes no changes.

---

## Where do new pages and stylesheets get their starting structure?

Install syncs four file templates and registers them, so a new file starts from the canon's skeleton: a complete page, a Jinja template (including any `.html` file under a `templates/` directory), a fragment under `partials/`, or a stylesheet.
