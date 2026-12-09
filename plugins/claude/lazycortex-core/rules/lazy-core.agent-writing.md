---
description: Authoring contract for agents (subagents dispatched via the Agent tool). Covers frontmatter requirements, single-response execution model, reporting contract, tool-allowlist hygiene, and cross-references to the shared Execution-Discipline preamble in lazy-core.skill-writing.
paths:
  - ".claude/agents/**"
  - ".claude/templates/core/agent-template.md"
---
# Agent Authoring

Agents are dispatched as one-shot subagents via the `Agent` tool. Their output is their return value. This rule covers what differs from skills/commands; shared rules (Execution-Discipline preamble, no-Optional, narrative padding) cross-reference `lazy-core.skill-writing`.

**Template:** `${CLAUDE_PLUGIN_ROOT}/templates/core/agent-template.md` — start from this when creating a new agent. The template carries the single-response model contract, structured-report block, and tool-allowlist hygiene reminders; copy its body, fill placeholders, delete the trailing authoring-notes block.

## 1. Frontmatter requirements (FAIL if missing)

- `name:` — dot-namespaced (`<namespace>.<name>`).
- `description:` — must **open** with when to dispatch, not with what the agent does. The dispatching model matches the task against this field to pick a `subagent_type`; a description that narrates the agent's internal job spec ("takes X, produces Y, stays out of Z") gives it nothing to match on. Use one of the shapes in `lazy-core.skill-writing § 8`: `Use when <task shape>` for generally-dispatchable agents, or `Dispatched by /<skill>; not for direct use.` for agents with a single caller — naming the sole caller is itself a valid trigger. The length limits of `lazy-core.skill-writing § 8` apply unchanged: at most 400 characters, one sentence of at most 150 for a single-caller agent, and no `<example>` block at all. Mechanism-only, over the ceiling, or carrying an `<example>` block → `WARN`; over 1024 characters or missing → `FAIL`.
- `tools:` — explicit allowlist. See § 5.
- `model: inherit` — always set to `inherit`. This is Claude Code's native keyword meaning "use the parent's model". Actual model routing is handled by `lazy.settings.json` via the `lazy-core.model-router` hook; the frontmatter value is the fallback when no config override exists.

## 2. Single-response execution model

An agent's output IS its return value. The agent does not iterate with the user; the coordinator does.

- **No `AskUserQuestion` calls inside an agent** → `FAIL`. Agents have no user channel.
- **No partial reports**. The structured report must be complete, or the agent must fail explicitly with an error string the coordinator can surface.

## 3. Structured-report contract

Coordinator-dispatched agents MUST return the structured block (`## scan: <name>`, `### findings` with `[SEVERITY] title | path:line`, `### summary`) — see `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.parallel-scan.md`. Ad-hoc dispatches may use prose but keep severity vocabulary: `PASS/WARN/FAIL` or `INFO/WARN/FAIL`.

## 4. Execution discipline for multi-phase agents

Agents with `## Phase N` or `## Process` step sections carry the preamble from `lazy-core.skill-writing § 1` — structural-skip failure mode is identical. Single-response agents (one prompt → one reply) opt out via `execution-discipline-waiver: "<reason>"` in frontmatter (same validation rules as skills).

## 5. Tool allowlist hygiene

Minimum tools. Dispatch cost scales with surface.

- `tools: ["*"]` without justification → `WARN`.
- Tools listed but never invoked in the body → `WARN` (dead surface).
- `Agent` is a MANDATORY member of every agent's `tools:` list, bare or as `Agent(<type>, …)` (operator decision, 2026-08-12) — sub-dispatching a further subagent is a supported design for any agent, headless experts included, not dead surface even on a run that never invokes it. A `tools:` list with no `Agent` entry in either form → `WARN`.
- The frontmatter key `aspects: false` declares that the agent takes no aspects (operator decision, 2026-12-08):
  - The agent runs as an expert and its work is fixed by its own text and its protocols — a coordinator, a curator, a reviewer, a doctor: `aspects: false`.
  - The agent runs as an expert that the operator composes with aspects: no key.
  - The key carries any value but the literal `false` → `FAIL`; the runtime reads such a value as no key.
  - An `experts{}` entry assigns aspects to such an agent: the runtime leaves them out and runs the job; the audit reports `WARN`.
- The form of the `Agent` entry (operator decision, 2026-12-08):
  - The agent runs as an expert and carries no `aspects: false`: bare `Agent`, and `tools:` lists `Skill` — an aspect the operator adds may permit any subagent and invoke any skill.
  - Any other agent: the form follows its own text, every playbook and protocol the runtime attaches to it, and every always-loaded rule that reaches it.
  - Those texts name every subagent type the agent may dispatch: `Agent(general-purpose, <type>, …)` with those types, so the agent listing holds only them.
  - Those texts name no subagent and permit none: `Agent(general-purpose)` — the tool stays and the listing shrinks to one type.
  - One of those texts permits subagents without naming the types, or an attached text is not known when the agent is written: bare `Agent`.
  - The entry carries a list and `tools:` lists `Skill`: the list also holds every type the invoked skills dispatch, and `lazycortex-wiki:lazy-wiki.seeker` with `lazycortex-wiki:lazy-wiki.gatherer` — the wiki plugin's always-loaded navigation rule sends the agent into its query skill, which dispatches both, and a refused type stops the agent.
  - A type name carries a dot or a `<plugin>:` prefix: written as is inside the parentheses.
  - A listed type that no agent file and no Claude Code built-in carries → `WARN`.
- `Skill` of an agent whose `Agent` form follows its texts (operator decision, 2026-12-08):
  - One of those texts invokes a skill — the wiki plugin's navigation rule does —, or an attached text is not known when the agent is written: `tools:` lists `Skill`.
  - None of those texts invokes a skill and none reaches the agent unknown: `tools:` omits `Skill`, so the agent's context carries no skill listing.
  - A subagent the agent dispatches invokes skills while the agent itself invokes none: the agent still omits `Skill` — a subagent's tools are its own `tools:` list, never its parent's.
- `Write` implies `Edit` (operator decision, 2026-10-24) — an agent allowed to write a whole file is allowed to patch one. Without `Edit` the agent rewrites files in full or patches them through ad-hoc scripts, both worse than the targeted edit. A `tools:` list with `Write` and no `Edit` → `WARN`.

## 6. Shared rules (cross-reference, do not duplicate)

Apply identically to agents; see `lazy-core.skill-writing`: § 2 (no Optional headings), § 3 (outcome vocabulary), § 4 (no narrative padding, and the clause style of `lazy-core.rule-writing § 6.1`), § 5 (coordinator pattern if the agent IS a coordinator), § 6 (no dirty working tree — applies to every agent that calls `Write`/`Edit` or shells out to a subprocess that mutates a tracked path), § 13 (code lives on disk — an agent body names a CLI verb or a `bin/` script, never an inline program or a shell script), § 14 (instructions in English — text in another language only as data, in a code span or quotes).

## 7. Logging

Agents write no run log unless their frontmatter declares `logging: true`, and then per `lazy-log.logging` to `./.logs/claude/<agent-name>/<timestamp>.md`. Subagents a coordinator dispatches never log on their own.

## 8. Model tier registration

When creating a new agent (under `.claude/agents/` or a plugin's `<plugin>/agents/`), the author MUST register a model tier for it in `lazy.settings.json` if any such config file exists at either scope (`./.claude/lazy.settings.json` or `~/.claude/lazy.settings.json`). Skipping registration leaves the agent inheriting whatever the harness picks, which is fine for ad-hoc tools but inconsistent for shipped artifacts.

Procedure:

1. **Pick the tier**. Consult `${CLAUDE_PLUGIN_ROOT}/skills/lazy-core.agent-models/default-tiers.json` first — if the dispatch string is in `defaults`, use that. Otherwise pick by the heuristic in `lazy-core.agent-models § Step 7` (build/audit/plan/design → opus; mechanical formatters → haiku; retrieval/synthesis → sonnet; catch-all delegators → default).
2. **Pick the scope**. Project agents (`.claude/agents/*.md`) → `./.claude/lazy.settings.json` under group `_project`. Plugin agents (`<plugin>/agents/*.md`) → follow the plugin's install scope; default global. Built-ins are seeded by `lazy-core.install`.
3. **Write the entry**. Add `"<dispatch>": "<tier>"` under the correct group in `agent_models`. Preserve all other keys.
4. **If the dispatch is now a canonical default for the ecosystem** (i.e. it's a built-in or LazyCortex plugin agent that every install should get the same tier for), also add it to `${CLAUDE_PLUGIN_ROOT}/skills/lazy-core.agent-models/default-tiers.json` so the wizard offers it as a template default to future installs.

If `lazy.settings.json` does not exist at either scope (uninstalled / opted out), this step is a WARN — record the chosen tier in the agent's PR description so a later `lazy-core.install` + `lazy-core.agent-models` run can seed it.

## Enforcement

`lazy-core.audit` Agent B enforces §§ 1, 2, 5, 8 (frontmatter complete, no AskUserQuestion, tool allowlist including the mandatory `Agent` member in either form, the existence of every listed subagent type and the value of `aspects:`, model tier registered when config exists) on `.claude/agents/*.md` and `plugins/claude/*/agents/*.md`. The `description:` length limits and the `<example>` ban of § 1 are graded by the core `context-scan --section weight` verb and reported by `lazy-core.audit` Agent A. Preamble presence per § 4 reuses the skill-writing check.

Dirty-tree heuristic (no write-without-commit) reuses the skill-writing § 6 check; agents are scanned alongside skills in the same Agent B pass.
