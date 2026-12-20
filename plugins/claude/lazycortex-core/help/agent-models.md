---
chapter_type: block
summary: "Assign model tiers to every agent, prune dead entries, and register non-Anthropic provider endpoints for expert jobs to spawn against."
last_regen: 2026-12-20
no_diagram: true
source_skills:
  - lazy-core.agent-models
  - lazy-core.agent-models-seed
  - lazy-core.providers
source_sha: 61ca4e05d3976d5800180666c0f7e7746b9a13ea
surface_sha: 7a8128ed512df32a657cec57d676bdee25642d8ff8d30f5338db6f5f87f4f360
---
# Per-agent model routing

Every `Agent` call in Claude Code spins up a subagent. By default they all run on the same model tier. That is fine for a handful of agents, but a vault with dozens — distill workers, diagram drawers, log taggers, expert-job processors — burns opus-level budget on work a haiku model handles just as well.

This block gives you two things: an interactive wizard that assigns each agent a tier once, and a runtime hook that enforces those assignments automatically on every subsequent dispatch. Run `/lazy-core.agent-models`, walk through the batched prompts, and from that point on every `Agent` call gets the right model without per-call flags or per-session reminders.

A related registry sits next to the wizard. `/lazy-core.providers` manages named LLM endpoints — a base URL, a credential variable name, and the same four-tier (fable/opus/sonnet/haiku) model map the wizard assigns per-agent — that an expert job can spawn against instead of Anthropic. Because an endpoint and its credential name are machine facts rather than a shared team decision, the registry lives only in the gitignored `.claude/lazy.settings.local.json`, never in the tracked settings file the wizard writes to. The runtime reads providers only from that local overlay: a `providers` entry found in the tracked file is ignored.

## When you'd use this

- After a fresh install, when `/lazy-core.audit` reports that `agent_models` entries are missing for discovered agents.
- After installing a new LazyCortex plugin — most of its shipped agents are pre-seeded with curated tiers automatically at install time (every plugin's install runs the same shared seeding step behind the scenes), so this wizard only needs to cover the rest.
- After authoring a new project-local agent in `.claude/agents/`.
- When you want a project-specific model tier that overrides your global default for a particular agent.
- When previewing what routing entries would be written before committing to them.
- When running `/lazy-core.slim-context` end-to-end — Phase 7 of that skill delegates to this wizard automatically.
- After an automated rollout leaves some agents unrouted — a run driven by `lazy-core.autosetup` only fills in curated defaults and reports the rest as needing your attention; run this wizard yourself to finish them.
- After removing a plugin or an agent it shipped — the next run cleans up that agent's now-dead tier for you.
- When an expert job needs to spawn against a different LLM endpoint than Anthropic — register it with `/lazy-core.providers add <name>` and point the expert's own `provider` field at it.
- When an expert should go back to the Claude subscription — set its `provider` to `claude` (the reserved name; it cannot be registered as a provider).

## How it fits together

Run `/lazy-core.agent-models`. The skill loads the `agent_models` sections from both your global `~/.claude/lazy.settings.json` and the project `./.claude/lazy.settings.json` (when you run it from a nested project that has its own `.claude/lazy.settings.json`, that nearest file is the project file; otherwise it is the repository root's), merges them into a single lookup, and discovers every dispatchable agent across your vault — Claude Code built-ins (`Explore`, `Plan`, `general-purpose`, `statusline-setup`), globally-authored agents under `~/.claude/agents/`, project-local agents under `./.claude/agents/`, and plugin-shipped agents — read from a plugin's own source tree first when this repo authors that plugin (so an agent you just added to a plugin you're building here shows up immediately, without waiting for a publish), and otherwise from the copy your machine's install registry (`~/.claude/plugins/installed_plugins.json`) records for that plugin — the highest recorded version. The plugin cache is never walked: it keeps every version ever installed, so its newest directory is not necessarily the one you have enabled. Any agent whose dispatch string already appears in the merged lookup — including those explicitly set to `default` — is considered decided and stays out of the wizard. An entry can look like either a bare tier string or a small object recording the tier plus the shipped default it was seeded from — install writes the object form, this wizard always writes bare strings when you make a choice here — but both forms count as decided the same way, so an install-seeded entry never resurfaces in the wizard just because it isn't a plain string. The distinction matters beyond the wizard, too: a seeded object left untouched can still change tier on its own the next time the plugin installs (see "Relationship to install" below), while a bare string is normally your pin, which install leaves alone — the one exception is a bare value that matches a tier the plugin ships or once shipped for that agent (see "Relationship to install" below).

Plugin-shipped agents pass through two filters before they ever reach the missing list. First, an install-scope filter: the install registry on your machine is shared across every project, so the wizard only counts an agent from a plugin installed at user (global) scope, or installed at project or local scope for this repo's main checkout. A subdirectory of the repo or a linked worktree maps to that same main checkout, so a plugin installed from the main checkout counts there too. A plugin this repo authors — its own `plugins/claude/<name>/` tree, not merely something installed — always counts too, regardless of any install record; building the plugin here is inclusion enough on its own. An agent belonging to a plugin some other project installed locally never surfaces here — so it can't get stuck popping up as "needs interactive" in every unrelated repo you happen to run this wizard in. Second, an enablement filter: a plugin that is installed but currently disabled in this repo's settings (`enabledPlugins` in `.claude/settings.json` or `.claude/settings.local.json`) is dropped too. The install record only says where a plugin was ever installed, not whether this repo still wants it running — without this second filter, a plugin you disabled after installing it would keep having its agents seeded back into the missing list on every run.

The remaining agents surface in three ordered batches. The first covers built-ins and agents from LazyCortex plugins that ship a curated tier table. For these the wizard already knows the right tier: `Explore` routes to haiku (fast, cheap navigation), `Plan` to opus (deliberate multi-step reasoning), review dispatchers and log taggers to haiku, and synthesis agents to sonnet. The second batch covers any other plugin agents not in the curated table. The third batch covers your own project agents. Each batch is a single prompt: accept all suggestions, review each agent individually, mass-set the whole batch to `default`, or skip it for now.

Accepting a batch records every entry as planned. Reviewing routes those agents into a per-agent prompt where you can accept the suggestion, pick a neighboring tier, fall back to `default`, or skip. For agents outside the curated table the wizard applies a heuristic: names containing `log`, `distill`, `tag`, or `timeline` whose description also reads as a rewriter, formatter, or other mechanical prose job land on haiku; names hinting at review, audit, planning, or design land on opus; everything else lands on sonnet.

After the prompts, the skill writes each entry to its structurally correct file. `_user.*` agents land in the global settings file (those agents live in `~/.claude/agents/`, so their tiers belong globally). `_project.*` agents land in the project settings file. Built-ins land in the global file because they are identical across every repo. Plugin agents follow the plugin's install scope. Pass `--scope=project` to force every entry into the project file — useful for repo-specific overrides — or `--scope=global` to bulk-promote decisions to your global settings.

One override cuts across all of that: if an agent is dispatchable by the runtime daemon — it is wired as an expert's `agent` in `lazy.settings.json`, or it is the built-in doctor dispatch — its entry always lands in the project settings file, regardless of group or `--scope`. The daemon reads `agent_models` from project scope only, so a globally-routed entry would be invisible to headless dispatches; the wizard writes where the stricter resolver actually looks, and flags the affected entries in the batch prompt so you know why they are routed that way.

Before writing anything new, the wizard also prunes stale tiers, under either of two proofs. First: a plugin-namespaced entry (`<plugin>:<agent>`) still sits in either settings file, the plugin itself is still installed (or is one this repo authors), but the copy resolved for it (the highest version the install registry records) no longer ships that agent — you updated the plugin and it dropped an agent, or removed one yourself. In a repo that authors the plugin, that check reads the plugin's own source tree, not the installed copy — an agent that exists only there is a new agent you haven't published yet, never a deleted one, so this proof can't fire on it and pruning never undoes the seed a future publish depends on. This proof also catches an entry whose plugin-namespaced key never named an agent to begin with — a dispatch string that looks like `<plugin>:<name>` but `<name>` is actually one of the plugin's skills, not an agent. The routing hook only ever matches an `Agent` dispatch, so a skill-shaped key can never fire and nothing re-creates it; the wizard prunes it the same way it prunes a genuinely deleted agent. Second: the plugin behind the entry is gone from *every* registered marketplace catalog, not merely uninstalled from this repo — a plugin you disabled or uninstalled here but that another marketplace still lists keeps its entries, since you might reinstall it; one that stands nowhere at all can never resolve again, so there is nothing left to keep the entry for. Either proof deletes the dead entry automatically, in both interactive and unattended runs, and the report names which proof retired it. No prompt, no confirmation: a tier for an agent that provably doesn't exist anymore is dead config, not a decision you made. The only thing the wizard won't touch on its own is an expert in `lazy.settings.json` still pointing its `agent` field at that removed dispatch — that comes back as a warning in the report instead, so you can fix the expert config yourself.

The `lazy-core.model-router` PreToolUse hook is the runtime counterpart. It fires before every `Agent` dispatch, reads the `agent_models` section, matches the dispatch string, and injects the configured tier silently. Agents with no entry, or entries set to `default`, fall through to Claude Code's built-in model default. No restart is needed after the wizard writes new entries — the hook picks them up on the next dispatch.

When this wizard runs without you at the keyboard — for example when `lazy-core.autosetup` is bringing a repo's whole install chain current across a cross-project rollout — only the first batch gets applied. Its curated tiers come from a plugin-shipped table, not a guess, so they are written immediately without a prompt. The second and third batches have no curated tier to fall back on, so nothing is written for them; they are reported as needing interactive attention and reappear the next time you run `/lazy-core.agent-models` yourself, exactly as if the automated run had never touched them. The stale-tier prune runs regardless of who is driving — it is mechanical either way.

## The provider registry

`/lazy-core.providers` manages the `providers` block in `.claude/lazy.settings.local.json` — a set of named LLM endpoints an expert job's `provider` field can point at instead of the default Anthropic dispatch. Each entry records a `base_url`, a `token_env` (the name of the environment variable holding the credential — never the credential itself), and a model name for each of the four tiers (`fable`, `opus`, `sonnet`, `haiku`).

Run `/lazy-core.providers` (or `/lazy-core.providers list`) to see every registered endpoint, its base URL, its token variable name, and whether it came from the local overlay or was found in the tracked settings file. A tracked entry is flagged with a warning: the runtime ignores it, because a job can write the tracked file, and only the local overlay is trusted. Run `/lazy-core.setup` and its core migration step moves such an entry into the overlay for you. `list` only reports a tracked entry; `add`, `update` and `remove` work on the local overlay alone. `/lazy-core.providers add <name>` walks you through the fields one at a time; `/lazy-core.providers update <name>` re-asks the same fields pre-filled with the current values; `/lazy-core.providers remove <name>` deletes an entry, warning you first if any expert's `provider` field still points at it.

If the mode and the registry disagree — `add` with a name that is already registered, or `update` with a name that is not — the skill asks whether to switch modes or pick a different name, so a typo never silently overwrites or creates an entry. `remove` run without a name asks which provider to drop (a registry with a single entry needs no answer).

Before writing anything, the skill validates the candidate entry against the same checks the runtime's own dispatch-time resolver enforces, so a broken entry can never slip through: the four tiers must all be present and none may hold a bare `claude-*` model name (which cannot pass through a foreign endpoint or the local proxy), the `openai` provider's tiers must carry the `rt-openai/` prefix, the token variable must actually resolve from your environment or `~/.claude/.env`, and the endpoint itself is probed live — a `curl` against `<base_url>/v1/models` with the resolved token must return `200` before the entry is written. The token value itself never appears in a tool-call transcript; only a presence verdict does.

Assigning a provider to a specific expert is a separate, content-level decision made on that expert's own `provider` field in `lazy.settings.json` — out of scope for this skill, which owns only the registry of available endpoints.

The name `claude` is reserved. It stands for the Claude subscription itself, so `add` and `update` refuse it and ask for another name. An expert whose `provider` is `claude` — or one with no `provider` at all — runs on the Claude subscription.

### Moving an expert between the subscription and a provider

- **To the Claude subscription:** set the expert's `provider` field to `claude`. A value set in the local overlay replaces a tracked one. The expert's own `model` may then be a full model name.
- **Back to a provider:** set `provider` to the provider's registered name. Its `model`, when set, must again be a tier alias (`fable`, `opus`, `sonnet` or `haiku`).

### When a provider refuses requests

- If a provider-bound run exits non-zero after HTTP 429 retries (balance exhausted, quota reached, key suspended), the job stays queued and its attempt is not spent. This runtime halts with `rate_limit` for 30 minutes, then lets one job try again.
- Once the provider accepts requests again, the next try succeeds and the runtime resumes by itself. There is nothing to lift.
- If the provider still refuses after 30 minutes, the halt repeats for another 30 minutes. Refill the balance, or move the expert off the provider as described above.
- Other runtimes on the same host are unaffected; the halt is recorded only in this runtime's state.
- A run that exits zero after retrying through 429 responses closes the job as usual, with no halt.

Two constraints are worth knowing before you register an endpoint:

- **The base URL must be `api.anthropic.com` or a local proxy.** The current `claude` CLI rejects non-`claude-*` model names against a public `ANTHROPIC_BASE_URL` before any network call is made; only `localhost` and `127.0.0.1` are exempt. A public Anthropic-compatible host that is neither will fail to spawn no matter what the wizard writes, so point such a provider at a local proxy instead. The wizard repeats this reminder in the base URL question and again if the liveness probe fails.
- **An expert bound to a provider reaches its models only through the tier map.** If that expert sets its own `model` field, the value must be one of the four tier aliases `fable`, `opus`, `sonnet` or `haiku`. Any other value — a full model id, a provider-native name, `default` — is refused at dispatch and fails `/lazy-runtime.preflight`. Put the provider's own model names into the registry's tier map, and keep the expert's `model` a tier alias (or drop it and let the agent's tier apply).

## Common adjustments

**Preview before writing.** Run `/lazy-core.agent-models --dry-run` to see exactly which entries would be written and to which file, without making any changes.

**Project-specific overrides.** If your global config sets `general-purpose` to `sonnet` but this repo's general-purpose work is lightweight, run `/lazy-core.agent-models --scope=project`. The project entry takes precedence over the global one without touching the global setting.

**After adding new agents.** The wizard is idempotent — running it again on a fully-configured vault reports "nothing to do". Run it freely after installing a new plugin or authoring a new agent; only the new agents surface.

**Changing an existing tier.** `/lazy-core.agent-models` never overwrites existing entries; it only adds missing ones. To override a tier that is already set globally, run `/lazy-core.agent-models --scope=project` — the project entry shadows the global one. To remove that project-level override and fall back to the global tier, delete the entry from `./.claude/lazy.settings.json` via `/lazy-core.slim-context` Phase 7, which re-prompts for any entries that go missing after cleanup.

**Relationship to install.** Every plugin's own install skill pre-seeds curated tiers for the agents it ships, through the same shared seeding step every LazyCortex plugin install calls — it reads the identical curated-tiers table this wizard uses, so a tier never drifts between the two paths. The seeding step finds that table through the core plugin's own resolution — the authoring repo's tree first, then the install registry — and never by scanning the plugin cache; if it cannot find the table it stops with a `sot-missing` error telling you to install `lazycortex-core` first, rather than falling back to a guess. An entry already seeded that way, or one already set to `default`, doesn't reappear in the wizard's missing list. `/lazy-core.agent-models` fills the remaining per-agent entries — anything not curated, plus your own project agents — across all discovered sources interactively. They do not overlap — install handles the bootstrap, this wizard handles everything discovered afterwards. That bootstrap step stays live on every re-install, too: if you never touched a seeded entry and the plugin later ships a different curated tier for that agent, the next install run silently rewrites it to match — a stale shipped default isn't something you decided, so it doesn't need your say-so to catch up. The moment you touch a seeded entry yourself — through this wizard, or by hand-editing the tier so it no longer matches what it was seeded from — that entry becomes your pin, and install leaves it alone, whatever the curated table says afterward.

A bare string is treated as your pin with one exception: a seed written before seeds recorded their origin. If a bare value equals the agent's current shipped tier, install converts it to the seed object and reports it `converted`; from then on it follows the plugin's curated tier like any other untouched seed. If a bare value equals a tier that agent held earlier in the plugin's tier-table history, install converts it and moves it to the current tier, reporting it `refreshed`. The history is readable only when the tier table sits in a git checkout; when it is unreachable, only a match with the current tier converts. A bare value that matches no shipped tier, past or present, stays your pin.

**Seeding tiers for a plugin's agents.** Seeding is the install-time half of the same routing. A plugin's install step seeds the `lazycortex` group of `lazy.settings.json` with the curated tiers for the agents that plugin ships, at the install scope (project or user) it already resolved. A plugin install that can run the core command-line tool does this directly through its `agent-models-seed` verb; one that cannot dispatches the `lazy-core.agent-models-seed` skill, which runs that same verb. You do not invoke the skill yourself. It is idempotent — a re-run with unchanged inputs writes nothing — and it reports one line per agent with a state: `added` (new entry), `unchanged`, `converted` (a bare value that matched the current shipped tier was turned into a seed entry), `refreshed` (an untouched seed, or a bare value matching an earlier shipped tier, moved to the plugin's new curated tier) or `kept-local` (you pinned the tier, so it was left alone). The overall outcome is `seeded-N`, `unchanged` or `no-entries`; the verb never claims a seed it did not perform.

**After an automated rollout.** If a repo was brought current by `lazy-core.autosetup` rather than by you running the install chain by hand, expect only the curated-default agents to already have tiers. Run `/lazy-core.agent-models` yourself afterward to finish routing the rest — it picks up exactly where the automated run left off.

**After removing a plugin agent.** Nothing to do by hand — the next run of `/lazy-core.agent-models` prunes that agent's now-dead tier automatically and lists it in the report as pruned, naming which of the two proofs retired it (the agent dropped from a still-installed plugin — including a plugin-namespaced entry that turns out to name a skill rather than an agent, which can never route through the model hook — or the plugin itself gone from every marketplace). If the report also warns that an expert still references the removed agent, update that expert's `agent` field yourself; the wizard reports the warning but will not edit your expert config. Uninstalling a plugin that another marketplace still lists does not prune its entries — you might reinstall it, so its tiers wait until the plugin is truly gone.

**After disabling a plugin without uninstalling it.** Nothing to do by hand either — the wizard's enablement filter keeps that plugin's agents out of the missing list for as long as it stays disabled in this repo's settings, without pruning its already-written tiers (it might come back).

**Working across multiple projects.** If the same plugin is installed project-locally (project or local scope) in more than one repo, its agents only surface in the wizard for the repo where that install happened, including that repo's linked worktrees — the install-scope filter keeps a project-scoped plugin's agents from bleeding into an unrelated repo's wizard run. Installing the plugin at user (global) scope instead makes its agents visible everywhere in one pass. If you author the plugin yourself, its agents surface in every repo where that `plugins/claude/<name>/` tree lives, independent of any install record.

**Registering a new provider endpoint.** Run `/lazy-core.providers add <name>` and answer the base URL, token variable name, and the four tier model names when prompted. The skill refuses to write anything until the structural checks, the token-presence check, and a live `/v1/models` probe all pass.

**Removing a provider no longer in use.** Run `/lazy-core.providers remove <name>`. If any expert's `provider` field still names it, the skill lists those experts before you confirm — the removal itself still proceeds on confirmation, but you'll want to repoint those experts afterward.

## Failure modes

**`/lazy-core.agent-models` fails immediately: "invalid --scope value".** An unrecognised flag or token was passed. Only `--scope=auto`, `--scope=project`, `--scope=global`, and `--dry-run` are accepted. Re-run with a valid flag.

**`/lazy-core.providers` fails: "provider `<name>` is not registered".** `remove` or `update` named a provider that isn't in the merged registry. Run `/lazy-core.providers list` to see the actual names.

**`/lazy-core.providers` fails validation on add/update.** A `claude-*` literal in one of the four tiers, a missing tier, an `openai` provider tier missing the `rt-openai/` prefix, a token variable that can't be found in your environment or `~/.claude/.env`, or an endpoint that doesn't answer `<base_url>/v1/models` with `200` — each aborts the write with the specific check that failed, before anything is saved. Fix the named field and re-run.

**`/lazy-core.providers` fails: "`base_url` is required" or "`token_env` is required".** The wizard left a mandatory field empty. Re-run the command and answer both.

**`/lazy-core.providers` fails: "models must cover tiers".** One or more of `fable`, `opus`, `sonnet`, `haiku` is missing or blank. Supply all four.

**A plugin install reports `sot-missing` while seeding tiers.** The curated tier table (`default-tiers.json`) shipped with the core plugin could not be found. Install the core plugin first, then re-run the plugin's install.

**A plugin install reports `settings-unparseable`.** The target `lazy.settings.json` is not valid JSON, and the seeding step leaves it untouched. Repair the file's JSON syntax, then re-run the install.

**Seeding reports `no-entries` for a plugin that ships agents.** The plugin's `<prefix>:<agent>` dispatch strings are missing from the core plugin's curated tier table, so there was nothing to seed. Until the table gains those entries, run `/lazy-core.agent-models` to assign the tiers yourself.

**`/lazy-core.providers` fails: "provider name 'claude' is reserved for the Claude subscription".** `add` or `update` was given the name `claude`. Choose another name. To run an expert on the subscription, set that expert's `provider` to `claude` instead of registering anything.

**Provider-bound jobs stop running and the runtime shows a `rate_limit` halt.** The provider kept answering 429 (balance exhausted, quota, suspended key), so the runtime paused for 30 minutes with the job's attempt unspent. It retries one job when the halt ends and resumes by itself once the provider answers. If the provider keeps refusing, refill the balance or point the expert at the Claude subscription by setting its `provider` to `claude`.

**`/lazy-core.providers list` warns that an entry is ignored, or an expert cannot find its provider.** The entry sits in the tracked `.claude/lazy.settings.json`, and the runtime reads providers only from the local overlay. Run `/lazy-core.setup`; its migration step moves the entry into `.claude/lazy.settings.local.json`. Or re-register it with `/lazy-core.providers add <name>`.

**An expert bound to a provider fails at dispatch or in preflight with "model must be one of the tier aliases".** The expert's own `model` field holds something other than `fable`, `opus`, `sonnet` or `haiku`. Change it to a tier alias (or drop it), and keep the provider's own model names in the registry's tier map.

**`/lazy-core.providers` refuses to write: "`.claude/lazy.settings.local.json` is not gitignored".** The local overlay path was removed from `.gitignore`. Restore the entry before the skill will write provider entries — it never writes machine-local endpoint facts into a path git would track.

## See also

- [install-and-audit](install-and-audit.md) — bootstrap lazycortex-core and verify your configuration baseline before setting up model routing.
