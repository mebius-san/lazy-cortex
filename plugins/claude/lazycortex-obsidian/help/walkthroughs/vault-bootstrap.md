---
chapter_type: walkthrough
summary: "Go from a bare repo to a fully-wired Obsidian vault — tag pages, Iconize sync, diagram glue, click-to-zoom — one chained install."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Journey at a glance"
  request: "Sequence diagram showing the vault bootstrap journey: user runs /lazy-obsidian.install, which first installs Dataview into the vault by running the plugin-install verb directly (not via /lazy-obsidian.update-plugin), then chains into /lazy-obsidian.iconize-install (installs folder-notes, obsidian-icon-folder, iconize-reloader, scaffolds icon-map and repaint routine), then in its own snippet step syncs every CSS snippet the plugin ships (mermaid-fit.css, ascii-fit.css, callouts.css) into .obsidian/snippets/ and enables all of them in appearance.json through the snippet-enable verb, and finally chains into /lazy-obsidian.diagram-install, which only installs mermaid-popup for click-to-zoom and never syncs or enables any snippet; ending with the user reloading Obsidian and verifying."
source_skills:
  - lazy-obsidian.install
  - lazy-obsidian.iconize-install
  - lazy-obsidian.diagram-install
  - lazy-obsidian.gen-tag-pages
source_sha: 2eb9215b7c3e09abe0dabcb04863f7421b38f075
surface_sha: a69a77168cbb6d2906555f12c882feec56d0922be5f654c0395c08eded6c13e0
code_sha: 9eff3bd52ac283770df3d334c3e17cbcf4594af40a38acdcdef81fd040db9eef
---
# How do I wire up a fresh vault from scratch?

This walkthrough takes you from a repo with a bare `.obsidian/` directory to a
fully configured vault: Iconize frontmatter-sync with its three hard-dependency
plugins, automatic icon repaint as you work, the diagram render
snippets that make mermaid fences fit the editor column, and click-to-zoom.
The journey is one entry point — `/lazy-obsidian.install` — that chains the
whole setup automatically. You get to the end without running three separate
commands.

## Outcome

After this walkthrough your vault has:

- A tag-page template scaffolded at `.claude/templates/lazy-obsidian.tag-page-template.md`
  (consumed by the `lazy-obsidian.gen-tag-pages` agent) and the **Dataview**
  community plugin installed, so tag pages render their `Index` section once
  you generate them.
- **Iconize** (`obsidian-icon-folder`), **Folder Notes**, and the bundled
  **iconize-reloader** plugin installed and configured with the opinionated
  settings that enable frontmatter-driven icon painting.
- An icon-map scaffold at `.claude/iconize/obsidian-icon-map.json` ready for
  you to populate with role/path-to-icon rules via `/lazy-obsidian.iconize-config`,
  seeded with a `paint_roots` scope so icon painting stays confined to your
  spec content root until you widen it. A tracked snapshot of the shipped
  template sits beside it at `.claude/iconize/obsidian-icon-map.base.json`;
  later installs compare against it to tell your changes from the plugin's.
- The `lazy-obsidian.repaint` routine registered (when the repo runs the
  lazycortex daemon), so icons reconcile after every commit.
- `mermaid-fit.css`, `ascii-fit.css`, and `callouts.css` installed in
  `.obsidian/snippets/` and enabled in `appearance.json` by the base install
  itself, so mermaid SVGs and ASCII diagrams fit the editor column and
  lazycortex's own callout types (`[!decision]`, `[!decision-candidate]`, …)
  get an icon and color automatically.
- The `mermaid-popup` community plugin installed for click-to-zoom on every
  mermaid fence.
- Obsidian's live `data.json` for Iconize listed in `.gitignore` so runtime
  state never creates merge conflicts.

## What you need

- `lazycortex-obsidian` enabled at **project scope** (not global — `.obsidian/`
  and `.mcp.json` are per-repo).
- An Obsidian vault already initialized in the repo root — meaning `.obsidian/`
  exists. Open the folder in Obsidian once to create it if it doesn't exist yet.
- `git` and `python3` on `$PATH`.
- Network access for the initial run so the community-registry lookups can
  resolve `dataview`, `folder-notes`, `obsidian-icon-folder`, and
  `mermaid-popup`.
- `lazycortex-core` enabled (declared as a dependency in `plugin.json`; the
  install pattern is reused).

The install detects its scope from where the plugin is enabled. This
walkthrough assumes project scope. If the plugin is enabled only globally, the
install syncs its rules into `~/.claude/rules/` and skips every vault step
(tag-page template, Dataview, both chains, snippets).

## The journey

### Step 1 — Run the base install

```
/lazy-obsidian.install
```

This is the vault bootstrap entry point. It syncs any plugin rules and the
tag-page template used by the `lazy-obsidian.gen-tag-pages` agent, then
installs **Dataview** into `.obsidian/` by running the plugin's `plugin-install`
verb directly, not through `/lazy-obsidian.update-plugin` (Dataview renders the
`Index` section of tag pages).

The rule sync is quiet: a rule missing from `.claude/rules/` is copied, a stale
copy is overwritten from the shipped source, and a rule the plugin no longer
ships (for example `lazy-obsidian.vault-hygiene.md` from an earlier version) is
left in place and reported as retired. The tag-page template is different — it
is seeded once and never touched again, so you can tailor it freely; later
installs report it as kept-local. If Dataview cannot be fetched, the install
records the failure and carries on: tag pages still render their `Summary`
section, but the `Index` block stays blank until you re-run
`/lazy-obsidian.update-plugin dataview`.

From there the base install chains automatically into
`/lazy-obsidian.iconize-install`, then syncs and enables its own CSS
snippets, then chains into `/lazy-obsidian.diagram-install` — no per-chain
opt-in, no separate commands. Enabling the plugin means full functionality;
the chains and the snippet step always run.

The full set of chained work happens inside this one invocation. Once both
chains and the snippet step are done, the install also seeds the model tier for
the tag-page agent (`lazy-obsidian.gen-tag-pages`) in `lazy.settings.json`, so a
later dispatch of that agent resolves a model without any extra setup.

### Step 2 — Iconize chain: three hard-dependency plugins

The iconize-install chain installs its three hard-dependency plugins in order —
`folder-notes`, `obsidian-icon-folder` (Iconize itself), and the bundled
`iconize-reloader` — by running the plugin's `plugin-install` verb directly for
each. These are non-optional: iconize-sync is non-functional without all three,
so the chain aborts rather than continuing if any one fails.

For each plugin, the `plugin-install` verb:

- Resolves the community registry or reads from the bundled source for
  `iconize-reloader`.
- Fetches `manifest.json`, `main.js`, and `styles.css` from the latest GitHub
  release (backup-safe writes).
- Deep-merges the opinionated override block for that plugin id from
  `templates/obsidian/plugin-settings.json` onto the vault's `data.json`,
  registering the plugin in `community-plugins.json`.

After the plugins land, the chain checks the three Iconize frontmatter-feature
settings (`iconInFrontmatterEnabled`, `iconInFrontmatterFieldName`,
`iconColorInFrontmatterFieldName`) in Iconize's `data.json`. These
must be set to the exact keys the worker writes (`iconize_icon` /
`iconize_color`) for Iconize to paint icons from frontmatter. The check only
reads: it reports **asserted** when the values are current, and
**refused** (quoting the reason) when they are not. It never prompts and never
writes, so a refused result means icons will not paint from frontmatter until
those settings carry the shipped values.

**Verification gate:** if any hard dependency returns FAIL the chain surfaces the
error and stops. Check network connectivity, run
`/lazy-obsidian.update-plugin <id>` directly to see the underlying error, then
re-run `/lazy-obsidian.install`.

### Step 3 — Iconize chain: icon-map, repaint routine, gitignore

With the plugins in place, the chain scaffolds the three remaining artifacts:

**Icon-map** — installs the starter template at
`.claude/iconize/obsidian-icon-map.json`. If the file already exists (re-run
scenario) the chain applies a three-way merge against the snapshot of the
template your map was last merged from (`obsidian-icon-map.base.json`, kept
beside the map and tracked in git). A value only the template changed takes the
template's value, a value only you changed stays, a key the template removed
and you left untouched is removed, and a key only the template added is added
— all silently. A prompt appears only when both sides changed the same key
(including a template removal of a key you changed), and you choose
`keep-authored` or `take-shipped` per key. You are asked about that key again
only when a later template changes it. Without a snapshot (a map from an
older install) the merge is two-way, so any key carrying different values on
both sides is a conflict. Once the map is in place the chain records the
current template as the new snapshot. A schema-version mismatch triggers an
automatic in-place migration when the transform chain is complete.

On a fresh install, the icon-map also gets a top-level `paint_roots` list — the
repo-relative directory prefixes the worker is allowed to paint inside.
Outside those roots the worker neither reads nor writes a note's icon keys, so
the rest of your repo keeps whatever it already has. The seeded value comes
from `spec.vault_root` in `.claude/lazy.settings.json` (falling back to
`specs` when that setting is absent), never a hardcoded template default, and
only when the key doesn't already exist — an icon-map you already authored a
`paint_roots` list into is never widened, narrowed, or overwritten by a re-run.
An icon-map that predates this key keeps painting the whole vault, exactly as
before.

**Repaint routine** — when the repo runs the lazycortex daemon, the chain
registers the `lazy-obsidian.repaint` routine, which repaints icons after each
commit and carries its own bot identity (`git_author: lazy-obsidian.repaint`)
directly on the routine entry, so sibling coordinators — lazycortex-review's
review loop, for instance — never mistake a repaint commit for an operator
edit and wake up on it; without a daemon this step reports `no-daemon` and
moves on. On a re-run, if the registered routine's type, command, watch
trigger, or bot identity no longer match what this install would register (an
older version wrote it), the chain refreshes those in place. Your
`interval_sec`, `branch`, and `ignore_halt` values are kept. If an older install also left a duplicate of that identity in
`lazy.settings.json`'s `experts` table, this run prunes it — the routine's own
identity is now the single record. A git-watch routine only sees commits made
after it starts, so right after registering it the chain also runs one
`reconcile` sweep to paint notes committed before the routine existed, and
reports how many paths it touched (or that the vault was already clean).

The routine commits only notes whose sole difference is their icon keys (a
frontmatter block holding nothing else counts). A note with other uncommitted
edits, or one git does not track yet, gets its previous text back instead, so
the repaint never leaves the tree dirty by its own write. A large repaint lands
as several commits.

**Callbacks directory and legacy cleanup** — the chain creates an empty
`.claude/callbacks/` directory (with a `.gitkeep`) where you can drop
executables for exotic `callback:` matchers. It also removes a leftover
pre-commit shim at `.githooks/pre-commit` from plugin versions before 3.0.0 —
but only when the file carries the plugin's own version marker; a pre-commit
file that is not the plugin's is left untouched. Commit-time repaint now
belongs to the repaint routine, so the old shim could only misfire.

**Gitignore entry** — Iconize's `data.json` at
`.obsidian/plugins/obsidian-icon-folder/data.json` is appended to `.gitignore`
(or `.gitignore` is created if absent). The file is runtime state rewritten on
every icon click; tracking it produces merge conflicts and noisy diffs. If the
file is currently tracked the report tells you to run
`git rm --cached .obsidian/plugins/obsidian-icon-folder/data.json` — the chain
never does this automatically.

**Closing check** — the chain ends by running the worker's version check
(`check-versions`) and a dry-run reconcile. The dry run prints what a full sweep
would change without applying it, so you can see the plan before you run a real
reconcile. An `incompatible` icon-map schema status here is a drift finding:
re-run `/lazy-obsidian.iconize-install` to resolve it.

### Step 4 — Sync and enable render snippets

Back in the base install, between the two chains, it syncs every CSS snippet
it ships into `.obsidian/snippets/` — discovered dynamically, so a future
plugin update that adds a new snippet lands here without a skill change.
Today that's three files:

- `mermaid-fit.css` — fits mermaid SVGs to container width without
  aspect-ratio distortion.
- `ascii-fit.css` — shrinks ASCII-diagram code blocks (`language-text` /
  `language-ascii`) in Reading Mode so wide diagrams fit the editor column with
  horizontal-scroll fallback.
- `callouts.css` — gives lazycortex's own callout types (e.g. `[!decision]`,
  `[!decision-candidate]`) an icon and color; Obsidian renders an unrecognized
  callout type with no styling of its own.

Each snippet is written silently when absent or unchanged. A locally edited
snippet is merged silently when the shipped change and your edit touch disjoint
regions; only a same-region conflict prompts you.

After the snippets land, the base install enables all three in
`appearance.json` under `enabledCssSnippets` — this is the one writer of that
array. `/lazy-obsidian.diagram-install` only declares the two diagram-fit
snippets it depends on; it does not install or enable them itself. The enable
step only adds entries and never removes one. If a plugin update withdraws a
snippet, its entry stays in the array until you remove it, for example by
switching it off under Settings → Appearance → CSS snippets.

**Verification gate:** if the report shows any snippet outcome of `deferred`
(snippet file absent — can happen if a conflict earlier in the run was
kept-local in a way that prevented writing), re-run `/lazy-obsidian.install`
after resolving the conflict. If it shows `refused` with a reason, the
`appearance.json` file could not be edited safely and was left as it was;
fix what the reason names and re-run.

### Step 5 — Diagram chain: click-to-zoom

The diagram-install chain then runs. It installs `mermaid-popup` by running
the `plugin-install` verb directly — this adds click-to-zoom (10% zoom step per
scroll wheel tick) on every mermaid fence. The CSS snippets that make diagrams
fit the editor column were already synced and enabled by the base install in
the previous step; this chain only declares them so `appearance.json` keeps a
single writer, and adds the click-to-zoom plugin on top.

A registry fetch failure here does not abort the chain: mermaid SVG fit and
the transparent-background theme directive still work via the CSS snippets
alone, and you can re-run `/lazy-obsidian.update-plugin mermaid-popup` later.

### Step 6 — Read the install report and act on next steps

Both chains and the snippet step print a structured report at the end of the
single `/lazy-obsidian.install` invocation. Scan it for:

- Any rule reported as **installed** or **refreshed** — restart Claude Code,
  because rules are loaded at session start.
- Any **kept-local** outcome (icon-map merge conflict or CSS snippet conflict
  you chose to keep) — note the key or region so you can reconcile it later.
- A **refused** outcome on the Iconize frontmatter settings (Step 2) —
  Iconize is not configured to paint from frontmatter; no prompt was raised and
  nothing was written. Fix the settings the quoted reason names, then re-run.
- A **refused** outcome on the snippet enable step (Step 4) — see the
  verification gate there.
- Any **kept-orphan** notes — a pre-1.0.0 vault-local protocol doc or a
  stale PostToolUse entry in `.claude/settings.json` that the chain left in
  place. The report names each file; remove them manually if you want a clean
  setup.
- A WARN if `data.json` is currently tracked in git (action: run
  `git rm --cached .obsidian/plugins/obsidian-icon-folder/data.json`).
- Any **enabled** outcome from the snippet sync step (Step 4) — this means you
  need to **reload Obsidian** (or click ↻ next to each snippet in Settings →
  Appearance → CSS snippets) before the snippets take effect mid-session.
- Any **refreshed** outcome on the repaint routine (Step 3) — a previous
  install wrote an older shape of the routine (its type, command, watch
  trigger, or bot identity) and this run brought it current; your
  `interval_sec`, `branch`, and `ignore_halt` values were preserved.
- A **kept-orphan** note for a legacy `mermaid-no-bg.css` snippet — the diagram
  chain leaves it in place; it is now redundant because mermaid fences carry a
  transparent-background directive, and you can delete it by hand.
- Any **failed:** outcome for `mermaid-popup` — note the reason and re-run
  `/lazy-obsidian.update-plugin mermaid-popup` when the network is available.
- A `paint-roots-seeded=<vault_root>` annotation on the icon-map line (Step 3)
  — confirms which directory prefix icon painting is scoped to on this run.

### Step 7 — Reload Obsidian and verify

Reload Obsidian (Cmd-R / Ctrl-R, or quit and reopen) so the newly installed
plugins and enabled snippets take effect.

Verify the result:

1. **Iconize** — in the file explorer, open any note, add
   `iconize_icon: LiInfo` to its frontmatter, save. The icon should appear
   next to the file name immediately. This checks Iconize itself;
   `paint_roots` limits only which notes the plugin's repaint writes icon keys
   into.
2. **mermaid-fit** — open a note containing a mermaid fence; the rendered SVG
   should fit the reading-pane width without overflowing.
3. **mermaid-popup** — click a rendered mermaid diagram; it should open in a
   zoom overlay.

If Iconize isn't painting from frontmatter, re-run `/lazy-obsidian.iconize-install`
(the `check-versions` step will surface any remaining drift) or open Obsidian's
plugin settings for Iconize and confirm the frontmatter field names are
`iconize_icon` / `iconize_color`.

## After you're done

The install is idempotent — re-run `/lazy-obsidian.install` any time to pick
up template changes after a plugin update, bring a newly cloned repo up to the
same baseline, or reconcile an older run's repaint routine to the current shape.

**Generate your first tag pages.** The template scaffolded in Step 1 doesn't
populate `Tags/` by itself. Ask Claude to regenerate tag pages (e.g.
"regenerate tag pages") to dispatch the `lazy-obsidian.gen-tag-pages` agent —
it scans every note's `tags:` frontmatter, creates pages under `Tags/` for new
tags, and removes stale ones. Existing pages are never rewritten; re-run it any
time tags change. The agent writes the files but does not
commit them; it reports the touched paths for you to commit. It refuses,
writing nothing, if the tag-page template from Step 1 is missing.

**Seed your icon registry.** The icon-map scaffold is intentionally empty.
Run `/lazy-obsidian.iconize-config` to add role/path-to-icon rules — that skill
is the canonical way to edit the registry without hand-editing JSON. Once rules
are in place, run `/lazy-obsidian.iconize-sync reconcile` to apply them across
all matched notes; Iconize and `iconize-reloader` repaint from the frontmatter
the worker writes.

**Widen where icons are allowed to paint.** The seeded `paint_roots` list
keeps icon painting scoped to your spec content root. If your notes live
elsewhere too, edit `paint_roots` directly in
`.claude/iconize/obsidian-icon-map.json` — it's a structural key, not a
registry entry, so `/lazy-obsidian.iconize-config` doesn't manage it. Removing
the key opens the whole vault back up, while an empty list stops the plugin
from painting any note.

**Install a single plugin out-of-band.** If you need to refresh one vault
plugin independently (e.g. after the community registry ships a new version),
use `/lazy-obsidian.update-plugin <id>`. Pass `--bundled` for
`iconize-reloader`.

**Diagram authoring.** The render glue installed here — CSS snippets from the
base install, click-to-zoom from the diagram chain — is the Obsidian-side
half. The lazycortex-diagram engine (`/lazy-diagram.draw`) is the recommended
producer — it emits mermaid fences with the correct theme directive so SVGs
inherit the panel background. The diagram-install chain works whether or not
`lazycortex-diagram` is enabled; it is useful for any vault that contains
mermaid fences.

## Journey at a glance

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant obsidianInstall as /lazy-obsidian.install
  participant iconizeInstall as /lazy-obsidian.iconize-install
  participant diagramInstall as /lazy-obsidian.diagram-install
  participant vault as Vault

  user->>obsidianInstall: run /lazy-obsidian.install
  obsidianInstall->>vault: install Dataview via plugin-install verb
  Note over obsidianInstall,vault: runs the verb directly, not via /lazy-obsidian.update-plugin
  obsidianInstall->>iconizeInstall: chain into iconize-install
  iconizeInstall->>vault: install folder-notes, obsidian-icon-folder, iconize-reloader
  iconizeInstall->>vault: scaffold icon-map and repaint routine
  iconizeInstall-->>obsidianInstall: iconize setup done
  obsidianInstall->>vault: sync mermaid-fit.css, ascii-fit.css, callouts.css into .obsidian/snippets/
  obsidianInstall->>vault: enable all snippets in appearance.json via snippet-enable verb
  obsidianInstall->>diagramInstall: chain into diagram-install
  diagramInstall->>vault: install mermaid-popup for click-to-zoom
  Note over diagramInstall,vault: no snippet sync, no snippet enable
  diagramInstall-->>obsidianInstall: diagram setup done
  obsidianInstall-->>user: bootstrap finished
  user->>vault: reload Obsidian and verify
```
