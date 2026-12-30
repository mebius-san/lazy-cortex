---
name: lazy-core.doctor
description: "Run when the operator asks whether the project config is healthy, or when something feels off — a rule or skill is not firing, plugins may be behind the marketplace, settings / agents / memory / hooks / CLAUDE.md have drifted apart. Applies mechanical repairs and asks per finding about the rest; the sibling `/lazy-core.audit` only measures and never fixes."
allowed-tools: Read, Write, Edit, Bash(ls *), Bash(wc *), Bash(mkdir -p *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(claude plugin update *), mcp__*__recall, mcp__*__retain, AskUserQuestion, Agent
---
# Project Health Check

Coordinator skill. Dispatches three **Explore** subagents in parallel to scan the project, merges their reports, presents a unified report, applies the repairs a finding fully determines, and asks about the ones that encode a decision.

Read `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.parallel-scan.md` before dispatching for the coordinator pattern. Severity vocabulary: `PASS` / `WARN` / `FAIL`, plus `INFO` (reserved for Phase 2.5 transient status lines — e.g. "marketplace unreachable, used cached manifest" — that don't require a user fix).

**CRITICAL PATH RULE** (applies to every dispatched agent): under `$HOME/.claude/` agents only `Read` files and list with a single-pattern `Bash(ls <dir or glob>)` — never `find`, `grep -r`, or `rg` over it. Only project-root paths may use `wc -c`. For `$HOME/.claude/` file sizes, estimate as `lines × 45 bytes`.

**Path expansion** (mandatory): `Read` does **not** shell-expand `~` or `$HOME`. Before any `Read` targeting a home-relative path, run `Bash(echo $HOME)` once and substitute the result (or read the absolute home path from the session env block). A literal `~/.claude/rules/<file>.md` or `$HOME/.claude/rules/<file>.md` passed to `Read` resolves nothing and silently reports "missing"; `Bash(ls …)` expands both forms itself.

**Read-first**: collect all findings before any fix. Never fix silently.

## Execution discipline (MANDATORY — read before any action)

This skill has 9 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Phase 0 — Mode detection`
   - `Phase 1 — Dispatch parallel scans`
   - `Phase 2 — Collect + merge`
   - `Phase 2.5 — Plugin version currency`
   - `Phase 2.55 — Naming-canon drift in consumer state`
   - `Phase 2.6 — Release-mode outdated-plugin suppression`
   - `Phase 2.7 — Waiver reconciliation`
   - `Phase 3 — Delegated audits`
   - `Phase 4 — Present + fix + waive (Report)`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced a report line for it". No-ops count only if they produced an explicit outcome line (e.g. `asserted`, `already-ignored`, `absent`, `skipped-per-user-choice`).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Phase 0 — Mode detection

Detect mode at the start of the run; pass the result to every dispatched agent and to Phase 2.6.

- **Local tool mode** — this repo *authors* plugins. Detected by `Bash(ls plugins/claude/*/.claude-plugin/plugin.json)` printing any path. Every content check also applies to plugin sources under `plugins/claude/**` (see per-agent scope expansions below). Outdated-plugin suppression (Phase 2.6) is **disabled** — the sources are authored here, so full integrity is required regardless of installed-plugin currency.
- **Release mode** (default) — this repo *consumes* installed plugins. Plugin-owned rule files in `.claude/rules/` and `$HOME/.claude/rules/` are synced copies; if the owning plugin is outdated (per Phase 2.5), content-level findings on those files are suppressed by Phase 2.6 and only the version-outdated WARN is surfaced (upgrading will overwrite the stale content).

The per-plugin "owned namespaces" set computed by Agent A's Plugin rule sync check is the key used to decide plugin ownership of any given rule filename.

## Phase 1 — Dispatch parallel scans

Dispatch these three Explore agents **in a single message with three Agent tool calls** (`subagent_type: "Explore"`, `mode: "dontAsk"`). Each prompt ends with the structured report contract from `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.parallel-scan.md` and a "Report under 400 words" budget.

### Agent A — artifact integrity

Scope: rules / agents / skills / commands files, their frontmatter, namespace format, hook scripts, gitignore coverage, cross-references, and `$HOME/.claude/plugins/installed_plugins.json` (read-only).

**Local tool mode scope expansion**: when the coordinator reports local tool mode, also apply every rules / agents / skills / commands / hooks check below to the plugin sources at:

- `plugins/claude/**/rules/*.md`
- `plugins/claude/**/skills/*/SKILL.md`
- `plugins/claude/**/agents/*.md`
- `plugins/claude/**/commands/*.md`
- `plugins/claude/**/hooks/**`

Findings from plugin sources must carry a `source: plugin` marker so Phase 2.6 can distinguish them from release-mode sync'd copies.

**Plugin-ownership tagging (both modes)**: when emitting any finding on a file under `.claude/rules/` or `$HOME/.claude/rules/`, record `plugin_owner: <name>` if the filename's leading dot-segment matches an installed plugin's owned namespace (see Plugin rule sync check). Leave the field absent for user-authored rules. Phase 2.6 uses this to suppress release-mode findings on outdated plugins.

Checks the agent performs:

- **Rules files** (`.claude/rules/*.md`, `$HOME/.claude/rules/*.md`): contract defined by `lazy-core.rule-writing`. Agent runs the checks enumerated there — mandatory frontmatter (`description` + `paths:` scope OR `always_loaded:` waiver), size budget (3 KB for `always_loaded:`, 10 KB WARN / 25 KB FAIL for `paths:`-scoped, or a `paths:` rule's own `size-waiver:` `max_bytes` per `lazy-core.rule-writing` § 2.1), no code blocks > 10 lines, dot-namespace filename, broken-artifact-reference scan, narrative-padding heuristic. Severities as defined in that rule. `lazy-core.rule-writing` auto-loads on this scan because the rule's `paths:` glob matches `.claude/rules/**`.
- **Agents** (`.claude/agents/*.md`):
  - `[FAIL]` missing / malformed frontmatter (`name`, `description`, `tools`)
  - `[WARN]` references a missing rules file
  - `[FAIL]` agent definition > 20 KB
- **Skills + commands** (`.claude/skills/*/SKILL.md`, `$HOME/.claude/skills/*/SKILL.md`, `.claude/commands/*.md`, `$HOME/.claude/commands/*.md`):
  - `[FAIL]` SKILL.md missing frontmatter (`name`, `description`)
  - `[WARN]` skill name in frontmatter doesn't match directory name
  - `[WARN]` skill references tools / agents that don't exist
  - `[WARN]` command file empty or < 50 bytes
- **Namespace** (skills / commands / agents / hooks / rules, skip `@`-prefixed external plugins):
  - `[WARN]` name lacks dot separator
- **Code embedded in an instruction** — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/inline_code_scan.py" <repo-root>)`, adding `--dev` in local tool mode so the plugin sources under `plugins/claude/*/` are read too. The worker prints a JSON list of `{path, line, kind, text}`; every entry is a skill, agent, command, rule or reference line that carries a program instead of naming one on disk — an interpreter handed its program inline (`kind: interpreter`), a shell script in a fence or a `Bash(…)` call (`kind: shell-script`), or a program fence in a skill body (`kind: code-fence`). Emit `[FAIL] <path>:<line> embeds code (<kind>) — move it into a plugin CLI verb or a bin/ script with its own test (lazy-core.skill-writing § 13)` per entry.
- **Plugin-CLI calls bypassing the interpreter** — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/cli_call_scan.py" <repo-root>)`, adding `--dev` in local tool mode so the plugin sources under `plugins/claude/*/` are read too. The worker prints a JSON list of `{path, line, text}`; every entry is a skill, agent, command, rule, hook, reference or help line that runs a `lazycortex-<plugin>` CLI as a bare command (`lazycortex-core detect-scope …`), as a path-only command (`<core-bin>/lazycortex-core …`), or through a shell variable holding the path (`$WIKI_BIN apply-node …`). One `[WARN]` per entry: `<path>:<line> runs a plugin CLI without the interpreter — the file carries no exec bit and no plugin bin/ is on PATH, so the call exits 126 on any checkout a mode-blind git client touched and under every headless spawn; spell it "${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> <verb>`. Entries from plugin sources carry `source: plugin`. Worker absent (older core) → `[INFO] cli_call_scan.py not shipped — skipping`.
- **Hook-language gitignore coverage**: if project has `*.py`, `.gitignore` must cover `__pycache__/` and `*.py[cod]`; `*.rb` → `*.rbc`; `*.js`/`*.ts`/`package.json` → `node_modules/`. `[WARN]` when missing, only for languages actually used.
- **Cross-reference integrity**:
  - `[WARN]` agent referenced in CLAUDE.md but file missing
  - `[WARN]` command listed in CLAUDE.md but file missing
- **Plugin dependencies** (read `$HOME/.claude/plugins/installed_plugins.json`):
  - Build the installed-plugin set by stripping the `@<marketplace>` suffix from each top-level key, keeping only entries whose scope applies to this project (same filter the Phase 3 availability probes use: `scope: "user"`, or `scope: "project"` / `"local"` with `projectPath` matching the main checkout of the current repo (what `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/plugin_locator.py" checkout` prints; a subdirectory or a linked worktree maps to it)).
  - For each installed plugin, read `<installPath>/.claude-plugin/plugin.json` and collect its `dependencies` array (default empty if absent).
  - `[WARN]` for each `<dep>` in that array where `<dep>` is not present in the installed-plugin set. Finding: `plugin <name> requires <dep> but <dep> is not installed — install it via its marketplace entry or remove the dependency`.
- **Plugin rule sync** (same installed-plugin set as above) — for each installed plugin that ships a `rules/` directory:
  - `Bash(ls <installPath>/rules/*.md)` → source-rule set; empty set → skip this plugin.
  - Compute the plugin's owned namespaces: the set of leading dot-segments from source-rule filenames (e.g. `lazy-log.logging.md` → `lazy-log`). One plugin may own multiple namespaces (e.g. `lazycortex-core` ships `lazy-core.*` and `lazy-guard.*`).
  - **Drift**: for each source rule whose filename also exists at `.claude/rules/<filename>` (or `$HOME/.claude/rules/<filename>` for user-scoped installs), compare contents. If bytes differ → `[WARN] rule <filename> drifted from <plugin> source — run /<namespace>.install to reconcile (per-rule overwrite/keep-local/merge prompt)`.
  - **Orphan**: any file in target rules dir whose filename matches one of the plugin's owned namespaces but is NOT in the source-rule set → `[WARN] rule <filename> is an orphan from <plugin> (removed between versions) — run /<namespace>.install to offer deletion`.
  - Missing rules (in source but not in target) are NOT a finding — users deliberately skip rules at install time via the per-rule `AskUserQuestion` prompt.
- **`lazy.settings.json` validation** — process each scope (project + global) in the following order. The verbatim read MUST come before the migrating helper call so that the root-`version` check sees the file before migration removes that key.

  **For each scope (project path `.claude/lazy.settings.json`, global path `$HOME/.claude/lazy.settings.json`):**

  1. **Verbatim read first** — the project scope reads through the core CLI's verbatim mode, which returns a section exactly as stored (no stub, no overlay, no migration): `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get <section> --verbatim)` for `agent_models`, `version`, `language`, `spec`, `wiki`, `products`, `review`; a section the file lacks prints `null`. The global scope keeps one raw `Read` of the absolute path (resolve `$HOME` via `Bash(echo $HOME)` first), because the CRITICAL PATH RULE forbids Bash under `$HOME/.claude/`.
     - If the file is absent (`Glob` for the project path, a missing file on the global read): emit `[INFO] lazy.settings.json absent at <path>` and skip all remaining checks for this scope.
     - If a project call exits 1 and prints an `error` JSON: the file does not parse — emit `[FAIL] lazy.settings.json is not valid JSON | <path>` and skip the remaining checks for this scope.
     - If present: the verbatim values (project) or the parsed raw JSON (global) feed the checks below.

  2. **Root `version` check (raw JSON)** — using step 1 (`settings-get version --verbatim` for the project scope, the parsed raw JSON for the global scope), check whether the top-level object contains a `"version"` key (a non-`null` value). If present, emit: `[WARN] <path> has root 'version' key — auto-migration to per-section _version not yet run. Trigger migration by running any lazy-core skill (e.g., /lazy-core.audit) so that load_section rewrites the file.` Why this must be the verbatim read: `load_section` runs `migrate_root_version_to_section_version` on every call, rewriting the file in place and removing the root `version` key before this check could see it.

  3. **Migrating helper read (project scope only)** — for the project file, call the core CLI to obtain the migrated section dict (the verb reads through `load_section`) and trigger on-disk migration if the file is still in the old format: ``` Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get agent_models) ``` Do NOT add a manual file-existence guard — the verb prints a stub with `_version` intact when the file is absent.

     For the **global scope**, do NOT call `load_section` via Bash (CRITICAL PATH RULE forbids Bash under `$HOME/.claude/`). Instead, pluck the `agent_models` value directly from the raw JSON parsed in step 1: `raw.get("agent_models", {})`. If `agent_models` is missing from the raw JSON treat it as an empty dict (no gap findings for the global scope).

  4. **Absent-at-both-scopes check** — after processing both scopes, if BOTH files were absent (both step-1 reads found no file): emit `[WARN] no lazy.settings.json found at either scope — agent routing disabled. Run /lazy-core.slim-context to create and fill.` and skip the remaining schema checks.

  5. **Schema checks** — for each present file, inspect the `agent_models` section dict obtained in step 3:
     - `[FAIL]` `agent_models` is not a dict (load returned a non-dict value).
     - `[WARN]` any value under `agent_models` that is a dict but has unexpected shape — finding: `malformed group <name> in <path>`. Skip any top-level key whose value is not a dict (e.g. `_version: int`) — only group sub-dicts carry dispatch mappings. Filter by shape, not by name, because `_user` / `_project` / `_builtin` are legitimate group-name keys that share the underscore prefix.
     - `[WARN]` unexpected reserved group — any group whose name starts with `_` and is NOT one of `_builtin`, `_user`, `_project`. Finding: `unknown reserved group <name> in <path> — reserved prefix`.
     - `[WARN]` cross-group duplicate keys — same dispatch string appearing in more than one group. Finding: `duplicate key <dispatch> in groups <a>, <b> (<path>) — router last-wins is non-deterministic`.
     - `[WARN]` invalid value — any value not in `{"haiku", "sonnet", "opus", "fable", "default"}`. Finding: `invalid value <x> for <group>.<key> in <path>`.
     - `[WARN]` orphan — dispatch string in any group that does NOT resolve to any discovered agent (see Agent discovery under `lazy-core.audit` / `lazy-core.slim-context`). Finding: `orphan agent_models entry: <group>.<key> (<path>)`.
     - `[INFO]` gap — discovered agent with no entry in any group (except those explicitly set to `"default"`, which are NOT gaps). Finding: `no agent_models entry for <dispatch-string> — run /lazy-core.slim-context to fill`.
     - `[INFO]` env-var status — current `LAZY_AGENT_MODEL_FLOOR` value if set, plus tier-order note `haiku < sonnet < opus < fable`.
  All non-blocking.

- **Language-key checks (project scope only)** — take the project values from step 1 (`settings-get language --verbatim`, and `--verbatim` on `spec`, `wiki`, `products`, `review`) and inspect every language key the settings schema lists: root `language`, `spec.language`, `wiki.language`, `wiki.domains.language`, and each `products[<key>].language`. Every one holds an ISO 639-1 code; a free-form name reaches code that compares against codes and silently loses.
  - `[WARN]` `settings.language-not-a-code` — a present key whose value is not a two- or three-letter lowercase code. Finding: `<key> holds "<value>", not an ISO 639-1 code | .claude/lazy.settings.json`; `detail:` the ISO 639-1 code of the language the value plainly names (`russian` → `ru`, `english` → `en`), or `no known mapping` when it names no language. `fix: rewrite <key> to "<code>"` — a coordinator-owned fix (see Phase 4), applied only for a value with a known mapping and only after the per-finding ask; a value with no mapping is reported and never guessed at.
  - `[INFO]` `settings.language-review-key` — a `review.language` key still present. It is inert: review no longer reads it. Finding message: `review.language is present but no longer read | .claude/lazy.settings.json`; `fix: remove review.language`.
  - An absent key is never a finding — every chain has a fallback and a floor.

- **Providers schema checks (project scope only)** — take `providers` from the gitignored local overlay alone (`settings-get providers --scope local`; the runtime ignores a tracked `providers` section, and `lazy-core.audit` D20 reports one) together with the merged `experts` section:
  - `[FAIL]` `provider_unknown` — an `experts[*].provider` or `routines[*].provider` value that is neither `claude` nor a name in the local `providers` block. Finding: `provider_unknown: <expert|routine> <key> -> provider <name>`.
  - **Per-entry validation** — for each entry in the local `providers` block, call `provider_env.validate_entry` (the same disk-free function `resolve_provider` calls at dispatch time, so this check can never drift from the runtime's):

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-validate '<name>' --entry '<entry-json>')
```

    The verb prints a JSON list of error strings. `[]` → entry structurally sound. Each message in the list maps to one finding code by substring, in order:
    - `[FAIL]` `provider_billing_invalid` — message contains `billing` or `must be a non-empty text`. Finding: `provider_billing_invalid: providers.<name> — <message>`.
    - `[FAIL]` `provider_endpoint_incomplete` — message contains `is required` (missing/blank `base_url` or `token_env`). Finding: `provider_endpoint_incomplete: providers.<name> — <message>`.
    - `[FAIL]` `provider_tier_gap` — message contains `must cover tiers`. Finding: `provider_tier_gap: providers.<name> missing <tiers>`.
    - `[FAIL]` `provider_claude_literal` — message contains `claude-* literal`. Finding: `provider_claude_literal: providers.<name>.<tier>=<value>`.
    - `[FAIL]` `provider_reserved_route` — message contains `interactive openai/ route`. Finding: `provider_reserved_route: providers.<name>.<tier>=<value>`.
  - `[WARN]` `provider_token_missing` — a `providers.<name>.token_env` variable that does not resolve via `provider_env.resolve_token` (environment, then `~/.claude/.env`). Finding: `provider_token_missing: providers.<name>.token_env=<var>`.
  - **Accounts and boundaries** — `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-usage)` prints one row per provider and exits 1 when a row carries an `error`:
    - `[WARN]` `provider_unusable` — a row with a non-null `error` that no finding above names. Finding: `provider_unusable: <provider> — <error>`; `fix: /lazy-core.providers`.
    - `[INFO]` `provider_unlimited` — a row with `unlimited` true: an API whose spend nothing stops. Finding: `provider_unlimited: <provider> has no weekly limit`; `fix: /lazy-core.providers account`.
  All non-blocking.

Agent must not propose fixes beyond one-line hints — coordinator owns fixes.

### Agent B — config + memory

Scope: settings files, memory index, CLAUDE.md files, hook registration, MCP server enablement.

Checks the agent performs:

- **Settings consistency** — read all four: ``` ~/.claude/settings.json          ~/.claude/settings.local.json .claude/settings.json            .claude/settings.local.json ```
  - `[FAIL]` any file is not valid JSON
  - `[FAIL]` project-specific permissions (service CLIs, `additionalDirectories`, service MCP servers, domain-specific WebFetch) in global `settings.json` instead of project `settings.local.json`
  - `[WARN]` duplicate permission entries across global + project files
  - `[WARN]` project `settings.json` (tracked) contains machine-specific paths
- **Permissions leakage into tracked `settings.json`** (both `$HOME/.claude/settings.json` and `./.claude/settings.json`):
  - Per-tool permission entries are personal and should live in the paired `settings.local.json` (gitignored), not in tracked `settings.json` where they ship to every teammate who clones the repo / dotfiles.
  - `[WARN]` tracked file has a `permissions.allow` or `permissions.ask` array containing any entry. Finding: `tracked settings file owns per-tool permissions — these leak to teammates | <path>`; `detail:` count of entries in each list; `fix: migrate permissions.* block to <paired settings.local.json>` (coordinator-owned fix — see Phase 4).
  - Tracked `settings.json` may still own `enabledPlugins`, `enabledMcpjsonServers`, `enableAllProjectMcpServers`, `hooks`, `env` (non-secret), and similar enablement flags that teammates legitimately share. Only `permissions.*` is flagged.
- **Plugin marketplace declaration** (project `./.claude/settings.json` + `./.claude/settings.local.json`):
  - A `enabledPlugins` key has the form `<plugin>@<marketplace>`. The entry only resolves where `<marketplace>` is known — declared in the same settings scope under `extraKnownMarketplaces`, or registered globally on that machine. A project file that enables a plugin without declaring its marketplace works only for the operator who happens to have it globally; on a fresh clone or another machine the plugin is silently never loaded.
  - Union the marketplaces declared under `extraKnownMarketplaces` in both project files → `declared`. For every `<plugin>@<marketplace>` with value `true` in either project file where `<marketplace>` ∉ `declared`:
    - `[WARN]` Finding: `<plugin>@<marketplace> enabled but marketplace not declared in project settings — resolves only where <marketplace> is registered globally | <path>`.
    - Resolve the marketplace source, in order: `$HOME/.claude/settings.json` `extraKnownMarketplaces.<marketplace>`, then `$HOME/.claude/plugins/known_marketplaces.json` `<marketplace>` (Read only — CRITICAL PATH RULE). Record the resolved block in the finding's `detail:` when found; `fix: add <marketplace> to extraKnownMarketplaces in <path>` (coordinator-owned fix — see Phase 4).
    - Unresolvable at both sources → keep the WARN, mark `detail: source unknown` — the operator must supply the marketplace source (report-only).
  - The mirror direction (a declared marketplace no enabled plugin references) is NOT a finding — operators pre-declare marketplaces ahead of enabling their plugins.
- **Routine registry conformance** (the project's `routines` settings, tracked and local overlay merged) — every entry is validated against its own type schema. A broken entry is invisible until the daemon reads it: it is then dropped, halts the daemon with `routine_config_invalid`, and stops every other routine of the repo until the settings are edited. An entry broken only by its provider (undeclared, not valid, or `run_when` on an API) is left out alone, with a `routine:<name>` incident and no halt, and so is one whose command the shared settings name and no installed plugin declared. Entries written by hand, seeded by a plugin's install skill, or left behind by a schema change are exactly the ones no write-time validator ever saw.
  - Run the validator over the merged view — never re-implement the schema here; the checker is the same function the daemon and `/lazy-routine.register` call. Each printed line is one broken entry, tab-separated as `<name>\t<message>`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" routine-validate)
```

  - `[FAIL]` one finding per printed line, with the message `routine <name> does not conform to its type schema — daemon halts on read | .claude/lazy.settings.json`, or `routine <name> cannot use its provider — daemon leaves this routine out | .claude/lazy.settings.json` when the validator's message is about the provider, or `routine <name> command refused — daemon leaves this routine out | .claude/lazy.settings.json` when the message starts with `routine <name> does not run`; `detail:` the validator's message verbatim, never paraphrased (it names the exact field).
  - **Report-only, no fix.** An unknown field can be a typo, a leftover of an older schema, or an intent the schema has not grown yet; a missing required field can mean the entry was meant to be a different type entirely. The operator decides. Offer the two routes in the finding's `fix:` line — hand-edit the entry, or re-register it via `/lazy-routine.register --force` — and never rewrite the entry from the doctor.
  - A refused command is routed by `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.routine-commands.md` § 6 instead; its removal is Fix L3. Never move such a command to the local file from the doctor: that file is the operator's consent to run it.
  - A non-dict value under `routines` (other than `_version`) is the same `[FAIL]`, phrased `routine <name> is not an object`.
  - No entries, or no settings file → no finding. An empty registry is a legitimate state.
- **Mandatory routine protocols** — protocols are routine-side: whatever a routine declares reaches every job it dispatches, and a job whose expert writes markdown into the vault without the core markdown protocol part it needs produces prose in the wrong shape with nothing to catch it. A coordinator routine carries its playbook; the coordinator's markdown part `lazy-core.markdown-dispatcher-callouts` rides in each coordinator job's bundle from the dispatch code, not in the routine. A plugin's install seeds the protocol; an operator who hand-edits the routine, or a settings file restored from before the plugin shipped the seed, silently loses it.
  - The routines whose jobs write markdown, and the protocol each must carry:

| Routine | Mandatory protocol |
|---|---|
| `lazy-review.coordinator-watch` | `lazycortex-review:lazy-review.coordination-playbook` |
| `lazy-spec.asset-coordinator-watch` | `lazycortex-specs:lazy-spec.coordination-playbook` |
| `lazy-spec.asset-coordinator-deletes` | `lazycortex-specs:lazy-spec.coordination-playbook` |
| `lazy-spec.release-plan-watch` | `lazycortex-specs:lazy-spec.coordination-playbook` |
| `lazy-wiki.scan` | `lazycortex-core:lazy-core.markdown-prose` |
| `lazy-wiki.relink-weekly` | `lazycortex-core:lazy-core.markdown-prose` |
| `lazy-wiki.domain-scan` | `lazycortex-core:lazy-core.markdown-prose` |
| `lazy-wiki.domain-full` | `lazycortex-core:lazy-core.markdown-prose` |

  - Check only the routines the merged registry actually contains (`Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get routines --scope merged)`) — an absent routine means the plugin is not installed here and is never a finding. Take each one's `protocols` list (or the singular `protocol`); a missing entry is `[WARN] routine <name> is missing its mandatory protocol <id> — its jobs write markdown with no style contract | .claude/lazy.settings.json`.
  - **Coordinator-owned fix**, mechanically derivable: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" add-protocols --routine <name> --ids <id>)`. The union only appends, so an operator's own additions survive.
  - Optional protocols are never checked here and never offered — attaching them is the operator's call through `/lazy-routine.offer-protocols`.
  - The table is the mandatory set the shipped installs seed; a plugin that adds a markdown-writing routine adds its row in the same change.
- **Memory consistency** — locate project memory dir under `$HOME/.claude/projects/*/memory/` matching the current project path:
  - `[FAIL]` `MEMORY.md` references a missing file
  - `[WARN]` memory `.md` exists but is not indexed in `MEMORY.md`
  - `[WARN]` `MEMORY.md` > 5 KB
  - `[WARN]` any memory file missing frontmatter (`name`, `description`, `type`)
  - `[WARN]` memory `type` not one of: `user`, `feedback`, `project`, `reference`
  - **Exempt from these checks**: any file under `doctor.waivers/` (both project `$HOME/.claude/projects/<slug>/memory/doctor.waivers/` and personal `$HOME/.claude/memory/doctor.waivers/`). Waivers are doctor-internal memory entries intentionally kept out of `MEMORY.md` to avoid always-loaded-context bloat; they carry their own frontmatter shape (see Phase 2.7d).
- **CLAUDE.md files**:
  - `[WARN]` project `CLAUDE.md` references paths that don't exist
  - `[WARN]` project `CLAUDE.md` > 10 KB
  - `[WARN]` global `CLAUDE.md` contains project-specific instructions
- **Always-loaded context budget** — measure everything Claude Code auto-loads into every session's context on every turn with one call, `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" context-scan --section weight)` — the same measurement `/lazy-core.audit` and `/lazy-core.slim-context` report. Its `always_loaded` list (exact `bytes`, largest first) is the set the budget counts and its `always_total` is the sum; do not add, drop, or re-measure files by hand.
  Severity: the verb's `level` grades the total — `WARN` becomes a `[WARN]` finding, `FAIL` a `[FAIL]` finding, `PASS` no finding; do not re-grade `always_total` by hand. This is the real token budget — individual per-file limits are a crude proxy; the sum is what hits every turn. Finding must list per-file breakdown (largest first) so the user knows what to cut.

  **Phrase the finding correctly.** This is a *budget* check, not a frontmatter-shape check. Always-loaded rules with a valid `always_loaded:` waiver are correctly authored; they only matter here because they contribute bytes. Do NOT emit findings reading "rule lacks `paths:` restriction" — that wording falsely implies the rule is misshaped. If a rule lacks BOTH `paths:` AND `always_loaded:`, that's a separate FAIL caught by `lazy-core.rule-writing` Check 2 and surfaced via `lazy-core.audit`, not this budget check.
- **Hooks** (registered in global `settings.json` under `hooks.*`):
  - `[FAIL]` hook command references a missing script
  - `[WARN]` hook script imports a module that is **not stdlib AND not declared in a project dependency manifest** (`requirements.txt`, `pyproject.toml`, `package.json`, `Gemfile`, `Cargo.toml` — match by interpreter). Declared third-party deps are fine; undeclared ones create install risk for teammates and slow every hook invocation.
  - `[WARN]` hook timeout > 10s
  - `[WARN]` hook scripts contain hardcoded project paths without sidecar configs
- **MCP server configuration** — check `$HOME/.claude/settings.json`, `$HOME/.claude/settings.local.json`, project `.claude/settings.json`, `$HOME/.mcp.json`, `.mcp.json`:
  - Determine mode first: Mode A (`enableAllProjectMcpServers: true`) or Mode B (explicit `enabledMcpjsonServers`).
  - `[FAIL]` any `.mcp.json` malformed
  - Mode A only: suppress "declared but not enabled" warnings.
  - Mode B only: `[WARN]` server in project `.mcp.json` but absent from any `enabledMcpjsonServers`; `[WARN]` non-empty project `.mcp.json` but no `enabledMcpjsonServers` anywhere
  - Always: `[WARN]` name in `enabledMcpjsonServers` but not defined in project `.mcp.json` or `$HOME/.mcp.json`
- **MCP permission wildcard detection** — Claude Code matches `permissions.allow` / `permissions.ask` / `permissions.deny` entries as **exact strings**. Wildcards (`*`, `?`) and brace expansions (`{foo,bar}`) in MCP permission entries are silently no-ops: the entry never matches any real tool call, so the "allow" or "ask" never takes effect and every invocation falls through to the default per-call prompt. Scan every permissions file (all four settings files listed above) and flag:
  - `[WARN]` MCP permission entry contains a wildcard — `entry matches /^mcp__/ AND entry contains any of: *, ?, {`. Finding: `MCP permission entry will never match — wildcards/braces are not expanded | <path>`; `detail:` quote the offending entry (e.g. `mcp__github__*`) and the owning list (`allow` / `ask` / `deny`); `fix: enumerate the exact mcp__<server>__<tool> names via lazy-guard.allow-mcp <server>` — that skill reads the runtime tool list and writes concrete entries.
  - A leading `^mcp__` guard on the regex avoids flagging non-MCP entries like `Bash(git push *)` or `Read(~/.claude/**)` which legitimately use Claude Code's own glob matcher. Only `mcp__*` entries are affected by this restriction.
- **MCP permissions hygiene** — for every *enabled* MCP server, verify that destructive tools aren't sitting in `allow`. The doctor **does not** flag "missing" tools — `skip` is a valid classification and per-call prompting is the intended fallback. The doctor also **does not** flag medium-risk (`skip`-classified) tools that the user pinned into `allow` or `ask` — that's a deliberate user decision, not a hygiene issue. Completeness and bucket re-shuffling are `lazy-guard.allow-mcp`'s job when the user invokes it; here we only catch truly destructive entries sitting in `allow` where they bypass confirmation.
  - Enumerate runtime tools by listing every tool name visible in your own tool list whose name matches `mcp__<server>__<tool>`, grouped by `<server>`. Do NOT invent names — only use names literally present. Claude Code matches exact strings in both `allow` and `ask`; no wildcards.
  - A server counts as *enabled* iff it's defined in `$HOME/.mcp.json` or `./.mcp.json` AND (Mode A, OR listed in `enabledMcpjsonServers` in either `./.claude/settings.json` or `./.claude/settings.local.json`). Skip servers that are defined-but-disabled, and skip servers that produced zero runtime tools (the server isn't loaded — a restart issue, not a permissions issue).
  - Resolve the target settings file per server using the routing rule from `lazy-guard.allow-mcp` Phase 4: default target is **`settings.local.json`** at the scope matching the server definition (global servers → `$HOME/.claude/settings.local.json` if the user registered globally; else `./.claude/settings.local.json`). Doctor checks both the target and the paired tracked `settings.json` (for leakage).
  - Classify each runtime tool using the 3-bucket classifier from `lazy-guard.allow-mcp` Phase 3:
    - **`allow`** — read verbs (get/list/search/query/recall/reflect/resolve/diff/status/show/log-as-read/fetch/refresh/audit) AND low-risk writes the user already trusts (`git_add`, `git_create_branch`, `retain`, `sync_retain`, `create_directive`, `create_mental_model`, `update_bank`, `update_mental_model`).
    - **`ask`** — irreversible destruction: `delete_*`, `remove_*`, `clear_*`, `reset*`, `checkout*`, `restore*`, `revert*`, force-pushes, bulk destructive ops.
    - **`skip`** — medium-risk verbs that should *not* be in either list: `commit*`, `cancel_*`, and anything ambiguous. Skipped tools trigger Claude Code's per-call prompt.
    - **Strict-match guard.** The `ask` bucket matches **only** the patterns above — do not extend by analogy. Tools whose names contain `commit`, `add`, `merge`, `pull`, or `push` (non-force) are **never** `ask`; `commit*` is `skip` and the rest are `allow`. A finding that classifies `mcp__git__git_commit` (or any other `commit*` tool) as `ask` is a bug — re-check the patterns before emitting.
  - Two comparisons per server (on the target `settings.local.json`):
    1. `misclassified_destructive = { t ∈ permissions.allow : t matches mcp__<server>__* AND classifier(t) == "ask" }` → `[WARN] Destructive MCP tools in allow list: <server> (<N> entries) | <target>`; `detail:` list the mis-placed tool names (`should be in permissions.ask — they cause irreversible loss and must prompt each time`); `fix: run lazy-guard.allow-mcp <server>` — allow-mcp will move them.
    2. `leaked_into_tracked = { t ∈ (tracked.permissions.allow ∪ tracked.permissions.ask) : t matches mcp__<server>__* }` → covered by the "Permissions leakage into tracked `settings.json`" check above; cross-reference but don't double-emit.
  - Emit at most one finding per server (misclassified). Do NOT emit per-tool findings — grouped lines keep the report scannable. Medium-risk (`skip`-classified) tools pinned to `allow` or `ask` are a user decision and never a finding.

### Agent C — path hygiene

Scope: every project-level config file (`.claude/agents/*.md`, `.claude/rules/*.md`, `.claude/skills/*/SKILL.md`, `.claude/commands/*.md`, `CLAUDE.md`), grepping for hardcoded paths.

**Local tool mode scope expansion**: when the coordinator reports local tool mode, also grep for the same hardcoded-path patterns across `plugins/claude/**/rules/*.md`, `plugins/claude/**/skills/*/SKILL.md`, `plugins/claude/**/agents/*.md`, `plugins/claude/**/commands/*.md`, and `plugins/claude/**/hooks/**`. Self-referential documentation of the path-hygiene rule itself (files whose purpose is to describe the bad patterns — e.g. `lazy-core.hygiene.md`, `lazy-guard.security.md`, `lazy-core.doctor/SKILL.md`, `lazy-guard.check-public/SKILL.md`) must be excluded via the `source: doc-of-rule` marker to avoid false positives.

Checks the agent performs:

- `[FAIL]` file contains `/Users/` or `/home/` (hardcoded absolute user path)
- `[FAIL]` file contains `<project>/` prefix (use relative paths instead)
- `[WARN]` file contains `~/Dropbox/` or other user-specific home subdirectories
- `[WARN]` file references `$HOME/.claude/` for something that is actually project-local

Allowed `$HOME/.claude/` references (agent must exclude these from WARN):
- `$HOME/.claude/CLAUDE.md`
- `$HOME/.claude/settings.json` / `$HOME/.claude/settings.local.json`
- `$HOME/.claude/rules/*.md`
- `$HOME/.claude/skills/*/SKILL.md`
- `$HOME/.claude/commands/*.md`
- `$HOME/.claude/projects/*/memory/`
- `$HOME/.mcp.json`

## Phase 2 — Collect + merge

Parse each returned block by splitting on `## scan:` headings. Deduplicate findings when two agents report the same `<path>:<line>` + title (happens rarely; A vs B overlap is minimal). Sum the three `### summary` blocks into overall `PASS / WARN / FAIL` counts.

### 2a. Coordinator-assigned fields (enable waiver matching)

For every finding after merge, the coordinator attaches three internal fields plus the `resolution` field described below. Agents don't emit them — the coordinator derives them from the finding's title + path. The three internal fields never appear in the printed report; they're used only by Phase 2.7 and the logs. `resolution` is the exception: it travels with the finding into `/lazy-core.checkup`'s merged table and is rendered there.

- **`check_id`** — a stable slug of the form `<area>.<rule>` that identifies the check the finding came from (e.g. `rules.broken-artifact-reference`, `rules.oversize`, `rules.unscoped-no-waiver`, `agents.filename-no-dot`, `agents.frontmatter-malformed`, `skills.name-dir-mismatch`, `commands.filename-no-dot`, `settings.tracked-owns-permissions`, `memory.not-indexed`, `memory.oversize`, `claude-md.path-missing`, `budget.always-loaded-warn`, `budget.always-loaded-fail`, `hooks.import-undeclared`, `mcp.entry-wildcard`, `mcp.destructive-in-allow`, `paths.user-home-abs`, `paths.user-home-subdir`, `paths.project-prefix`, `paths.claude-home-for-local`, `runtime.external-dir-broken`, `runtime.inbox-collision`). The coordinator maintains an explicit title→slug table; new titles must be added to the table with their slug before shipping.
- **`scope`** — one of `project` / `personal` / `ambiguous`. Derived from the finding's primary path:
  - path inside the repo (no leading `~`, no `/Users/…`) → `project`
  - path under `$HOME/.claude/**` or `$HOME/.mcp.json` → `personal`
  - plugin-outdated WARN → `personal` (version applies machine-wide)
  - path spans both scopes (e.g. a hook file at global scope referencing a project path) → `ambiguous`
  - findings with no path (e.g. `budget.always-loaded-warn`) default to `project` if the sum was computed primarily from project files, else `personal`
- **`fingerprint`** — the tuple `(check_id, normalized_path, detail_hash)` used by Phase 2.7 to match findings against stored waivers:
  - `normalized_path` — project-relative (`./.claude/rules/foo.md`), `~`-prefixed (`$HOME/.claude/CLAUDE.md`), or `*` for findings with no path.
  - `detail_hash` — first 8 hex chars of sha256 of a normalized detail string (drop whitespace, drop byte counts, keep the referenced symbol / path / tool name). Specific enough that "missing agent X" is waived independently of "missing agent Y"; stable enough that whitespace edits don't re-surface the same finding.

### 2b. Resolution class (the third field beside severity and path)

Every finding carries a `resolution` alongside its severity and its path, and `/lazy-core.checkup` reads it to decide whether to offer a fix-flow at all. Three values:

- **`mechanical`** — the change follows unambiguously from what the check already read. These are exactly the fixes Phase 4 marks **(auto)**: install-managed rule drift restored from source, a derived `description:` line, the inline-array `paths:` migration, the authoring-rule template scaffold, a missing routine protocol appended, the memory index rebuilt, settings and permissions leakage moved to the file the hygiene split assigns, an undeclared marketplace block copied in verbatim, gitignore coverage appended, path hygiene rewritten to its `$HOME`-anchored equivalent, a stale `enabledMcpjsonServers` entry removed, a naming-canon rename, the plugin auto-update lock of the daemon checkout, and the Phase 2.5 plugin update. Doctor applies these during the run; they reach checkup already under `### Applied`, and a finding that remains after the apply keeps its class.
- **`selective`** — the operator must choose between defensible answers, or the repair deletes something. These are exactly the fixes Phase 4 marks **(ask)**, plus every fix a finding hands to Phase 4 as *offered* rather than auto-applied and every conditional Loop-runtime offer (Fix L1–L7): an oversized rule's slimming, a rule's scope key, an orphan rule's deletion, MCP enablement and whitelisting, plugin-dependency warnings, a dead runtime key's deletion, a bot identity's domain rewrite, an unregistered sanitizer routine, a language value rewritten to the code it maps to, a daemon restart, orphan-job deletion, routine unregistration, a broken external directory, a shared inbox, an unconfigured `daemon.git`, and a sandbox scope that misses a resolved location.
- **`report-only`** — no change is expected of this run. Every `[INFO]` line (marketplace cache fallback, agent-model gaps, env-var status, suppression counters, the `review.language` inert-key note), every finding Phase 4 lists as report-only (agents, skills, `CLAUDE.md`, hook-script bodies, a marketplace source that did not resolve, a language value with no known mapping, an external dir holding real content), and every finding already suppressed by a waiver in Phase 2.7.

A finding from a delegated audit in Phase 3 carries the resolution that audit assigned it; one that arrives without the field is folded in as `report-only`, never as a reason to ask. A check added to this skill is assigned a resolution in the same edit as its Phase 4 fix bullet — the class and the bullet's `(auto)` / `(ask)` / report-only mark are one decision, written twice, and they must not disagree.

## Phase 2.5 — Plugin version currency

Coordinator-owned inline check (not an Explore agent — it performs a `git fetch`, which violates the parallel-scan read-only contract). Runs in the main session after the merge above and before delegated audits.

Steps:

1. **Collect installed plugins.** Read `$HOME/.claude/plugins/installed_plugins.json`. Keep only entries whose scope applies to this project: `scope: "user"`, OR `scope: "project"` / `"local"` with `projectPath` equal to the main checkout of the current repo (what `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/plugin_locator.py" checkout` prints; a subdirectory or a linked worktree maps to it). Same filter Agent A already uses.
2. **Group by marketplace.** Strip the `@<marketplace>` suffix from each top-level key → `{ marketplace → [plugin entries] }`.
3. **Refresh each referenced marketplace (live).** Read `$HOME/.claude/plugins/known_marketplaces.json` to resolve each marketplace's `source` and `installLocation`. For each:
   - If `source.source == "github"`: run `git -C <installLocation> fetch --quiet origin` with a **5-second timeout** (`timeout 5 git ...` on Linux, `gtimeout 5 git ...` on macOS with coreutils; when neither exists, skip the fetch and read the manifest already checked out). Then read the latest manifest via `git show origin/HEAD:.claude-plugin/marketplace.json`. Non-destructive — working tree untouched, only remote-tracking refs advance.
   - On fetch timeout, fetch failure, or parse failure: fall back to the on-disk `<installLocation>/.claude-plugin/marketplace.json` and emit one `[INFO]` line (see schema).
   - Non-github sources (none today): read the cached manifest directly and treat as fallback.
4. **Parse remote manifests.** Extract `plugins[].name` and `plugins[].version` from each refreshed `marketplace.json`. A marketplace entry without a `version` field is *unversioned* — the manifest format doesn't carry versions (e.g. GCS-distributed tarballs) so currency is not decidable.
5. **Compare.** For each installed plugin, look up the marketplace entry by name. **Skip the comparison silently** (no finding of any severity) when either side lacks a comparable version:
   - Installed `version` is missing, empty, or `"unknown"` in `installed_plugins.json`.
   - Marketplace entry has no `version` field.
   Otherwise compare version strings with plain equality — no semver parsing. A genuine downgrade (marketplace moved backwards) is still surfaced; acceptable.
6. **Emit findings** into the merged list rendered by Phase 4.

Findings are emitted only for plugins where both sides carry a comparable version AND the versions differ. Unversioned plugins (either side) are not a doctor concern — reinstalling doesn't change the manifest format, so warning the user is noise.

Finding schema:

- Outdated plugin: `[WARN] plugin <name>@<mp> is outdated (<installed> → <latest>) | installed_plugins.json` `detail: scope=<user|project> | path=<installPath>` `fix: `claude plugin update <name>` (auto-applied in Phase 4; takes effect after a session restart)`
- Marketplace cache fallback (one per unreachable marketplace): `[INFO] marketplace <mp> unreachable — using cached manifest (last updated <lastUpdated>)`

Worst-case latency: 5 s × number of referenced marketplaces (sequential today; parallelize if it bites).

## Phase 2.55 — Naming-canon drift in consumer state

Coordinator-owned inline check. `lazy-core.hygiene` § Naming puts routine names and hook short names in the owning plugin's namespace; consumer state written before a plugin adopted that canon still carries the pre-namespace form. Nothing migrates by force — this phase names the drift and offers the rename, per plugin, in Phase 4. Doubt reads as not-a-problem: a name, key, or identity this phase cannot prove drifted stays unreported — a wrong rename is worse than a stale one.

Scan four surfaces — the first three in the merged settings, each section printed by `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get <section> --scope merged)` for `routines`, `experts` and `hooks`:

1. **Routine keys** — a `routines[<name>]` whose first dot-segment is not a `lazy-*` namespace, while the plugin its `command[0]` (or `expert`) resolves to owns a `lazy-*` one. The canonical key is that plugin's namespace plus the existing verb and scope segments.
1a. **Expert keys — the same canon read backwards.** An `experts[<key>]` whose first dot-segment IS a `lazy-*` namespace drifted the other way: § Naming keeps an expert key at `<domain>.<role>`, because it names a role in a domain rather than a file any plugin ships. The canonical key is the existing one with the leading `lazy-` stripped (`lazy-review.coordinator` → `review.coordinator`). Rename only when the entry's `agent` resolves to an installed plugin and the stripped key is free; a `lazy-*` key nothing serves is unresolvable, not drifted. Three things move as one unit or the dispatch breaks: the key, the `git_author` derived from it (only when its email is still `<old key>@bot.invalid` — a customised identity is the operator's), and every `routines[<name>].expert` naming it. The routine's own key is NOT touched — it is on the other side of the split and already canonical.
2. **Hook short names** — entries in a routine's `hooks_enabled` or in `hooks.disabled` that are not a shipped hook's canonical name (the stem of its file under `<plugin>/hooks/`).
3. **Seeded consumer files** — a file under `.claude/templates/` whose name matches a shipped template's pre-namespace form while the plugin now seeds it namespaced. The seeding install step only ever writes the canonical name; moving a consumer's customised copy is this phase's job, not the installer's, so one place owns every such rename rather than seven install skills each carrying their own.

Emit one finding per drifted name. The fix is a rename in place — the settings key, or `mv` for a file — never a delete and never a fresh default written beside the old copy: the consumer's own content moves to the canonical name. A routine rename also carries its `last_run` entry in the daemon state, so the routine does not read as never-run and fire an unscheduled pass.

Finding schema:

- `[WARN] <kind> `<current>` is outside the naming canon (→ `<canonical>`) | <where>` `detail: <plugin> owns the `lazy-*` namespace for this key` `fix: rename in place (auto-applied in Phase 4)`
- Expert key (surface 1a, reverse direction): `[WARN] expert key `<current>` carries a plugin namespace (→ `<canonical>`) | lazy.settings.json` `detail: an expert key is `<domain>.<role>`; `<plugin>:<agent>` stays the artifact reference` `fix: rename key + derived git_author + every routines[].expert naming it (auto-applied in Phase 4)`

Silent when nothing drifted. A name whose owning plugin cannot be resolved is left alone — an unresolvable owner is not evidence of drift.

**Dead settings keys (same pass, same finding style).** Keys of retired features are dead config — the precedent is the `agent_models` prune of deleted agents. Look in the merged `routines` section printed above, and in what `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --key git/max_concurrent_tasks --scope merged)` prints, for: `isolate` or `allow_merge` inside any `routines[<name>]` block, and a `daemon.git.max_concurrent_tasks` that is not `null` (all retired with the routine-side worktree path; the runtime ignores them with a stderr warning). Emit one finding per occurrence:

- `[WARN] dead key `<key>` in `<where>` — retired with the routine-side worktree path` `fix: delete the key (offered in Phase 4)`

The fix deletes the key only, never the enclosing routine or git block. Silent when none present.

**Retired grouping shape (same pass, same finding style).** A file-level `git` routine that still carries `group_globs`, or a boolean `group`, is on the retired unit-of-work shape and fails validation (the daemon halts with `routine_config_invalid` naming it). Look for either on any `routines[<name>]` block of `type: git` in the merged `routines` section printed above (`settings-get routines --scope merged`). Emit one finding per routine:

- `[FAIL] retired grouping shape on `routines[<name>]` (`<key>`) — the unit of work is the `group` key: "all" | "file" | "dir" | [globs]` `fix: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-migrate --apply` (offered in Phase 4)`

The fix is the migrate verb itself, never a hand edit: `group: false` becomes `"file"`, `group: true` becomes `"dir"`, and `group_globs` is dropped so the whole-tick default takes over. Silent when none present. `<core-cli>` stands for this plugin's own `bin/lazycortex-core` file, `${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core`, run through the interpreter because the file carries no exec bit.

**Bot-identity domain canon (same pass, same finding style).** Every automatic git identity uses the `@bot.invalid` domain (RFC 2606 — undeliverable by construction, and recognised as-is by every consumer that classifies commits by the `@bot.` substring). Look in the merged `experts` and `routines` sections printed above (`settings-get <section> --scope merged`) for any `experts[<name>].git_author.email` or `routines[<name>].git_author.email` that does not end in `@bot.invalid`. Emit one finding per occurrence:

- `[WARN] bot identity `<email>` in `<where>` is off the `@bot.invalid` canon` `detail: loop-detect and coordinator operator-vs-bot checks key on the canonical domain` `fix: rewrite the domain, keeping the local part (offered in Phase 4)`

Silent when every identity is canonical or no `git_author` blocks exist.

**Sanitizer-routine registration (same pass, same finding style).** The state sanitizers only run when their routines are registered, and an install that predates them leaves a repo silently unsanitized whether a daemon supervises it or the operator ticks it by hand. Check per enabled plugin (enabled-set per `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.setup-phases-contract.md`):

- `lazycortex-core` → `routines["lazy-core.autocheckup"]` and `routines["lazy-memory.cleanup"]` present.
- `lazycortex-review` (with a `review` settings section) → `routines["lazy-review.sanitize"]` present.
- `lazycortex-wiki` (with a non-empty `wiki.scopes`) → `routines["lazy-wiki.doctor-apply"]` present.

Emit one finding per missing routine:

- `[WARN] sanitizer routine `<name>` is not registered | lazy.settings.json` `fix: re-run /<owning-namespace>.install (offered in Phase 4)`

Silent when the daemon is disabled, the owning plugin is disabled or unconfigured, or every routine is present.

## Phase 2.6 — Release-mode outdated-plugin suppression

Runs after Phase 2.5, before delegated audits. **Skipped entirely in local tool mode** (Phase 0 disables it — plugin sources are authored here, so every check must surface).

Build the outdated set from Phase 2.5:

- `outdated_plugins = { p : Phase 2.5 emitted the "outdated" WARN for p }`

Filter the merged findings in place:

- For any finding whose `path` starts with `.claude/rules/` or `$HOME/.claude/rules/` AND whose `plugin_owner` field (set by Agent A) is in `outdated_plugins`, **drop the finding from the merged list** and increment a `suppressed_by_outdated_plugin` counter keyed by plugin.
- Findings with no `plugin_owner` (user-authored rules) are never suppressed.
- Findings from Agent A Plugin rule sync (drift / orphan) are never suppressed — drift is exactly what an upgrade resolves, and the finding itself is the pointer.
- Findings from any other agent / scope (Agent B, Agent C, cross-reference integrity, etc.) are never suppressed.

For each plugin with a non-zero `suppressed_by_outdated_plugin` counter, emit one summary line alongside the existing version WARN:

`[INFO] <N> content findings on <plugin>-owned rules suppressed — upgrade via `/plugin update <name>` to re-validate.`

This keeps the user focused on the root cause (stale install) instead of chasing content issues that the upgrade will overwrite. Re-run the doctor after upgrading to surface any remaining issues.

## Phase 2.7 — Waiver reconciliation

Suppress `WARN` findings the user has previously waived. `FAIL` findings are **never** checked against the waiver set — a stale waiver must not mask broken state.

### 2.7a. Discover memory backends (once per run, cached for Phase 4)

The coordinator supports two backend shapes. It never names a specific MCP server; it probes for whatever is available and uses the first reachable option per scope.

1. **File-based store (preferred — always accessible, no MCP required).**
   - Project-scoped waivers live under `$HOME/.claude/projects/<slug>/memory/doctor.waivers/`.
   - Personal-scoped waivers live under `$HOME/.claude/memory/doctor.waivers/`.
   - `<slug>` is the project memory slug Claude Code already writes to at session start (same directory that owns the project's `MEMORY.md` — the existing Phase 1 memory checks already operate on it). Resolve `<slug>` from the running session's own auto-memory path; never construct it from the current `pwd`.
   - A missing directory is a silent zero-match, not an error.

2. **MCP-backed memory (opt-in fallback only).**
   - Probe the runtime tool list for any tool name matching both `mcp__<server>__retain` AND `mcp__<server>__recall` for the same `<server>`. If any such pair exists, mark MCP available.
   - The coordinator never writes the matched server name into the skill text — it uses whichever tool name is present at runtime. One or multiple servers are fine.

3. **If neither backend is reachable** for a given scope, Phase 4 downgrades the "Waive permanently" option to "Skip for now" with a visible warning and writes nothing.

### 2.7b. Load waivers

1. **File-based** — `Bash(ls <dir>/*.md)` on each scoped `doctor.waivers/` directory. `Read` each match; parse its YAML frontmatter into a waiver record (see §2.7d).
2. **MCP (only if discovered)** — call the discovered `recall`-shaped tool with `tags: ["doctor-waiver"]`. A tool error is a soft-fail: log it, continue with only file-based waivers.
3. Build `waiver_set = { fingerprint → {reason, date, scope, backend, location} }`. If the same fingerprint exists in both file and MCP backends, the **file entry wins** and an `INFO` note is appended to the run log so the user notices the drift. No automatic cleanup.

### 2.7c. Suppress matching findings

For every `WARN` finding in the merged list:

- Compute its `fingerprint` (see Phase 2a).
- If `fingerprint` is in `waiver_set`, move the finding from the merged list to a separate `waived_findings` list. Phase 4 renders `waived_findings` under a collapsed "Waived (N)" section.
- `FAIL` findings are left untouched regardless of any matching waiver.

### 2.7d. Waiver record shape (backend-agnostic)

A waiver carries these fields regardless of where it's stored:

- `check_id` — stable check slug (Phase 2a table).
- `normalized_path` — project-relative, `~`-prefixed, or `*`.
- `detail_hash` — 8-hex fingerprint of the normalized detail.
- `reason` — one-line free-text; defaults to the finding's own message + `accepted permanently on <YYYY-MM-DD>`.

**File-based encoding** — `<doctor.waivers-dir>/<fingerprint>.md` where `<fingerprint>` is `<check_id>__<detail_hash>` (path-safe). Frontmatter mirrors the shape the doctor already validates for memory entries (so this dir doesn't itself trip a memory-index WARN):

```
---
name: doctor waiver: <check_id>
description: <finding title — short>
type: reference
tags: [doctor-waiver, severity:warn, check:<check_id>, scope:<scope>]
check_id: <check_id>
normalized_path: <normalized_path>
detail_hash: <detail_hash>
scope: <project|personal>
added: <YYYY-MM-DD>
---

<reason>
```

Do **not** link the waiver file from `MEMORY.md` — waivers are doctor-internal and must not enter always-loaded context. (Phase 1's `memory.not-indexed` WARN does not fire for entries inside `doctor.waivers/` — add an exemption in Agent A's memory check so this dir is excluded.)

**MCP encoding** — invoke the discovered `retain`-shaped tool with:
- `content`: `"Doctor waiver: <finding title — short> | <normalized_path>. Accepted permanently on <YYYY-MM-DD>."`
- `tags`: `["doctor-waiver", "severity:warn", "check:<check_id>", "scope:<scope>"]`
- `context`: object carrying `check_id`, `normalized_path`, `detail_hash`, `reason`, `added`.

## Phase 3 — Delegated audits (inline, not dispatched)

Doctor delegates to sibling audit skills for scope-specific checks rather than replicating their logic. Each sub-check verifies the sibling skill is reachable, then checks its run condition, and silently skips if either fails. Doctor never warns about missing sibling plugins.

Each delegation follows four steps:

1. **Availability probe** — is the sibling skill reachable?
2. **Run condition** — is the opt-in gate satisfied?
3. **On skip** — if either fails, skip silently; no entry in the report.
4. **On invoke** — fold the sibling's summary into a named subsection, then name the repair route: the sibling's own interactive fix flow where it has one, and where it has none (`lazy-spec.audit` and `lazy-wiki.audit` are read-only in every invocation) the route that delegation names below. Never promise an interactive fix a read-only sibling cannot run, and do NOT re-run any fix flow yourself — the one exception is a mechanical repair verb a delegation below tells doctor to run (11l's specs `doctor --apply`).

**Availability probe — canonical signal set.** A sibling plugin counts as available if **any** of these signals is true (not just the first):

1. `$HOME/.claude/plugins/installed_plugins.json` contains a top-level entry `<plugin>@<marketplace>` whose scope applies to this project (`scope: "user"`, or `scope: "project"` / `"local"` with `projectPath` matching the main checkout of the current repo (what `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/plugin_locator.py" checkout` prints; a subdirectory or a linked worktree maps to it)).
2. **Local tool mode** — `plugins/claude/<plugin>/.claude-plugin/plugin.json` exists in the current repo (the plugin is authored here; all its skills are reachable via the local path).
3. **Enabled via settings** — `enabledPlugins["<plugin>@<marketplace>"] === true` in any of `$HOME/.claude/settings.json`, `$HOME/.claude/settings.local.json`, `./.claude/settings.json`, `./.claude/settings.local.json`. This catches the case where the user enabled the plugin via `/plugin install` flow that wrote to settings but where `installed_plugins.json` lacks a matching `projectPath` record (common when multiple machines / Dropbox-synced project paths diverge).

Any one signal is sufficient — doctor should not skip a delegated audit just because one signal is absent. If none are true, skip silently.

**11a. Public-repo guard** → `lazy-guard.check-public`
- *Availability*: `lazycortex-core` meets the canonical signal set above.
- *Run condition*: `.guard-public.json` exists at the repo root.
- *On invoke*: fold guard's summary (category × severity counts, waivered count) and FAIL/WARN findings into a **Guard** subsection.

**11b. Logging coverage** — inline, via `lazy-core.audit` Phase 1 checks
- *Availability*: `lazycortex-core` meets the canonical signal set above.
- *Run condition*: always — the logging compliance checks live in `lazy-core.audit` Phase 1 and apply whenever the plugin is enabled.
- *On invoke*: run the L1–L4 logging compliance checks from `lazy-core.audit` Phase 1 inline (do NOT dispatch a separate skill — execute the same logic described there). Fold findings into a **Logging** subsection.

**11c. Diagram coverage** → `lazy-diagram.audit`
- *Availability*: `lazycortex-diagram` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into a **Diagram** subsection.

**11d. Expert composition** → `lazy-experts.audit`
- *Availability*: `lazycortex-experts` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in. The audit reports `INFO no-experts-configured` on a project with no entries yet and checks the shipped surface alone, so there is nothing to gate on beyond the plugin being present.
- *On invoke*: fold audit findings into an **Expert composition** subsection. Scope is the plugin's own shipped agents and aspect references against the `experts` entries this project seeded — the runtime state of queued jobs is 11f's, not this one's.

**11e. Review coverage** → `lazy-review.audit`
- *Availability*: `lazycortex-review` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into a **Review** subsection.

**11f. Expert runtime** — inline, via `lazy-core.audit` Agent D findings
- *Availability*: always (expert-runtime checks are part of `lazycortex-core` itself — no separate plugin probe needed).
- *Run condition*: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get experts --verbatim)` prints a non-empty section (more than `_version`) **or** `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get external_dirs --key paths)` prints a non-empty list. Skip if neither is present (no expert runtime configured — silent skip, no report entry). Test the `external_dirs.paths` list, never the `external_dirs` section: a settings migration stamps a `{"_version": 1}` stub for every known section into every repo, so "non-empty section" would match everywhere and defeat the skip.
- *On invoke*: run the Agent D sub-checks from `lazy-core.audit` inline (do NOT dispatch a separate skill — just execute the same D1–D22 logic described in `lazy-core.audit`'s Agent D section). Fold findings into a **Loop runtime** subsection. Retain all D-findings for Phase 4 fix-offer matching (see "Loop runtime fix offers" in Phase 4).

**11g. Obsidian coverage** → `lazy-obsidian.audit`
- *Availability*: `lazycortex-obsidian` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into an **Obsidian** subsection. Drift-only scope: the skill compares the live vault config against `.obsidian.manifest.json` (silent `no-manifest` skip when the repo carries none); it no longer audits the plugin's own shipped artifacts.

**11h. Python coverage** → `lazy-python.audit`
- *Availability*: `lazycortex-python` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into a **Python** subsection.

**11i. `Agent`-tool presence** — inline, via `lazy-core.audit` skill-writing check 6 + agent-writing check 4
- *Availability*: always — the contract lives in `lazycortex-core` itself.
- *Run condition*: at least one file in `.claude/skills/*/SKILL.md`, `plugins/claude/*/skills/*/SKILL.md`, `.claude/agents/*.md`, or `plugins/claude/*/agents/*.md`. No local skills or agents → silent skip.
- *On invoke*: for each agent file, grep `^tools:` and flag `[WARN]` when present but missing `Agent`; for each skill file, grep `^allowed-tools:` and flag `[WARN]` the same way (a skill with no `allowed-tools:` field is out of scope — it inherits the caller's tools). Never flag `Agent`'s presence. Fold into an **Agent-tool coverage** subsection.

**11j. Research-marker semantics** — inline, via `lazy-core.audit` skill-writing check 7
- *Availability*: always — the contract lives in `lazycortex-core` itself.
- *Run condition*: at least one file in `.claude/skills/*/SKILL.md` or `plugins/claude/*/skills/*/SKILL.md`. No local skills → silent skip.
- *On invoke*: judge each skill's description/body against the research-marker convention per `lazy-core.skill-writing § 10` (do NOT dispatch a separate skill); flag `[WARN]` per missing-marker or marker-without-query-contract finding. Fold into a **Research markers** subsection.

**11k. Metrics pipeline** → `lazy-observe.audit`
- *Availability*: `lazycortex-observe` meets the canonical signal set above.
- *Run condition*: the answer file at `${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml` exists. A host that merely has the plugin enabled but never ran `/lazy-observe.install` would otherwise report `FAIL not-installed` on every doctor run — the answer file is the opt-in.
- *On invoke*: fold audit findings into a **Metrics** subsection. Host-scoped, not repo-scoped: the checks cover every metrics-enabled daemon on this machine, so the same findings surface from any repo.

**11l. Spec catalog** → specs `doctor --apply`, then `lazy-spec.audit`
- *Availability*: `lazycortex-specs` meets the canonical signal set above.
- *Run condition*: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get products --verbatim)` prints at least one key besides `_version`. No registered product → silent skip.
- *On invoke*, in this order:
  1. **Mechanical repairs (auto).** Resolve `<specs-cli>` (below), then run `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> doctor --apply)` — no question to the operator: every class it repairs has exactly one correct result, and the verb commits its own writes. It prints one JSON object, `{findings, applied, pending}`, each finding `{check, path, message, applied}`; exit 2 means a repair or the run failed, and a run failure prints `{error}` instead. Each finding with `applied: true` is one line under `### Applied` (`<check> | <path> — <message>`). Each finding with `applied: false` is a FAIL in the **Spec** subsection quoting its `message`, which carries the reason the repair did not land; its route is a re-run of the same verb once that reason is cleared. An `error` object is one FAIL naming it.
  2. **The audit.** Run `lazy-spec.audit` in all-products mode over the registered keys — doctor never raises the audit's own product question. Fold its findings into the same **Spec** subsection. The audit is read-only and has no fix mode: carry each finding's repair route from the audit's own `## Repair routes` table, which the operator runs.
  3. **Precedence-orphaned gates (ask).** A gate-precedence finding (a later gate true while an earlier one is false) has two valid repairs, so it is never repaired in step 1: list it under `### Fixes available` as an (ask) fix naming both routes the audit gives — turn the orphaned later gate off, or halt the asset — and apply only the one the operator picks in Phase 4.

**Resolve `<specs-cli>` once, before the first call.** It is the specs plugin's `bin/lazycortex-specs` file: `<root>/bin/lazycortex-specs`, where `<root>` is what `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" plugin-root lazycortex-specs)` prints; exit 1 with an `error:` line means the specs plugin is not installed, and 11l is skipped silently. Run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

**Resolve `<wiki-cli>` once, before the first call.** It is the wiki plugin's `bin/lazycortex-wiki` file: `<root>/bin/lazycortex-wiki`, where `<root>` is what `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" plugin-root lazycortex-wiki)` prints — the `$LAZYCORTEX_PLUGIN_DIRS` entry first, then the dev-vault sibling beside core's own tree, and last the install `~/.claude/plugins/installed_plugins.json` records for this repo or for the user; exit 1 with an `error:` line means the wiki plugin is not installed. Hold the absolute path and run every verb as `Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb> …)` — never as a bare command: the file carries no exec bit and no plugin `bin/` is on `PATH`.

**11m. Wiki coverage** → `lazy-wiki.audit`
- *Availability*: `lazycortex-wiki` meets the canonical signal set above.
- *Run condition*: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get wiki --key scopes)` prints at least one scope. No configured scope → silent skip.
- *On invoke*: run it over every configured scope (no `<scope-id>` argument). Fold findings into a **Wiki** subsection. The audit is read-only and has no fix mode: findings it tags `(fixable)` — the index and See-also ones (`orphan-topic`, `index-desync`, `see-also-path-base`, `broken-see-also`, `stale-gloss`) — are repaired by `Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor <scope-id> --apply)`; every other finding carries the hand-repair route the audit names with it.

**11n. JavaScript coverage** → `lazy-js.audit`
- *Availability*: `lazycortex-js` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into a **JavaScript** subsection.

**11o. HTML coverage** → `lazy-html.audit`
- *Availability*: `lazycortex-html` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into an **HTML** subsection.

**11p. Data-file coverage** → `lazy-data.audit`
- *Availability*: `lazycortex-data` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into a **Data** subsection.

**11q. Checks inside the daemon sandbox** — inline, via the core `sandbox-probe` and `error-list` verbs
- *Availability*: always — the probe and the error ledger are `lazycortex-core`'s own.
- *Run condition*: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-run-here --cwd "$PWD" check)` prints `run-here` — this checkout is the one the daemon runs its jobs in. Any other output → silent skip.
- *On invoke*, in this order:
  1. **Refused checks on record.** `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" error-list --state open --kind job_error)` prints the open job incidents as a JSON list; each row whose `cause` is `sandbox_denied` is one `[FAIL]` quoting its `expert`, `job_id` and `detail` (the detail names the refused paths): a job was blocked because the sandbox refused one of its checks.
  2. **The probe.** `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-probe --repo-root "$PWD")` runs every installed `cli/chk-<language>` and `cli/tst-<language>` command in one `claude -p` session confined exactly as an expert job, and prints `{repo, sandbox, spawn_error, timed_out, commands}`, one `{command, status, denied_paths, output_tail}` per command. It spends model tokens and runs every check and test suite. `sandbox: false` or empty `commands` → no finding. `spawn_error` → one `[FAIL]` quoting it. Each command with `status: denied` → one `[FAIL]` naming the command and every path of `denied_paths`; each `fail` → one `[WARN]` naming the command with its `output_tail`, labelled a failure of the check or tests themselves, not of the sandbox; each `not-run` → one `[WARN]` naming the command.
- *Repair route*, carried by each refused-path finding (`report-only` — doctor never writes a grant): a tool cache or a temporary file needs no grant, the plugin's wrapper must send it into the job's cache directory or `TMPDIR`, so the finding names that plugin's wrapper as defective; a project path (a key file, a tool config directory, a working directory outside the tree) goes into the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout, under `sandbox.filesystem.allowRead` for a path a job only reads and `allowWrite` for one it writes. A blocked job is continued or rebuilt by its pipeline once the cause is fixed.
- Fold every finding into a **Daemon sandbox** subsection.

**11r. Pilot coverage** → `lazy-pilot.audit`
- *Availability*: `lazycortex-pilot` meets the canonical signal set above.
- *Run condition*: same as availability — plugin installation / enablement is the opt-in.
- *On invoke*: fold audit findings into a **Pilot** subsection.

## Phase 4 — Present + fix + waive

Render in the existing format, with a new "Waived" tail section covering findings Phase 2.7 suppressed:

```markdown
## lazy-core.doctor -- Health Report

### Summary
- Checks run: N
- PASS: N | WARN: N | FAIL: N | Waived: N
- Resolution: mechanical N | selective N | report-only N

### Issues

#### [FAIL] (selective) Rules: openclaw.md is 25 KB (limit: 3 KB)
Reference material should be in .claude/agents/openclaw-config.md.
**Fix**: Run `/lazy-core.slim-context` to slim rules files.

#### [WARN] (mechanical) Memory: feedback_old_thing.md not in MEMORY.md index
File exists but has no index entry.
**Fix**: Add `- [old-thing](feedback_old_thing.md) — <description>` to MEMORY.md

(... one section per issue, followed by Guard and Logging subsections if delegated audits ran ...)

### Waived (<N>)
- <check_id> | <normalized_path> — waived <YYYY-MM-DD>, backend=<file|mcp>, location=<abs path or mcp memory-id>, reason="<reason>"
(omit the whole section when N == 0)

### Applied (<N>)
- <check_id> | <path> — <what changed, one line>
(omit the whole section when N == 0)

### Fixes available
- [ ] Fix 1: <description>
- [ ] Fix 2: <description>

Apply? [y/N]
```

Fixes split into two classes, marked per bullet below:

- **(auto)** — the correct result follows from what the check already read; there is no second defensible answer. Doctor writes it during the run and records one line under `### Applied`. No prompt, no diff preview. The write is small, in-file, and recoverable from git.
- **(ask)** — the fix encodes a decision the checks cannot derive (a rule's audience, whether a plugin should be enabled), or it deletes something. Doctor proposes and waits.

After the report, ask the user which of the **(ask)** fixes to apply, and apply only those. Then enter the **per-WARN waive loop** described in 4a below.

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Present + fix + waive; target `<repo>` (plus `$HOME/.claude/` for personal-scope findings)
- Found: the `### Fixes available` list above — <N> (ask) fixes, each naming its finding, path, and the write it would make; <N> (auto) fixes already under `### Applied`
- Why asking: each (ask) fix encodes a decision the checks cannot derive (a rule's audience, which servers to trust, whether to enable a plugin) or deletes something
- Answers: one option per (ask) fix — selecting it applies that fix now to the path in its bullet; `None` — nothing applied, the findings reappear next run. Not persisted; a declined fix is offered again (waive it in 4a to stop that).
AskUserQuestion: header "Apply fixes", question "Which of the <N> (ask) fixes listed above should doctor apply to `<repo>` now?", multi-select, one option per fix with the descriptions above.
```

Fixes available in-coordinator:

- Rules oversized (ask) → suggest running `/lazy-core.slim-context`; don't auto-slim here.
- Rule drift on an install-managed rule (auto) → restore the file from the owning plugin's shipped source. A plugin rule is not an editing surface: a project that needs different behaviour writes its own rule alongside it, so a divergence from the plugin source is stale content rather than a deliberate override, and preserving it means the consumer silently runs on a rule the plugin no longer ships. Identify install-managed status from the owning install skill's registry (`lazy-log.*` rules are owned by `/lazy-core.install`), never from the filename. Report which rules were restored so an operator who did mean to edit one sees it immediately.
- Orphan rule — a `.claude/rules/*.md` no installed plugin claims (ask) → report; deleting a file whose owner is simply not installed right now is not doctor's call.
- Missing rules frontmatter (mixed) → `description:` is derived from the rule body and written (auto). The scope key (`paths:` vs `always_loaded:`) is a separate decision — see the next bullet.
- Rule lacks scope AND waiver (ask) → ask the user, per rule, whether the rule is legitimately always-loaded. Context printed before each question: where — `/lazy-core.doctor · Phase 4`, target the rule file path; found — its frontmatter as read, with neither `paths:` nor `always_loaded:`; why asking — only the user knows the rule's true audience; answers — `Yes — always-loaded` adds `always_loaded: <reason>` (reason must be substantive — one line explaining *why* every turn needs it, not `true`), `No — scope to paths` adds a `paths:` block-list narrowing it to the folders where it applies; either persists in the file's frontmatter and is never re-asked. `header` "Rule scope"; `question` names the file: "Is `<rule path>` legitimately loaded on every turn, or should it be scoped to paths?". Show the proposed frontmatter diff before writing. Never auto-pick a scope — only the user knows the rule's true audience.
- Inline-array `paths:` shape (FAIL from `lazy-core.audit` rule-writing check 3) (auto) → in-place migration to canonical YAML block-list. Parse the existing `paths: ["a", "b", ...]` line, preserve all globs verbatim (including quote style), rewrite as a key on its own line followed by one `  - "<glob>"` per array element. No glob is added, dropped, or reworded, so the rule's scope is byte-equivalent before and after.
- Authoring rule without template reference (WARN from `lazy-core.audit` rule-writing check 9) (auto) → two-step scaffold. (1) Derive `<artifact-type>` from the rule filename (`*.writing.md` → strip `-writing`/`.writing` and pluralize as needed; e.g. `lazy-core.skill-writing.md` → `skill`), copy the matching base template (`<plugin>/templates/core/{rule,skill,agent}-template.md`) to `<plugin>/templates/<group>/<derived-name>-template.md`, with `<group>` = the plugin's primary namespace (`core` for `lazycortex-core`). (2) Prepend `**Template:** ${CLAUDE_PLUGIN_ROOT}/templates/<group>/<derived-name>-template.md — start here when creating a new <artifact-type>.` immediately after the rule's H1 + orientation paragraph, before the first `## ` section. Per `lazy-core.scaffold`. Both the derived name and the group follow from names already on disk; a maintainer who wants a different group renames the file afterwards.
- Missing mandatory routine protocol (auto): `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" add-protocols --routine <name> --ids <id>)` per finding. The routine and the protocol both come from the check's own table, and the union only appends — nothing the operator attached is touched.
- Memory index (auto): add missing entries, remove broken links; flag stale for review.
- Settings leakage (auto): move each misplaced key to the file the split in `rules/lazy-core.hygiene.md` assigns it.
- Permissions leakage into tracked `settings.json` (auto): move the entire `permissions.*` block (both `allow` and `ask` arrays) from tracked `settings.json` to the paired `settings.local.json`. Merge with any existing entries there, preserving order and deduplicating. Leave `enabledPlugins`, `hooks`, `env`, `enabledMcpjsonServers`, and similar enablement flags in the tracked file untouched. The destination is fixed by the hygiene split, and the permission set itself is unchanged by the move.
- Undeclared plugin marketplace (auto, only when the source resolved): add `<marketplace>` to `extraKnownMarketplaces` in the settings file that enables the plugin, copying the resolved block verbatim (`source`, plus `autoUpdate` when present — never `installLocation` / `lastUpdated` from `known_marketplaces.json`). Purely additive; touches nothing else in the file. When the source did not resolve, report only — inventing a marketplace source is the operator's call.
- Gitignore coverage (auto): append missing patterns under a dedicated language section.
- Path hygiene (auto): replace hardcoded paths with their relative or `$HOME`-anchored equivalents.
- Stale `enabledMcpjsonServers` entry naming a server no `.mcp.json` defines (auto): remove it.
- Plugin auto-update in the daemon checkout (auto) → once per run, `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" autoupdate-lock --repo-root "$PWD")`. Every job is a Claude Code session that updates plugins at start, and the daemon checkout gets new plugin versions only through rollout. The verb writes only when this checkout is the one `daemon.run_here` names for this host, and only into the gitignored `.claude/settings.local.json`: `env.DISABLE_AUTOUPDATER` `"1"`, no `env.FORCE_AUTOUPDATE_PLUGINS`, `autoUpdate: false` on every marketplace the tracked `.claude/settings.json` or the local file declares; every other key keeps its value and place. It prints `{status, path, changed, unfixable}`: `locked` → one line under `### Applied` listing `changed`; `unchanged` / `not-daemon-checkout` → nothing. A non-empty `unfixable` (the tracked `.claude/settings.json` sets `env.FORCE_AUTOUPDATE_PLUGINS`) → `[FAIL]` (report-only) `the tracked settings force plugin auto-update in the daemon checkout | .claude/settings.json`; removing it is the operator's. Exit 1 → `[FAIL]` (report-only) with the printed `error`; the file was left as it was. Nothing to commit: the file is gitignored.
- MCP enablement (ask): either set `enableAllProjectMcpServers: true` in global settings or add `enabledMcpjsonServers` to project settings — which servers this project trusts is the operator's call.
- MCP tools not whitelisted (ask): invoke `lazy-guard.allow-mcp <server>` for each confirmed finding — do NOT write `permissions.allow` directly from doctor. `allow-mcp` owns scope-routing, dedup, and cross-scope cleanup; reusing it keeps both skills consistent.
- Agents / skills / CLAUDE.md / hook scripts — report only, never auto-edit. The one carve-out is the `description:` frontmatter line, via the rewrite above; every other byte of a skill or agent stays report-only.
- Plugin dependency warnings (ask) — report only; fixing requires enabling the missing plugin in `settings.json` (user's decision) or editing the declaring plugin's manifest.
- Plugin outdated (Phase 2.5) (auto) → run `Bash(claude plugin update <name>)` and record the version delta under `### Applied`. The update itself is mechanical — the marketplace decides the target version, not doctor. What doctor cannot finish is the tail: the CLI applies the new files only after a session restart, and a MINOR bump means `/<namespace>.install` has to run against those new files, i.e. after the restart. So every applied update also emits a report line naming both follow-ups. In release mode, Phase 2.6 suppresses content findings on this plugin's owned rules — the suppression counter is surfaced so the user knows to re-run after upgrading.

### Loop runtime fix offers

These seven fix offers are conditional on findings from Phase 3 § 11f. Each is offered via `AskUserQuestion` only when the corresponding finding is present in the Loop runtime subsection.

**Fix L1 — Daemon stalled** (trigger: D10 WARN "runtime daemon appears stale")

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Fix L1 Daemon stalled; target: the supervisor unit of `<repo>`
- Found: D10 — no runtime log activity in the last <N>s (last seen: <timestamp or 'never'>); pgrep / supervisor state: <detail>
- Why asking: a restart interrupts any job the daemon may still be running
- Answers: `Restart via supervisor` — restart now, without a password whichever way the daemon starts, liveness re-probed, reported `restarted` or `restart-attempted`; `Skip` — untouched, D10 reappears next run. Not persisted.
AskUserQuestion: header "Restart daemon", question "The runtime daemon of `<repo>` is stalled — no log activity in the last <N>s (last seen: <timestamp or 'never'>). Restart it via the supervisor?", options `Restart via supervisor` / `Skip` with the descriptions above.
```

On Restart:
1. `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-unit restart --repo-root "$PWD")`. The verb finds the unit itself, started at login or at boot, and prints one JSON line. Exit 1 → print `reason` verbatim and report `restart-attempted`; a `sudo` command named in it is the operator's to run.
2. Verify: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" daemon-unit status --repo-root "$PWD")`. `state` `running` → report `restarted`; anything else → `restart-attempted`.

**Fix L2 — Stale orphan jobs** (trigger: D8 WARN "orphan job directory")

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Fix L2 Stale orphan jobs; target `.jobs/` of `<repo>`
- Found: D8 — <N> job director(y/ies) `<comma-joined .jobs/<expert>/ paths>` for experts no longer in `lazy.settings.json[experts]`
- Why asking: deletion is irreversible and the directories may still hold job output
- Answers: `Delete all` — each listed directory removed now, one report line per directory; `Keep` — untouched, D8 reappears next run. Not persisted.
AskUserQuestion: header "Delete orphan jobs", question "Found <N> orphan job director(y/ies) under `.jobs/` of `<repo>` for experts no longer in `lazy.settings.json[experts]` (<comma-joined paths>). Delete them?", options `Delete all` / `Keep` with the descriptions above.
```

On Delete: for each orphan job dir identified in D8, run:
```
Bash(rm -rf '.jobs/<expert>')
```
Report one line per deleted directory: `deleted: .jobs/<expert>/`.

**Fix L3 — Routine command refused** (trigger: FAIL "routine <name> command refused")

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Fix L3 Routine command refused; target `.claude/lazy.settings.json[routines.<name>]` of `<repo>`
- Found: routine `<name>` does not run — <the validator's message verbatim>
- Why asking: unregistering deletes the routine entry, and the command may be the operator's own or belong to a plugin that waits for an update
- Answers: `Unregister` — `routine-unregister` removes the entry now; `Keep — I'll fix it` — untouched, the finding reappears next run; the ways to fix it are in `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.routine-commands.md` § 6. Not persisted.
AskUserQuestion: header "Unregister routine", question "Routine `<name>` of `<repo>` does not run, because no installed plugin declared its command `<command>` and it is not in your local settings file. Unregister the routine?", options `Unregister` / `Keep — I'll fix it` with the descriptions above.
```

On Unregister:
```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" routine-unregister '<name>')
```
The verb prints `unregistered`. Report: `unregistered routine: <name>`. If the call fails (non-zero exit, e.g. settings file not writable), surface its error text as a FAIL finding and skip the write.

Offer Fix L3 per-routine when multiple routines are refused — one `AskUserQuestion` per routine, each filling the block from that routine. Do not batch them silently.

**Fix L4 — External directory broken** (trigger: D11 FAIL, status `missing` / `dangling` / `wrong_target`)

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Fix L4 External directory broken; target `external_dirs.paths` of `<repo>`
- Found: D11 — <N> declared external director(y/ies) do not resolve in this checkout: <path: missing | dangling | wrong_target, …>; `external_dirs.root` = `<root>`
- Why asking: re-linking rewrites symlinks inside the checkout
- Answers: `Re-link` — `external_dirs.apply` recreates each symlink from `external_dirs.root` now, one report line per path; `Skip` — untouched, D11 reappears next run. Not persisted.
AskUserQuestion: header "Re-link external dirs", question "<N> declared external director(y/ies) of `<repo>` do not resolve in this checkout (<comma-joined paths>). Re-link them from `external_dirs.root`?", options `Re-link` / `Skip` with the descriptions above.
```

On Re-link:
```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" external-dirs apply)
```
The verb prints JSON rows `{path, status, action}`. Report one line per row as `<path>: <action>`. `not_a_symlink` and `source_missing` rows are never offered here — real content and an absent source are reported only.

**Fix L5 — Shared inbox** (trigger: D12 FAIL `inbox_collision`)

Report only, no fix offer: print the conflicting `other_repo` and state that one of the two projects must stop naming a checkout on this host in its `daemon.run_here`. Doctor does not choose which checkout drives a shared inbox.

**Fix L6 — `daemon.git` unconfigured** (trigger: D3 FAIL "daemon.git is null" or "daemon.git missing required field base_branch")

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Fix L6 `daemon.git` unconfigured; target `.claude/lazy.settings.json[daemon.git]` of `<repo>`
- Found: D3 — `daemon.git` is <null | missing `base_branch`>; derived values: `base_branch` = `<current branch>`, `remote_sync` = <`pull_push` (origin exists) | omitted (no origin)>
- Why asking: the block decides which branch routine commits ride and whether they sync with origin
- Answers: `Derive` — `bootstrap_daemon_git` writes the derived block now (receipt `seeded` / `kept-local` / `skipped-no-branch`); never re-asked once the block has content; `Skip` — untouched, routine commits stay in this checkout, D3 reappears next run
AskUserQuestion: header "Seed daemon.git", question "`daemon.git` of `<repo>` carries no `base_branch`, so routine commits ride no branch and never sync with origin — they stay in this checkout. Derive the block from this checkout (`base_branch` = `<branch>`, `remote_sync` = `<value>`)?", options `Derive` / `Skip` with the descriptions above.
```

The derived values are shown in the context block and the question before the write: `base_branch` = the current branch, `remote_sync` = `pull_push` when an `origin` remote exists (omitted otherwise).

On Derive:
```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" install-phase daemon-git)
```
Report the receipt verbatim: `seeded`, `kept-local`, or `skipped-no-branch`. `kept-local` here means the block acquired content between the scan and the fix — re-run the audit rather than writing again.

**Fix L7 — Sandbox scope misses a location its sources grant** (trigger: D13 FAIL / WARN)

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4 — Fix L7 Sandbox scope; target the gitignored sandbox-scope state of `<repo>`
- Found: D13 — <N> location(s) a rebuild of the expert-spawn sandbox grants are not recorded in it: <comma-joined paths>; and/or <M> declared sandbox key(s) the file does not record as declared: <comma-joined keys>
- Why asking: confined spawns fail every write there with `Operation not permitted`; recording widens where spawned experts may write
- Answers: `Record` — `sandbox_scope.sync` rebuilds the file from its sources now (receipt `changed=… added_write=… removed_write=…`), dropping every recorded entry no source names, nothing to commit; `Skip` — untouched, D13 reappears next run, and the expert pump rebuilds the file anyway before the next job
AskUserQuestion: header "Record sandbox paths", question "The expert-spawn sandbox of `<repo>` does not record <N> location(s) its sources grant (<comma-joined paths>). Confined spawns fail every write there with `Operation not permitted`. Rebuild it?", options `Record` / `Skip` with the descriptions above.
```

On Record:
```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" sandbox-sync --repo-root "$PWD")
```
The verb prints JSON `{path, present, enabled, added_read, added_write, removed_read, removed_write, closed_links, changed}`; report the receipt as `changed=<changed> added_write=<added_write> removed_write=<removed_write>` from those fields. The file is gitignored daemon state, so there is nothing to commit. The sync rebuilds both allowlists from their sources — the repo root and the daemon write root `${XDG_CACHE_HOME:-~/.cache}/lazy-runtime/<checkout name>/` (read and write), on macOS the host's per-user temporary directory (read and write), the plugin cache `~/.claude/plugins/cache/lazycortex` (read), the paths the local-overlay settings `sandbox.filesystem.allowRead` / `allowWrite` declare, and the external directories `external_dirs.confirmed` names there (read and write) — and lays the rest of the local overlay's `sandbox` section over the file, the switches `enabled` and `allowUnsandboxedCommands` `true` and `false` when it sets none. Every other recorded entry is dropped (reported as `removed_read` / `removed_write`); a `sandbox` section in the tracked settings is ignored whole, and the two local settings files of the checkout and the sandbox file itself stay in `denyWrite`. When `removed_*` names a path a job still needs, tell the operator where it belongs: the local overlay of the daemon's checkout, `sandbox.filesystem.allowRead` for a path a job only reads (a key file), `allowWrite` for one it writes (a working directory, a tool config directory); tool caches need no entry, the plugins' wrappers send them to the write root.

**Fix L8 — Directory closed to jobs** (trigger: D13 FAIL on a `closed_links` item of kind `external_dir` or `named_link`)

Report only, no fix offer: print the finding's path, target and remedy verbatim, and state that every job working in that directory fails until the operator runs the command in the checkout the daemon runs from. Never run `external-dirs confirm` and never write the target into `sandbox.filesystem.allowWrite`: a job can declare the directory or redirect the link, so a grant taken from what is on disk would let a job choose what the next one may write.

For any finding surfaced by a delegated audit (Guard / Logging), direct the user to run that sibling skill for fixes. Doctor never auto-fixes issues owned by sibling audits.

### 4a. Per-WARN waive loop

After the fix batch is applied (or declined), iterate the remaining `WARN` findings — i.e. every WARN that was not auto-fixed and not already suppressed by Phase 2.7. `FAIL` findings are **never** offered a waive option.

For each remaining WARN, one question per finding. Each iteration fills the block from that finding:

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4a — Per-WARN waive loop; target `<finding path>` (scope `<project | personal | ambiguous>`)
- Found: `[WARN] <finding title>` — <detail line>; `check_id` `<check_id>`; not auto-fixable, not previously waived
- Why asking: only the operator knows whether this WARN is accepted state or something to fix later
- Answers: `Skip for now` — no persistent effect; the finding reappears on the next doctor run; `Waive permanently` — opens the permanence confirmation below, then writes a waiver to `<resolved backend + location>` that suppresses this fingerprint on every later run
AskUserQuestion: header "Waive finding", question "`<finding title>` at `<finding path>` — skip it for now, or waive it permanently?", options `Skip for now` (default-recommended — safest) / `Waive permanently` with the descriptions above.
```

If the user picks **Waive permanently**, a second `AskUserQuestion`:

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4a — permanence confirmation; target `<resolved backend + location>`
- Found: waiver record to write — `check_id` `<check_id>`, `normalized_path` `<normalized_path>`, `detail_hash` `<detail_hash>`, reason "<finding title> — accepted permanently on <YYYY-MM-DD>"
- Why asking: the write persists across sessions and hides the finding from every later run
- Answers: `Confirm permanent waiver` — writes to the resolved backend now; undone only by deleting the file / memory entry; `Cancel — treat as a skip` — no write; the finding reappears next run
AskUserQuestion: header "Confirm waiver", question "Write a permanent waiver for `<finding title>` (`<check_id>` | `<normalized_path>`) to `<resolved backend + location>`? Future doctor runs will suppress this finding. This is not a temporary skip — the waiver persists across sessions.", options with the descriptions above.
```

If the finding's `scope` is `ambiguous`, insert a **storage-choice** question between the permanence confirmation and the write:

```
Context (print before asking):
- Where: /lazy-core.doctor · Phase 4a — storage choice; target `<check_id>` | `<normalized_path>`
- Found: the finding's path spans both scopes (<e.g. a global hook referencing a project path>), so no single waiver store follows from it
- Why asking: the store decides whether the waiver applies to this repo only or to every project on this machine
- Answers: `Save under this project` — `$HOME/.claude/projects/<slug>/memory/doctor.waivers/` (project scope); `Save for all projects on this machine` — `$HOME/.claude/memory/doctor.waivers/` (personal scope). Persisted with the waiver; never re-asked for this fingerprint.
AskUserQuestion: header "Waiver scope", question "Store the waiver for `<finding title>` under this project (`<repo>`) or for all projects on this machine?", options `Save under this project` (default-recommended — smaller blast radius, easy to revert by deleting the file) / `Save for all projects on this machine` with the descriptions above.
```

On confirmation, resolve the backend via the Phase 2.7a priority ladder using the finding's `scope`:

- **File-based (preferred)** — `Bash(mkdir -p <doctor.waivers-dir>)` in one step, then the `Write` tool in a separate step (never chained; per `lazy-log.logging`) to create `<doctor.waivers-dir>/<check_id>__<detail_hash>.md` with the frontmatter from Phase 2.7d.
- **MCP fallback (only if discovered and the user opted in)** — call the discovered `retain`-shaped tool with the payload from Phase 2.7d. The skill reads the discovered tool name from the runtime tool list — no specific server name is written here.

**Reachability fallback.** If the preferred backend write fails (filesystem error, permission denied, MCP tool error), retry via the next backend in the Phase 2.7a ladder and append a one-line note to the report: `note: <X> unreachable, waiver saved to <Y>`. If every backend for the resolved scope fails, downgrade the "Waive permanently" option to "Skip for now" with a visible warning and write nothing.

**No free-text reason is solicited by default.** The waiver stores the finding's own short title + date, which is enough for future recall to explain itself. If the user wants to record a reason, they can supply it via the `AskUserQuestion` "Other" field on the permanence prompt — whatever they type becomes the `reason` field.

**Un-waiving is out of scope for this skill.** To remove a waiver the user deletes the file (for file-based) or deletes the memory entry via their existing memory tooling (for MCP-backed). On the next doctor run, the finding reappears in the main WARN list.

## Failure modes

- **Fix L1 fails with "is not loaded" or "Unit not found"** — no supervisor unit is installed or loaded for this checkout → run `/lazy-core.daemon-setup` in the checkout that drives the daemon.
- **Fix L1 liveness probe still stale after restart** — the daemon started but hasn't written a JSONL log line yet (can take up to one polling interval). Wait `polling_interval_sec` seconds, then re-run `/lazy-core.doctor` to confirm.
- **Fix L2 fails with "Permission denied" on rmtree** — the job directory has restricted permissions (e.g. created by a different user or process). Doctor surfaces the error; the user must remove the directory manually.
- **Fix L3 "unregister_routine" raises "settings file not writable"** — `.claude/lazy.settings.json` is read-only or the process lacks write permission → fix file permissions, then re-run `/lazy-core.doctor`.
- **Fix L3 offered but routine reappears on next doctor run** — the settings write completed but the installed plugin's default-routines bootstrap re-added the entry. Re-run `/lazy-core.install` with the `skip expert-pump routine` option, or add the routine to a local exclusion list in `lazy.settings.json`.
- **Phase 3 § 11f skipped unexpectedly** — neither a non-empty `experts` section nor a non-empty `external_dirs.paths` list was found in `lazy.settings.json`. If expert runtime is configured but the file is in a non-standard location, run `/lazy-core.audit` directly to surface Agent D findings without the skip guard.
