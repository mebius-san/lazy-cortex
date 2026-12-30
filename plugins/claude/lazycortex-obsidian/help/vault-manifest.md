---
chapter_type: block
summary: "Carry a vault's whole Obsidian configuration as one tracked, reviewable file that any checkout can rebuild from."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How capture and deploy fit together"
  request: "Flow diagram: on the source machine, lazy-obsidian.capture snapshots .obsidian/ into .obsidian.manifest.json and commits it; that commit reaches a second checkout via git; on the second machine (fresh clone, .obsidian/ absent), lazy-obsidian.deploy reads the manifest and rebuilds .obsidian/. For each plugin the first decision is whether it ships bundled inside lazycortex-obsidian: if yes, the bundled copy is installed without asking GitHub for it; if no, its latest GitHub release is fetched; if that release cannot be fetched, the local cache is used; if nothing is cached, the plugin is skipped and reported. Then the operator opens Obsidian once so plugins run their own settings migrations."
  kind_hint: flow
source_skills:
  - lazy-obsidian.capture
  - lazy-obsidian.deploy
source_sha: c7f38c5da0fbdd5b12e90a7bdd02d1dd5a60ad8a
surface_sha: 80374d86f3c650418ef62f279bb4f4e6a2b332634186b2520db0e7fc78ea95c4
code_sha: 9a6d12f914cf6507943f599409bed1db6f798b48c2ffec43b58b8d50a6fd214d
---
# Vault manifest — carry your Obsidian config as one tracked file

Obsidian's `.obsidian/` directory is not something you want in git directly — it is a hundred-odd files, several of them rewritten wholesale by the mobile app or by a plugin's own settings migrations, and committing it invites merge conflicts on files nobody meant to touch by hand. The vault-manifest block gives you a middle ground: `/lazy-obsidian.capture` snapshots the whole `.obsidian/` surface into one tracked, reviewable JSON file, `.obsidian.manifest.json`, and `/lazy-obsidian.deploy` rebuilds `.obsidian/` from that file on any checkout that needs it. Your vault's configuration travels through git as a single diff you can actually read, not as a pile of binary-ish plugin state.

## When you'd use this

- Cloning a repo whose Obsidian vault you've never opened on this machine — deploy rebuilds the whole config in one pass.
- Changed a setting, added a plugin, or tweaked a snippet or theme, and want that change to reach every other checkout — capture records it.
- Setting up a new machine or a fresh CI-style checkout where `.obsidian/` should exist but doesn't yet.
- Migrating a vault off blanket-committing `.obsidian/**` and onto the single-file manifest instead.
- Confirming that an API token or password living in some plugin's settings never ends up committed — the worker refuses to record secrets and tells you what it skipped.

## How it fits together

You run `/lazy-obsidian.capture` after changing anything under `.obsidian/` — install a plugin, tweak a setting, drop in a snippet, switch the theme. It runs the manifest worker's capture step, which walks the config directory and writes `.obsidian.manifest.json`: the list of installed plugins with their settings, snippet filenames (and whether each is vault-owned or plugin-shipped), the active theme, and top-level config files. Anything that looks like a secret — an API key, a password — is deliberately left out and reported as `secrets_omitted`, so you know to enter it by hand on any machine that deploys from this manifest. The check also drops any long unbroken base64-style value of 40 characters or more, even a harmless one, so read that list. Capture is idempotent: re-running it on an unchanged vault rewrites the same bytes and commits nothing. It reviews the diff before committing (`git diff --stat`), so a plugin's schema-migration rewrite doesn't slip past you unnoticed. The commit carries the manifest and only the manifest.

On any checkout that needs `.obsidian/` — a fresh clone, a machine that never opened this vault — you run `/lazy-obsidian.deploy`. It reads `.obsidian.manifest.json` and rebuilds the config directory: the plugins installed, the captured settings layered on top, snippets, and the top-level config files restored. A plugin that ships bundled inside this LazyCortex plugin, such as `iconize-reloader`, is installed from that bundled copy first, without asking GitHub for it. Every other plugin comes from its latest GitHub release, or from your local cache when the release cannot be fetched. The theme is fetched the way Obsidian fetches one: the manifest carries only the name, and deploy resolves that name through the community theme catalogue and reads the theme's two files off its repository's default branch. A copy already in the vault is replaced, on the same terms as the settings, snippets, and plugins around it. Deploy tells you which source each plugin landed from: `bundled`, `upstream` (fetched fresh from GitHub), or `cache` (the copy an earlier deploy saved, used when GitHub was unreachable or the release lacked assets). Deploy never pins a plugin to the exact version it was captured under — a plugin migrates its own settings forward the first time Obsidian opens it, which is why deploy always ends with a reminder to open Obsidian once after it finishes. If `.obsidian/` already exists at the target — this checkout already has a configured vault — deploy asks before overwriting, since local changes made since the last capture would be lost. That includes any token or password you typed into a plugin's settings: the manifest does not carry it, so enter it again afterwards.

Neither skill touches `workspace*` files, bookmarks, caches, or obsidian-git authentication — those are genuinely local. Iconize's `data.json` is captured and deployed like any other plugin's settings, except that only its settings-like blocks (`settings`, `rules`) travel: the per-path icon entries are rebuilt by `iconize-reloader` from your notes' frontmatter rather than by this block, and the recently used icons stay on each device: deploying over an existing vault keeps the list that device already has.

## Personal state stays on each device

Two things in a vault belong to whoever is using a device, not to the vault itself: Obsidian's bookmarks (`bookmarks.json`) and Iconize's list of recently used icons (`recentlyUsedIcons`). Capture no longer records either one, deploy never lays them down, and the drift report never lists them. Each device keeps its own `.obsidian/bookmarks.json`, and nothing in this block reads or overwrites it — so bookmarking a note on your phone no longer leaves the manifest stale on your laptop, and one person's bookmarks no longer reach every clone that pulls the manifest.

Deploy applies this even to a manifest written by an earlier release that still carries those entries: it ignores them and does not bring them back.

### Cleaning an existing manifest

A manifest captured before this change still holds both entries until they are removed. Two migration steps do it for you when you run `/lazy-core.setup` after updating the plugin: `001-manifest-personal-state`, and `002-manifest-nested-recent-icons` for a manifest that still carries the recently used icons after the first step. Each runs the manifest worker's `strip-personal` verb, which removes exactly those two entries and leaves every other key, its value, and its order as they were. It only edits `.obsidian.manifest.json`; it never reads or writes `.obsidian/`. Commit the resulting change to the manifest like any other. After that, a fresh `/lazy-obsidian.capture` stays free of both.

## Common adjustments

**Passing a different vault root.** Both skills take an optional positional argument for the repo root; omit it and they use the current repo (`git rev-parse --show-toplevel`).

**A vault still tracks `.obsidian/**` directly.** Capture never untracks it or edits `.gitignore` for you — it tells you once, in its summary, the two commands to run by hand: add `.obsidian/` to `.gitignore`, then `git rm -r --cached .obsidian`. That's a one-time migration you do deliberately, not something the skill does silently.

**Capture says there is no `.obsidian/` to capture.** The checkout has no vault config yet. If a manifest already exists, run `/lazy-obsidian.deploy`; otherwise open the folder as a vault in Obsidian first, then capture.

**Deploy says there is no `.obsidian.manifest.json`.** This vault was never captured. Run `/lazy-obsidian.capture` on a machine where the vault is configured, commit, pull on this checkout, and re-run deploy.

**The capture diff is huge on a vault that barely changed.** A plugin rewrote its whole settings file, usually a schema migration after an update. Read the diff before accepting the commit; the manifest is a reviewed file, and that review is the point. The first capture after a plugin update can also show changes of layout only, such as short lists now written on one line.

**A plugin is reported as not in the community catalog.** It has no public catalog entry, so deploy cannot find where to fetch it. A plugin like that either needs its source repository recorded in its manifest entry (as `owner/name`) or has to ship bundled with the LazyCortex plugin. Without either, and with no cached copy, deploy skips it and reports the error, and the rest of the vault is still written. Capture does not carry a hand-added repository entry over, so check the diff after the next capture and put it back.

**Deploy reports `secrets_omitted`.** Expected, not an error — the manifest deliberately never carries API tokens or passwords. Enter each listed value into Obsidian by hand after deploy finishes.

**A plugin reports `served from cache` after deploy.** GitHub was unreachable, or the release lacked the expected assets. Re-run deploy later when the network is back to pull the real latest release instead of the cached copy.

**A theme is named in the deploy errors.** A `served from cache` message means the cached copy was installed. Any other message means the theme was not installed; it says why, for example no catalogue entry, an HTTP failure, or no network. Re-run with network access — the first successful fetch caches the theme for later offline deploys. A theme that is not in the community catalogue has to be copied into `.obsidian/themes/` by hand.

**Icons and folder colours are missing after deploy.** The per-path icon entries are expected to be absent right after a deploy — `iconize-reloader` rebuilds them from your notes' frontmatter once Obsidian opens, or you can run `/lazy-obsidian.iconize-sync reconcile` yourself. If they stay missing, check Iconize's settings in Obsidian: the option to read icons from frontmatter must be on, and the field names must be `iconize_icon` and `iconize_color`. A manifest captured before Iconize settings were recorded carries no Iconize data at all, so the deployed vault starts without them. Fix those settings in the live vault, then re-run `/lazy-obsidian.capture` so the manifest carries them from now on. `iconize-reloader` also corrects those settings on its own each time it loads, and on desktop whenever Iconize rewrites its file, unless you have switched that correction off in its settings.

**Deploying onto a checkout that already has `.obsidian/`.** Deploy asks before overwriting; default is to cancel. Say yes only when you're sure the manifest is more current than whatever local config is already there.

**My bookmarks did not arrive on the new machine.** Expected. Bookmarks are per-device personal state and are neither captured nor deployed; set them up again on each device.

## Where this fits

`/lazy-obsidian.audit` is the read-only companion: it compares the live `.obsidian/` against the manifest and reports drift — settings that differ, plugins installed but not captured (or the reverse), a plugin enabled on one side only. Personal state is outside that comparison. When it reports drift you meant to keep, run `/lazy-obsidian.capture`; when the manifest is the side you trust, run `/lazy-obsidian.deploy`.

## How capture and deploy fit together


```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  captureSnapshot["Source machine: lazy-obsidian.capture snapshots .obsidian/ into .obsidian.manifest.json and commits it"]
  freshClone["Second machine: fresh clone, .obsidian/ absent"]
  deployManifest["lazy-obsidian.deploy reads the manifest and rebuilds .obsidian/"]
  pluginBundled{"Plugin ships bundled inside lazycortex-obsidian?"}
  installBundled["Install the bundled copy"]
  releaseFetched{"Latest GitHub release fetched?"}
  installRelease["Install the latest GitHub release"]
  cacheAvailable{"Cached in the local cache?"}
  useCache["Use the local cache"]
  skipPlugin["Plugin skipped and reported"]
  openObsidian["Operator opens Obsidian once so plugins run their own settings migrations"]

  captureSnapshot -->|reaches via git| freshClone
  freshClone -->|runs| deployManifest
  deployManifest -->|checks each plugin| pluginBundled
  pluginBundled -->|yes| installBundled
  pluginBundled -->|no, fetch| releaseFetched
  releaseFetched -->|yes| installRelease
  releaseFetched -->|no| cacheAvailable
  cacheAvailable -->|yes| useCache
  cacheAvailable -->|no| skipPlugin
  installBundled -->|then| openObsidian
  installRelease -->|then| openObsidian
  useCache -->|then| openObsidian
  skipPlugin -->|then| openObsidian

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class captureSnapshot entry
  class freshClone action
  class deployManifest action
  class pluginBundled guard
  class installBundled action
  class releaseFetched guard
  class installRelease action
  class cacheAvailable guard
  class useCache action
  class skipPlugin error
  class openObsidian success
```
## See also

- [`install-and-audit`](install-and-audit.md) — the broader vault bootstrap block; run it first on a brand-new vault before this block's manifest has anything to capture.
