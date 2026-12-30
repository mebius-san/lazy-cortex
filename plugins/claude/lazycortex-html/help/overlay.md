---
chapter_type: block
summary: "Per-project additions to the markup and CSS canon, kept in two overlay files that are read after the canon and win on conflict."
no_diagram: true
source_skills:
  - lazy-html.install
  - lazy-html.markup-guidelines
  - lazy-html.css-guidelines
  - lazy-html.guidelines-index
last_regen: 2026-12-30
source_sha: d0aad815c4a48db1596691caaf9e2439b8f7535f
surface_sha: 795511ebdd318a355692232569adc5cf60a34af1469474f6c6a1aec31f06389c
code_sha: 9d60468a00df35ef8d499164d9cff15237e841a26e6989bf3b81364640cff891
---
# Overlay: your project's own additions to the markup canon

The canon that `lazycortex-html` ships is the same for every project. Your project is not: it may name its CSS custom properties in a house style, fix a set of layout classes, or settle a Jinja convention the canon leaves open. The overlay is where those conventions live. It is two plain markdown files in your repository, owned by you, that Claude and the reviewer read right after the canon and obey when the two disagree.

Nothing in this block is shipped as an executable. The plugin creates the empty stubs when you install and checks them when you audit; what goes into them is up to you.

## What's in this block

**`docs/guidelines/html/markup_guidelines.md`.** Your additions to `lazy-html.markup-guidelines`: the canon for HTML pages, Jinja templates and template fragments. Use it for conventions about structure, naming, template tags or accessibility that go beyond what the canon says.

**`docs/guidelines/html/css_guidelines.md`.** Your additions to `lazy-html.css-guidelines`: the canon for stylesheets, whether they sit in a `.css` file or in a `<style>` element. Use it for conventions about custom-property names, selector style or file organisation.

Both files start as stubs. Each opens with a heading that names its topic in lower case, `# Project additions to markup guidelines` or `# Project additions to css guidelines`, followed by three comment lines: the file is read by the `lazy-html.*` agents and skills after the canon, the canon it refines lives in the plugin's `references/` folder, and project-specific deltas go below and override the canon on conflict. Everything below those comments is yours to write.

## How they work together

**Creation.** `/lazy-html.install` writes a stub for each overlay that does not exist yet. An overlay that is already there is never touched, whatever it holds, so re-running install after a plugin update cannot overwrite your text. The install report says `overlay-created-N` when it wrote at least one stub and `overlay-already-present` when both files were already in place.

**Precedence.** The canon's index states the order: an overlay is read after the canon file it refines and overrides it on conflict. When the canon asks for one thing and your overlay another, the overlay is what Claude follows while writing markup and what the reviewer judges against. The markup overlay refines the markup canon and the CSS overlay refines the CSS canon, so a change to a template draws on the markup pair and a change to a stylesheet draws on the CSS pair.

**The limit.** An overlay refines the canon; it never switches a check off. Turning a check off, or loosening it with an `exclude` entry, an extra allowed language or a higher line limit, is a configuration change that needs your explicit approval for that exact change, and an overlay is not the place for it. When the markup is right and a check is wrong, the route is a narrow waiver comment on the construct, not a sentence in the overlay. Wherever the check allows a waiver, whoever does the work may add it with a real reason that says why the markup or CSS is right as written; a waiver is never used just to make a finding go away, and a check that does not allow waivers is fixed in the code. The same holds for the project's runner: if you want a different command to run the checks, declare it through the checker settings rather than in the overlay, and keep any runner the overlay names identical to the one configured.

**What to put in it.** Write a convention the project actually holds and a reader can apply without asking: a naming scheme, a required structure, a preference between two forms the canon allows. Keep each entry short and state the rule, not the history. Because the overlay is read after the canon, there is no need to repeat canon rules in it.

**Section markers.** A section of an overlay may open with either or both of two optional HTML comments. Put each on a line of its own, after the section's heading and before its first text.

- `<!-- when: … -->` names the case in which the section is needed. Write it in the words of the work, such as `a template passes a value into an attribute`, not in the words of the rule. An expert job receives guidelines as separate sections with a table of contents, and the table shows this case; a section without the marker is listed by its heading.
- `<!-- overrides: <heading> -->` names the canon heading the section changes, for a section whose own heading differs from the canon's. A section with the same heading as a canon section needs no marker. If the canon repeats that heading, add the enclosing headings, outermost first, joined by ` > `, as in `A > B`.

In an expert job, a section paired with a canon section arrives together with it: the canon text first, then yours, with a line saying that yours wins on conflict. A section that pairs with nothing still arrives, on its own and marked as your project's.

**Keeping it healthy.** `/lazy-html.audit` includes the overlays in its read-only checks. The overlay stub headers check verifies that each overlay opens with its `# Project additions to <topic> guidelines` header, so a reader can tell it from the canon. A missing overlay is a finding whose repair route is `/lazy-html.install`, which writes the missing stub and leaves every existing file alone. An overlay that opens with another header is reported too; restore the header and keep your body. A stub left by an earlier plugin version, with the old header, is rewritten by `/lazy-core.migrate`, which touches only an overlay that still holds that old stub byte for byte and never one you have edited. An overlay that cannot be read as UTF-8 text is a failure to fix by hand, since it holds your own additions.

The overlay links check verifies that every `overrides` marker names exactly one heading of the canon file the overlay refines. A marker that names a heading the canon lacks, or one it repeats, is a `WARN`. The finding names the overlay, its section, the text of the marker and the canon; correct the marker in the overlay by hand, using the `A > B` form when the heading repeats. The check also warns when it cannot judge a link: fix an unreadable project file by hand, or update or reinstall `lazycortex-html` if the fault is in the plugin's own files. If the finding says the `lazycortex-core` plugin cannot be reached, refuses or is too old, install or enable that plugin, then run `/lazy-html.install`.

**Where Claude reads it.** `/lazy-html.check-style` loads the canon from the plugin and then whichever overlays exist, on every run, and treats an overlay as overriding the canon on conflict. The `lazy-html.style` rule points at the same two files, so the overlay applies when you write markup outside a check run too.

## Where this fits

The `discipline` block holds the canon the overlay refines: the two always-on rules and the four reference guidelines. The `install-and-audit` block is where the stubs are created and checked. The `agents` block's reviewer reads the overlay with the canon when it judges the rules that only review can prove, so a convention you record here is held to the same standard as a canon rule.
