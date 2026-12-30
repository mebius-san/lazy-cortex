---
chapter_type: block
summary: "Keep a Tags/ folder in sync with the tags in your notes' frontmatter — missing pages created, stale pages pruned."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-obsidian.gen-tag-pages
source_sha: 2eb9215b7c3e09abe0dabcb04863f7421b38f075
surface_sha: 64e4bd10a034be48f0ac660b44ea22b6a2d2ffc66f67a28f3d40e46e737baf1c
code_sha: bb566a647d33ca75b1bf16a769ee73dfecdc64883856be456f051a77ca4305e0
---
# Tag page generation

When a vault accumulates tags across dozens or hundreds of notes, navigating by tag becomes friction: you can search, but you can't browse a tag the way you browse a note. Tag pages solve that — one page per tag, auto-populated by a Dataview query, sitting in a `Tags/` folder whose hierarchy mirrors the tag hierarchy. The `lazy-obsidian.gen-tag-pages` agent builds and maintains that folder for you: it reads the frontmatter tags of your notes, derives the full set of tags (including implicit parent segments for nested tags like `docs/api/endpoints`), and creates, keeps, or removes pages to match reality.

The template each page is rendered from lives in your repo at `.claude/templates/lazy-obsidian.tag-page-template.md`. It ships with a DataviewJS `Index` block that lists the notes carrying the tag, leaving out those under `Ω System/`. You can edit the template freely — every run reads it fresh and never overwrites a page that already exists, so your customised summaries survive regeneration.

## When you'd use this

- You added a batch of notes with new tags and want the `Tags/` folder to catch up.
- You renamed or removed a tag from several notes and want the stale tag page cleaned up.
- You've just bootstrapped the vault and want to generate the full tag hierarchy from scratch.
- You want a browsable index of every tag in the vault without building it by hand.

## What's in this block

The block has one member, the `lazy-obsidian.gen-tag-pages` agent. It works in four ordered phases and reports on each: plan (what would be created, kept and deleted), write summaries (a short description for every new page), apply (write and delete the pages), and report. It never commits and never rewrites a page that already exists.

## How they work together

Ask Claude to "regenerate tag pages" and it dispatches the agent, which handles everything in one pass. The agent is not a slash command, so you ask for it in plain words.

The run opens with a scan of the `tags:` frontmatter in your vault's `.md` notes. These are left out of the scan:

- the `Ω System/` folder and the `Tags/` folder itself;
- every directory whose name starts with a dot, `.claude/` included;
- plugin template trees, `plugins/claude/<plugin>/templates/`.

Write `tags:` as an inline list, a comma-separated value, or an indented block list. Template placeholder tags (anything containing `<` or `>`) are silently ignored, and so are tags with an empty, `.` or `..` segment.

Once the tag set is collected, the agent expands it: `docs/api/endpoints/auth` implicitly requires pages for `docs`, `docs/api`, and `docs/api/endpoints` as well, so those parent entries are added automatically. It then inventories what already exists under `Tags/`, computes the three-way diff (create / keep / delete), and acts on it.

Pages in the "keep" set are left untouched — their summaries survive across runs. Pages in the "delete" set are removed and any directories they leave empty are pruned. This covers every `.md` file under `Tags/` that matches no current tag, including one you wrote by hand, so keep your own notes elsewhere. Pages in the "create" set are written from your local template: the agent infers a concise 1–2 sentence summary for each tag (drawing on the tag name, the notes that carry it, and its position in the hierarchy) before substituting `{{TAG_PATH}}` and `{{SUMMARY}}` into the template. A tag that no note carries directly but that exists only as a parent of nested tags gets a category-style summary that describes the tags it groups.

The scanning, diffing, deleting and writing are done by the plugin's `tag-pages` verb in two steps: `plan` reports what would be created, kept and deleted, and `apply` carries it out. The agent's own contribution is the summaries between the two. If either step refuses to run, no page is written or deleted and the run reports the reason it gave. The vault must be inside a git repository, or the plan step refuses.

The Dataview `Index` block inside the default template is identical for every page — all live queries resolve at Obsidian render time.

When the run finishes, the agent reports how many tags it found, how many pages already existed, and which pages it created and deleted. It also lists the paths it touched; it does not commit, so committing them is up to you.

The template must exist before any page can be written. If it's missing, the apply step refuses and tells you to run `/lazy-obsidian.install`, which scaffolds the default template in one step.

## Common adjustments

**Changing how pages look.** Edit `.claude/templates/lazy-obsidian.tag-page-template.md` directly — the DataviewJS block, any frontmatter you want each page to carry, extra headings. Every run reads the template fresh, and your changes apply to newly created pages.

**Resetting a page's summary.** Delete the page under `Tags/` (or the whole `Tags/` folder). The next run treats those tags as new and regenerates the pages with freshly inferred summaries.

**Bootstrapping the template.** If the template is absent, run `/lazy-obsidian.install` — it writes the plugin default and never prompts. Once the file exists it is yours: install leaves it alone on every later run, so your edits survive plugin updates. To reset it to the plugin default, delete it and re-run the install.

**Generating without a model.** The `apply` step of the `tag-pages` verb also accepts `--templated`. It gives each new page a fixed line naming the tag instead of a written summary, in Russian for a Russian-language vault and in English otherwise. The agent never uses this option.

## See also

- [install-and-audit](install-and-audit.md) — installs the plugin and scaffolds the tag-page template as part of the full vault bootstrap
