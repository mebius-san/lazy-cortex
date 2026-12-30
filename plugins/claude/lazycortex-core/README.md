# lazycortex-core

Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)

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

## Skills

| Skill | Description |
|---|---|
| `lazy-core.agent-models` | Run when the operator asks which model each subagent runs on or wants to set them — after adding agents, after a fresh `/lazy-core.install`, or when an audit reports missing `agent_models` entries. Also runs as Phase 7 of `/lazy-core.slim-context`. Interactive wizard over the entries install did not already seed; also prunes entries whose agent file is gone. Cheap, standalone, safe to re-run. |
| `lazy-core.agent-models-seed` | Dispatched by a plugin install flow that cannot run `bin/lazycortex-core` itself, to seed its agent-model tiers; not for direct use. |
| `lazy-core.audit` | Run when the operator asks why sessions start heavy, what is loaded into context at startup, or whether this repo's skills / agents / rules follow the authoring and logging rules. Read-only, reports only — the sibling `/lazy-core.doctor` is the one that checks cross-artifact consistency and offers fixes. |
| `lazy-core.daemon-authoring` | Use when a new daemon, cron job, or periodic process that calls an LLM is being written in any repository — before the first line of its launch command exists. Walks the routine-vs-standalone decision, wires every LLM call through the rate-limit-guarded `lazy-claude` wrapper, and hands over a launchd skeleton for the standalone case. |
| `lazy-core.daemon-setup` | Use when the operator wants a background daemon to drive this project, wants to move the daemon to another machine or checkout, wants it to start at boot instead of at login on macOS, or wants its Prometheus metrics endpoint — or when the daemon never starts because no supervisor unit was installed. `/lazy-core.install` never touches the daemon; this skill is the one that does. |
| `lazy-core.doctor` | Run when the operator asks whether the project config is healthy, or when something feels off — a rule or skill is not firing, plugins may be behind the marketplace, settings / agents / memory / hooks / CLAUDE.md have drifted apart. Applies mechanical repairs and asks per finding about the rest; the sibling `/lazy-core.audit` only measures and never fixes. |
| `lazy-core.git-status` | Run when a git command was refused because another Claude session is staging, or the operator asks who holds the git staging lock and whether it can be broken. Read-only — `/lazy-core.git-unlock` is the one that breaks it. |
| `lazy-core.git-unlock` | Run when the operator asks to force the git staging lock open after `/lazy-core.git-status` shows a holder the hook's automatic heuristics (dead PID / other host / stale-and-idle) will not break — typically a live holder that has abandoned its staging window. Confirms before deleting the lock. |
| `lazy-core.install` | Run when the operator asks to set up lazycortex-core in a repo (or globally), or when core artifacts are missing — the plugin's rules are not in `.claude/rules/`, `lazy.settings.json` has no runtime section, `.experts/` is not initialised. Installs this plugin only; `/lazy-core.setup` runs every plugin's install, and `/lazy-core.daemon-setup` sets up the daemon. |
| `lazy-core.iterate` | Use when the operator asks to keep going until something is clean — audit this spec until no findings remain, fix these failures round after round, stabilise the refactor, drive the suite green. Locks target, done-state, and the verification action upfront, then loops with hard caps on cycles, repeated findings, and regression spirals so it cannot run away. |
| `lazy-core.migrate` | Run when the operator asks to migrate consumer state after a plugin update; also the closing stage of `/lazy-core.setup`. Applies every migration step the enabled plugins ship that still applies to this repository, without asking questions, commits each applied step on its own, and stamps the migrated version per plugin. |
| `lazy-core.providers` | Run when the operator asks to add, change, remove, or list the LLM providers the expert-job runtime can spawn against, to set an API account's weekly limit and prices, to change the percent at which this project stops using a provider, or to see how much of each provider is spent. |
| `lazy-core.scaffold-local` | Run when the operator asks to add or drop a repo-specific template type — a `_local` scaffold entry with its own group, kind, and path globs, so new files matching those globs start from that template. Use instead of hand-editing the registry file `.claude/scaffold.registry.json`; plugin-shipped entries belong to the `scaffold sync-plugin` verb each plugin's install runs. |
| `lazy-core.scaffold-sync` | Dispatched by a plugin install flow that cannot run `bin/lazycortex-core` itself, to sync its scaffold templates; not for direct use. |
| `lazy-core.setup` | Run after `/plugin update`, on a fresh clone, after enabling a new plugin, or whenever the operator asks to set lazycortex up in this project — the meta-installer that runs every enabled plugin's `<namespace>.install` skill in one ordered pass, so install skills are never invoked one by one. |
| `lazy-core.slim-context` | Run when startup feels slow, the always-loaded context budget crosses its WARN threshold, a rules file has grown oversized, or a project-specific permission leaked into global settings. Unlike `lazy-core.audit`, which only reports, this one rewrites: it moves reference material out of rules into on-demand agent definitions and relocates leaked settings entries to the local scope. |
| `lazy-expert.cancel-job` | Run when the operator wants an expert job stopped — wrong expert, changed requirements, a moved source file, or a job that should not finish. Confirms, kills the executor, and marks the bundle CANCELLED; the job directory stays on disk for forensics and the dedup key is released so the same work can be re-dispatched. |
| `lazy-expert.collect-job` | Run when the operator asks for the result of an expert job already dispatched, naming the expert and job_id. Reports pending / done / deferred / failed / dead / cancelled and, when the job finished, the result file paths to read. |
| `lazy-expert.dispatch-job` | Run when a task should be handed to a named expert to run in the background instead of blocking the session — long work the operator wants queued and picked up later. Returns a job_id in seconds; the runtime daemon executes the job and `/lazy-expert.collect-job` retrieves the output. |
| `lazy-expert.list-jobs` | Run when the operator asks what the expert queue is doing — whether a job has finished, whether the daemon is busy, which experts have work outstanding, or to recover a job_id they lost. Optional filters by expert name and by status. |
| `lazy-guard.allow-mcp` | Use when the user says 'allow context7 mcp', 'allow all mcp tools', 'trust the brave-search MCP server', or asks to stop being prompted for one server's tools on every call. Writes risk-sorted allow / ask entries to the gitignored `settings.local.json`, never to tracked settings. |
| `lazy-guard.check-public` | Use when auditing a public repo (or a public subtree inside an otherwise private repo) for leaked secrets, PII, infrastructure details, or hardcoded local paths. Run before making a repo/subtree public, after adding new configs, or as a periodic hygiene check. Reads .guard-public.json for accepted exceptions and optional `public_scopes` globs. |
| `lazy-log.clean` | Run when the operator asks to tidy `./.logs/claude/` — stray or misnamed run-log folders, clusters of anonymous `task-N` dirs, logs left behind by skills that no longer exist. Read-first and interactive: classifies every folder against the live artifact names and offers merge / delete / leave before anything is touched. |
| `lazy-memory.index` | Run when memory tag files have drifted — an audit reports a note carrying `memory/<topic>` that its tag file does not list, a global tag file points at a missing local one, or notes were hand-edited or moved. Also offered by `/lazy-core.slim-context`. Recovery only: `/lazy-memory.write` keeps `.tags/` in sync on every normal write. |
| `lazy-memory.mark-persona` | Run when the operator asks to give an expert memory (let it keep notes between jobs), or when an audit reports that `.memory/<expert>/` exists but the expert is not marked persona. Appends the persona aspect to that one expert; idempotent. |
| `lazy-memory.reflect` | Run when the operator asks an expert to consolidate what it has learned — fold its recent run logs into its memory notes. Dispatches one `kind=reflect` job for that expert; refuses an expert that is not persona-marked (run `/lazy-memory.mark-persona` first). |
| `lazy-memory.write` | Invoked by a persona-marked expert whenever it records or updates a memory note (per `lazy-memory.persona-aspect`), and by the operator when merging notes by hand — the only blessed writer of `.memory/`. Direct `Write` / `Edit` under `.memory/` silently desyncs the tag index; this skill writes the note, regenerates the touched `.tags/` files, and commits atomically under the memory-bot identity. |
| `lazy-repo.mark-public` | Use when preparing a local/private repo — or a subtree inside one — to become public. Runs the full lazy-guard.check-public audit, walks through fixes and waivers, creates .guard-public.json to enable the pre-commit hook, and optionally flips the repo to public on GitHub. Accepts an optional scope argument to mark a subtree public (e.g., `plugins/claude/**`) without touching GitHub visibility. |
| `lazy-routine.offer-protocols` | Run when the operator asks to attach optional protocol references to a writer-dispatching routine — it discovers the flagged candidates, offers the contextually relevant ones, and unions the picks into the routine's flat `protocols` list. Operator-invoked only: install skills never dispatch it, a system routine's protocol set is fixed by design and seeded without questions. |
| `lazy-routine.register` | Run when the daemon should start doing something on its own — the operator asks to schedule recurring work, watch an inbox directory, react to local git HEAD, or scan markdown files by frontmatter. Also dispatched by plugin install skills to wire their own routines instead of hand-writing settings JSON. |
| `lazy-routine.unregister` | Run when the operator asks to stop a daemon routine for good, or before re-registering one with a different shape (register refuses to overwrite). Idempotent on a name that is not registered; refuses to remove the built-in `lazy-expert.pump` without `--force`. |
| `lazy-runtime.preflight` | Run before wiring a new expert or MCP server into a live routine, and when a routine's expert spawns keep timing out, die instantly, or never produce a response. Emulates each expert launch with a trivial prompt and proposes a fix, applied only after the operator confirms. |
| `lazy-runtime.recover` | Run when the runtime daemon has stopped scheduling — routines no longer fire, or `.runtime/state.json` carries a `daemon_halted` block, or expert jobs wait for a provider whose limit was reset or refilled — and the operator asks to unblock it. Walks the operator through the halt reason, then clears the halt and releases every held provider of this project so the daemon resumes. |
| `lazy-runtime.tick` | Run when the operator asks to tick the runtime by hand — run the due routines once, drain the queues, or fire one named routine — on a checkout whose daemon is not running. Same primitives and serial order as the daemon; commits like the daemon, never pushes without an explicit word. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [add-memory-to-expert](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/walkthroughs/add-memory-to-expert.md) — Give an existing expert memory, let its jobs record notes, run the first reflect pass, and verify the durable notes in .memory/.
- [make-repo-public](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/walkthroughs/make-repo-public.md) — Make a repo public safely and keep it audited: audit, fix secrets, set your public author identity, create the waiver file, flip visibility, re-audit.
- [setup-expert](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/walkthroughs/setup-expert.md) — Add a named expert role and dispatch your first async job — keep working while the daemon runs it, then collect the result.
- [setup-routine](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/walkthroughs/setup-routine.md) — Register a dot-namespaced periodic routine with the runtime daemon and remove it cleanly when it is no longer needed.
- [setup-runtime](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/walkthroughs/setup-runtime.md) — Bootstrap the per-repo runtime daemon, then recover it with /lazy-runtime.recover from any of its halt reasons.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/troubleshooting.md) — Common failure modes across lazycortex-core skills — symptoms, likely causes, and fixes.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-core/help/faq.md) — Answers on install, daemon setup, providers and spend limits, experts, routines, the sandbox, git staging, and MCP permissions.

## Agents

| Agent | Description |
|---|---|
| `lazy-core.autocheckup` | Dispatch from a cross-project rollout loop (one agent per project), or directly with `repo=<absolute path>`, when ONE repo's lazycortex config should be checked and mechanically repaired with no operator in the loop. Applies only derivable fixes and reports everything else. Sibling `lazy-core.autosetup` runs the install chain instead of the checks. |
| `lazy-core.autosetup` | Dispatch from a cross-project rollout loop (one agent per project), or directly with `repo=<absolute path>`, when ONE repo's lazycortex config must be brought current with no operator in the loop — e.g. after a plugin update changed what install seeds. NOT for first-time project setup. Sibling `lazy-core.autocheckup` checks and repairs instead of installing. |
| `lazy-log.bullets` | Use when one plugin is being released and its CHANGELOG.public.md needs a release block drafted from a commit range — dispatched by any release-drafting flow, or directly with plugin + range + version. Renders the `### <version> — <date> UTC` block of user-visible bullets, the one release-facing writer in the lazy-log family. |
| `lazy-log.recall` | Use when the user asks why or when one specific thing changed — 'why was X changed?', 'when did we switch to Y?', 'what commit removed Z?'. Returns ranked matches with git SHAs. Pick this over `lazy-log.summary` (thematic narrative of a topic) and `lazy-log.timeline` (dated list) when the answer is a particular change to point at. |
| `lazy-log.summary` | Use when the user wants the whole story of a feature, refactor, or area — 'how did the plugin system evolve', 'catch me up on the logging skills', 'explain the auth middleware migration'. Pick this over `lazy-log.recall` (ranked matches with SHAs) and `lazy-log.timeline` (dated list) when the answer is an explanation rather than a list. |
| `lazy-log.timeline` | Use when the user wants what happened when — 'what changed last week', 'everything on hooks since 2026-03-01', 'walk me through the last two weeks'. Pick this over `lazy-log.recall` (ranked matches for one change) and `lazy-log.summary` (thematic narrative, no dates) when chronology is the point. |
| `lazy-runtime.doctor` | Dispatched hourly by the `lazy-runtime.doctor` routine when a runtime job or halt looks stuck; not for direct use. |

## Commands

| Command | Description |
|---|---|
| `lazy-core.checkup` | Run when the operator asks for one pass over everything — 'check my whole config', 'run all the audits', 'is anything broken across the lazycortex plugins' — and wants to be asked at the end what to fix. Sibling `/lazy-core.audit` only measures and never fixes; `/lazy-core.doctor` is one cross-artifact scan with a per-finding fix loop. |
| `lazy-core.help` | Run when the operator asks what lazycortex-core can do, which of its verbs handles a job, or what is available now that it is installed — config install / audit / doctor / setup, the expert job runtime and routines, model and provider routing, git staging-lock verbs, guard scans, and the change-history log agents. |

## Rules

| Rule | Description |
|---|---|
| `lazy-core.agent-writing.md` | Authoring contract for agents (subagents dispatched via the Agent tool). Covers frontmatter requirements, single-response execution model, reporting contract, tool-allowlist hygiene, and cross-references to the shared Execution-Discipline preamble in lazy-core.skill-writing. |
| `lazy-core.error-ledger.md` | Failures of a routine, a daemon, or the agents and skills a routine runs reach the lazycortex-core error ledger and nothing else — signal failure, report in-band failures through the core CLI, keep causes stable, and build no failure channel of your own. Loads when editing agents, skills, commands, or the routine registry. |
| `lazy-core.git.md` | Protect the shared git index: the pathspec commit discipline and the staging-window mutex, enforced by the lazy-core.git-guard hook. |
| `lazy-core.hook-writing.md` | Authoring contract for Claude Code lifecycle hooks — PreToolUse, PostToolUse, Stop, SessionStart, etc. Covers script discipline, trigger gating, branch determinism, loop guards, transactional skip, the no-dirty-tree clause, and logging. |
| `lazy-core.hygiene.md` | Project hygiene constraints checked by lazy-core.audit, lazy-core.doctor, and lazy-core.slim-context — scope, naming, settings split, MCP scope, and path hygiene. |
| `lazy-core.live-session.md` | How a test job starts a live Claude session to check a skill or an agent, which failures are limits of the environment, and what to do when the session does not start |
| `lazy-core.reference-writing.md` | Authoring contract for reference docs (protocols, schemas, contracts) under references/ at any scope. |
| `lazy-core.rule-writing.md` | Authoring contract for rule files. Mandatory frontmatter (description + paths scope OR always_loaded waiver), size budget, dot-namespace filename, no large code blocks, artifact-reference integrity, no narrative padding. |
| `lazy-core.scaffold.md` | Start every new file from the authoring template its path is registered for. |
| `lazy-core.shell.md` | Shape every Bash command so it runs under an allow-list permission mode — no redundant cd, one plain command per call, the pathspec commit form, one plain retry after a denial, no change to the given environment. |
| `lazy-core.skill-writing.md` | Authoring contract for skills, commands, and runnable scripts. Covers Execution-Discipline preamble, no-Optional headings, outcome vocabulary, narrative-padding ban, waiver mechanism, parallel-scan coordinator pattern, no-dirty-tree clause, the optional Failure-modes section, the mandatory `Agent` member of a restricting `allowed-tools` list, the context block every `AskUserQuestion` site carries, the ban on code embedded in the instruction — a step names a program on disk, never carries one — and English as the language of every instruction. |
| `lazy-guard.security.md` | Security constraints that the lazy-guard.* scanners and pre-commit hooks enforce — credential safety, secret blocking everywhere, and public-repo readiness. |
| `lazy-log.logging.md` | Run-log format for the skills, agents, and commands that opt into logging. |

## Hooks

| Hook | Trigger | Description |
|---|---|---|
| `lazy-core.git-guard` | `Bash`, `mcp__git__git_commit`, `mcp__git__git_add`, `mcp__git__git_reset`, `Stop`, `SubagentStop` | Pre/PostToolUse/PostToolUseFailure + Stop/SubagentStop hook guarding the shared git index against agent sessions. |
| `lazy-core.model-router` | `Agent` | PreToolUse hook — route Agent dispatches to a configured model. |
| `lazy-guard.check-public` | `Bash`, `mcp__git__git_commit` | PreToolUse hook: warn about PII and infrastructure leaks staged for a public repo (or for the public subtree of a partially-public repo). |
| `lazy-guard.secrets` | `Bash`, `mcp__git__git_commit` | PreToolUse hook: block any git commit whose staged diff contains a secret. |
| `lazy-guard.settings` | `Edit\|Write` | PreToolUse hook: guard Claude Code settings files against dangerous changes. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-core@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-core:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-core.agent-models
/lazy-core.agent-models-seed
/lazy-core.audit
/lazy-core.daemon-authoring
/lazy-core.daemon-setup
/lazy-core.doctor
/lazy-core.git-status
/lazy-core.git-unlock
/lazy-core.install
/lazy-core.iterate
/lazy-core.migrate
/lazy-core.providers
/lazy-core.scaffold-local
/lazy-core.scaffold-sync
/lazy-core.setup
/lazy-core.slim-context
/lazy-expert.cancel-job
/lazy-expert.collect-job
/lazy-expert.dispatch-job
/lazy-expert.list-jobs
/lazy-guard.allow-mcp
/lazy-guard.check-public
/lazy-log.clean
/lazy-memory.index
/lazy-memory.mark-persona
/lazy-memory.reflect
/lazy-memory.write
/lazy-repo.mark-public
/lazy-routine.offer-protocols
/lazy-routine.register
/lazy-routine.unregister
/lazy-runtime.preflight
/lazy-runtime.recover
/lazy-runtime.tick
```
