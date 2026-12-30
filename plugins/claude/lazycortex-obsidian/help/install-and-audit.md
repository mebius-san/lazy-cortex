---
chapter_type: block
summary: "Install, keep current, and audit the lazycortex-obsidian plugin — vault bootstrap, Obsidian plugin management, and vault-manifest drift checks in one pass."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How the three skills compose"
  request: "Flow diagram showing how lazy-obsidian.install runs the plugin-install verb directly (for Dataview, and again for Obsidian community plugins via the chained iconize-install; lazy-obsidian.update-plugin is only the standalone skill wrapper of that verb, not a step in the chain), syncs and enables its own CSS snippets (diagram-fit + callouts), and how lazy-obsidian.audit runs independently as a read-only drift report — every finding line already names its own repair route (lazy-obsidian.capture / lazy-obsidian.deploy), the audit itself never asks a question and writes nothing at all (its report is its return value, no run log); show the idempotent re-run loop"
  kind_hint: flow
source_skills:
  - lazy-obsidian.install
  - lazy-obsidian.audit
  - lazy-obsidian.update-plugin
source_sha: 2eb9215b7c3e09abe0dabcb04863f7421b38f075
surface_sha: 2f726e96554c7346142fa91767a4aad3cf00b7c0960f1a76860fef9888b42023
code_sha: e687582c0399574f8f6204276112a4c3030ff5e705f966e056e945b9da856920
---
# Install and audit

Getting `lazycortex-obsidian` working in a project comes down to three skills that each own a distinct part of the lifecycle. `/lazy-obsidian.install` is the one-stop entry point: it syncs plugin rules and the tag-page template, installs Dataview into your vault, and chains into the iconize-sync and diagram render-glue setups so the full vault reaches a usable baseline in a single pass. `/lazy-obsidian.update-plugin` is the skill form of the `plugin-install` verb that install itself runs — the verb resolves, fetches, deep-merges opinionated settings, and registers any single Obsidian community plugin; call the skill directly when you need to refresh one plugin out of band. `/lazy-obsidian.audit` is the drift check you run when the vault's config may have moved — it compares the live config against the tracked manifest, when the vault has one, and prints a grouped report in which every finding already names its repair route.

All three are idempotent. Running `/lazy-obsidian.install` a second time produces no mutations if nothing changed, and `/lazy-obsidian.update-plugin` skips the binary copy when the vault is already at the latest version.

## When you'd use this

- Bootstrapping a freshly cloned repo: run `/lazy-obsidian.install` once to bring the vault to a working baseline (Dataview, Iconize, CSS snippets, diagram render glue) without any manual setup.
- Refreshing a single vault plugin after a new upstream release: run `/lazy-obsidian.update-plugin <id>` directly — no need to re-run the full install.
- Checking whether a vault whose config you snapshotted has since drifted — someone toggled a setting, added a snippet, or a plugin was quietly upgraded: `/lazy-obsidian.audit` reports it automatically whenever the repo carries a tracked `.obsidian.manifest.json`.
- Moving to a new machine or sharing the vault: the manifest carries the vault's shared config, while your bookmarks and recently used icons stay per device and are not part of it.
- Re-running install safely after a plugin update: `/plugin update lazycortex-obsidian@lazycortex` refreshes the plugin cache but does not re-sync rule or template files — follow it with `/lazy-obsidian.install` to pick up changes.

## How it fits together

You start with `/lazy-obsidian.install`. It first works out the scope from where the plugin is actually enabled, not from where `/plugin install` last ran: a plugin enabled in the project's `.claude/settings.json` is a project install, one enabled only in your user settings is a user install, and a plugin that was never installed on this machine stops the run — enable `lazycortex-obsidian@lazycortex`, run `/plugin install lazycortex/lazycortex-obsidian`, and re-run. You are never asked about scope.

At user scope install is rule-only: it syncs the plugin's rules into `~/.claude/rules/` and seeds the agent-model tier, and skips everything that needs a vault. At project scope it works through the following in order.

- **Rules.** Every rule the plugin ships is mirrored into `.claude/rules/`. A rule that differs from the shipped copy is overwritten (the rules are install-managed mirrors, so a consumer who wants different content writes a rule file of their own). A rule an earlier version shipped that no longer exists, such as `lazy-obsidian.vault-hygiene.md`, is left in place and reported as retired; delete it by hand if you want it gone. No prompt, ever.
- **Tag-page template.** The template the `lazy-obsidian.gen-tag-pages` agent reads is seeded once into `.claude/templates/`. After that it belongs to your vault: a later install never touches it, so tailor it freely. A plugin update that changes the shipped default does not reach it.
- **Dataview.** Install runs the `plugin-install` verb for `dataview` directly (not through `/lazy-obsidian.update-plugin`) — the verb fetches the latest release from GitHub, deep-merges the opinionated `dataview` override block from `plugin-settings.json` onto the vault's `data.json`, and registers the id in `community-plugins.json`. Without Dataview the `Summary` section of a tag page still renders but its `Index` block stays blank; if the install fails (for example, no network), re-run later or run `/lazy-obsidian.update-plugin dataview`.
- **Iconize chain.** It chains into `/lazy-obsidian.iconize-install` automatically (no opt-in) — that chain runs the same verb for its own dependencies (Iconize, Folder Notes, the bundled `iconize-reloader`).
- **CSS snippets.** It syncs and enables every CSS snippet the plugin ships — the mermaid and ASCII diagram-fit snippets plus `callouts.css` (styling for the `[!decision]`, `[!decision-candidate]`, `[!gate]`, and `[!asset-proposal]` callout types) — into your vault's `snippets/` folder, appending each one to `appearance.json`'s `enabledCssSnippets` array through the plugin's `snippet-enable` verb. The plugin owns that array through this one verb, which `/lazy-review.install` also calls for its own snippets; the diagram-install chain that follows only declares its own snippet files rather than touching the array itself. The step only ever adds entries and never removes one: if a later plugin update withdraws a snippet, its entry in `enabledCssSnippets` stays until you remove it yourself. A snippet whose file is missing from disk is not added; the report marks it deferred.
- **Diagram chain.** It chains into `/lazy-obsidian.diagram-install` automatically (no opt-in), which installs the `mermaid-popup` plugin with its calibrated zoom setting.
- **Agent-model tier.** At either scope it seeds the tier for the plugin's `lazy-obsidian.gen-tag-pages` subagent into `lazy.settings.json` — non-destructively, so a tier you've already customized locally is left alone.

At the end you get a single structured report with one line per step. Every step reports an explicit outcome, such as installed, unchanged, refreshed, merged, kept-local, kept-orphan, chained, or failed with a reason. Three follow-ups come out of that report: restart Claude Code when a rule was installed or refreshed (rules load at session start); reload Obsidian, or click the refresh arrow next to a snippet in Settings, Appearance, CSS snippets, when a snippet was newly enabled, since Obsidian does not watch `appearance.json` mid-session; and re-run install later to pick up an upstream snippet change once you've reconciled a conflict you chose to keep local.

`/lazy-obsidian.update-plugin` is intentionally narrow: a thin wrapper over the `plugin-install` verb that install and the iconize and diagram chains call directly. One plugin id per call, no side effects on sibling plugin directories, and it touches no top-level vault settings file other than `community-plugins.json`. The verb is version-aware: it installs a missing plugin, updates an older one, and leaves a current one alone, then re-applies the opinionated override block on every run. A failed write is rolled back — the previous plugin files are restored and a plugin directory the run created is removed — so a refused or failed run leaves the vault as it was. When you pass `--bundled`, the skill copies binaries from the plugin's own templates instead of hitting GitHub — useful for `iconize-reloader`, which ships inside this plugin, and safe in offline environments. The state tuple it prints (`binary=... overrides=... community=...`) is machine-readable so a calling skill can log it verbatim, and any `WARN:` lines appear under it — a cached bundle served while upstream was unreachable, a vault plugin newer than its source (`binary=vault-newer`, left as it is), or credential-like values in `data.json` that the overrides touch.

`/lazy-obsidian.audit` runs independently of install — invoke it any time you want a drift check. When the repo carries a tracked `.obsidian.manifest.json`, it compares the live vault config against that manifest; without one it reports `INFO no-manifest` and stops — nothing to compare yet. The audit is read-only end to end and writes nothing at all — its report is its return value. Every finding line already names its repair route, so there is no in-audit question to answer. `PASS` means the vault and its manifest agree; `INFO` covers a plugin whose installed version moved past what its settings were captured under (or a credential the manifest can never carry) — nothing to act on either way; `WARN` is a genuine disagreement between `<repo>/.obsidian/` and the manifest, and only you know which side is right — `/lazy-obsidian.capture` when the vault is right (record it), `/lazy-obsidian.deploy` when the manifest is (restore it); `FAIL worker-refused` means the manifest itself doesn't parse (fixed by re-running `/lazy-obsidian.capture` to rewrite it from the live vault) or the vault has no `.obsidian/` config directory at all yet (run `/lazy-obsidian.install` first). Two kinds of per-device personal state are outside the audit's view entirely: Obsidian's bookmarks (`bookmarks.json`) and Iconize's recently used icons (`recentlyUsedIcons`). The manifest no longer records them, so a bookmark you add on one machine, or an icon you picked recently, never shows up as drift. Findings are grouped by severity with a closing summary line, `audit: <PASS|WARN|FAIL> (<n> findings)`, where the verdict is the highest severity present and `INFO` counts as `PASS`. It is also the target of `lazy-core.doctor` Phase 3, so running the core doctor in any project that has this plugin enabled will delegate to this skill automatically.

## Common adjustments

- **Refreshing one Obsidian plugin**: run `/lazy-obsidian.update-plugin <id>`. Pass `--bundled` only for plugins that ship inside this plugin's templates (currently `iconize-reloader`).
- **Dry run before committing**: add `--dry-run` to any `/lazy-obsidian.update-plugin` call to see the state tuple (`binary`, `overrides`, `community`) that would be produced without writing anything.
- **When update-plugin refuses**: the vault is left exactly as it was, and the reason is printed. A bare plugin id is required (no path separators). `--bundled` is only valid for a plugin this plugin ships; an id missing from the Obsidian community registry usually means a misspelling, or `--bundled` was left off for `iconize-reloader`. A network failure with no cached copy of the registry or the release is fixed by checking connectivity and retrying. If `community-plugins.json` is not a JSON array, open Obsidian once so it rewrites the file, then re-run.
- **A CSS snippet you customized conflicts with an upstream change**: `/lazy-obsidian.install` only prompts when your local edit and the shipped update touch the exact same region of a snippet — it asks you to pick **merge-shipped** (take the shipped version for that region) or **keep-local** (keep yours, still apply any non-conflicting shipped changes). Non-conflicting drift merges silently every time; you'll never be asked about it. When install runs unattended — no operator to ask, e.g. under `/lazy-core.autosetup` — it keeps your local region for that conflicting snippet automatically and still applies the rest of the shipped delta, rather than stalling on a question nobody can answer.
- **Agent model routing**: `/lazy-obsidian.install` seeds the `lazy-obsidian.gen-tag-pages` subagent's tier automatically on every run, without overwriting a tier you've already customized. If you want to adjust which tier handles `lazy-obsidian` subagents yourself, run `/lazy-core.agent-models --scope=project` — it reads the canonical defaults from `lazycortex-core` and lets you override per-agent without hand-editing `lazy.settings.json`.
- **After a plugin update**: re-run `/lazy-obsidian.install` after every `/plugin update lazycortex-obsidian@lazycortex`. The cache refresh does not propagate rule, template, or CSS snippet changes into your repo; the install skill does.
- **Vault manifest drift reported by `/lazy-obsidian.audit`**: this only appears once you've captured a baseline. If you haven't, the audit reports `INFO no-manifest` and stops — nothing to fix. Once a manifest exists, every disagreement is reported with its repair route already on the finding line — the audit itself never asks you to pick; you choose whichever side reflects intent: `/lazy-obsidian.capture` to record the vault's current state, or `/lazy-obsidian.deploy` to restore the vault from the manifest.

- **Bookmarks and recently used icons are yours alone**: the vault manifest does not capture `bookmarks.json` or Iconize's `recentlyUsedIcons`, `/lazy-obsidian.deploy` never lays them down (even from a manifest that still carries them), and the audit never reports them. Each device keeps its own `.obsidian/bookmarks.json` and its own recent-icons list, and nothing in this plugin touches them. Icon-to-path mappings and Iconize's `settings` and `rules` are still shared through the manifest as before.
- **A manifest captured by an earlier release**: it still holds both entries, so until they are stripped every bookmark change on another device leaves it stale and it keeps shipping one device's bookmarks to every clone. Migration steps `001-manifest-personal-state` and `002-manifest-nested-recent-icons` remove exactly those two entries through the manifest worker's `strip-personal` verb and leave every other key and its order alone; they never read or write `.obsidian/`. The second step exists because an earlier release looked for the recent-icons list in the wrong place, so a manifest that went through the first step could still carry it. Run `/lazy-core.setup` after updating the plugin and the migrations are applied for you. A freshly captured manifest never carries them, so there is nothing to strip.

## How the three skills compose

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  installRun["lazy-obsidian.install runs"]
  dataviewInstall["Run plugin-install verb directly for Dataview (lazy-obsidian.update-plugin is only its standalone skill wrapper)"]
  iconizeInstall["Chained iconize-install runs plugin-install verb for Obsidian community plugins"]
  syncSnippets["Sync and enable own CSS snippets: diagram-fit + callouts"]
  installDone["Vault configured, nothing left to do"]
  auditRun["lazy-obsidian.audit runs independently, read-only"]
  driftFound{"Drift found?"}
  noDriftReport["Return report: no drift, no questions, no writes, no run log"]
  findingLines["Return report: finding lines, each naming its repair route"]
  captureRoute["lazy-obsidian.capture"]
  deployRoute["lazy-obsidian.deploy"]

  installRun -->|install Dataview| dataviewInstall
  dataviewInstall -->|chain to iconize-install| iconizeInstall
  iconizeInstall -->|sync and enable snippets| syncSnippets
  syncSnippets -->|all steps done| installDone
  installDone -->|idempotent re-run, steps already in place are skipped| installRun

  auditRun -->|compare live config with manifest| driftFound
  driftFound -->|no| noDriftReport
  driftFound -->|yes| findingLines
  findingLines -->|live config is right| captureRoute
  findingLines -->|manifest is right| deployRoute

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class installRun entry
  class auditRun entry
  class driftFound guard
  class dataviewInstall action
  class iconizeInstall action
  class syncSnippets action
  class captureRoute action
  class deployRoute action
  class installDone success
  class noDriftReport success
  class findingLines error
  class captureRoute sub
  class deployRoute sub
```

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

## See also

- [iconize](iconize.md) — the iconize-sync block (configure and apply vault icon mappings)
- [walkthroughs/vault-bootstrap](walkthroughs/vault-bootstrap.md) — end-to-end walkthrough using this block as its first step
