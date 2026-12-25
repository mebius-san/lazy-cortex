---
name: lazy-experts.install
description: "Run when the operator asks to set up lazycortex-experts in a repo or to add or complete an expert class (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`), or when an expert dispatch fails because `lazy.settings.json` lacks its `experts` entry or model tier. `/lazy-experts.audit` only checks; this writes."
allowed-tools: Read, Write, Edit, Glob, AskUserQuestion, Bash(mkdir -p *), Bash(git rev-parse*), Bash(date *), Bash(ls *), Bash(printenv *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
---
# Install lazycortex-experts

Seed three things so dispatch routing works out of the box: the rule this plugin ships, copied into the consumer's rules directory; agent-model tiers in `lazy.settings.json` (so each generic agent gets the right Claude tier); and composed expert entries per the role table (Step 5), each carrying the aspects its role composes and no other. Both settings shapes are **dispatch-routing config consumed by interactive flows (spec / review / direct expert dispatch) as well as the daemon**, so neither is gated on `daemon.enabled`.

## Execution discipline (MANDATORY — read before any action)

This skill has 7 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Detect install scope`
   - `Step 2 — Determine target paths and sync the rule`
   - `Step 3 — Determine expert classes`
   - `Step 4 — Seed agent_models`
   - `Step 5 — Seed expert entries`
   - `Step 6 — Check system experts`
   - `Step 7 — Verify / Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a report line for it". No-ops count only if they produced an explicit outcome line (e.g. `asserted`, `unchanged`, `added`, `kept-local`, `asked`, `derived`).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Decisions are remembered, never re-asked

This skill is **idempotent and quiet on re-run**. It asks exactly one thing, and only on a fresh project:

- **Expert classes** — which product classes to register (e.g. `claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`). Asked ONLY when the `experts` section holds no domain-class entries — a fresh project, or one that so far carries only system experts seeded by sibling plugins (`wiki.curator`, `review.doc_doctor`, …). When domain-class entries exist, the skill derives the classes already present from their keys and completes those — never re-asking, never silently dragging in classes you didn't choose.
- **Install scope** is derived from where the plugin is *enabled* (see Step 1); a project-scope enablement wins even when the install record's `scope` is `user`.
- **Expert git identity** is a deterministic bot id (`{name: <title-cased expert>, email: <expert-key>@bot.invalid}`), never the operator's `git config`.
- **Existing entries are never overwritten**, including hand-customized composed experts. Their `aspects` are never edited here: an aspect an older install seeded and the role no longer composes is removed by the plugin's migration step, which `/lazy-core.setup` runs after the install chain.
- **No daemon gate.** Experts and `agent_models` tiers are dispatch-routing config used outside the daemon too (interactive `Agent` dispatch, spec / review writers), so this skill seeds them regardless of `daemon.enabled`. Nothing this plugin family installs is daemon-gated — the flag reaches only the supervisor unit and metrics endpoint `/lazy-core.daemon-setup` installs.

## Step 1: Detect install scope

Scope = **where the plugin is actually enabled**, not where `/plugin install` last ran. The `scope` field in `installed_plugins.json` records the install command's origin, which drifts from the activation scope — a plugin enabled per-project in `.claude/settings.json` can carry an install record of `scope: "user"`. Resolve it via the core CLI, which reads `enabledPlugins` from the project settings first, then the global settings, falling back to the install record's own `scope` only when neither enables the plugin.

**Resolve the project root (`<repo-root>`) first**, by run kind — the `<core-cli>` resolver below and every later step use it:

1. Headless run — the invoking prompt carries `repo=<abs>` (e.g. from `lazy-core.autosetup`): `<repo-root>` **is** that path. Do **not** run `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target.
2. Interactive run with no `repo=`: `<repo-root>` = `git rev-parse --show-toplevel`.
3. Not in a git repo: fall back to the current working directory — but warn the user.

**Resolve `<core-cli>` once, before the first call.** It is the core plugin's `bin/lazycortex-core` file. Try these stages in order and take the first file that exists (`Bash(ls -d <path>)` — the path is present when the command lists it, absent when it fails with "No such file or directory"): (1) `<dir>/bin/lazycortex-core` for each `:`-separated entry `<dir>` of `$LAZYCORTEX_PLUGIN_DIRS` (`Bash(printenv LAZYCORTEX_PLUGIN_DIRS)`; an empty or unset variable skips the stage); (2) the dev-vault sibling `"${CLAUDE_PLUGIN_ROOT}/../lazycortex-core/bin/lazycortex-core"`; (3) the repo's own `<repo-root>/plugins/claude/lazycortex-core/bin/lazycortex-core`; (4) last, `<installPath>/bin/lazycortex-core` from the highest-`version` `lazycortex-core@lazycortex` record a `Read` of `$HOME/.claude/plugins/installed_plugins.json` shows (never a walk of `~/.claude/plugins/cache/`). No stage matching means core is not installed: abort, naming every stage searched — `$LAZYCORTEX_PLUGIN_DIRS`, the dev-vault sibling, `<repo-root>/plugins/claude/lazycortex-core/`, `installed_plugins.json`. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-experts@lazycortex --cwd <repo-root>)
```

The command prints exactly one word:
- `project` → target `<repo-root>/.claude/lazy.settings.json` (project wins even when the install record's scope is `user`, and when both scopes enable it).
- `user` → target `~/.claude/lazy.settings.json` (enabled only globally, or the fallback resolved there).
- `not-installed` → `lazycortex-experts@lazycortex` is absent / has an empty array in `installed_plugins.json`; the plugin has never been installed on this machine.

**Do NOT compare `projectPath` against the current working directory.** Step 2 targets `<repo-root>` regardless.

The scope is derived — do NOT ask. Abort **only** on `not-installed` (the shared plugin cache is the sole proof of installation, and enablement cannot substitute for missing sources). Message: `lazycortex-experts not enabled — add "lazycortex-experts@lazycortex": true to enabledPlugins in your settings.json and run /plugin install lazycortex/lazycortex-experts.`

Outcome: `scope-detected: <user|project>`.

## Step 2: Determine target paths and sync the rule

| Scope | Rules dir | `lazy.settings.json` path |
|---|---|---|
| `user` | `~/.claude/rules/` | `~/.claude/lazy.settings.json` |
| `project` | `<repo-root>/.claude/rules/` | `<repo-root>/.claude/lazy.settings.json` (`<repo-root>` as Step 1 resolved it) |

`<settings-flag>` is the settings-layer flag every `settings-get` / `settings-set` call of this skill carries: `--home` at `user` scope, `--cwd <repo-root>` at `project` scope. Without it the verb resolves `$LAZY_REPO_ROOT` or the process cwd, which under a `repo=`-targeted run is the coordinator's repo.

The `lazycortex-core` defaults file (`default-tiers.json`, the tier SOT) is located by the seeding primitive itself in Step 4 — this step only resolves the target `lazy.settings.json` path from the scope.

### Sync the rule

`<installPath>` is what `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd <repo-root>)` prints; Step 3 says why it is never read from `installed_plugins.json` by hand.

The rules this plugin ships (`lazy-experts.expert-writing.md`) are install-managed mirrors: the plugin owns them, and a consumer who wants different content writes a rule of their own. So absent → copy, byte-identical → nothing, different → overwrite from the shipped source, with no question:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> file-sync --src <installPath>/rules --dst <rulesDir> --copy-diverged --owned-glob 'lazy-experts.*.md')
```

The command creates the destination directory, copies absent targets (**installed**), byte-compares the rest (**unchanged**), overwrites every stale target from the shipped source (**refreshed**), and reports owned targets with no source as **kept-orphan** (left in place, never deleted). Exit code 3 with a non-empty `failed` array means a write did not verify — report it as **failed**, never as applied. Target files outside the `lazy-experts` namespace are never touched.

Outcome: `target-resolved: <path>`, plus one line per rule: `<name>.md: <state>`.

## Step 3: Determine expert classes

The expert "classes" are the product aspects this plugin ships. Enumerate the available classes and the role table, then decide which classes to register based on whether the project already has experts. This is the skill's only interactive decision — and only on a fresh (empty) experts list.

### Enumerate available classes and roles

- `<installPath>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd <repo-root>` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-experts/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records. Never read `installed_plugins.json` for it by hand — in a repo that authors the plugin that hands back the previous publish instead of the sources at hand, and every role, rule, template, or tier row added since is silently missed.
- List the shipped files and the role table, one call each — the verbs do the listing, so no file search precedes them:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-experts" list-classes --root <installPath>)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-experts" list-roles --root <installPath>)
```

- **Classes (product aspects)**: the first answer's `classes` — the `lazy-experts.*-aspect.md` files of `<installPath>/references/`, minus the aspects the role table assigns to roles (they compose onto experts, they are not classes). The class key is the basename minus the `lazy-experts.` prefix and the `-aspect.md` suffix.
- **Agents**: the first answer's `roles` — the `lazy-experts.*.md` files of `<installPath>/agents/`, keyed by basename minus the `lazy-experts.` prefix and `.md` suffix.
- **The role table**: the second answer. `roles` maps every role to its `kind` (`technical`, `fiction` or `common`), its `agent` ref, whether it takes the class's product aspect (`product_aspect`), and its own `aspects` refs in order. `domains` maps every class to the domain its expert keys carry. `fiction_classes` lists the fiction classes; every other class is technical. `common_domain` is the domain of the roles registered once per project.

The first verb prints `{"outcome": "ok", "classes", "roles"}` and exits 0. When either set comes out empty it prints `{"outcome": "plugin-cache-incomplete", "missing": <dir>}` and exits 1: abort with `plugin-cache-incomplete: <missing>`. The second verb prints `{"outcome": "ok", …}` with the table's keys and exits 0, or `{"outcome": "table-unreadable", "message"}` and exits 1: abort with `plugin-cache-incomplete: <message>`.

### Decide the class set

Load the `experts` section: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts <settings-flag>)`. Partition the entries (besides `_version`) into two groups:

- **Domain entries** — entries whose key is `<domain>.<role>` with `<role>` a role of the table (the role is the key's part after its first dot), `<domain>` a value of the table's `domains` map or its `common_domain`, and whose `agent` is a `lazycortex-experts:` ref. These are the working expert sets this skill owns.
- **System entries** — everything else: experts seeded by sibling plugins (`wiki.curator`, `review.doc_doctor`, `spec.asset-coordinator`, `runtime.doctor`, …). They never count toward the class decision.

Decide on the **domain entries of a product domain only** — an entry under `common_domain` belongs to no class:

- **No such entries** (fresh project, or only system experts so far) → ask the operator which classes to register:

```
Context (print before asking):
- Where: /lazy-experts.install · Step 3 — Determine expert classes; target <lazy.settings.json path from Step 2>
- Found: experts section <absent | holds only system entries: <keys>>; no domain-class entry on record; available classes <the `classes` list>
- Why asking: which domains this project works in is project config nothing on disk derives
- Answers: each selected class — Step 5 seeds one expert per role the table assigns to the class's kind into experts now; the set is sticky — later runs derive it from the entries and never re-ask; a class added later is registered by hand (see Notes)
AskUserQuestion: header "Expert classes", question "Which expert classes should <lazy.settings.json path> register for this project?", multiSelect, one option per available class, each described as the product aspect the generic experts load for it.
```

  The chosen classes are the class set. State `asked: <classes>`.

- **Such entries exist** → do NOT ask. Derive the class set from their keys: map each entry's `<domain>` back to its class through the table's `domains` map. That derived set is the class set — Step 5 completes any missing roles for exactly those classes and adds no others. State `derived: <classes>`.

Outcome: `classes: <comma-list> (asked|derived)`.

## Step 4: Seed agent_models

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group in the target `lazy.settings.json` with every `lazycortex-experts:` agent the core tier table lists. The step is here so every expert Step 5 composes resolves a model for its generic agent at dispatch time.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-experts --scope <scope> --cwd <repo-root>)
```

`<scope>` is the value resolved in Step 1 (`user` or `project`); `--cwd <repo-root>` is passed at both scopes — it fixes the repository the verb resolves the core tier table from, and `--scope user` still writes `~/.claude/lazy.settings.json`. The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `sot` names the tier table it read; `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Capture that JSON; Step 7 folds it into the install report.

Outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Step 5: Seed expert entries

Seed the expert entries the **role table** from Step 3 prescribes for the class set: one entry per (class × role) pair for the roles of the class's kind, and one entry per project for every role of kind `common`.

### The role table

- A technical class seeds every role of kind `technical`; a fiction class (one listed in `fiction_classes`) seeds every role of kind `fiction`. Neither crosses to the other kind.
- A role of kind `common` is seeded once for the whole project, under `common_domain`, whatever the class set: its input is shared by every product, so it belongs to no class.
- An entry's aspects are the product aspect of its class, `lazycortex-experts:lazy-experts.<class>-aspect`, when the role's `product_aspect` is true, followed by the role's own `aspects` in the table's order. A role whose `product_aspect` is false, and every role of kind `common`, carries no product aspect.
- An aspect the table does not give a role is never added to its entry. What belongs in an aspect and why a role gets one is stated by the rule `lazy-experts.expert-writing`.

### Compose

For each `(class, role)` pair, the expert key is `<domain>.<role>` — dot-separated — with `<domain>` the value the table's `domains` map holds for the class (a class the map does not list uses its own name). For a role of kind `common` the key is `<common_domain>.<role>`. Examples: `claude-plugin.designer`, `game.planner`, `common.interpreter`. This is the marketplace-wide expert-key convention `<domain>.<role>` (cf. `review.doc_doctor`, `wiki.curator`, `spec.asset-coordinator`).

The entry's `agent` is the role's `agent` ref from the table: two roles run an agent of another basename, and the table names it.

The composed entry's shape:

```jsonc
"<expert-key>": {
  "agent": "<the role's agent ref>",
  "aspects": [
    "lazycortex-experts:lazy-experts.<class>-aspect",   // only when the role's `product_aspect` is true
    "<the role's own aspects, in the table's order>"
  ],
  "git_author": {
    "name": "<title-case-with-spaces>",
    "email": "<expert-key>@bot.invalid"
  },
  "workspace": "branch",   // developer/data-writer/docs-writer/debugger roles only — omit for every other role
  "can_commit_in_repo": true,   // writing roles and tester (see below) — omit for interpreter/reviewer/editor/fiction-writer/fiction-editor
  "commit_after_run": [ "trials/" ]   // tester only — omit for every other role
}
```

**A common role waits for its migration.** When the `experts` section holds an entry `<domain>.<role>` of a `common` role under a product domain — an older install seeded one per class — do not seed `<common_domain>.<role>`: the plugin's migration step builds it from that entry, so the operator's edits to it survive. State `pending-migration: <common_domain>.<role>`.

The `git_author.name` is the expert key with the `.` separator and any `-` replaced by spaces, title-cased (e.g. `claude-plugin.designer` → `Claude Plugin Designer`, `game.interpreter` → `Game Interpreter`). The email pins the canonical local domain so commits attributed to the expert are visibly distinct from operator commits.

`workspace: branch` is seeded ONLY when `<role>` is `developer`, `data-writer`, `docs-writer`, or `debugger` — the roles whose job changes code or data in the repository and commits it itself, on a job-scoped branch (`lazy-core.expert-runtime-schema.md` § Workspace). Every other role stays on `workspace: main`, which the schema expresses as the field being absent; the literal `"main"` is never written.

The `researcher` and the `tester` are deliberately NOT among them: the researcher's only product is a catalog document that travels back through the job's `result/`, and the tester commits only its scenarios folder, and only when a run writes or changes a scenario, so an isolated branch that a run reusing its scenarios never commits to fails the runtime's own branch rule. The `debugger` is the opposite case and gains the key here — it edits code in the tree, and that work belongs on a branch.

**The branch roles get the key on every run, not only at creation.** An existing entry for one of those roles with no `workspace` is missing an install-managed value, not carrying an operator's choice — absence is indistinguishable from the default, so there is nothing of the operator's to preserve. Write `workspace: "branch"` in and state `refreshed`. An entry that already carries the key keeps whatever value it holds, in either direction: `"main"` written by hand is a deliberate opt-out and stays. Without this backfill the role set that runs isolated drifts per repository. A `researcher` or `tester` entry that still carries `workspace: "branch"` from an earlier install is a stale install-managed value, not an operator choice: remove the key and state `refreshed`.

**Session limits of the `developer` and `tester` roles, on every run.** After the entry pass, for every entry whose role is `developer` or `tester`, existing entries included, run the calls of its role:

```
# developer
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> seed-value experts --key <expert-key>.max_budget_usd --value 57 <settings-flag>)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> seed-value experts --key <expert-key>.timeout_sec --value 7200 <settings-flag>)
# tester
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> seed-value experts --key <expert-key>.timeout_sec --value 3600 <settings-flag>)
```

- Each call prints one JSON line; `outcome` is `added`, `unchanged`, `refreshed` or `kept-local` (exit 0), or `error` with a `message` (exit 1).
- `outcome` other than `unchanged`: add `<key>: <outcome>` to the entry's outcome line, e.g. `experts.claude-plugin.developer (kept-local; max_budget_usd: added, timeout_sec: added)`.
- `outcome` `error`: add `<key>: error <message>` to the entry's line and go on with the next call.
- Any other role: seed no limit.
- A limit already in the entry: leave it to the verb, never write it with `settings-set`; the verb keeps an operator's number and refreshes only an untouched seed.

`merge` (`auto` / `ask`) is deliberately not seeded. It defaults to `ask`, it is read only by the spec coordinator's own prompt logic, and `ask` is the right pairing for an isolated workspace; writing it would only restate the default.

`can_commit_in_repo: true` is seeded for every **writing role** — `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `researcher`, `debugger` — and for the `tester`, and omitted for `interpreter`, `reviewer`, `editor`, `fiction-writer`, and `fiction-editor`. What each role may land in the tree is decided by the destination rule (`lazy-core.expert-runtime-contract.md` § Working tree), not by this flag: a document or attachment bound for the spec catalog goes back through `result/` for the collector to place, whatever the flag says. The flag exists for what lands OUTSIDE the catalog — the build roles committing code, data and product documentation on their job-scoped branch, debugger fixing code in the tree, the tester committing its release scenarios under `trials/<product key>/` in the tree it runs on, with no branch. Without it, `expert_pump` extends the spawn prompt with a no-commit clause and that branch work never lands. The change-cascade dispatch is not one of those cases: the designer folds a change's delta into another asset's document and returns the folded document through `result/`, for the coordinator to land on the job-done wake (`lazy-spec.install` § 6e). The non-writing roles deliver through the review payload channel (interpreter, fiction-writer, and both editors, whose product is the document they were handed) or deliver findings without editing at all (reviewer), so they stay without commit rights. The tester returns its report through `result/`, and its scenarios are the one thing it commits.

`commit_after_run: ["trials/"]` is seeded for the `tester` alone. A tester run can stop before it commits a scenario it wrote, at its time limit or by a cancel; the runtime then commits, after every session, the uncommitted files under the prefixes this key names, so a scenario left behind never halts the runtime as an unclean tree (`lazy-core.expert-runtime-schema.md` § Commit rights).

### Apply

Ensure `experts` exists as an object with `_version: 1` (create if absent — never overwrite). For each composed entry, per-key semantics:

- **absent** → add the entry verbatim. State `added`.
- **present** (any shape) → leave every field the operator owns untouched. State `kept-local`. Do NOT overwrite a differing `agent` ref, `git_author`, `workspace`, or `aspects` — operators may have customized. Three exceptions complete what an older run left out rather than overriding anything: a `workspace` key absent from one of the four isolated roles (above), an absent `can_commit_in_repo`, and an absent `commit_after_run` of the tester (below). All three are gaps, not choices — a differing value is a choice and stays.

### Complete the commit flag

An existing entry of a writing role or of the `tester` (per the role list above) that carries NO `can_commit_in_repo` key at all gets `true` seeded — the absence is an incomplete entry from before the flag shipped, and without it the expert's own branch work, or the tester's scenarios, never land. An explicit `false` is an operator's choice and stays untouched, exactly like a customized `workspace`.

An existing `tester` entry that carries NO `commit_after_run` key and no explicit `can_commit_in_repo: false` gets `["trials/"]` seeded — an entry the operator barred from committing keeps no run files either. Any value already there, an empty list included, stays untouched.

State one line per touched entry, naming every key the pass wrote: `experts.<expert-key> (completed: can_commit_in_repo, commit_after_run)`.

Every write goes through `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set <section> --key '<key>' --value '<json>' <settings-flag>)`, which reads and writes the tracked file only, so the local overlay never leaks into it and the `_version` stamp of `agent_models` and `experts` is preserved.

Outcome (one line per composed entry): `experts.<expert-key> (<state>)`.

## Step 6: Check system experts

Report-only completeness check for the **system entries** from Step 3 — experts that sibling plugins register via their own install skills. This skill NEVER seeds or edits them (the owning plugin's install is the sole writer); it only detects gaps so a plugin update that shipped a new system expert doesn't go unnoticed.

### The system-expert registry — read from the manifests, never from a table here

Each plugin declares the expert keys its own install registers, in its `.claude-plugin/plugin.json`:

```json
"provides_experts": ["wiki.curator", "wiki.terms-curator", "wiki.tag-curator", "wiki.structure-curator", "wiki.domain-writer"]
```

Build the registry at run time from the plugins this repo enables. Take the enabled set from the discovery the setup chain itself runs:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> setup discover <repo-root>)
```

Its JSON `plugins` maps every plugin enabled in `<repo-root>/.claude/settings.json` or `settings.local.json` that this machine has sources for to its source root; `skipped` lists the enabled plugins with no sources. For every plugin in `plugins`, read `provides_experts` from `<root>/.claude-plugin/plugin.json`, `<root>` being the source root the JSON maps it to, and take the union, remembering which plugin declared each key. The plugin's own install skill is the fix for any key it declares.

**Do NOT use `detect-scope` to decide whether a sibling plugin is enabled.** It answers where a plugin's config lands, and when no settings file enables the plugin it falls back to the install record's own scope — so a plugin installed once for this repo and never enabled here still answers `project`, and its experts would be expected where the plugin does not run.

A hardcoded table here would name only the roles that existed when someone last edited this step, so every role added since reads as `unknown` — a false alarm on a healthy install and silence on a real absence. `lazy-core.hygiene` § Dynamic content forbids exactly that; the manifest is the machine-readable source it requires. A plugin with no `provides_experts` key declares no system experts, which is a valid answer and not a finding.

### The check

For each plugin in the discovery's `skipped` list, state `skipped: <plugin> not installed`; it contributes no keys. A plugin the repo does not enable is in neither list and contributes no keys either.

For each key the registry holds, check presence in the loaded `experts` section:

- **present** → state `system: <key> (present)`.
- **missing** → state `system: <key> (missing — run /<plugin-namespace>.install to register, or ignore if the feature is deliberately unconfigured)`. Do NOT seed it yourself.

Additionally, list any system entry (from the Step 3 partition) whose key no enabled plugin declares as `system: <key> (unknown — declared by no enabled plugin's manifest)`. Informational only; a key left by a plugin the operator removed or disabled lands here legitimately.

Outcome: `system-experts: complete` or `system-experts: <N> missing`.

## Step 7: Verify / Report

- Read back each written section with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get <section> <settings-flag>)` (`agent_models`, `experts`) and confirm it parses + contains the `lazycortex-experts:*` keys under `agent_models.lazycortex` (one per shipped generic agent — the Step 3 `roles` list) AND the expert keys the Step 5 role table prescribes for the class set under `experts`, a key reported as `pending-migration` excepted.
- For each seeded expert, confirm every aspect ref the role table gave it resolves: the class aspect (already proved by the Step 3 `classes` list), each `lazycortex-experts:` ref of the role (under `<installPath>/references/`), and each `lazycortex-core:` ref (under `<core-root>/references/`, where `<core-root>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-core --cwd <repo-root>` prints). Each is one `Bash(ls -d <dir>/<aspect>.md)`: the aspect resolves when the command lists it, and is missing when it fails with "No such file or directory".
- For each seeded expert, confirm its `agent` ref resolves to an existing file under `<installPath>/agents/`: the ref's `lazy-experts.<name>` part, minus the prefix, is in the Step 3 agents list. A missing agent file is a `verify-failed: agent-ref-unresolved <expert-key>` outcome — unless a migration step of this plugin is still pending, because `/lazy-core.setup` runs the migrations after the install chain and a step may be the one that rewrites a retired agent ref. On the first unresolved ref, run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> migrate-plan --plugin lazycortex-experts --repo <repo-root>)` once. Each entry of its `plugins.lazycortex-experts.applicable` array carries the step's `path` and its expanded `writes` list; count only the entries whose `writes` names `.claude/lazy.settings.json` — a step that writes nothing there cannot rewrite an agent ref. When at least one such entry exists, every unresolved ref is reported as `pending-migration: <expert-key> (agent <ref>; steps <basename>[, <basename>…])`, listing the basenames of those entries' `path`, and is not a verify failure. When none exists, or the `migrate-plan` call fails (a non-zero exit, or an `error` key in its JSON), every unresolved ref stays `verify-failed: agent-ref-unresolved <expert-key>`.
- Report to the user:
  - Scope detected.
  - Plugin version + commit synced from (from `installed_plugins.json`).
  - Class set + whether it was `asked` or `derived` (Step 3).
  - The `agent_models` seed result: fold in the Step 4 verb's answer (its `sot` path, its `outcome`, and one line per `entries` key). If the `outcome` is a refusal or `no-entries`, surface that line prominently.
  - The rule sync result of Step 2, one line per rule.
  - Per-key outcome for `experts`, a `pending-migration` key included.
  - System-expert check result (Step 6): the `system-experts:` outcome plus one line per missing/unknown key.
  - One line per entry the Step 5 completion pass touched: `experts.<expert-key> (completed: <keys>)`.
  - One line per unresolved agent ref deferred to a pending migration step: the `pending-migration: <expert-key> (…)` lines above.

Outcome: `verified`, `verified-pending-migration` (every check passed except agent refs reported as `pending-migration`), or `verify-failed: <reason>`.

## Report

One line per task in the canonical list above, with its outcome word.

## Failure modes

- **`/lazy-experts.install` aborts: "plugin not enabled"** — `lazycortex-experts@lazycortex` has no entry in `~/.claude/plugins/installed_plugins.json` → add `"lazycortex-experts@lazycortex": true` to `enabledPlugins` in `settings.json`, restart Claude Code, re-run.
- **`/lazy-experts.install` aborts: "lazycortex-core not installed"** — Step 4's `agent-models-seed` verb answered `sot-missing` → install `lazycortex-core` first (`/plugin install lazycortex/lazycortex-core`), then re-run.
- **`/lazy-experts.install` aborts: "plugin-cache-incomplete"** — the agents or references glob under `<installPath>` returned nothing, or the role table under its `references/` cannot be read → run `/plugin update lazycortex-experts@lazycortex` to restore the cache, then re-run.

## Notes

- **Idempotent**: re-running this skill is safe. Entries are only added when absent; an existing entry keeps every field the operator owns, its `aspects` included — so a second run right after the first changes nothing.
- **Class set is sticky once seeded**: with no domain-class entries (fresh project, or system experts only) the skill prompts for classes; once domain entries exist it derives the classes already present and completes their roles. To ADD a new class to an already-populated project, register one expert of that class by hand (or remove all domain entries and re-run to be re-prompted — system entries don't block the prompt).
- **Re-run after `/plugin update`**: `/plugin update` refreshes the plugin cache but does not re-sync settings. Re-run if `default-tiers.json` shipped new `lazycortex-experts:*` rows OR a new role agent shipped — Step 5 fills the missing entries the role table prescribes for the existing class set.
- **Scope independence**: project-scope installs do not affect global config.
- **Not daemon-gated**: experts and tiers are routing config used by interactive dispatch too, so this skill seeds them whether or not the project runs the daemon. The daemon only affects whether *routines* fire (registered by `lazy-core.install` and the routine-owning plugins).
- **Memory side-effect**: an expert whose role the table gives `lazycortex-core:lazy-memory.persona-aspect` writes to `.memory/<self>/` via `lazy-memory.write`; the other roles keep no memory. `lazy-core.install` ensures the `.memory/` directory exists. Removing the persona aspect from a seeded expert is supported (the expert just stops growing memory) — the install skill never re-adds it on re-run.
