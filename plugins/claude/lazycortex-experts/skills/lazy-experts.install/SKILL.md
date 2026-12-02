---
name: lazy-experts.install
description: "Run when the operator asks to set up lazycortex-experts in a repo or to add or complete an expert class (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`), or when an expert dispatch fails because `lazy.settings.json` lacks its `experts` entry or model tier. `/lazy-experts.audit` only checks; this writes."
allowed-tools: Read, Write, Edit, Glob, AskUserQuestion, Bash(mkdir -p *), Bash(git rev-parse*), Bash(date *), Bash(ls *), Bash(printenv *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
---
# Install lazycortex-experts

Seed two things into the consumer's `lazy.settings.json` so dispatch routing works out of the box: agent-model tiers (so each generic agent gets the right Claude tier) and composed expert entries per the class map (Step 5), every entry carrying the persona aspect so the expert accumulates private memory under `.memory/<self>/`. No rules to sync — this plugin ships none. Both shapes are **dispatch-routing config consumed by interactive flows (spec / review / direct expert dispatch) as well as the daemon**, so neither is gated on `daemon.enabled`.

## Execution discipline (MANDATORY — read before any action)

This skill has 7 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Detect install scope`
   - `Step 2 — Determine target paths`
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

- **Expert classes** — which domain aspects to register (e.g. `claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`). Asked ONLY when the `experts` section holds no domain-class entries — a fresh project, or one that so far carries only system experts seeded by sibling plugins (`wiki.curator`, `review.doc_doctor`, …). When domain-class entries exist, the skill derives the classes already present from their `aspects` and completes those — never re-asking, never silently dragging in classes you didn't choose.
- **Install scope** is derived from where the plugin is *enabled* (see Step 1); a project-scope enablement wins even when the install record's `scope` is `user`.
- **Expert git identity** is a deterministic bot id (`{name: <title-cased expert>, email: <expert-key>@bot.invalid}`), never the operator's `git config`.
- **Existing entries are never overwritten**, including hand-customized composed experts. A missing mandatory cross-cutting aspect is appended to `aspects[]` and nothing else is touched — completing a mandatory list is not overwriting a choice (Step 5).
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

## Step 2: Determine target paths

| Scope | `lazy.settings.json` path |
|---|---|
| `user` | `~/.claude/lazy.settings.json` |
| `project` | `<repo-root>/.claude/lazy.settings.json` (`<repo-root>` as Step 1 resolved it) |

`<settings-flag>` is the settings-layer flag every `settings-get` / `settings-set` call of this skill carries: `--home` at `user` scope, `--cwd <repo-root>` at `project` scope. Without it the verb resolves `$LAZY_REPO_ROOT` or the process cwd, which under a `repo=`-targeted run is the coordinator's repo.

The `lazycortex-core` defaults file (`default-tiers.json`, the tier SOT) is located by the seeding primitive itself in Step 4 — this step only resolves the target `lazy.settings.json` path from the scope.

Outcome: `target-resolved: <path>`.

## Step 3: Determine expert classes

The expert "classes" are the domain aspects this plugin ships. Enumerate the available classes, then decide which to register based on whether the project already has experts. This is the skill's only interactive decision — and only on a fresh (empty) experts list.

### Enumerate available classes and roles

- `<installPath>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-experts --cwd <repo-root>` prints: the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling, then the repo's own `plugins/claude/lazycortex-experts/`, and last the `installPath` the install `~/.claude/plugins/installed_plugins.json` records. Never read `installed_plugins.json` for it by hand — in a repo that authors the plugin that hands back the previous publish instead of the sources at hand, and every role, rule, template, or tier row added since is silently missed.
- List both sets in one call — the verb does the listing, so no file search precedes it:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-experts" list-classes --root <installPath>)
```

- **Classes (domain aspects)**: the answer's `classes` — the `lazy-experts.*-aspect.md` files of `<installPath>/references/`, minus the cross-cutting aspects `discipline`, `research`, `tech-writing`, `terms`, and `structure` (they compose onto experts, they are not classes). The class key is the basename minus the `lazy-experts.` prefix and the `-aspect.md` suffix — currently `claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`.
- **Roles (agents)**: the answer's `roles` — the `lazy-experts.*.md` files of `<installPath>/agents/`, keyed by basename minus the `lazy-experts.` prefix and `.md` suffix — currently `interpreter`, `designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-implementer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor`, `fiction-writer`, `fiction-editor`. Which roles a class seeds — and which agent each role resolves to (two roles map onto an agent of a different basename, see Step 5's mapping table) — is decided by the class map in Step 5.

The verb prints `{"outcome": "ok", "classes", "roles"}` and exits 0. When either set comes out empty it prints `{"outcome": "plugin-cache-incomplete", "missing": <dir>}` and exits 1: abort with `plugin-cache-incomplete: <missing>`.

### Decide the class set

Load the `experts` section: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts <settings-flag>)`. Partition the entries (besides `_version`) into two groups:

- **Domain entries** — entries whose `aspects` list contains at least one ref of the form `lazycortex-experts:lazy-experts.<domain>-aspect`, excluding the cross-cutting aspects `discipline`, `research`, `tech-writing`, `terms`, and `structure` (they compose onto every technical expert and are not classes). These are the working expert sets this skill owns.
- **System entries** — everything else: experts seeded by sibling plugins (`wiki.curator`, `review.doc_doctor`, `spec.coordinator`, `runtime.doctor`, …). They never count toward the class decision.

Decide on the **domain entries only**:

- **No domain entries** (fresh project, or only system experts so far) → ask the operator which classes to register:

```
Context (print before asking):
- Where: /lazy-experts.install · Step 3 — Determine expert classes; target <lazy.settings.json path from Step 2>
- Found: experts section <absent | holds only system entries: <keys>>; no domain-class entry on record; available classes <list from the references glob>
- Why asking: which domains this project works in is project config nothing on disk derives
- Answers: each selected class — Step 5 seeds one expert per role the class map assigns (technical classes: every engineering role the class map's technical row lists; sci-fi / fantasy: fiction-writer and fiction-editor) into experts now; the set is sticky — later runs derive it from the entries and never re-ask; a class added later is registered by hand (see Notes)
AskUserQuestion: header "Expert classes", question "Which expert classes should <lazy.settings.json path> register for this project?", multiSelect, one option per available class (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, `sci-fi`, `fantasy`), each described as the domain aspect the generic experts load for it.
```

  The chosen classes are the class set. State `asked: <classes>`.

- **Domain entries exist** → do NOT ask. Derive the class set from them: collapse each entry's `lazycortex-experts:lazy-experts.<domain>-aspect` refs to a set of `<domain>` values. That derived set is the class set — Step 5 completes any missing roles for exactly those classes and adds no others. State `derived: <classes>`.

Outcome: `classes: <comma-list> (asked|derived)`.

## Step 4: Seed agent_models

The `agent-models-seed` verb seeds the `agent_models.lazycortex` group in the target `lazy.settings.json` with every `lazycortex-experts:` agent the core tier table lists. The step is here so every expert Step 5 composes resolves a model for its generic agent at dispatch time.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-experts --scope <scope> --cwd <repo-root>)
```

`<scope>` is the value resolved in Step 1 (`user` or `project`); `--cwd <repo-root>` is passed at both scopes — it fixes the repository the verb resolves the core tier table from, and `--scope user` still writes `~/.claude/lazy.settings.json`. The verb prints one JSON line: `outcome` is `seeded-N`, `unchanged`, or `no-entries` (exit 0), or a refusal — `sot-missing`, `missing-prefix`, `missing-scope`, `settings-unparseable` (exit 1, with a `message`); `sot` names the tier table it read; `entries` carries one `{dispatch, tier, state}` line per key, `state` being `added` / `unchanged` / `converted` / `refreshed` / `kept-local`. Capture that JSON; Step 7 folds it into the install report.

Outcome: `seeded` (the verb answered `seeded-N`) or `unchanged` (it answered `unchanged` or `no-entries`); never report a seed the verb did not answer.

## Step 5: Seed expert entries

Seed one composed expert entry per (class × role) pair from the **class map** below, for the class set from Step 3. Every seeded entry also carries `lazycortex-core:lazy-memory.persona-aspect` (memory subsystem opt-in) and the cross-cutting aspects the map assigns.

### The class map

| Class kind | Classes | Roles seeded | Cross-cutting aspects (appended after the domain aspect) |
|---|---|---|---|
| technical | `claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, and any future class not listed as fiction | `interpreter`, `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`, `reviewer`, `tester`, `editor` | `lazy-experts.discipline-aspect`, `lazy-experts.research-aspect`, `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, `lazy-experts.structure-aspect`, `lazy-memory.persona-aspect` |
| fiction | `sci-fi`, `fantasy` | `fiction-writer`, `fiction-editor` | `lazy-experts.discipline-aspect`, `lazy-experts.research-aspect`, `lazy-memory.persona-aspect` |

`data-writer` seeds with every technical class — writing data files against an approved design is a general genre, not a game-dev particularity.

Each row seeds the editor of its own kind, because an editing pass over what another expert wrote is a general need rather than a property of one domain. `editor` reads the technical row's prose canon and corrects technical documents; `fiction-editor` reads the class's genre aspect and edits literary text. Neither crosses to the other row: the technical canon's bans contradict literary craft, and a genre aspect has nothing to say about a plan.

Technical classes never seed a fiction role (`fiction-writer`, `fiction-editor`); fiction classes never receive `lazy-experts.tech-writing-aspect` (its bans contradict literary craft) or `lazy-experts.terms-aspect` (an obligation to call a thing by its registered term, read literally inside a scene, replaces pronouns and descriptive phrases with the entity name) or `lazy-experts.structure-aspect` (a repository map has nothing to say inside a scene). The fiction row is the closed list above; a future genre aspect extends it in the same edit that ships the aspect.

### Compose

For each `(class, role)` pair from the class map (restricted to the Step 3 class set), build the expert key by domain-mapping the class to its short form:

| Class (aspect basename suffix) | Expert-key domain |
|---|---|
| `claude-plugin` | `claude-plugin` |
| `game-dev` | `game` |
| `dotfiles` | `dotfiles` |
| `obsidian-plugin` | `obsidian-plugin` |
| `data-pipeline` | `data-pipeline` |
| `software-product` | `software` |
| `sci-fi` | `sci-fi` |
| `fantasy` | `fantasy` |
| *(other / future)* | `<class>` (verbatim) |

The expert key is `<domain>.<role>` — dot-separated. Examples: `claude-plugin.designer`, `game.interpreter`, `dotfiles.planner`. The domain map is closed-set for the eight shipped classes (six technical + two fiction); future classes fall through to the verbatim class name. This is the marketplace-wide expert-key convention `<domain>.<role>` (cf. `review.doc_doctor`, `wiki.curator`, `spec.coordinator`).

Two roles do not share their agent's basename — the role names the job, the agent stays under its own name:

| Role | Agent |
|---|---|
| `data-writer` | `lazycortex-experts:lazy-experts.data-implementer` |
| `system-designer` | `lazycortex-experts:lazy-experts.designer` |

Every other role's agent is `lazycortex-experts:lazy-experts.<role>` verbatim.

The composed entry's shape:

```jsonc
"<expert-key>": {
  "agent": "lazycortex-experts:lazy-experts.<role>",   // or the mapped agent from the table above
  "aspects": [
    "lazycortex-experts:lazy-experts.<class>-aspect",
    "lazycortex-experts:lazy-experts.discipline-aspect",
    "lazycortex-experts:lazy-experts.research-aspect",
    "lazycortex-experts:lazy-experts.tech-writing-aspect",   // technical classes only — omit for fiction classes
    "lazycortex-experts:lazy-experts.terms-aspect",          // technical classes only — omit for fiction classes
    "lazycortex-experts:lazy-experts.structure-aspect",      // technical classes only — omit for fiction classes
    "lazycortex-core:lazy-memory.persona-aspect"
  ],
  "git_author": {
    "name": "<title-case-with-spaces>",
    "email": "<expert-key>@bot.invalid"
  },
  "workspace": "branch",   // developer/data-writer/docs-writer/debugger roles only — omit for every other role
  "can_commit_in_repo": true   // writing roles only (see below) — omit for interpreter/reviewer/editor/fiction-writer/fiction-editor
}
```

The `git_author.name` is the expert key with the `.` separator and any `-` replaced by spaces, title-cased (e.g. `claude-plugin.designer` → `Claude Plugin Designer`, `game.interpreter` → `Game Interpreter`). The email pins the canonical local domain so commits attributed to the expert are visibly distinct from operator commits.

`workspace: branch` is seeded ONLY when `<role>` is `developer`, `data-writer`, `docs-writer`, or `debugger` — the roles whose job changes code or data in the repository and commits it itself, on a job-scoped branch (`lazy-core.expert-runtime-schema.md` § Workspace). Every other role stays on `workspace: main`, which the schema expresses as the field being absent; the literal `"main"` is never written.

The `researcher` and the `tester` are deliberately NOT among them: the researcher's only product is a catalog document, and the tester's only product is its report, which both travel back through the job's `result/`, so an isolated branch they would never commit to fails the runtime's own branch rule on every run. The `debugger` is the opposite case and gains the key here — it edits code in the tree, and that work belongs on a branch.

**The branch roles get the key on every run, not only at creation.** An existing entry for one of those roles with no `workspace` is missing an install-managed value, not carrying an operator's choice — absence is indistinguishable from the default, so there is nothing of the operator's to preserve. Write `workspace: "branch"` in and state `refreshed`. An entry that already carries the key keeps whatever value it holds, in either direction: `"main"` written by hand is a deliberate opt-out and stays. Without this backfill the role set that runs isolated drifts per repository. A `researcher` or `tester` entry that still carries `workspace: "branch"` from an earlier install is a stale install-managed value, not an operator choice: remove the key and state `refreshed`.

**Session limits of the `developer` role, on every run.** After the entry pass, for every entry whose role is `developer`, existing entries included, run both:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> seed-value experts --key <expert-key>.max_budget_usd --value 57 <settings-flag>)
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> seed-value experts --key <expert-key>.timeout_sec --value 7200 <settings-flag>)
```

- Each call prints one JSON line; `outcome` is `added`, `unchanged`, `refreshed` or `kept-local` (exit 0), or `error` with a `message` (exit 1).
- `outcome` other than `unchanged`: add `<key>: <outcome>` to the entry's outcome line, e.g. `experts.claude-plugin.developer (kept-local; max_budget_usd: added, timeout_sec: added)`.
- `outcome` `error`: add `<key>: error <message>` to the entry's line and go on with the next call.
- Any other role: seed no limit.
- A limit already in the entry: leave it to the verb, never write it with `settings-set`; the verb keeps an operator's number and refreshes only an untouched seed.

`merge` (`auto` / `ask`) is deliberately not seeded. It defaults to `ask`, it is read only by the spec coordinator's own prompt logic, and `ask` is the right pairing for an isolated workspace; writing it would only restate the default.

`can_commit_in_repo: true` is seeded for every **writing role** — `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `researcher`, `debugger` — and omitted for `interpreter`, `tester`, `reviewer`, `editor`, `fiction-writer`, and `fiction-editor`. What each role may land in the tree is decided by the destination rule (`lazy-core.expert-runtime-contract.md` § Working tree), not by this flag: a document or attachment bound for the spec catalog goes back through `result/` for the collector to place, whatever the flag says. The flag exists for what lands OUTSIDE the catalog — the build roles committing code, data and product documentation on their job-scoped branch, debugger fixing code in the tree. Without it, `expert_pump` extends the spawn prompt with a no-commit clause and that branch work never lands. The change-cascade dispatch is not one of those cases: the designer folds a change's delta into another asset's document and returns the folded document through `result/`, for the coordinator to land on the job-done wake (`lazy-spec.install` § 6e). The non-writing roles deliver through the review payload channel (interpreter, fiction-writer, and both editors, whose product is the document they were handed), deliver findings without editing at all (reviewer), or check the deployed product and return only their report through `result/` (tester), so they stay without commit rights.

### Apply

Ensure `experts` exists as an object with `_version: 1` (create if absent — never overwrite). For each composed entry, per-key semantics:

- **absent** → add the entry verbatim. State `added`.
- **present** (any shape) → leave every field the operator owns untouched. State `kept-local`. Do NOT overwrite a differing `agent` ref, `git_author`, `workspace`, or the domain aspect — operators may have customized. Two exceptions complete what an older run left out rather than overriding anything: the mandatory cross-cutting aspects below, and a `workspace` key absent from one of the four isolated roles (above). Both are gaps, not choices — a differing value is a choice and stays.

### Complete the mandatory cross-cutting aspects

Five cross-cutting aspects are **mandatory on every domain-class entry**, whenever that entry was created: `lazy-experts.discipline-aspect` and `lazy-experts.research-aspect` on every entry regardless of class kind, plus `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, `lazy-experts.structure-aspect` on **technical**-class entries only, per the class map in Step 5. An entry created before one of them shipped is not a customized entry — it is an incomplete one, and leaving it that way means an expert seeded a year ago silently writes to a different contract than the one seeded today.

So for every existing entry that references a domain aspect of this plugin — technical or fiction — append `lazy-experts.discipline-aspect` and `lazy-experts.research-aspect` when missing from its `aspects` array; for every entry that references a **technical**-class domain aspect specifically, also append each of `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, `lazy-experts.structure-aspect` that is missing. Appending only: order is preserved, nothing is reordered, nothing is removed, and no other field is touched. Fiction-class entries receive `discipline` and `research` alone — `tech-writing`, `terms`, and `structure` never compose onto them.

`can_commit_in_repo` follows the same completion rule: an existing writing-role entry (per the role list in Step 5) that carries NO `can_commit_in_repo` key at all gets `true` seeded — the absence is an incomplete entry from before the flag shipped, and without it the expert's own branch work never lands. An explicit `false` is an operator's choice and stays untouched, exactly like a customized `workspace`.

This narrows the "existing entries are never overwritten" promise rather than breaking it: completing a mandatory list is not overwriting a choice. An operator who deliberately dropped one of the five sees it named in the report and can drop it again; there is no opt-out marker, and adding one would be config for a case nobody has had.

State one line per touched entry: `experts.<expert-key> (completed: <aspect>[, <aspect>…])` — a seeded commit flag is reported the same way (`completed: can_commit_in_repo`).

Every write goes through `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set <section> --key '<key>' --value '<json>' <settings-flag>)`, which reads and writes the tracked file only, so the local overlay never leaks into it and the `_version` stamp of `agent_models` and `experts` is preserved.

Outcome (one line per composed entry): `experts.<expert-key> (<state>)`.

The completion pass above replaces the counting this step used to do for `research` and `tech-writing`: those two are now appended, not tallied.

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

- Read back each written section with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get <section> <settings-flag>)` (`agent_models`, `experts`) and confirm it parses + contains the `lazycortex-experts:*` keys under `agent_models.lazycortex` (one per shipped generic agent — the Step 3 `roles` list) AND the expert keys the Step 5 class map prescribes for the class set under `experts`.
- For each seeded expert, confirm every aspect ref the class map assigns resolves: the class aspect (already proved by the Step 3 `classes` list), `lazy-experts.discipline-aspect`, `lazy-experts.research-aspect`, and — for technical-class experts — `lazy-experts.tech-writing-aspect`, `lazy-experts.terms-aspect`, and `lazy-experts.structure-aspect` (all under `<installPath>/references/`), and `lazy-memory.persona-aspect` (under `<core-root>/references/`, where `<core-root>` is what `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-core --cwd <repo-root>` prints). Each is one `Bash(ls -d <dir>/<aspect>.md)`: the aspect resolves when the command lists it, and is missing when it fails with "No such file or directory".
- For each seeded expert, confirm its `agent` ref resolves to an existing file under `<installPath>/agents/`: the ref's `lazy-experts.<name>` part, minus the prefix, is in the Step 3 `roles` list. A missing agent file is a `verify-failed: agent-ref-unresolved <expert-key>` outcome — unless a migration step of this plugin is still pending, because `/lazy-core.setup` runs the migrations after the install chain and a step may be the one that rewrites a retired agent ref. On the first unresolved ref, run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> migrate-plan --plugin lazycortex-experts --repo <repo-root>)` once. Each entry of its `plugins.lazycortex-experts.applicable` array carries the step's `path` and its expanded `writes` list; count only the entries whose `writes` names `.claude/lazy.settings.json` — a step that writes nothing there cannot rewrite an agent ref. When at least one such entry exists, every unresolved ref is reported as `pending-migration: <expert-key> (agent <ref>; steps <basename>[, <basename>…])`, listing the basenames of those entries' `path`, and is not a verify failure. When none exists, or the `migrate-plan` call fails (a non-zero exit, or an `error` key in its JSON), every unresolved ref stays `verify-failed: agent-ref-unresolved <expert-key>`.
- Report to the user:
  - Scope detected.
  - Plugin version + commit synced from (from `installed_plugins.json`).
  - Class set + whether it was `asked` or `derived` (Step 3).
  - The `agent_models` seed result: fold in the Step 4 verb's answer (its `sot` path, its `outcome`, and one line per `entries` key). If the `outcome` is a refusal or `no-entries`, surface that line prominently.
  - Per-key outcome for `experts`. Every technical class set includes `<domain>.data-writer`, `<domain>.use-case-writer`, `<domain>.ui-designer`, `<domain>.researcher`, and `<domain>.editor`, seeded by the class map's technical row; every fiction class set includes `<domain>.fiction-editor` beside `<domain>.fiction-writer`.
  - System-expert check result (Step 6): the `system-experts:` outcome plus one line per missing/unknown key.
  - One line per entry the Step 5 completion pass touched, naming the aspects appended: `experts.<expert-key> (completed: <aspect>[, <aspect>…])`.
  - One line per unresolved agent ref deferred to a pending migration step: the `pending-migration: <expert-key> (…)` lines above.

Outcome: `verified`, `verified-pending-migration` (every check passed except agent refs reported as `pending-migration`), or `verify-failed: <reason>`.

## Report

One line per task in the canonical list above, with its outcome word.

## Failure modes

- **`/lazy-experts.install` aborts: "plugin not enabled"** — `lazycortex-experts@lazycortex` has no entry in `~/.claude/plugins/installed_plugins.json` → add `"lazycortex-experts@lazycortex": true` to `enabledPlugins` in `settings.json`, restart Claude Code, re-run.
- **`/lazy-experts.install` aborts: "lazycortex-core not installed"** — Step 4's `agent-models-seed` verb answered `sot-missing` → install `lazycortex-core` first (`/plugin install lazycortex/lazycortex-core`), then re-run.
- **`/lazy-experts.install` aborts: "plugin-cache-incomplete"** — the agents or references glob under `<installPath>` returned nothing → run `/plugin update lazycortex-experts@lazycortex` to restore the cache, then re-run.

## Notes

- **Idempotent**: re-running this skill is safe. Entries are only added when absent; an existing entry keeps every field the operator owns, and the only thing a re-run changes on it is appending a mandatory cross-cutting aspect it lacks — so a second run right after the first changes nothing.
- **Class set is sticky once seeded**: with no domain-class entries (fresh project, or system experts only) the skill prompts for classes; once domain entries exist it derives the classes already present and completes their roles. To ADD a new class to an already-populated project, register one expert of that class by hand (or remove all domain entries and re-run to be re-prompted — system entries don't block the prompt).
- **Re-run after `/plugin update`**: `/plugin update` refreshes the plugin cache but does not re-sync settings. Re-run if `default-tiers.json` shipped new `lazycortex-experts:*` rows OR a new role agent shipped — Step 5 fills the missing entries the class map prescribes for the existing class set.
- **Scope independence**: project-scope installs do not affect global config.
- **Not daemon-gated**: experts and tiers are routing config used by interactive dispatch too, so this skill seeds them whether or not the project runs the daemon. The daemon only affects whether *routines* fire (registered by `lazy-core.install` and the routine-owning plugins).
- **Memory side-effect**: every seeded expert carries `lazycortex-core:lazy-memory.persona-aspect`, which lets the expert write to `.memory/<self>/` via `lazy-memory.write`. `lazy-core.install` ensures the `.memory/` directory exists. Removing the persona aspect from a seeded expert is supported (the expert just stops growing memory) — the install skill never re-adds it on re-run.
