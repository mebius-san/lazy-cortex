---
name: lazy-wiki.install
description: "Run when the operator asks to set up the wiki in a repo, after a lazycortex-wiki update, or when wiki skills fail because the `lazy-wiki.navigation` rule, a `wiki` / `structure` / `terms` settings section, or a wiki expert is missing. Bootstrap only — what the wiki, the terms dictionary or the structure map covers is `/lazy-wiki.configure`."
allowed-tools: Read, Write, Edit, Glob, AskUserQuestion, Skill, Bash(git rev-parse*), Bash(test *), Bash(date *), Bash(diff *), Bash(ls *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
---
# Install lazycortex-wiki

Bootstrap the plugin in the right scope: create the wiki template directory, sync the rules shipped by the plugin (`lazy-wiki.navigation`, `lazy-wiki.structure`) into the consumer's rules directory, seed the `wiki`, `structure`, and `terms` settings sections, seed agent model tiers for the curators and the domain-spec writer, compose the `wiki.terms-curator`, `wiki.structure-curator`, and `wiki.tag-curator` experts (unconditionally — they are dispatch-routing config, not daemon-only), and align the `wiki.curator` expert and the five wiki routines (`lazy-wiki.scan`, `lazy-wiki.scan-deletes`, `lazy-wiki.relink-weekly`, `lazy-wiki.doctor-apply`, `lazy-wiki.tag-normalize`) with the configured scopes: registered while the wiki has a scope, removed when it has none. When `wiki.domains` is configured, additionally compose the `wiki.domain-writer` expert and register the three domain routines (`lazy-wiki.domain-scan`, `lazy-wiki.domain-full`, `lazy-wiki.domain-collect`). For every scope carrying a `mirror` block, additionally register its `lazy-wiki.mirror-sync.<scope-id>` schedule routine. The structure map's three scan routines are per-repo wiring owned by `/lazy-wiki.configure structure`, alongside the terms scopes' scan routines owned by `/lazy-wiki.configure terms` — neither family is registered here; the structure routines' derived `path_filter` is refreshed here whenever they exist. Idempotent and quiet on re-run.

## Execution discipline (MANDATORY — read before any action)

This skill has 10 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Detect install scope`
   - `Step 2 — Determine paths`
   - `Step 3 — Create template directory`
   - `Step 4 — Sync rules`
   - `Step 5 — Seed wiki + structure + terms settings sections`
   - `Step 6 — Ensure the doc-kind wiki axis`
   - `Step 7 — Seed agent_models`
   - `Step 8 — Register curator experts + routines`
   - `Step 9 — Register the plugin-CLI Bash allow-pattern`
   - `Step 10 — Verify / Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they produced an explicit outcome (`unchanged`, `merged`, `kept-local`, `already-present`, …).
3. **Do not reach the Report step until every prior task is `completed`.**
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Decisions are remembered, never re-asked

This skill is **idempotent and quiet on re-run**. Every choice it makes is persisted, and on the next run the persisted value is read first and honoured silently — the user is asked again only when nothing is on record yet.

- **Plugin enabled = full functionality.** An enabled plugin is installed whole. There is no per-rule "install this rule?" prompt and no per-artifact opt-in.
- **No daemon gate.** Experts and routines alike are registered unconditionally. A registered routine fires under `/lazy-runtime.tick` on a checkout with no daemon, so `daemon.enabled` withholds nothing this skill writes; the flag reaches only the supervisor unit and metrics endpoint `/lazy-core.daemon-setup` installs.
- **Everything derivable is derived, not asked:** install scope (from where the plugin is *enabled* — see Step 1), curator git identity (a deterministic bot id), the watched branch.

## File-sync policy (applies to every file this skill writes)

Two classes of file, two policies. Which applies follows from who owns the bytes, never from how large the diff is.

**Install-managed mirrors** — every rule under `rules/`, copied verbatim out of the plugin cache. The plugin owns them end to end; a consumer who wants different content authors **their own** rule file rather than editing the mirror, so a target that differs from the shipped source is a stale copy by construction. Absent → copy (`installed`); byte-identical → nothing (`unchanged`); different → overwrite from the source (`refreshed`). No diff preview, no merge, no question. An orphan inside an owned namespace is left in place (`kept-orphan`) — this skill never deletes consumer files. The verdict comes from `file_sync.py`'s byte comparison and its post-write re-check, never from reading the two files and judging.

The navigation rule's `## Coverage` section is the one region a mirror carries that the shipped source cannot: `/lazy-wiki.configure` derives it from the configured scopes. It is **derived**, not authored — Step 4 composes the rule from the shipped source plus the Coverage rendered from `lazy.settings.json` and writes it once, so the file on disk never holds the placeholder while scopes exist, and nothing is preserved or lost.

**Consumer-owned config** — `lazy.settings.json` and anything else the consumer authors: add what is missing, leave what is there byte-for-byte. A direct contradiction (an existing value that opposes a required one) is the ONLY case that asks. The site that raises it fills the four context items from the run and prints them before the call (`lazy-core.skill-writing § 11`): where — `/lazy-wiki.install · Step <N>`, the settings file path and the key in conflict; found — the local value and the required value, both quoted, with a unified diff of the region; why asking — the two contradict and nothing says which should survive; answers — `merge-shipped` writes the required value over the local one now, `keep-local` leaves the file byte-for-byte and the step reports `kept-local`; neither answer is persisted, so a contradiction still present on the next run asks again. `AskUserQuestion`: header "Settings conflict", question naming the file and the key (`Replace <key> in <settings-path> — local <local value>, shipped <required value>?`), options `merge-shipped` / `keep-local` with those descriptions. "Conflict" means you cannot determine what should survive, not merely that the bytes differ.

## Step 1: Detect install scope

Scope = **where the plugin is actually enabled**, not where `/plugin install` last ran. The `scope` field in `installed_plugins.json` records the install command's origin, which drifts from the activation scope — a plugin enabled per-project in `.claude/settings.json` can carry an install record of `scope: "user"`. Resolve it via the core CLI, which reads `enabledPlugins` from the project settings first, then the global settings, falling back to the install record's own `scope` only when neither enables the plugin.

**Resolve the project root (`<repo-root>`) first**, by run kind — `detect-scope` below and every later step use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `Bash(git rev-parse --show-toplevel)`.
3. Not in a git repo: fall back to the current working directory — but warn the user.

Then resolve `<settings-root>`, the directory whose `.claude/lazy.settings.json` this install seeds with the plugin's own sections — the nearest one from the start upward within its checkout, the checkout's root when none is nearer: a headless run takes `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/wiki_locator.py" settings-root --start <repo-root>)`, an interactive run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/wiki_locator.py" settings-root)`. The sections the daemon reads — `experts`, `agent_models` and `routines` — stay in the settings of `<repo-root>`, the checkout's root, as do the rules and templates directories and `settings.local.json`.

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file; `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli --repo <repo-root>)` prints its absolute path — this plugin's own resolver tries the daemon's `$LAZYCORTEX_PLUGIN_DIRS`, then the dev-vault sibling `plugins/claude/lazycortex-core/`, then the install `~/.claude/plugins/installed_plugins.json` records. The `--repo <repo-root>` flag is required: without it the resolver searches the current directory, and a headless run whose current directory is another checkout would run the core installed for that checkout against this repository; exit 1 with an `error:` line means core is not installed — abort and say so. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-wiki@lazycortex --cwd <repo-root>)
```

The command prints exactly one word:
- `project` → target `<repo-root>/.claude/` (project wins even when the install record's scope is `user`, and when both scopes enable it).
- `user` → target `~/.claude/` (enabled only globally, or the fallback resolved there).
- `not-installed` → `lazycortex-wiki@lazycortex` is absent / has an empty array in `installed_plugins.json`; the plugin has never been installed on this machine.

**Do NOT compare `projectPath` against the current working directory.** Step 2 targets `<repo-root>` regardless of any entry's `projectPath`.

The scope is derived — do NOT ask. Abort **only** on `not-installed` (the shared plugin cache is the sole proof of installation, and enablement cannot substitute for missing sources). Message: *"lazycortex-wiki not enabled — add `"lazycortex-wiki@lazycortex": true` to `enabledPlugins` in your `settings.json` and run `/plugin install lazycortex/lazycortex-wiki`."*

Outcome: `scope-detected: <user|project>`.

## Step 2: Determine paths

`<repo-root>` is the project root Step 1 resolved. `<installPath>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-wiki --cwd <repo-root>` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling beside core's own tree, and last the install `~/.claude/plugins/installed_plugins.json` records for this repo or for the user. Never read `installed_plugins.json` for it by hand — when an export or the sibling stage names a source tree, that hands back the previous publish instead of the sources at hand, and every role, rule, template, or tier row added since is silently missed.

Resolve paths:

| Scope | Rules dir | `lazy.settings.json` |
|---|---|---|
| `user` | `~/.claude/rules/` | `~/.claude/lazy.settings.json` |
| `project` | `<repo-root>/.claude/rules/` | `<settings-root>/.claude/lazy.settings.json` (the daemon-read `experts`, `agent_models` and `routines`: `<repo-root>/.claude/lazy.settings.json`) |

The `lazycortex-core` tier SOT (`default-tiers.json`) is located by the seeding primitive itself in Step 7 — this step only resolves the rules dir and target `lazy.settings.json` path from the scope. Below, `<target-root>` is `~` at user scope or `<settings-root>` at project scope, and `<daemon-root>` is `~` at user scope or `<repo-root>` at project scope.

Outcome: `target-resolved: <settings-path>`.

## Step 3: Create template directory

Ensure `<repo-root>/.claude/templates/wiki/` exists (project scope) or `~/.claude/templates/wiki/` exists (user scope). Create it through the core verb — every write this skill makes into the protected `.claude/` tree goes through a `<core-cli>` verb, never `mkdir` / `Write` / `Edit` on the target, so a background install (`lazy-core.autosetup`) is not denied the write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> ensure-dirs <templates-wiki-dir>)
```

The verb prints `{"results": [{"path", "state"}], "failed": [...]}`; the one entry's `state` is the outcome — `created` → `created`, `already-exists` → `already-present`. `not-a-directory` (something else occupies the path; the verb leaves it untouched) or `failed` (the verb exits 3) is a failure: report it with the path and continue with the next step.

This directory is reserved for future per-project curator template customisation. Creating it now is idempotent.

Outcome: `created`, `already-present`, or `failed` (the `not-a-directory` / `failed` entry above, with its path).

## Step 4: Sync rules

Enumerate every rule file shipped by the plugin: `Bash(ls <installPath>/rules/*.md)` (currently `lazy-wiki.navigation.md` and `lazy-wiki.structure.md`). If the listing returns zero files → FAIL: *"Plugin cache is empty — run `/plugin update lazycortex-wiki@lazycortex` to refresh."*

Owned namespace: `lazy-wiki`.

An enabled plugin installs its whole rule surface — the rules are install-managed mirrors, so the **File-sync policy** applies: absent → copy, identical → nothing, different → overwrite. No per-rule prompt of any kind, and nothing here is yours to judge — byte comparison decides, the script writes, and it verifies each write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src <installPath>/rules --dst <rulesDir> --copy-diverged --owned-glob 'lazy-wiki.*.md' --exclude lazy-wiki.navigation.md)
```

The navigation rule is excluded here and composed below, because its Coverage section is derived and the shipped copy carries only a placeholder.

`<core-cli>` is the core plugin's `bin/lazycortex-core` file, the path `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" core-cli --repo <repo-root>)` prints (the daemon's export first, then the dev-vault sibling, and last the install `installed_plugins.json` records); it runs through the interpreter because the file carries no exec bit — `lazycortex-core` is a hard dependency of this plugin, so the CLI is always present.

The command creates the destination directory, copies absent targets (**installed**), byte-compares the rest (**unchanged**), overwrites every stale target from the shipped source (**refreshed**), and reports owned targets with no source as **kept-orphan** (left in place, never deleted). Exit code 3 with a non-empty `failed` array means a write did not verify — report it as **failed**, never as applied.

Target files outside the `lazy-wiki` namespace (other plugins, user-authored rules) are never touched and never reported as orphans.

### Compose the navigation rule

The shipped `lazy-wiki.navigation.md` carries placeholder `## Coverage` and `## Domain coverage` sections; the installed copy must carry the scope list and the domain tree instead. One call composes and lands it:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" render-navigation-rule --rules-dir <rulesDir> --create --repo <target-root>)
```

The verb renders both sections from `lazy.settings.json` into the shipped text — with no scopes yet, Coverage keeps the shipped text and `/lazy-wiki.configure` renders it later — compares the result with `<rulesDir>/lazy-wiki.navigation.md` byte for byte, and writes the finished text in one write only when it differs. Read `status` (`installed` / `refreshed` / `unchanged`), `coverage` and `domain_coverage` from its one-line JSON. The comparison is against the composed target, never against the shipped source: a mirror byte-identical to the shipped placeholder is exactly the stale state this step exists to replace.

Outcome (one line per rule): `<name>.md: <state>`, plus the receipt's `counts` line verbatim for the synced rules and `coverage: <rendered|no-scopes>` plus `domain-coverage: <rendered|no-domains>` for the composed one.

## Step 5: Seed wiki + structure + terms settings sections

Read each section from the target file with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get <section> --cwd <target-root>)` (`<target-root>` is `~` at user scope or `<settings-root>` at project scope — the Step 2 split), and write every missing key with one `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set <section> --key '<key>' --value '<json>' --cwd <target-root>)` call — the verb writes that one key and leaves every other value in the file as it was. A section absent altogether is seeded key by key the same way. A target file that is not valid JSON makes `settings-set` refuse instead of overwriting it: stop the step and report it.

Ensure the `wiki` key exists. If absent, seed:

```json
{
  "_version": 2,
  "scopes": {},
  "tag_axes": [],
  "exclude": ["docs/structure.md"]
}
```

The stamp is `2` because a section seeded here is already in the post-hoist shape; the v1 → v2 ladder exists for repositories whose vocabulary still sits inside the scopes.

`tag_axes` is the repository-wide axis vocabulary every scope narrows from — seeded empty here and filled by Step 6 (`doc-kind`) and `/lazy-wiki.configure vault`. `exclude` is the glob list unioned into every scope's `exclude_paths`; it seeds with `docs/structure.md` and nothing else — the project-structure map carries no frontmatter to defend itself, so without the entry the curator appends a `# See also` block to it. The generated domain-spec tree needs no entry: it is derived from `wiki.domains.output` and excluded from every scope structurally. `language` is not seeded: it is the optional ISO 639-1 code the wiki writers write in, and an absent key means the wiki follows the repository-wide top-level `language` (and `en` below that). `/lazy-wiki.configure vault` is what asks for and writes it.

Both keys are completed at every depth, never merely checked for at the top: when `wiki` is already present but lacks one of them, add just that key and leave every existing value byte-for-byte. A section carrying only `{"_version": …}` is a partial write to finish, not an entry to accept — `settings-get` returns exactly that stub for a section that was never written, so a top-level presence test cannot tell the two apart and reports a seeded section either way.

Ensure the `structure` key exists. If absent, seed:

```json
{
  "_version": 1,
  "depth_profiles": {},
  "exclude": ["docs/structure.md", ".memory/**"]
}
```

`exclude` seeds with two mandatory entries and nothing else. `docs/structure.md` is the map itself, which `lazy-wiki.structure`'s `rebuild` mode would otherwise describe inside the map. `.memory/**` is the experts' own memory tree: every note is a tracked file landed by its own commit, so without the entry a note wakes the scan, the scan dispatches the curator, and a curator that writes a note wakes the scan again. Both entries exist for the same reason — a writer's own output must not be what triggers it.

`exclude` is mandatory and is completed on a present section exactly as the `wiki` keys above are: a `structure` section holding only `_version` is the stub `settings-get` returns for an unwritten section, and accepting it leaves the map describing itself. Completion is per entry, so a section written before `.memory/**` was mandatory gains it on the next run without any other value moving: write the existing `exclude` array with the missing entries appended, through the same `settings-set` call.

**`depth_profiles` seeds empty**; classes are per-repo, and `/lazy-wiki.configure structure` is the wizard that collects and writes them.

Ensure the `terms` key exists. If absent, seed:

```json
{
  "_version": 2,
  "scopes": {}
}
```

`_version: 2` is the shape in which each scope names its dictionary directory under `dir`; the core settings ladder brings an older section to it. `scopes` seeds empty: which documents a dictionary serves, where its directory lives, and which of them are term sources are per-repo decisions made by `/lazy-wiki.configure terms`, which also registers the scope's scan routine.

Never overwrite an existing `wiki`, `structure`, or `terms` key or any nested key within any of them — a key already present gets no `settings-set` call. State **seeded** if added, **already-present** if the key was there — independently per section.

Outcome: `wiki-section: <seeded|already-present>` (with `tag_axes: <seeded|already-present>` and `exclude: <seeded|already-present>` appended), `structure-section: <seeded|already-present>`, `terms-section: <seeded|already-present>`.

## Step 6: Ensure the doc-kind wiki axis

`doc-kind` is the mandatory classification axis of the vault's vocabulary — the value that says what a node is by form (`design`, `skill`, `rule`, …), owned by this plugin. It is not an operator choice: no question is asked, and the axis is unioned into the repository-wide `wiki.tag_axes` unconditionally, exactly like any other install-managed default. Every scope reaches it from there: a scope declaring no narrowing speaks the full vocabulary, and one that narrows can only pick from it.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" ensure-axes doc-kind --repo <target-root>)
```

`<target-root>` is `~` at user scope or `<settings-root>` at project scope — the same split as the settings path in Step 2's table (the CLI writes `<target-root>/.claude/lazy.settings.json`). Omitting it would let the primitive fall back to `$LAZY_REPO_ROOT`-or-cwd, which at user scope is the wrong file — this install skill runs from whatever directory the operator invoked it in, not from `~`.

The primitive writes `wiki.tag_axes` and nothing else — no scope is read or written, and there is no scope-targeting flag. The union is idempotent: an already-declared axis keeps its position, is never duplicated, and the settings file is not rewritten at all. The call prints `{"status": "added", "added_axes": ["doc-kind"]}` when the vocabulary grew, or `{"status": "unchanged"}` when it already carried the axis. It is load-bearing from the very first run — the vocabulary belongs to the repository, so it exists before any scope does.

A non-zero exit (the `lazycortex-core` CLI `ensure-axes` shells out to for the settings read/write could not be resolved, the write itself failed, or `wiki.tag_axes` is not a list — the primitive then prints `{"error": "wiki.tag_axes must be a list"}`) does NOT abort the whole install — report `doc-kind-axis: axes-cli-failed (<stderr or error first line>)` and continue to Step 7; the operator re-runs `/lazy-wiki.install` once the underlying cause (missing `lazycortex-core`, unwritable settings file, a hand-edited `tag_axes`) is fixed.

Outcome: `doc-kind-axis: <added|unchanged|axes-cli-failed>`.

## Step 7: Seed agent_models

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group with every `lazycortex-wiki:` subagent the core tier table lists. The step is here so the curator experts Step 8 registers resolve a model when the runtime dispatches them.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-wiki --scope <scope> --cwd <repo-root>)
```

`<scope>` is the value resolved in Step 1 (`project` or `user`); `--cwd <repo-root>` is passed at both scopes — it fixes the repository the verb resolves the core tier table from, and `--scope user` still writes `~/.claude/lazy.settings.json`. The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Fold the `entries` lines into the Step 10 report. Act on the `outcome`:

- `sot-missing` → abort the install (`lazycortex-core` not installed) — same FAIL as Step 2's defaults check.
- any other refusal → stop the step and relay its `message`; write no seed lines.
- `no-entries` → surface plainly (`default-tiers.json` is missing this plugin's agents); not an abort.
- `seeded-N` / `unchanged` → the normal path.

Outcome: `agent-models: <seeded-N|unchanged|no-entries>`, the verb's own value; never report a seed the verb did not answer.

## Step 8: Register curator experts + routines

The `wiki.curator` and `wiki.terms-curator` **experts** are dispatch-routing config — the entries that resolve which agent + aspects run when each curator is dispatched.

**A curator is seeded with no aspects, and this skill never adds one.** These four experts are mechanical: a path changed, they reconcile one generated file against it and stop. An aspect is prompt text prepended to every job, so on a curator it is paid for on every dispatch and repaid on none — the memory aspect in particular obliges the expert to read its notes before each job and to attempt a note whenever a trigger fires, which on a curator fires on the routine churn itself. An operator who wants one on a curator adds it deliberately; `aspects: []` is the shipped value and a re-run never replaces it. Nothing here is daemon-gated: `/lazy-runtime.tick` fires routines on a checkout with no daemon, so `daemon.enabled` gates nothing here. The `wiki.curator` expert and the five wiki **routines** (`lazy-wiki.scan`, `lazy-wiki.scan-deletes`, `lazy-wiki.relink-weekly`, `lazy-wiki.doctor-apply`, `lazy-wiki.tag-normalize`) follow the wiki plan below instead: a project with no wiki scope has the wiki turned off and pays for none of them. The non-daemon parts of this install (rule, settings section, doc-kind axis, `agent_models`, template dir, CLI allow-pattern) are done by Steps 3–7 and Step 9.

### Wiki plan

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" routine-plan --repo <target-root>)`. It prints one JSON line, `{"routines": {"<routine>": "register|unregister", …}, "experts": {"wiki.curator": "register|unregister"}}`, decided from the scopes, the domain tree, the terms scopes, the structure map, the leftovers of removed scopes and the wiki's open incidents: with a scope everything is `register`; with none the scan, prune, relink routines and the curator are `unregister`, while `lazy-wiki.doctor-apply` stays while leftovers of the removed scopes or an open incident wait, or for the domain tree, a terms scope or the structure map, and `lazy-wiki.tag-normalize` stays for the domain tree. An exit 1 stops this step with outcome `plan-failed` and the printed error in the report; nothing below is registered or removed then. Hold the plan for the sub-steps below.

**Removing what the plan drops.** For a routine marked `unregister`: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-show '<name>' --cwd <daemon-root>)`; on `absent` report `routines.<name>: absent`, on `present` run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-unregister '<name>' --cwd <daemon-root>)` and report `routines.<name>: unregistered`. For `wiki.curator` marked `unregister`: `settings-get experts --key wiki.curator` as below; on `null` report `experts.wiki.curator: absent`, otherwise `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key wiki.curator --delete --cwd <daemon-root>)` and report `experts.wiki.curator: removed`. Its `agent_models` entry stays: it costs nothing while the expert is absent and keeps the operator's tier for a later scope.

### Experts

Every expert entry below is read and written by its own key, never as the whole `experts` section, and only through the core verbs (Step 3) — never `Write` or `Edit` on `lazy.settings.json`. `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key <expert-key> --cwd <daemon-root>)` prints the entry on record, or `null` when there is none; on `null`, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key <expert-key> --value '<entry-json>' --cwd <daemon-root>)` writes the shipped entry and touches no other expert. A non-zero exit of `settings-get` means `lazy.settings.json` does not parse: write nothing, stop the step with outcome `settings-unparseable`, and name the file in the report. The verb creates the section with its version stamp when it is absent; an entry on record gets no write. Apply these absent-only semantics for the `wiki.curator` key when the plan marks it `register` (an `unregister` is handled by the wiki plan above):

```json
"wiki.curator": {
  "agent": "lazycortex-wiki:lazy-wiki.curator",
  "aspects": [],
  "plugins": [ "lazycortex-wiki", "lazycortex-diagram", "lazycortex-obsidian" ],
  "git_author": {
    "name": "Wiki Curator",
    "email": "wiki.curator@bot.invalid"
  },
  "can_commit_in_repo": true,
  "priority": 500
}
```

State `experts.wiki.curator: <seeded|kept-local|removed|absent>`.

The `wiki.terms-curator` **expert** is registered on the same terms — dispatch-routing config, not daemon-gated, absent-only:

```json
"wiki.terms-curator": {
  "agent": "lazycortex-wiki:lazy-wiki.terms-curator",
  "aspects": [],
  "plugins": [ "lazycortex-wiki", "lazycortex-obsidian" ],
  "git_author": {
    "name": "Wiki Terms Curator",
    "email": "wiki.terms-curator@bot.invalid"
  },
  "can_commit_in_repo": true,
  "priority": 500
}
```

`can_commit_in_repo: true` is load-bearing: the curator writes the dictionary into the working tree itself. The default is `false`, and a git routine never passes the flag, so without it on the record the curator cannot write to the repository at all.

State `experts.wiki.terms-curator: <seeded|kept-local>`.

The terms **routines** are not registered here. There is one per terms scope (`path_filter` is a single pathspec and cannot span a scope's unrelated trees), and scopes are `/lazy-wiki.configure terms`' business — it registers, rewrites, and removes them alongside the scope.

The `wiki.structure-curator` **expert** is registered on the same terms — dispatch-routing config, not daemon-gated, absent-only:

```json
"wiki.structure-curator": {
  "agent": "lazycortex-wiki:lazy-wiki.structure-curator",
  "aspects": [],
  "plugins": [ "lazycortex-wiki", "lazycortex-obsidian" ],
  "git_author": {
    "name": "Wiki Structure Curator",
    "email": "wiki.structure-curator@bot.invalid"
  },
  "can_commit_in_repo": true,
  "priority": 500
}
```

`can_commit_in_repo: true` is load-bearing here for the same reason as above: the curator writes `docs/structure.md` into the working tree itself. The structure **routines** (`lazy-wiki.structure-scan`, `lazy-wiki.structure-scan-deletes`, `lazy-wiki.structure-scan-renames`) are registered by `/lazy-wiki.configure structure`, not here.

State `experts.wiki.structure-curator: <seeded|kept-local>`.

The `wiki.tag-curator` **expert** is registered on the same terms — dispatch-routing config, not daemon-gated, absent-only:

```json
"wiki.tag-curator": {
  "agent": "lazycortex-wiki:lazy-wiki.tag-curator",
  "aspects": [],
  "plugins": [ "lazycortex-wiki", "lazycortex-obsidian" ],
  "git_author": {
    "name": "Tag Curator",
    "email": "wiki.tag-curator@bot.invalid"
  },
  "can_commit_in_repo": true,
  "priority": 500
}
```

`can_commit_in_repo: true` is load-bearing here for the same reason as above: the curator writes `docs/tags.md` and the retagged files it normalizes into the working tree itself. The tag-normalize **routine** (`lazy-wiki.tag-normalize`) is registered below, in the same unconditional pass as the rest.

State `experts.wiki.tag-curator: <seeded|kept-local>`.

**Every wiki expert queues behind the rest.** The pump serves READY jobs by the expert's `priority`, lower first, an absent key counting as 100. The wiki experts keep generated files in step with documents someone else just changed, so their jobs wait until no other expert has a job ready; `500` is the shipped value on all five (the four curators above and `wiki.domain-writer` below). An entry on record that carries no `priority` key gets it: for each of the five keys whose entry exists, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key '<expert-key>/priority' --cwd <daemon-root>)`, and on `null`, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key '<expert-key>/priority' --value '500' --cwd <daemon-root>)`. A `priority` already on record is the operator's and is never rewritten. State `experts.<expert-key>/priority: <seeded|kept>` per existing entry.

**Every wiki expert runs with only the plugins its work names.** A job loads the skills, agents, rules and start-up hooks of every plugin it keeps, and pays for them on each turn. The `plugins` list in each entry above names the plugins whose skills, agents or rules the expert's own texts use: the wiki plugin for its CLI and navigation rules, the obsidian plugin for vault-safe markdown, and, for the two writers that follow the markdown prose protocol (`lazycortex-core:lazy-core.markdown-prose`), the diagram plugin. An entry on record that carries no `plugins` key gets it: for each of the five keys whose entry exists, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key '<expert-key>/plugins' --cwd <daemon-root>)`, and on `null`, `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key '<expert-key>/plugins' --value '<list-json>' --cwd <daemon-root>)` with the list shipped for that key above. A `plugins` list already on record is the operator's and is never rewritten. State `experts.<expert-key>/plugins: <seeded|kept>` per existing entry.

### Routines

Register each of the five routines below that the plan marks `register` through the core `reconcile-routine` verb rather than writing the JSON into the file by hand; one it marks `unregister` was handled by the wiki plan above. `<name>` is the routine's key in the block below and `<cfg-json>` its object body, placeholders filled:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '<cfg-json>' --managed type,watch,command,expert,request,path_filter,git_author --cwd <daemon-root>)
```

The verb prints `{"status": "registered|refreshed|unchanged"}` and exits 0, or `{"status": "error", "reason": …}` and exits 1 when the merged entry fails the routine schema — report that routine as `failed: <reason>` and continue with the next.

**Absent-only seeding is what leaves a consumer on an old shape forever.** A routine registered before this plugin changed what it watches or how it dispatches keeps the old record, because nothing ever revisits an entry that already exists. The keys named in `--managed` are this plugin's own knowledge and are corrected on every install run. `git_author` is among them for the same reason it is on every other routine this plugin registers: every check across the runtime reads that identity to tell a system commit from a person's, so a registration predating the block would keep the wrong answer indefinitely. The cadence keys `interval_sec`, `timeout_sec`, `priority` and `hooks_enabled` stay outside the list because an operator may have tuned them.

`filter` is deliberately outside the list too. An operator's own predicates on a routine's `filter` must survive every install, and a wiki run that reasserted the block would delete them on every pass.

`protocols` is outside it for the same shape of reason. An operator attaches an extra protocol to a routine deliberately, and reasserting the shipped list would delete that attachment on every install. The shipped refs still reach a registration that lacks them, through the additive union the protocol sub-step below performs.

Report each routine as `registered`, `refreshed`, or `unchanged`, whichever the verb returned.

**`lazy-wiki.scan`** — event-driven git-watch routine, processes changed files:

```json
"lazy-wiki.scan": {
  "type": "git",
  "watch": "changed_files",
  "branch": "<current-branch>",
  "interval_sec": 60,
  "filter": {
    "frontmatter": { "review_active": { "not_in": [true] } },
    "folder_note": false
  },
  "command": ["lazycortex-wiki", "process-file"]
}
```

Substitute `<current-branch>` with the output of `Bash(git rev-parse --abbrev-ref HEAD)` (the branch the daemon watches). The core `dispatch_git` routine type reads `branch` as a branch-name string for `git rev-parse <remote>/<branch>` — a boolean breaks it.

The `filter` block is the earliest cut, on two criteria. `frontmatter` drops a changed file whose frontmatter matches before `process-file` runs, so a document under review (`review_active: true`) never reaches the curator. `folder_note: false` drops a note named after its own folder (`sync/sync.md`) — under the folder-notes convention that file renders as the folder itself, a structural navigation node rather than a document, so curating it produces summary + tags + See-also on a container. A file of that name with a `spec_doc_type` in its frontmatter is a spec document beside its own attachments, not a folder note, and reaches the curator. The predicate is tri-state: omitting the key means "do not restrict", and `true` selects folder notes exclusively. Both mirror the per-scope `filter` (the source of truth honored on every path); seeding them here keeps the daemon quiet during review and off the folder tree. Reconciliation fills in a shipped key the registration never carried, so a routine registered before this filter existed gains it. A `filter` block the operator deliberately emptied is a different case the plugin cannot tell apart from the first, and it is re-seeded on the next install; removing the whole routine is what stops it for good.

**`lazy-wiki.scan-deletes`** — event-driven git-watch routine, prunes links to deleted nodes:

```json
"lazy-wiki.scan-deletes": {
  "type": "git",
  "watch": "deleted_files",
  "branch": "<current-branch>",
  "interval_sec": 60,
  "command": ["lazycortex-wiki", "prune-node"],
  "git_author": { "name": "lazy-wiki.scan-deletes", "email": "lazy-wiki.scan-deletes@bot.invalid" }
}
```

Same `<current-branch>` substitution as `lazy-wiki.scan`. No `filter` block — a deleted file has no frontmatter to read; `prune-node` itself skips paths that resolve to no scope. The consumer is deterministic (no curator dispatch): it drops See-also lines pointing at the deleted node, rebuilds `topics.md`, and commits — `git_author` stamps those commits with the routine's own bot identity instead of the daemon process's, so loop-detect and coordinator author checks see a bot, not the operator.

**`lazy-wiki.relink-weekly`** — weekly full rescan, the insurance against a missed `lazy-wiki.scan` wake: it walks every node of every scope and dispatches a classify job only for a node whose operator source changed since its last curation (or that was never curated); a node whose stored `wiki_src_hash` still matches its source is left alone, exactly as `process-file` leaves it:

```json
"lazy-wiki.relink-weekly": {
  "type": "schedule",
  "cron": "0 4 * * 1",
  "command": ["lazycortex-wiki", "relink-all"]
}
```

**`lazy-wiki.doctor-apply`** — daily deterministic sanitizer; applies only the `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" doctor --apply` CLI's fixable finding set (`orphan-topic`, `index-desync`, `index-stale`, `see-also-path-base`, `broken-see-also`, `stale-gloss` — pure index/link derivations, never mirror or content findings) across every scope, clears what removed scopes left behind (`retired-node`, `retired-index`: the summary, connectors, source hash and See-also section of a document no scope covers, and a topics index no scope owns), and commits what it repaired. It ends by rechecking the incidents the wiki left open in the error ledger: it closes each one whose cause is gone, and queues one more `wiki.terms-curator` job for a document whose terms incident only the curator can settle:

```json
"lazy-wiki.doctor-apply": {
  "type": "schedule",
  "cron": "15 4 * * *",
  "command": ["lazycortex-wiki", "doctor", "--apply", "--commit"],
  "git_author": { "name": "lazy-wiki.doctor-apply", "email": "lazy-wiki.doctor-apply@bot.invalid" }
}
```

The verb dispatches its own curator jobs, so no protocol is attached to the routine. `--commit` makes the CLI commit its own repairs — without it the routine's worktree writes would trip the daemon's dirty-tree guard; `git_author` stamps those commits with the routine's own bot identity.

**`lazy-wiki.tag-normalize`** — weekly tag-value consolidation, dispatches `wiki.tag-curator` jobs per scope:

```json
"lazy-wiki.tag-normalize": {
  "type": "schedule",
  "cron": "0 6 * * 1",
  "command": ["lazycortex-wiki", "tag-tick"],
  "protocols": ["lazycortex-wiki:lazy-wiki.tag-curator-protocol"]
}
```

The curator dispatch carries the plugin's own `lazy-wiki.tag-curator-protocol` so the expert sees its request/response contract — the mandatory-protocol seeding below does not reach this routine (that sub-step is scoped to `lazy-wiki.scan` and `lazy-wiki.relink-weekly`), so the reference is written inline in the seed JSON above instead of via a separate `add-protocols` call.

### Domain-spec expert + routines (only when `wiki.domains` is configured)

Get `wiki.domains` with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --key domains --cwd <target-root>)`. Absent (`null`) → skip this whole sub-step silently with outcome `skipped-no-domains` (the section is created by `/lazy-wiki.configure domains`; re-running this install afterwards registers everything below). Present → seed the expert with absent-only semantics, through the same keyed `settings-get` / `settings-set experts --key wiki.domain-writer` pair as the curators above, and register the three routines through the core `reconcile-routine` verb exactly as the five above:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '<cfg-json>' --managed type,watch,command,cron,git_author --cwd <daemon-root>)
```

`cron` is this plugin's own here and not the operator's: the weekly full pass is insurance against a missed wake, not a cadence anyone tunes, and the pair only works when the two schedules stay apart. `git_author` is owned because every check across the runtime reads it to tell a system commit from a person's. `interval_sec`, `timeout_sec` and `priority` stay outside the list. Report each of the three as `registered`, `refreshed`, or `unchanged`.

**Expert `wiki.domain-writer`** (registered whenever `wiki.domains` is present — dispatch-routing config, not daemon-gated):

```json
"wiki.domain-writer": {
  "agent": "lazycortex-wiki:lazy-wiki.domain-spec-writer",
  "aspects": [],
  "plugins": [ "lazycortex-wiki", "lazycortex-diagram", "lazycortex-obsidian" ],
  "git_author": {
    "name": "Domain Writer",
    "email": "wiki.domain-writer@bot.invalid"
  },
  "priority": 500
}
```

An existing entry without `priority` or `plugins` gets the key as the paragraphs on queue order and on the plugin set above say.

No `can_commit_in_repo` here, unlike the curators: the writer returns its files through the job's `result/` and never touches the working tree, so the pump's no-commit clause is exactly its contract. The `lazy-wiki.domain-collect` routine below lands the files, refreshes the index, and commits.

**An existing entry loses the flag.** Absent-only seeding leaves a `wiki.domain-writer` entry composed by an earlier release carrying `can_commit_in_repo: true`, which keeps the pump's no-commit clause out of the writer's prompt. That key is this plugin's own knowledge, not an operator choice, so when the existing entry carries it, remove that one key with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key 'wiki.domain-writer/can_commit_in_repo' --delete --cwd <daemon-root>)` and leave every other key as it is; report `flag-dropped`, otherwise nothing.

**Routines**:

**`lazy-wiki.domain-scan`** — event-driven git-watch routine; every changed file ticks the consumer, which itself skips paths outside the configured `code` globs, the dictionary and the files the documents' `## Discrepancies` anchors name, and exits 0 with zero work when every group hash matches:

```json
"lazy-wiki.domain-scan": {
  "type": "git",
  "watch": "changed_files",
  "branch": "<current-branch>",
  "interval_sec": 60,
  "command": ["lazycortex-wiki", "domain-tick"],
  "git_author": { "name": "lazy-wiki.domain-scan", "email": "lazy-wiki.domain-scan@bot.invalid" }
}
```

**`lazy-wiki.domain-full`** — weekly full pass, the insurance against missed wakes: the same detect with no trigger-path filter, and a document that counts as current is rewritten too while its `## Discrepancies` section still lists a claim its comment makes:

```json
"lazy-wiki.domain-full": {
  "type": "schedule",
  "cron": "0 5 * * 1",
  "command": ["lazycortex-wiki", "domain-tick", "--full"],
  "git_author": { "name": "lazy-wiki.domain-full", "email": "lazy-wiki.domain-full@bot.invalid" }
}
```

**`lazy-wiki.domain-collect`** — the landing channel: every minute it lands each finished `wiki.domain-writer` job — writes every returned file — the group's folder note and the docs of its changed blocks — at the path the request names, refreshes `domains.md`, commits exactly those paths under this routine's identity, and retires the job. A pass takes only as many finished jobs as fit within the routine's timeout; the rest wait, finished, for the next pass. A job that cannot be landed (writer error, an empty or missing result file, a file the request never named, a path outside the output tree) fails the tick, which the daemon records as a routine error:

```json
"lazy-wiki.domain-collect": {
  "type": "subprocess",
  "interval_sec": 60,
  "command": ["lazycortex-wiki", "domain-collect"],
  "git_author": { "name": "lazy-wiki.domain-collect", "email": "lazy-wiki.domain-collect@bot.invalid" }
}
```

The consumer is deterministic (no expert dispatch), so no protocol is attached to it. The two dispatching routines dispatch `wiki.domain-writer` jobs that write markdown docs with formulas, so attach the markdown prose protocol, `lazycortex-core:lazy-core.markdown-prose`, to each (idempotent union, exactly like `lazy-wiki.scan` in the protocol sub-step below):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-wiki.domain-scan --ids lazycortex-core:lazy-core.markdown-prose --cwd <daemon-root>)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-wiki.domain-full --ids lazycortex-core:lazy-core.markdown-prose --cwd <daemon-root>)
```

### Mirror-sync routines (only for scopes with a `mirror` block)

Get `wiki.scopes` with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --key scopes --cwd <target-root>)`. For every scope whose entry carries a `mirror` block, register one schedule routine named `lazy-wiki.mirror-sync.<scope-id>` through the core `reconcile-routine` verb:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine lazy-wiki.mirror-sync.<scope-id> --cfg-json '<cfg-json>' --managed type,command,git_author --cwd <daemon-root>)
```

`cron` is deliberately outside the list here, unlike the domain pair: how often a mirror re-fetches its source is a judgement about that source, and an operator who slowed a noisy one down must keep the answer. `command` is owned because the scope id it carries is the routine's whole identity, and `git_author` because the mirror family commits under one identity that authorship checks key on. Report each scope's routine as `registered`, `refreshed`, or `unchanged`.

```json
"lazy-wiki.mirror-sync.<scope-id>": {
  "type": "schedule",
  "cron": "30 4 * * *",
  "command": ["lazycortex-wiki", "mirror-sync", "<scope-id>"],
  "git_author": { "name": "lazy-wiki.mirror-sync", "email": "lazy-wiki.mirror-sync@bot.invalid" }
}
```

The consumer is deterministic (fetch → sync → commit; no expert dispatch), so no protocol is attached. `git_author` is one family identity across every mirror scope — the routine key already names the scope, the commit subject names the synced paths, and `git blame` on mirrored content must point at the sync bot, never at the operator who has not seen it. The commit it lands is picked up by the git-watch `lazy-wiki.scan` routine, which re-curates the changed mirror nodes — no second curation channel. Scopes without a `mirror` block get nothing; when no scope carries one, state the outcome `skipped-no-mirrors`. The block is created by `/lazy-wiki.configure mirror`; re-running this install afterwards registers the routine.

### Structure-scan routines (refresh only)

The three structure-scan routines (`lazy-wiki.structure-scan`, `lazy-wiki.structure-scan-deletes`, `lazy-wiki.structure-scan-renames`) are registered by `/lazy-wiki.configure structure`, never here — which depth classes the map describes is a per-repo answer. Their `path_filter` is not: it is derived from the `structure` section Step 5 just completed and from the dictionary directories of the terms scopes, which the map never describes, so a registration that predates the derivation, one made before the section's `exclude` grew, or one made before a terms scope named its directory is brought current on every install run without a question. Skipping this leaves a routine watching trees the map does not describe, and `lazy-wiki.audit` fails on it in every repo until someone re-runs the configure wizard by hand.

For each of the three names, read whether it is registered:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-show <name> --cwd <daemon-root>)
```

`absent` → outcome `skipped-not-registered`; nothing is written — a missing routine is `/lazy-wiki.configure structure`'s to create. `present` → derive the filter once for the run:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki" structure-watch-config --repo <target-root>)
```

The command prints one JSON object carrying `path_filter` and nothing else. Pass it through verbatim as the shipped config, owning that one key. Probe first — the dry run reports the status the write would return and touches nothing:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '<printed object>' --managed path_filter --cwd <daemon-root> --dry-run)
```

`unchanged` → report the routine as `unchanged` and issue no write. `refreshed` → apply with the same arguments minus `--dry-run`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '<printed object>' --managed path_filter --cwd <daemon-root>)
```

`lazy-wiki.structure-scan` and `lazy-wiki.structure-scan-deletes` also carry `pair_renames: true`: the family moves a renamed path through its own `lazy-wiki.structure-scan-renames` job, so the added-files and deleted-files routines must not see the same rename again as an addition and a deletion. Run before that, a curate job enters the new path afresh, and the rename job no longer carries a moved directory's description over to its new name. A registration made before the key existed is brought current here. For each of those two names that `routine-show` reported `present`, probe, then apply on `refreshed` exactly as above:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '{"pair_renames": true}' --managed pair_renames --cwd <daemon-root> --dry-run)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '{"pair_renames": true}' --managed pair_renames --cwd <daemon-root>)
```

Every other key stays as the configure wizard or the operator wrote it — `watch`, `expert`, `request`, `protocols`, the cadence keys. A retired grouping key (`group_globs`, a boolean `group`) is not this step's business: `lazy-wiki.audit` reports it and the core `routine-migrate` verb rewrites it. Report each present routine as `refreshed` or `unchanged`, whichever the verb returned.

Every expert entry this step changed was already written by its own `settings-set experts --key <expert-key>` call above, and the verb keeps the section's version stamp; the routine registrations are written by the `reconcile-routine` verb. No other write to `lazy.settings.json` follows.

### Seed the mandatory protocol

`lazy-wiki.scan` and `lazy-wiki.relink-weekly` dispatch curator jobs that write into vault notes (`wiki_summary`, tag values, the glossed `# See also` block), so both carry one mandatory protocol. Attach it to each of the two the plan marks `register`, after the routine registration, whatever the `reconcile-routine` verb reported — the union is idempotent and never removes what the operator added:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-wiki.scan --ids lazycortex-core:lazy-core.markdown-prose --cwd <daemon-root>)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> add-protocols --routine lazy-wiki.relink-weekly --ids lazycortex-core:lazy-core.markdown-prose --cwd <daemon-root>)
```

`lazy-wiki.scan-deletes` gets nothing: `prune-node` is deterministic and dispatches no expert, so a protocol there would be dead config.

No question is asked: a mandatory protocol is not an operator choice, and the step must also land under `lazy-core.autosetup`, where every question-gated step is skipped. Optional protocols remain `/lazy-routine.offer-protocols`' business — do NOT offer them for these routines, the curator writes frontmatter and one-line glosses, and no flagged candidate fits that.

This sub-step carries no outcome of its own — each seeded routine's line below gains a `+protocol` suffix.

Outcome (one line per seeded entry): `experts.wiki.curator: <seeded|kept-local|removed|absent>` (always), `experts.wiki.domain-writer: <seeded|kept-local|flag-dropped|skipped-no-domains>`, `experts.<expert-key>/priority: <seeded|kept>` (one line per existing wiki expert entry), `routines.<key>: <registered|refreshed|unchanged|unregistered|absent|skipped-no-domains|skipped-no-mirrors>`, `routines.lazy-wiki.structure-scan*: <refreshed|unchanged|skipped-not-registered>` (one line per name), with `+protocol` appended on `lazy-wiki.scan`, `lazy-wiki.relink-weekly`, `lazy-wiki.domain-scan`, and `lazy-wiki.domain-full` whenever the seeding above ran.

### First scope pointer

Do NOT ask. When `wiki.scopes` is empty, print one line stating the state — *"The wiki is off in this project: no wiki scopes are configured (`/lazy-wiki.configure` adds one)."* When `wiki.scopes` already has entries, say nothing. A project may keep the wiki off on purpose, so this line states the state and never urges a scope; configuring one is the operator's call via `/lazy-wiki.configure`.

## Step 9: Register the plugin-CLI Bash allow-pattern

The plugin ships `bin/lazycortex-wiki` which is invoked from other skills via `Bash(lazycortex-wiki ...)` — `lazy-wiki.curator` (the daemon-dispatched expert) calls it to apply node curation, build the index, and dispatch link jobs. Expert subprocesses spawned by the `lazy-core.runtime` daemon run under Claude Code's `dontAsk` permission mode — that mode silently denies any Bash command not on the auto-allow list. Without this entry, every CLI invocation from the curator (`apply-node`, `build-index`, `dispatch-link`, `retag`) fails with `Permission to use Bash has been denied because Claude Code is running in don't ask mode`, and the curator drifts off-protocol mid-job.

Per `lazy-core.hygiene` § Settings split, per-tool permissions live in `settings.local.json` (gitignored), never tracked `settings.json`. Target file resolves from Step 1's scope:

- project install → `<repo-root>/.claude/settings.local.json`
- user install → `~/.claude/settings.local.json`

Probe first — the probe reads the file and writes nothing, so a repo that already carries the pattern never sees a settings write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <settings-local> 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)' --check)
```

`present` → outcome **cli-allow-already-present**; do not issue the writing call. `absent` → apply via the same verb without the flag:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <settings-local> 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)')
```

Outcome: **cli-allow-added**.

## Step 10: Verify / Report

- Confirm the written `lazy.settings.json` parses: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get wiki --cwd <target-root>)` exits 0.
- Confirm `wiki`, `structure`, `terms`, and `agent_models.lazycortex` are present, that `wiki.exclude` carries `docs/structure.md`, and that `wiki.tag_axes` includes `doc-kind` — the last one holds on a fresh install too, since the vocabulary is the repository's and does not wait for a scope. Do NOT expect `doc-kind` in any scope's own `tag_axes`: a scope list is a narrowing, and an absent or empty one means the scope uses the whole vocabulary.
- Confirm `experts.wiki.terms-curator`, `experts.wiki.structure-curator`, and `experts.wiki.tag-curator` are present (all always registered; the terms, structure, and tag curators carry `can_commit_in_repo: true`; each carries a `priority`, `500` unless the operator set another value). Do NOT expect any `routines.lazy-wiki.terms-scan-*` or `routines.lazy-wiki.structure-scan*` key — those families belong to `/lazy-wiki.configure terms` / `/lazy-wiki.configure structure`; a structure-scan routine that IS present carries the `path_filter` Step 8 derived, and `lazy-wiki.structure-scan` / `lazy-wiki.structure-scan-deletes` carry `pair_renames: true`. Confirm that `experts.wiki.curator` and each of the five wiki routines are present exactly when the wiki plan marked them `register` and absent when it marked them `unregister`, that a present `lazy-wiki.scan` / `lazy-wiki.relink-weekly` carries `lazycortex-core:lazy-core.markdown-prose` in its `protocols`, and that a present `lazy-wiki.tag-normalize` carries `lazycortex-wiki:lazy-wiki.tag-curator-protocol` in its `protocols`.
- When `wiki.domains` is configured: confirm `experts.wiki.domain-writer` is present, carries a `priority`, and carries no `can_commit_in_repo: true` (an entry reported `flag-dropped` lost it in this run), along with `routines.lazy-wiki.domain-scan` / `routines.lazy-wiki.domain-full` with `lazycortex-core:lazy-core.markdown-prose` in their `protocols` and `routines.lazy-wiki.domain-collect`. When `wiki.domains` is absent, do NOT expect any of them.
- For every scope with a `mirror` block, confirm `routines.lazy-wiki.mirror-sync.<scope-id>` is present. When no scope carries one, do NOT expect any.

Routine keys carry the plugin namespace and expert keys do not, per `lazy-core.hygiene` § Runtime-registry keys — `routines.lazy-wiki.scan` beside `experts.wiki.curator`. Verifying a routine under the expert form reports every routine missing on a healthy install.
- Report to the user:
  - Scope detected.
  - Plugin version + commit synced from `installed_plugins.json`.
  - Defaults file path used.
  - Per-rule outcome from Step 4.
  - Settings-section outcomes from Steps 5–8.

Outcome: `verified`.

## Report

One line per task in the canonical list above, with its outcome word.

## Failure modes

- **`/lazy-wiki.install` aborts: "plugin not enabled"** — `lazycortex-wiki@lazycortex` absent or empty in `~/.claude/plugins/installed_plugins.json` → add `"lazycortex-wiki@lazycortex": true` to `enabledPlugins`, restart Claude Code, re-run.
- **`/lazy-wiki.install` aborts: "lazycortex-core not installed"** — Step 7's `agent-models-seed` verb answered `sot-missing` → install `lazycortex-core` first, then re-run.
- **`/lazy-wiki.install` aborts: "plugin cache is empty"** — rule glob returned zero files → run `/plugin update lazycortex-wiki@lazycortex`, then re-run.
- **Step 5 stops on a `settings-set` error, or Step 8 reports `settings-unparseable`** — the target `lazy.settings.json` is not valid JSON, and the verb refuses to overwrite it → repair the file by hand, then re-run.
- **`/lazy-wiki.install` reports `unknown subcommand: ensure-dirs`** — the installed lazycortex-core is older than this plugin and lacks the verb → update it with `/plugin update lazycortex-core@lazycortex`, then re-run.
- **Curator never runs after install** — the routines are registered but nothing fires them: this checkout has no daemon supervising it → tick them by hand with `/lazy-runtime.tick`, or run `/lazy-core.daemon-setup` to enable the daemon and install a supervisor.
