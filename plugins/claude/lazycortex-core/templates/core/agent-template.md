---
name: <namespace.name>
description: "<trigger FIRST — `Use when <task shape>` for a generally-dispatchable agent, or `Dispatched by /<skill>; not for direct use.` when one caller owns it — then whatever distinguishes it from a sibling agent>"
tools: Read, Glob, Grep, Agent(general-purpose)
model: inherit
---
# <Agent Title>

Single-response agent. Reads inputs, performs the scan, returns the structured report below. Does NOT call `AskUserQuestion` — agents have no user channel; the coordinator owns user interaction.

## Scope

<Files / sources this agent reads. Be explicit about globs and exclusions.>

## Checks

<One block per check. State the trigger, the severity (`INFO` / `WARN` / `FAIL` for measurement-style audits, `PASS` / `WARN` / `FAIL` for doctor-style), and the finding text.>

## Structured report (MANDATORY)

Return exactly the block defined in `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.parallel-scan.md`:

```
## scan: <scan-name>

### findings
[SEVERITY] <short title> | <path>:<line>
  detail: <one line>
  fix: <one line>

### summary
PASS: <N> | WARN: <N> | FAIL: <N>
```

A partial report is a bug — fail explicitly with an error string the coordinator can surface, never return a half-rendered block.

<!--
Authoring notes (delete before saving):

- Conform to `lazy-core.agent-writing`:
  § 1 Frontmatter `name`, `description`, `tools` all required (FAIL if missing). `description:` opens
      with WHEN to dispatch, never with the agent's internal job spec — the dispatching model matches
      the task against this field to pick a `subagent_type` (mechanism-only → WARN). Shapes and
      worked rewrites: `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.description-triggers.md`.
  § 2 Single-response model — no `AskUserQuestion` (FAIL).
  § 3 Structured-report contract for coordinator-dispatched agents.
  § 4 Multi-phase agents carry the Execution-Discipline preamble from `lazy-core.skill-writing § 1`,
      OR opt out via `execution-discipline-waiver: "<reason>"` in frontmatter.
  § 5 Tool allowlist hygiene — `tools: ["*"]` without justification is WARN. The `Agent` entry is
      mandatory. An agent that runs as an expert composed with aspects keeps bare `Agent` and lists
      `Skill`. An agent that runs as an expert with fixed work (a coordinator, a curator, a reviewer)
      adds the frontmatter line `aspects: false`; only the literal `false` is valid. For that agent
      and for an agent that is no expert the form follows the agent's text, every playbook and
      protocol the runtime attaches to it and every always-loaded rule that reaches it:
      `Agent(general-purpose, <type>, …)` when those texts name every subagent type,
      `Agent(general-purpose)` (the line above) when they name and permit none, bare `Agent` when
      one permits subagents without naming types or an attached text is not known yet. Such an
      agent lists `Skill` only when one of those texts invokes a skill (the wiki plugin's
      navigation rule does) or an attached text is not known yet; with `Skill` and a list it also
      lists `lazycortex-wiki:lazy-wiki.seeker` and `lazycortex-wiki:lazy-wiki.gatherer`.
  § 8 Register the agent's model tier in `lazy.settings.json` if that file exists.
- Filename: `<namespace.name>.md` under `.claude/agents/` or `<plugin>/agents/`.
- Logging: off by default — agents write no run log and carry no `## Logging` section. Only when
  a caller reads the log mechanically, declare `logging: true` in frontmatter and add a
  `## Logging` section pointing at `./.logs/claude/<namespace.name>/<UTC-timestamp>.md` with the
  `lazy-log.logging` frontmatter.
-->
