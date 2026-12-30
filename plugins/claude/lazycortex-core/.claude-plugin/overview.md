## Why this plugin

Claude Code configurations drift fast. Rule files bloat. `settings.json` accumulates one-off permissions. New MCP servers each demand another round of allow prompts. And if the repo ever becomes public, the secrets and internal paths nobody was looking for are the things that ship.

`lazycortex-core` is the opinionated hygiene and runtime layer for Claude Code projects. It tells you what is actually loading into context, slims what is oversized, flags what is risky before the commit, and classifies new MCP servers in one step.

It also gives you an **asynchronous team**. You dispatch a job to a named expert (designer, developer, reviewer, or your own role) and keep working in the main session; a per-repo serial daemon drains the queue in the background, each expert gets a clean working tree without contention, and you collect the result later when it is ready. Routines work the same way for periodic checks. Every other lazycortex plugin assumes this one is installed.

## Who it's for

- **Claude Code users** who want to see — and shrink — their startup context footprint.
- **Maintainers of public-facing repos** who need a deterministic pre-commit check for secrets, PII, and internal paths.
- **Teams adopting MCP** who are tired of per-tool allow prompts.
- **Plugin authors** who need a consistent rules + settings + runtime baseline across their own plugins.

## Blocks

- **install-and-audit** — Bootstrap and verify the lazycortex-core plugin in your project. Covers what `/lazy-core.install` drops (rules, authoring templates, the `lazy.settings.json` scaffold, the per-repo expert runtime) and `/lazy-core.daemon-setup`, the rarely-run skill that gives a project a background daemon (supervisor unit, `daemon.run_here`, metrics endpoint), and the deeper checks `/lazy-core.audit`, `/lazy-core.doctor`, and `/lazy-core.slim-context` perform. Plus `/lazy-core.setup`, the meta-installer that chains every enabled plugin's install with core's first and the rest alphabetically, and the non-interactive maintenance pair for cross-project rollout loops: the `lazy-core.autosetup` agent re-runs the install chain for one repo without questions, and `lazy-core.autocheckup` applies only mechanically derivable fixes from the checkup passes. Members: lazy-core.install, lazy-core.audit, lazy-core.doctor, lazy-core.slim-context, lazy-core.setup, lazy-core.autosetup, lazy-core.autocheckup, lazy-core.daemon-setup.
- **guardian** — Public-repo guardrails and MCP permission management. Blocks secrets in every commit Claude Code makes (always-on `lazy-guard.secrets` hook) and catches PII and internal paths before they ship; classifies new MCP servers' tools so consumers stop drowning in allow prompts. Members: lazy-repo.mark-public, lazy-guard.check-public, lazy-guard.allow-mcp.
- **runtime** — Per-repo serial daemon that drives the async team. Routines and expert jobs run in order without contending over the working tree; the recovery skill restores the daemon after a halt, and the preflight skill validates that a routine's expert is actually launchable (config + MCP servers) before it runs live. A rate-limit guard pauses a project's spawns while the subscription window is closed or spent to the project's own threshold, and the daemon-authoring skill teaches new standalone daemons to ride the subscription guard, at a fixed 97 percent, via the `lazy-claude` wrapper. Members: lazy-routine.register, lazy-routine.unregister, lazy-runtime.recover, lazy-runtime.preflight, lazy-runtime.tick, lazy-core.daemon-authoring, lazy-core.runtime-schema, lazy-core.routine-types-schema, lazy-core.state-schema, lazy-core.expert-runtime-schema, lazy-core.metrics-schema.
- **experts** — An async team of named experts. Dispatch jobs to specialized workers, keep the main session free, and collect results later. Each expert is a role configured at install time with its own prompt and tools; the runtime daemon drains the queue without holding up the caller. Members: lazy-expert.dispatch-job, lazy-expert.collect-job, lazy-expert.cancel-job, lazy-expert.list-jobs.
- **memory** — Per-expert long-term memory under `.memory/<expert>/`, tracked in git. Persona-marked experts grow over runs: they consult notes before primary work, write new notes via `lazy-memory.write` as a side-effect of jobs, and consolidate via `kind=reflect` passes. Members: lazy-memory.write, lazy-memory.index, lazy-memory.reflect, lazy-memory.mark-persona.
- **agent-models** — Per-agent Claude model tier routing. The wizard fills in haiku/sonnet/opus tiers for every dispatchable agent in your vault; the `lazy-core.model-router` PreToolUse hook injects the configured tier on every `Agent` call that names no model of its own so cheap-by-default works without per-agent flags. The provider registry extends the same four-tier map past Anthropic: `/lazy-core.providers` records named LLM endpoints — base URL, token variable, model per tier — in the machine-local settings overlay, and an expert job spawns against whichever one its `provider` field names. Members: lazy-core.agent-models, lazy-core.providers.
- **git-coordination** — Coordinated git staging across hooks and skills: by default a git guard hook requires commits to name their paths, and with `pathspec_enabled: false` it uses a per-repo staging lock instead. Inspect who currently holds the lock and break it manually when the auto-break heuristics don't apply. Members: lazy-core.git-status, lazy-core.git-unlock.
- **change-history** — Run-log housekeeping and change-history access. Classifies and prunes `.logs/claude/` run-log directories against the live skill/agent/command name set; answers "why was X changed?" / "when did we touch Y?" across `.logs/`, git log, and memory; drafts user-facing changelog bullets. Members: lazy-log.clean, lazy-log.recall, lazy-log.timeline, lazy-log.summary, lazy-log.bullets.

## Walkthroughs

- **make-repo-public** — Make a repo public safely and keep it audited. Path: lazy-repo.mark-public (audit, fix, write `.guard-public.json`, optional GitHub-visibility flip) → ongoing `/lazy-guard.check-public` runs (the pre-commit hook then activates automatically on every commit Claude Code makes).
- **setup-runtime** — Bootstrap the per-repo serial daemon so the async team has an executor. Path: lazy-core.install (expert runtime) → lazy-core.daemon-setup (daemon gates + supervisor unit) → the supervisor starts the daemon → first `/lazy-runtime.recover` if the tree halts.
- **setup-routine** — Register a custom periodic routine with the runtime daemon and remove it cleanly when no longer needed. Path: lazy-routine.register → daemon picks it up on the next cycle → lazy-routine.unregister.
- **setup-expert** — Add a named expert to your async team and dispatch your first job. Path: lazy-core.install (expert registration) → lazy-expert.dispatch-job → lazy-expert.list-jobs → lazy-expert.collect-job.
- **add-memory-to-expert** — Opt an existing expert into the memory subsystem and run the first reflect pass. Path: lazy-memory.mark-persona → first few dispatches, in which the expert writes its first `.memory/<expert>/*.md` notes via lazy-memory.write → lazy-memory.reflect → expert consolidates those notes.

## Requirements

- **Claude Code** with plugin support.
- **git** — the public-repo flow and most hooks assume a git repo.
- **Python 3** — bundled hook scripts (`lazy-guard.secrets`, `lazy-guard.check-public`, `lazy-guard.settings`, `lazy-core.model-router`, `lazy-core.git-guard`) are Python.
- **GitHub CLI (`gh`)** — optional, only needed if you want `/lazy-repo.mark-public` to flip repo visibility for you.

## Quick start

1. Install the plugin (see the README's Installation section — `/plugin marketplace add` + `/plugin install`).
2. Run `/reload-plugins`.
3. Run `/lazy-core.install` inside each project (or once globally) to drop the always-loaded `lazy-core.hygiene` and `lazy-guard.security` rules, sync authoring templates, and seed `lazy.settings.json`.
4. Run `/lazy-core.audit` to see what is currently loading; run `/lazy-core.doctor` whenever the config feels off.
5. For public repos: run `/lazy-repo.mark-public` to set up `.guard-public.json` and opt into pre-commit scanning.
