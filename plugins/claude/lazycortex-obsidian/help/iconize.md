---
chapter_type: block
summary: "Scaffold, configure, and run the iconize-sync system to keep Obsidian file and folder icons in sync with your vault's frontmatter-driven icon registry."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the three skills fit together"
  request: "Flow diagram showing the three-skill iconize block: iconize-install scaffolds plugins + icon-map + hooks; iconize-config edits the icon-map registry; iconize-sync runs the worker to write iconize_icon/iconize_color into note frontmatter; the Iconize plugin paints file icons straight from that frontmatter; the iconize-reloader plugin reads folder-note frontmatter and writes folder entries into Iconize data.json (the reloader never paints by itself and the worker never writes data.json), and Iconize paints folder icons from those entries."
  kind_hint: flow
source_skills:
  - lazy-obsidian.iconize-install
  - lazy-obsidian.iconize-config
  - lazy-obsidian.iconize-sync
source_sha: 2eb9215b7c3e09abe0dabcb04863f7421b38f075
surface_sha: cac07af44bd36014fe9baa2afa8a4df55af77c7309b5299b8e06cf0a01e194e7
code_sha: 547d56a3a5356116398f7636d09ffe11c952729a6b1dd02ac35dcddbe41bdace
---
# Iconize — frontmatter-driven icon management for Obsidian vaults

The iconize block gives you a declarative, version-controlled way to keep every file and folder icon in your Obsidian vault in sync with the vault's own frontmatter semantics. Instead of clicking icons one by one inside Obsidian, you maintain a registry — a JSON map of roles, stages, statuses, and any other domain you care about — and the worker writes the correct `iconize_icon` and `iconize_color` keys into each note's YAML frontmatter automatically. The Iconize plugin reads those keys live and paints icons in file tabs and titles; the bundled iconize-reloader plugin watches folder-note frontmatter and bridges it into folder icons in the file explorer. When Notebook Navigator is installed, the reloader also keeps it reading the same two keys.

Three skills divide the work cleanly: `/lazy-obsidian.iconize-install` sets up the entire system from scratch in a single pass; `/lazy-obsidian.iconize-config` is a wizard for editing the icon registry without touching the file by hand; and `/lazy-obsidian.iconize-sync` runs the worker that reconciles the registry into your vault's notes.

## When you'd use this

- Setting up Iconize on a fresh repo or after cloning a project that has an Obsidian vault — install all three dependency plugins and scaffold the registry in one command.
- Extending or refining the icon scheme after adding new frontmatter roles, stages, or status values to your vault.
- Applying a changed registry across the whole vault, a path prefix, or just the files touched in a pending commit.
- Keeping icons consistent across machines — the registry lives in `.claude/iconize/obsidian-icon-map.json` and is tracked by git, together with the `obsidian-icon-map.base.json` snapshot the install merges against; Iconize's runtime `data.json` is gitignored because the worker regenerates it.
- Upgrading a vault that still carries an old `.githooks/pre-commit` shim from a pre-3.0 install — re-running `/lazy-obsidian.iconize-install` removes it for you.
- Keeping the worker's painting confined to the part of the repo that actually holds your semantic content — e.g. a spec catalog — so notes elsewhere in the repo keep whatever icons they already have.

## How it fits together

You start with `/lazy-obsidian.iconize-install`. This skill installs the three required Obsidian plugins (`obsidian-icon-folder`, `folder-notes`, and the bundled `iconize-reloader`) into your vault through the `plugin-install` verb (version-aware and idempotent, so a re-run brings each one current; if any of the three cannot be installed or updated, the whole install stops with the reason rather than carrying on without it), scaffolds the icon-map at `.claude/iconize/obsidian-icon-map.json`, registers the `lazy-obsidian.repaint` daemon routine (when the repo runs a daemon), and adds Iconize's `data.json` to `.gitignore` so runtime state does not pollute commits. It also asserts the Iconize frontmatter-feature settings (`iconInFrontmatterEnabled`, `iconInFrontmatterFieldName`, `iconColorInFrontmatterFieldName`) in your vault's plugin config so the worker's output keys match what Iconize expects to read. Those settings are merged in while the Iconize plugin is installed; the later settings step only verifies them. It never asks about a conflict and never overwrites: if the settings do not carry the required values, the install refuses that setting, reports it as refused with the command's output, and carries on with the remaining steps. Icons will not paint from frontmatter while the settings carry other values. The iconize-reloader plugin also corrects these three keys when it loads; re-run the install to confirm them. The install is quiet and idempotent — safe to re-run on any repo that already has it set up. On an icon-map you already have, a re-run merges the shipped template into it without overwriting your work: it records a git-tracked snapshot of the template it last merged from, `.claude/iconize/obsidian-icon-map.base.json`, beside the icon-map, and compares your file and the new template against that snapshot. An entry only the template changed takes the template's value, an entry only you changed stays, an entry only the template added is added, and an entry the template dropped is removed when you never touched it — so template removals reach your vault too. Only a key that both sides changed (a template removal of an entry you changed included) is a real conflict, and the install asks about each one separately: keep your value or take the shipped one. A map that has no snapshot yet is compared two ways, so any shared key whose values differ is asked about. Your `paint_roots` value is never asked about. Commit the snapshot with the icon-map so every machine merges from the same baseline. Re-running it also keeps the daemon routine's wiring current: `type`, `watch`, `command`, and `git_author` are corrected to the shipped value on every run — typically because an older plugin version registered the routine on a different shape — while `interval_sec`, `branch`, and `ignore_halt` are yours to tune; reconcile only fills them in when the recorded entry never carried them, and never touches a value you already set. The same re-run drops the duplicate bot identity older versions parked in the `experts` table: the routine carries its own `git_author` now, and an experts entry naming no agent fails the runtime's own preflight. When the repo runs a daemon, the install also runs one full reconcile and commits what it repainted, because the routine reacts only to commits made after it was registered. The install also creates a git-tracked `.claude/callbacks/` directory, empty apart from a `.gitkeep`, where you can drop executable scripts that implement unusual `callback:` matchers. The vault root the install and worker resolve against is always your repo's git toplevel, so nothing here depends on where `.obsidian/` happens to sit.

Commit-time repaint is entirely the `lazy-obsidian.repaint` daemon routine's job now — there is no pre-commit shim any more. If your vault still has one from an older install (a `.githooks/pre-commit` file with the shim's `HOOK_VERSION` marker), `/lazy-obsidian.iconize-install` removes it automatically and unsets `core.hooksPath` if `.githooks/` ends up empty; a foreign `pre-commit` file without that marker is left alone. Nothing here disturbs the PostToolUse hook that already keeps individual notes current as you edit them — that hook ships with the plugin itself and is unaffected.

The install also tells you which plugin-shipped icon registries are visible from this vault. Any LazyCortex plugin can ship its own `references/<namespace>.iconize-registry.json` alongside its skills; the worker discovers and composes those live on every reconcile without ever merging them into your local icon-map, so a plugin's own iconography ships and updates with the plugin, not with your vault's registry file.

On a fresh install, the icon-map also seeds a top-level `paint_roots` list — the repo-relative directory prefixes the worker is allowed to paint inside. Outside those roots the worker neither reads nor writes a note's icon keys, so the rest of your repo keeps whatever it already has. The seeded value comes from `spec.vault_root` in `.claude/lazy.settings.json` (falling back to `specs` when that setting is absent), never from a hardcoded template default, and only when the key doesn't already exist — an icon-map you already authored a `paint_roots` list into is never widened, narrowed, or overwritten. An icon-map that predates this key (or one where you deliberately never added it) still paints the whole vault, exactly as before.

Once the system is scaffolded, `/lazy-obsidian.iconize-config` is how you grow the registry. It walks you through adding, editing, or removing entries in any named registry (roles, steps, requests, or a custom one you name) via one-question-at-a-time prompts. Each entry needs a key name, a Lucide icon name (PascalCase with `Li` prefix) or emoji, and an optional lowercase hex color (`#rgb` or `#rrggbb`). After every session the skill writes the updated JSON back with stable formatting. Run `/lazy-obsidian.iconize-sync reconcile` after any registry edit so the new entries land in your vault's frontmatter.

`/lazy-obsidian.iconize-sync` is the worker dispatcher. Its most-used subcommands are:

- `reconcile` — walks all `.md` files (or a `--prefix` subtree) and rewrites `iconize_icon` / `iconize_color` everywhere the registry has an opinion. Scaffolding templates (`.claude/templates/` and a plugin's own `templates/` tree) are never painted. A file no rule claims is left untouched: the worker never strips icon keys, so anything another tool wrote survives.
- `sync <path>` — resolves and rewrites a single file; this is what the PostToolUse hook calls after every Write or Edit to keep things current without a full sweep.
- `sync-paths <path>...` — resolves several named notes in one pass and reports every rewritten file in a `touched` array. It is the door for another plugin's committing routine: that routine runs it on the paths it is about to commit and folds `touched` into its own commit, so the repaint rides in the same commit. It only rewrites the working tree and never stages or commits; a named path that is not markdown, does not exist, or that no rule claims is skipped.
- `reconcile-commit [<sha>]` — what the `lazy-obsidian.repaint` routine runs: it repaints every directory one commit touched, then commits the notes whose icons drifted. Only a note whose whole diff is confined to its own `iconize_icon` / `iconize_color` lines joins that commit (a frontmatter block holding nothing else counts, so a note that had no frontmatter lands too). A note with any other change, and a note git does not track yet, is left uncommitted and gets its previous text back, so your own edits never ride a bot commit and the run does not leave the tree dirty. The result lists those notes under `restored`. A large repaint commits in parts of up to 25 notes, so one commit of yours can produce several icon commits. A commit the routine made itself is skipped. A callback that does not answer within 10 seconds leaves the notes that depend on it with their current icons. It exits 6 when the repaint commit does not land, 7 when it stops with notes left for the next run of the same commit, 143 when it is terminated, and 1 when a note could not be repainted or put back.
- `reconcile-dirty` — safety net for files written via Bash or bulk renames that bypass the PostToolUse hook; run it yourself after such a batch. It repaints every directory that holds a changed note, nested folders included, so a changed note at the repo root repaints everything in scope.
- `check-versions` — confirms the icon-map's `schema_version`, and its `min_hook_version` when it declares one, are compatible with the installed worker.

The PostToolUse hook (on Write/Edit) plus the `lazy-obsidian.repaint` daemon routine (repaints after each commit via `reconcile-commit`, when a daemon runs) mean you rarely need to call `iconize-sync` directly — icons stay current as you work. The only time you call it explicitly is after a registry change (`reconcile`) or a bulk operation that bypassed the hook (`reconcile-dirty`). Apart from the routine's own commits, nothing is committed for you, and nothing is left staged: commit whatever a sync changed (`reconcile` and `reconcile-dirty` report only a count, so `git status` shows which files).

Iconize's `data.json` holds three kinds of content, and they are treated differently when the vault's Obsidian config is captured and deployed (`/lazy-obsidian.capture`, `/lazy-obsidian.deploy`). Its `settings` and `rules` blocks travel in the vault manifest like any other plugin's settings. The per-path icon entries do not: the iconize-reloader plugin rebuilds folder entries from your notes' frontmatter. The list of recently used icons (`recentlyUsedIcons`, kept inside `settings`) is each device's own personal state — it is no longer captured into the manifest, never deployed to another machine, and never reported as drift by `/lazy-obsidian.audit`. A manifest captured by an older version that still carries the list does not bring it back on deploy. Picking icons on one machine therefore never changes another machine's recent-icons picker.

## Common adjustments

**Adding or changing icons for a new frontmatter value.** Run `/lazy-obsidian.iconize-config` and pick the registry that holds the value. The wizard prompts for the key, icon name, and color. After saving, run `/lazy-obsidian.iconize-sync reconcile` to apply everywhere.

**Scoping a reconcile to one plugin or folder.** Pass `--prefix <path>` to `reconcile`, or use `reconcile-plugin <plugin>` if you want to reconcile a specific LazyCortex plugin subtree. Neither writes to the git index — `reconcile-plugin` reports every rewritten path in its `touched` array, and it's on you (or the pipeline calling it) to fold those paths into the commit that should carry them.

**Limiting where the worker is allowed to paint at all.** This is a different knob from `--prefix` — `--prefix` narrows a single reconcile run, while `paint_roots` in `.claude/iconize/obsidian-icon-map.json` is the standing scope for every run, including the PostToolUse hook and the repaint routine. Edit the list directly in the icon-map (it's a structural key, not a registry entry, so `/lazy-obsidian.iconize-config` doesn't manage it) if the seeded value doesn't match where your semantic content actually lives. Only an absent `paint_roots`, or a value that is not a list, keeps the whole vault in scope. An empty list paints no note at all.

**An entry vanished from your icon-map after re-running the install.** If the plugin's shipped template dropped that entry and you had not changed it, the three-way merge against `.claude/iconize/obsidian-icon-map.base.json` removes it on purpose. An entry you did change is never removed silently — the install asks whether to keep your value or take the shipped one. Re-add an entry you still want through `/lazy-obsidian.iconize-config`.

**Checking whether your install is current after a plugin update.** Run `/lazy-obsidian.iconize-sync check-versions`. Exit code 0 means the icon-map is compatible (a missing icon-map also exits 0, meaning the vault has not opted in). If it exits 5 because the schema is older, re-run `/lazy-obsidian.iconize-install` to migrate it. If the map's schema is newer than the worker knows, or its `min_hook_version` is above the installed worker, update the plugin instead. While the map is incompatible, the worker paints nothing. The same re-run also catches up the daemon routine's own wiring if a prior install version left it stale — see "How it fits together" above.

**The icon-map schema needs migration.** If `/lazy-obsidian.iconize-install` detects the vault's icon-map is on an older schema, it applies the transform silently when a migration path exists. If no path exists, it asks whether to replace the file with the current empty-schema template or keep it. Replacing wipes every authored registry, matcher and stage color, so copy out what you need first. Keeping it leaves icon painting disabled until a plugin release supplies the missing migration.

**Editing matcher logic.** The icon-map `matchers` array controls which frontmatter values resolve to which registry entries. Matchers are structural and benefit from seeing the whole file at once — edit `.claude/iconize/obsidian-icon-map.json` directly for that section. Only registry entries (the `registries` key) are managed through `/lazy-obsidian.iconize-config`.

**A plugin ships its own icon registry.** You don't need to add anything to your local icon-map for that. `/lazy-obsidian.iconize-install`'s report lists every plugin registry the worker currently sees, so you can confirm one landed after installing or updating a plugin.

**Your recent icons differ between machines.** That is by design. The recently used icons list lives only in each device's own Iconize `data.json`; capture skips it, deploy does not write it, and audit does not flag a difference in it. Shared icon behaviour comes from the icon-map and your notes' frontmatter, not from that list.

**Migrating off the old pre-commit shim.** Vaults set up before the 3.0 line used a `.githooks/pre-commit` script to repaint icons at commit time. Re-run `/lazy-obsidian.iconize-install` — it deletes the shim (verified by its own `HOOK_VERSION` marker) and unsets `core.hooksPath` if that leaves `.githooks/` empty. Commit-time repaint continues through the `lazy-obsidian.repaint` daemon routine instead.

## How the three skills fit together

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  iconizeInstall["iconize-install"]
  iconizeConfig["iconize-config"]
  iconizeSync["iconize-sync"]
  pluginsAndHooks["Plugins and hooks"]
  iconMapRegistry["icon-map registry"]
  noteFrontmatter["Note frontmatter: iconize_icon, iconize_color"]
  iconizeReloader["iconize-reloader plugin"]
  iconizeDataJson["Iconize data.json folder entries"]
  iconizePlugin["Iconize plugin"]
  fileIcons["File icons"]
  folderIcons["Folder icons"]

  iconizeInstall -->|scaffolds| pluginsAndHooks
  iconizeInstall -->|scaffolds| iconMapRegistry
  iconizeConfig -->|edits| iconMapRegistry
  iconMapRegistry -->|read by| iconizeSync
  iconizeSync -->|runs worker to write| noteFrontmatter
  noteFrontmatter -->|read directly by| iconizePlugin
  noteFrontmatter -->|folder-note frontmatter read by| iconizeReloader
  iconizeReloader -->|writes| iconizeDataJson
  iconizeDataJson -->|read by| iconizePlugin
  iconizePlugin -->|paints| fileIcons
  iconizePlugin -->|paints| folderIcons

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class iconizeInstall,iconizeConfig,iconizeSync entry
  class pluginsAndHooks,iconMapRegistry,noteFrontmatter,iconizeReloader,iconizeDataJson,iconizePlugin action
  class fileIcons,folderIcons success
```

## See also

- [`install-and-audit`](install-and-audit.md) — the broader vault bootstrap block that chains into iconize-install as part of the full project setup
