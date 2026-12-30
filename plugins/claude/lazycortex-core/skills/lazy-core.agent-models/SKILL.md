---
name: lazy-core.agent-models
description: "Run when the operator asks which model each subagent runs on or wants to set them — after adding agents, after a fresh `/lazy-core.install`, or when an audit reports missing `agent_models` entries. Also runs as Phase 7 of `/lazy-core.slim-context`. Interactive wizard over the entries install did not already seed; also prunes entries whose agent file is gone. Cheap, standalone, safe to re-run."
allowed-tools: Read, Write, Edit, Glob, AskUserQuestion, Bash(mkdir -p *), Bash(git rev-parse*), Bash(date *), Bash(test *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
lazy_setup_phase: post-install
---
# Fill agent_models

Standalone wizard for the `agent_models` settings section. Extracted from `lazy-core.slim-context` so you can fill model routes without paying for the full optimize pipeline (Phases 1–6: audit-repair, metadata, hygiene checks, parallel-scan refactor candidates, etc.).

## When to invoke

- **Directly**: `/lazy-core.agent-models` — after adding new agents, after a fresh `lazy-core.install`, or when `lazy-core.audit` reports missing `agent_models` entries.
- **From `lazy-core.slim-context`**: Phase 7 of that skill delegates to this one. Running optimize end-to-end triggers this skill as its final interactive phase.

## Arguments

Optional flags on invocation:

- `--scope=auto|project|global` — default `auto`. Overrides per-entry routing.
  - `auto` (default) — route each entry by its group: `_user.*` → global file, `_project.*` → project file, `_builtin.*` → global file, plugin-domain groups → follow the plugin's own install scope (from `~/.claude/plugins/installed_plugins.json`; if the plugin is installed at both scopes, default global).
  - `project` — force every answered entry into `./.claude/lazy.settings.json` regardless of group. Useful when overriding globally-set tiers for just this repo.
  - `global` — force every answered entry into `~/.claude/lazy.settings.json`. Useful when bulk-promoting project answers to user-global.
- `--dry-run` — walk the wizard and report what would be written, but skip all `Write` calls. Useful for previewing scope routing.

## Execution discipline (MANDATORY — read before any action)

This skill has 9 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical list (titles verbatim):
   - `Step 1 — Parse arguments`
   - `Step 2 — Load or initialize configs`
   - `Step 3 — Discover agents`
   - `Step 4 — Build missing- and stale-entries lists`
   - `Step 5 — Resolve scope per entry`
   - `Step 6 — Offer entries in three ordered batches`
   - `Step 7 — Per-agent wizard loop (review-bound only)`
   - `Step 8 — Write back`
   - `Step 9 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** A no-op counts only if it produced an explicit outcome line in the Report (e.g. `nothing to do`, `dry-run — N entries would write`).
3. **Do not reach Report until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**
4. **The Report step is a structural verifier.** Its output MUST contain one line per step above. A missing line is a bug.

## Step 1: Parse arguments

Parse `$ARGUMENTS`:

- Extract `--scope=<value>` → `scopeMode`. Default: `auto`. Validate against `{auto, project, global}` — anything else → FAIL with a clear usage message.
- Extract `--dry-run` → `dryRun` (boolean). Default: `false`.
- Any other token → FAIL with usage. Ignore trailing whitespace.

Record the parsed values in the report.

**Resolve the project root (`<repo-root>`)**, by run kind: a headless run whose prompt carries `repo=<abs>` (`lazy-core.autosetup`) takes that path, and never `git rev-parse` — a dispatched agent's Bash cwd is the coordinator's repo, not the target; an interactive run takes the directory `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/plugin_locator.py" settings-root)` prints — the nearest one from the current directory upward holding `.claude/lazy.settings.json`, never above the checkout's toplevel, else that toplevel, so a nested project with its own settings keeps them; outside a git repo, the current directory, with a warning. Every `./.claude/` path below means `<repo-root>/.claude/`, and every project-file `settings-get` / `settings-set` call carries `--cwd <repo-root>`.

## Step 2: Load or initialize configs

Load both settings files via the core CLI (the verb reads through `bin/lazy_settings.py`); the first call prints `projectConfig`, the second `userConfig`, each as the section's JSON:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get agent_models --cwd <repo-root>)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get agent_models --home)
```

The verb handles missing files (it prints a section containing only `_version` metadata) and applies any pending migrations — no manual "treat as empty" branching needed.

**Two entry shapes.** A value is either a bare tier string — the operator's pin — or a seed object `{"tier": …, "seeded_from": …}` written by an install step, where `seeded_from` is the shipped default in force when it was seeded (`lazy-core.install` Step 6 defines the shape). Read the effective tier from `tier` when the value is an object, from the string itself otherwise; treat the two identically everywhere below except where a step says otherwise. This wizard's own writes are operator decisions, so they are always bare strings.

Build an in-memory merged view: `projectConfig` wins per-group over `userConfig`. Flatten to `{dispatch_string: effective_tier}` for lookup in Step 4, keeping the raw value beside it for Step 8. Skip any top-level key whose value is not a dict (e.g. `_version: int`) — only group sub-dicts carry dispatch mappings. (Filter by shape, not by name, because `_user` / `_project` / `_builtin` are legitimate group-name keys that share the underscore prefix.)

**Do not write in this step.** Writes happen in Step 8 only for scopes that actually receive new entries.

## Step 3: Discover agents

One core verb discovers every agent and builds both lists Step 4 reports; it reads the directories, the install registry, the marketplace catalogs and both `agent_models` sections itself, so no file listing precedes it:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" agent-discover --cwd <repo-root>)
```

It prints one JSON object and exits 0: `agents` (one `{dispatch, group, plugin, source}` per discovered agent, deduped by dispatch string), `missing` and `stale` (Step 4). The enumeration it applies:

1. **Built-ins** — `Explore`, `Plan`, `general-purpose`, `statusline-setup`. Group: `_builtin`. Dispatch: bare name.
2. **User-authored, global** — `~/.claude/agents/*.md`. Group: `_user`. Dispatch: filename stem.
3. **User-authored, project** — `<repo-root>/.claude/agents/*.md`. Group: `_project`. Dispatch: filename stem.
4. **Plugin-shipped** — every plugin `installed_plugins.json` records, plus every `plugins/claude/<name>/` with a manifest in a repo that authors plugins: `<root>/agents/*.md`, `<root>` being what `plugin-root <name>` resolves (never a walk of `~/.claude/plugins/cache/`). Group: plugin name up to the first `-`, else the whole name. Dispatch: `<plugin-name>:<stem>`. **Install-scope filter:** kept only when installed at `user` scope, or at `project` / `local` scope with a `projectPath` equal to the main checkout of `<repo-root>` (what `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/plugin_locator.py" checkout --start <repo-root>` prints; a subdirectory or a linked worktree maps to it), or authored by the repo — a plugin installed only into some other project's scope is invisible here, so it is never re-flagged `needs-interactive` in every unrelated repo. **Enablement filter:** then dropped unless `enabledPlugins["<plugin>@<marketplace>"]` is `true` in the merged `<repo-root>/.claude/settings.json` + `settings.local.json` — the install registry records where a plugin was ever installed, never whether this repo still wants it.

For each entry Step 7 needs the agent's frontmatter `description`: `Read` the `source` path the verb printed. A non-zero exit is `failed: agent-discover: <stderr>` — skip Steps 4–8 and report it.

## Step 4: Build missing- and stale-entries lists

Both lists come from the Step 3 answer; this step only records them.

**Missing** — the answer's `missing`: every discovered dispatch string absent from both `agent_models` sections. Entries explicitly set to `"default"` in either scope count as decided and are not listed.

**Stale** — the answer's `stale`: one `{scope, group, dispatch, proof}` per configured plugin-namespaced key (`<plugin>:<stem>`) in either scope file that one of two proofs retires (`proof` is `agent-deleted` or `plugin-retired`):

1. **The agent was deleted.** The plugin is present in `~/.claude/plugins/installed_plugins.json` (or authored by this repo) AND the root the `plugin-root` resolution gives it has no `agents/<stem>.md` — the agent provably existed under that plugin's dispatch convention and is gone. The cached version alone is never the proof — the install registry is `plugin-root`'s last stage: when an export or the sibling stage names a source tree, an agent that exists only there is a new agent, not a deleted one, and pruning its row would undo the seed the next publish depends on.
2. **The plugin was retired.** The plugin appears in NEITHER `installed_plugins.json` NOR any registered marketplace's catalog (`~/.claude/plugins/marketplaces/*/.claude-plugin/marketplace.json`, the `plugins[].name` values). A plugin the operator merely uninstalled still stands in its marketplace and is left alone; one that stands nowhere no longer exists to be reinstalled, so its keys can never resolve again. A plugin the repo authors is never retired.

Keys that are not plugin-namespaced (built-ins, `_user`/`_project` stems) are never listed — absence can't be proven for them. A plugin-namespaced key whose stem names a skill rather than an agent (`superpowers:brainstorming`) is NOT exempt: the model router matches `Agent(subagent_type: …)` alone, a skill is never dispatched that way, and no seed re-creates the key, so proof 1 retires it like any other.

If both lists are empty → skip Steps 5–8, go to Step 9 with outcome `nothing to do`.

## Step 5: Resolve scope per entry

Map each missing entry to its destination file. Behavior depends on `scopeMode` from Step 1:

### `scopeMode = project`

Every entry → `./.claude/lazy.settings.json`. No ambiguity, no plugin-scope lookup.

### `scopeMode = global`

Every entry → `~/.claude/lazy.settings.json`. No ambiguity.

### `scopeMode = auto` (default)

**Daemon-dispatchable override — applies before the group table.** If the dispatch string is the `agent` of an entry that `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get experts --scope merged --cwd <repo-root>)` prints (tracked and local overlay together), or is the built-in doctor dispatch `lazycortex-core:lazy-runtime.doctor`, route the entry to `./.claude/lazy.settings.json` regardless of its group. The expert runtime resolves `agent_models` from the project scope only — a globally-routed entry would be invisible to every daemon dispatch, and per-machine global config must not steer headless spend. Note the override in the Step 6 question body (`(→ project — daemon-dispatchable)`).

Per-group routing:

| Group | Destination |
|---|---|
| `_user` | `~/.claude/lazy.settings.json` (global — `_user.*` is globally-authored agents) |
| `_project` | `./.claude/lazy.settings.json` (project — `_project.*` is this repo's agents) |
| `_builtin` | `~/.claude/lazy.settings.json` (global — built-ins are identical everywhere) |
| Plugin-domain (e.g. `lazycortex`, `superpowers`) | Read `~/.claude/plugins/installed_plugins.json` and find the plugin's `scope` field. `user` → global file; `project` → project file; both scopes → global (most common). Plugin not found in installed_plugins.json → global (WARN in report). |

Record the resolved destination per entry for Step 6's question body and Step 7's write plan.

## Step 6: Offer entries in three ordered batches

Group missing entries into three batches in this order. Offer each non-empty batch as one `AskUserQuestion`. **Never present individual agents in Step 6** — only batches. Per-agent prompts happen in Step 7 only for entries the user explicitly routes there via `review each individually`.

Read `${CLAUDE_PLUGIN_ROOT}/skills/lazy-core.agent-models/default-tiers.json` once. The `defaults` map is dispatch-string → tier for curated agents (built-ins + LazyCortex plugin agents).

### Batch composition

| Batch | Order | Members | Suggested tier source |
|---|---|---|---|
| **1. Curated defaults** | First | Entries whose dispatch is a key in `default-tiers.json` (built-ins + LazyCortex plugin agents). | template tier from `defaults` |
| **2. System & other plugins** | Second | Remaining entries in groups `_user`, `_builtin` (none expected — built-ins are in batch 1), or any plugin-domain group NOT covered by the template. | heuristic (Step 7's resolver) |
| **3. Project agents** | Third | Remaining entries in group `_project`. | heuristic (Step 7's resolver) |

If a batch is empty, skip it and move to the next.

### Per-batch prompt

For each non-empty batch, print the context block, then fire one `AskUserQuestion`. Each iteration fills the block from that batch:

```
Context (print before asking):
- Where: /lazy-core.agent-models · Step 6 — Offer entries in three ordered batches; batch <N>/<total> (<batch-name>), target <destination file(s) from Step 5>
- Found: <count> discovered agent(s) with no `agent_models` entry in either scope — one row per entry: `<dispatch> → <suggested-tier>  (→ <destination>)`, daemon-dispatchable rows marked `(→ project — daemon-dispatchable)`
- Why asking: a model tier is spend and quality policy the wizard never writes without an operator decision (batch 1 tiers come from `default-tiers.json`, batches 2–3 from the Step 7 heuristic)
- Answers: `accept all suggestions` — plan all <count> writes at the suggested tiers, written in Step 8, never re-asked; `review each individually` — one Step 7 prompt per agent in this batch, suggested tier carried forward; `mass-set to default` — plan every entry as `default`, written in Step 8, never re-asked; `skip this batch for now` — nothing written, the same batch re-prompts on the next run
AskUserQuestion: header "Batch <N>/<total>", question "Batch <N>/<total>: <batch-name> — apply the suggested model tiers to these <count> agent(s) for <repo-root>?", options with descriptions.
```

- **options** (exactly four — `AskUserQuestion` caps at 4), each carrying a `description` that restates its Answers line:
  1. `accept all suggestions` *(Recommended)*
  2. `review each individually` — defer this batch's entries to Step 7's per-agent wizard. Suggested tier carries forward.
  3. `mass-set to default` — record every entry in the batch as **planned** with tier `default`. Useful when a batch isn't worth tier-tuning right now but you want it out of the wizard.
  4. `skip this batch for now` — record every entry as **skipped**; next run re-prompts the same batch.

On answer:

- `accept all` → for each entry: record **planned** `(destination, group, dispatch, suggested-tier)`. Remove from missing list.
- `review each individually` → leave entries in missing list, tagged `review-bound` so Step 7 picks them up.
- `mass-set to default` → record **planned** with tier `default` for every entry. Remove from missing list.
- `skip this batch` → record **skipped** for every entry. Remove from missing list.

Process batches strictly in order (1 → 2 → 3). Wait for the answer to each before showing the next.

### Non-interactive execution (no user channel)

When this skill is executed by an agent without a user channel (`lazy-core.autosetup` executing the setup chain), the batches resolve without prompting:

- **Batch 1 (curated defaults)** — auto-accept: record every entry as **planned** at its `default-tiers.json` tier. A curated template tier is a plugin-shipped recorded decision, not a guess — the same table `lazy-core.autocheckup` applies when pinning unpinned models.
- **Batches 2 and 3** — no recorded tier exists: report every entry as `needs-interactive` and leave it missing. The next interactive run re-prompts.

Step 7 is interactive-only — a non-interactive run never enters it. Steps 8–9 run unchanged (writes, report, log).

## Step 7: Per-agent wizard loop (only for `review each individually` entries)

For each entry tagged `review-bound` in Step 6 (and only those), print the context block, then fire a single `AskUserQuestion`. Each iteration fills the block from that entry:

```
Context (print before asking):
- Where: /lazy-core.agent-models · Step 7 — Per-agent wizard loop; target <resolved destination path> (<scopeMode>)
- Found: `<dispatch-string>` — group <group>, source <path or "(built-in)">, description "<agent's frontmatter description, or (no description)>"; no `agent_models` entry in either scope; suggested tier <suggested-tier> (<template | heuristic>)
- Why asking: the operator routed this batch to per-agent review in Step 6 — the tier is a spend decision the wizard does not make alone
- Answers: `add as <suggested>` — plan the entry at the suggested tier, written in Step 8, never re-asked; `add as default` — plan `default` (agent frontmatter / harness default decides), never re-asked; `add as <neighbor>` — plan the next-closest tier, never re-asked; `skip` — nothing written, re-prompts on the next run
AskUserQuestion: header "Model tier", question "Which model tier should `<dispatch-string>` run on, written to <resolved destination path>?", options with descriptions.
```

Suggested tier resolution order:
1. `templateTier` from `default-tiers.json` if this dispatch string is in the template (always wins).
2. Heuristic fallback:
   - _builtin: Explore→haiku, Plan→opus, general-purpose→default, statusline-setup→haiku.
   - *log*/*distill*/*tag*/*timeline* + description mentions rewriter/formatter/distill/prose/mechanical → haiku.
   - *review*/*audit*/*plan*/*design* → opus.
   - Otherwise → sonnet.

- **options** (exactly four — `AskUserQuestion` caps at 4), each carrying a `description` that restates its Answers line:
  1. `add as <suggested>` *(Recommended)*
  2. `add as default` — fall back to agent frontmatter / harness default; use when this agent doesn't need a project-specific tier.
  3. `add as <neighbor>` — the next-closest tier to the suggestion, picked deterministically:
     - suggested = `haiku` → neighbor = `sonnet`
     - suggested = `sonnet` → neighbor = `opus` (upgrade path; haiku is rarely the right manual override for a sonnet-default agent)
     - suggested = `opus` → neighbor = `sonnet`
     - suggested = `fable` → neighbor = `opus` (the tier directly below fable)
     - suggested = `default` → option 1 already covers default; replace option 2 with `add as sonnet` and option 3 with `add as haiku` (so the four become: `add as default (Recommended)`, `add as sonnet`, `add as haiku`, `skip`).
  4. `skip` — decide later. Next run re-prompts.

Rationale: `AskUserQuestion` allows at most 4 options. Showing every tier would force dropping options arbitrarily; this curated set always includes the recommendation, the default escape hatch, one explicit alternate near the recommendation, and skip.

On answer:

- `skip` → record **skipped**; no write planned. Next run re-prompts.
- any `add as <tier>` → record **planned**: `(destination, group, dispatch, tier)`.

One `AskUserQuestion` at a time. Wait for each answer before the next prompt.

## Step 8: Write back

**Prune first.** For each stale entry from Step 4, delete the key with `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set agent_models --key '<group>/<dispatch>' --delete --cwd <repo-root>)` (`--home` in place of `--cwd <repo-root>` when the entry's `scope` is `user`), then delete the group itself the same way when it has no entries left. Pruning is mechanical — both staleness proofs rest on what is on disk, not on judgement — so it applies in interactive AND non-interactive runs without a prompt; every removal is reported in Step 9, naming which proof retired it. If a pruned dispatch is still referenced as `experts.<name>.agent`, do NOT touch the expert entry — report it as `WARN: expert <name> references deleted agent <dispatch>`.

Then group the planned writes from Steps 6 and 7 by destination file. For each destination that has at least one planned entry:

1. Load the current section from the destination file via `load_section` (handles missing file transparently — no separate existence check needed).
2. Apply all planned entries for this destination to the loaded section dict (creating missing group sub-keys on demand, preserving all existing keys — never overwrite; this loop only writes *missing* entries). Every entry it writes is a bare tier string: a value the operator chose in this wizard is a pin, and a pin carries no `seeded_from`. Writing one over a seed object replaces the object outright, which is the intended effect — the operator has spoken.
3. Persist via the core CLI — one call per planned entry, with `--home` when the resolved destination is the user file (`$HOME/.claude/lazy.settings.json`) and `--cwd <repo-root>` for the project file:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set agent_models --key '<group>/<dispatch>' --value '"<tier>"' --cwd <repo-root>)
```

The verb does steps 1–2 itself (it loads the section, creates the missing group sub-key on demand, and prints `{"status":"written",...}`), performs an atomic write and never discards unrelated sections in the file.

If `dryRun = true`, skip all writes. Report what *would* have been written, per destination.

## Step 9: Report

### Report

Render a compact table:

```
destination                         | added | skipped | via-scope
-----------------------------------+-------+---------+----------
./.claude/lazy.settings.json        |   N   |    S    | <mode>
~/.claude/lazy.settings.json        |   N   |    S    | <mode>
```

Plus one line per *added* entry: `<group>.<dispatch> = <tier> → <destination>`, and one line per *pruned* entry: `pruned <group>.<dispatch> (agent deleted) ← <source file>`.

If `dryRun = true`, wrap the whole table with `[DRY RUN — no files modified]`.

If both Step 4 lists were empty, render: `nothing to do — all agents have routing entries, none stale`.

## Failure modes

- **`/lazy-core.agent-models` fails immediately: "invalid --scope value"** — an unrecognised flag or token was passed (only `--scope=auto|project|global` and `--dry-run` are accepted) → re-run with a valid flag.

## Notes

- **Idempotent**: a second run on a fully-configured vault shows "nothing to do".
- **No destructive writes to decided tiers**: never overwrites existing entries; only adds missing ones. The single exception is the Step 8 prune, which removes entries whose plugin agent file provably no longer exists — a tier for a deleted agent is dead config, not a decision.
- **Scope auto-routing is structural**, not cosmetic. `_user.*` lives in the global file by definition (the agents themselves live in `~/.claude/agents/`); `_project.*` in the project file for the same reason. Writing them elsewhere creates split-brain configs that `lazy-core.audit` will flag.
- **Override scope deliberately**: use `--scope=project` when you want a project-specific override of a globally-set tier, or `--scope=global` when bulk-promoting decisions. These are intentional deviations from the structural default; document the reason in your run log.
- **Relationship to `lazy-core.install`**: `install` seeds `_builtin` defaults at the install scope (non-interactive). This skill fills *missing* per-agent entries across all discovered sources (interactive wizard). They do not overlap.
- **Daemon-dispatchable agents always land in the project file** (see Step 5). The interactive `lazy-core.model-router` hook merges global under project, but the headless expert runtime reads the project file only — that asymmetry is deliberate (per-repo reproducibility of daemon spend), so the wizard writes where the stricter resolver reads.
