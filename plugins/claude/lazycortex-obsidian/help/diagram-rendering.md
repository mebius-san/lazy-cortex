---
chapter_type: block
summary: "Install click-to-zoom for mermaid diagram fences in Obsidian; fit-CSS lives in the shared install step, not here."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-obsidian.diagram-install
source_sha: 2eb9215b7c3e09abe0dabcb04863f7421b38f075
surface_sha: 4a81947bc8e8e2f50fd7f6c879eb5c141c14b021412c86d0445a4872a3241ada
code_sha: 5badbda891ea970f330670b1c9c57d2f1175e39a7cd13b0c6fd8bbba02f34963
---
# Diagram rendering

This block solves one job: clicking a mermaid diagram in Obsidian zooms it. `/lazy-obsidian.diagram-install` installs `mermaid-popup`, the community plugin that lets you click any mermaid fence in Reading Mode to zoom it. That is the only artifact this skill writes to your vault. It does **not** install or enable the CSS snippets that fit mermaid SVGs and ASCII diagrams to your editor column — `mermaid-fit.css` and `ascii-fit.css` are installed and enabled by `/lazy-obsidian.install`'s shared snippet step instead, so there is only one writer of `appearance.json`'s `enabledCssSnippets` array in a given run.

You do not need the lazycortex-diagram engine installed for this to be useful. Any vault that already contains mermaid fences benefits from the popup plugin; the engine is the recommended producer, not a requirement.

## What's in this block

**`/lazy-obsidian.diagram-install`** is the block's only member. It sets up click-to-zoom in one command: it finds your vault, installs or refreshes `mermaid-popup` with an opinionated zoom setting, and checks for a leftover legacy snippet from an earlier diagram skill. It is idempotent, so you can run it any time.

## When you'd use this

- You want click-to-zoom on mermaid fences without configuring it yourself.
- You just enabled lazycortex-obsidian and want the full diagram experience wired up alongside Iconize.
- You updated the plugin and want to pick up revised `mermaid-popup` zoom-ratio overrides.

**Mermaid fences overflowing the column, sitting on a white box, or clipped ASCII diagrams are not this skill's job.** Those symptoms are fixed by `/lazy-obsidian.install`'s shared snippet step — run that instead.

## How they work together

Running `/lazy-obsidian.diagram-install` takes care of click-to-zoom in a single command. It first locates your repo root via `git rev-parse --show-toplevel` and verifies that `.obsidian/` is present — if Obsidian has never been opened in this repo, it tells you to open it once first, then re-run.

With the vault confirmed, it runs the `plugin-install` verb of the plugin's own command-line tool for `mermaid-popup`. That verb resolves the plugin from the Obsidian community registry, fetches the latest release binaries, applies the opinionated override block (10% zoom step per scroll wheel tick, calibrated for diagram fences), and registers the plugin as a community plugin. The verb is version-aware and idempotent, so this step runs unconditionally on every call — "manifest present" doesn't mean "already current". The run report shows the outcome as three states, `binary`, `overrides`, and `community`, plus any warnings the verb raised. If the current release cannot be fetched, the verb falls back to the copy of `mermaid-popup` it cached from an earlier successful download. It installs from that copy and adds a warning to the report. It refuses only when nothing cached can serve the plugin, or when another check or the file write fails. On a refusal the skill reports the verb's reason as a failure and continues rather than aborting: mermaid SVG fit and theme color still work via the CSS snippets alone (once `/lazy-obsidian.install` has enabled them).

Finally, it checks for a legacy `mermaid-no-bg.css` snippet left behind by an earlier diagram skill. The current engine ships every mermaid fence with a transparent-background theme directive, making that snippet redundant — the skill leaves it in place (it does no harm) and notes it in the run report so you can remove it manually if you want a clean snippets directory.

## Common adjustments

**Re-running after a plugin update.** At project scope, `/lazy-obsidian.install` chains into this skill unconditionally. If you update lazycortex-obsidian and want to pick up revised `mermaid-popup` overrides without re-running the full install, run `/lazy-obsidian.diagram-install` directly — it is idempotent and safe to re-run at any time.

**Installing or refreshing the popup plugin independently.** Use `/lazy-obsidian.update-plugin mermaid-popup` directly — this is also the route the skill's report points you to when its install step failed. It is version-aware and no-ops when the vault already has the current release.

**Legacy `mermaid-no-bg.css`.** Vaults that previously used an earlier diagram skill may have a `mermaid-no-bg.css` snippet in `.obsidian/snippets/`. The engine's built-in transparent-background directive makes it redundant. The skill detects it, leaves it in place, and notes it in the run report so you can remove it manually if you want a clean snippets directory.

## When something goes wrong

**"No Obsidian vault found" abort.** The repo root has no `.obsidian/` folder. Open the repo in Obsidian once so it creates the folder, then re-run `/lazy-obsidian.diagram-install`.

**The run report shows `failed:<reason>` for `mermaid-popup`.** The `<reason>` text says what stopped the install. The possible causes are:

1. The community registry could not be fetched and nothing cached could serve the plugin.
2. The plugin was not found in the registry and nothing cached could serve it.
3. The release could not be downloaded and nothing cached could serve it.
4. `.obsidian/community-plugins.json` exists but is not a JSON array.
5. The zoom override could not be merged, for example because the plugin's `data.json` is not a valid JSON object.
6. The plugin files could not be written. The previous files are restored.

A refused install does not remove a copy of `mermaid-popup` that is already in the vault. If there is none, click-to-zoom is unavailable until the plugin is installed. Diagram fit and theme color keep working through the CSS snippets once `/lazy-obsidian.install` has enabled them. Fix the cause the reason names, then re-run `/lazy-obsidian.update-plugin mermaid-popup`, or install the plugin from Obsidian's Community Plugins UI.

**The run report warns that the cached bundle was installed.** The current release could not be fetched, so the version in the vault may be older than the latest one. Re-run `/lazy-obsidian.update-plugin mermaid-popup` when the network is back.

## Where this fits

`/lazy-obsidian.install` owns the fit-CSS snippets and chains into this skill as part of the full vault bootstrap. Diagram authoring itself belongs to the lazycortex-diagram engine; this block only makes the result zoomable.

- [Obsidian vault setup](./install-and-audit.md) — the `install-and-audit` block that owns the fit-CSS snippets and chains into this skill as part of the full vault bootstrap
