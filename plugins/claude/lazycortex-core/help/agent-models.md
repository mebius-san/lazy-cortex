---
chapter_type: block
summary: "Assign model tiers to agents, prune dead entries, and manage the non-Anthropic providers expert jobs run on, with their spend limits."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-core.agent-models
  - lazy-core.agent-models-seed
  - lazy-core.providers
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: 4863c064723fb66129619ae70ef41aee3e7d268656922bab241afa1847e53bb4
code_sha: 137482898320e686a429576e2f0482b87791cc42d2be20bf38a7749f57abe494
---
# Per-agent model routing

Every `Agent` call in Claude Code spins up a subagent. By default they all run on the same model tier. That is fine for a handful of agents, but a vault with dozens — distill workers, diagram drawers, log taggers, expert-job processors — burns opus-level budget on work a haiku model handles just as well.

This block gives you two things: an interactive wizard that assigns each agent a tier once, and a runtime hook that applies those assignments on every subsequent dispatch. Run `/lazy-core.agent-models`, walk through the batched prompts, and from that point on an `Agent` call gets the configured model without per-call flags or per-session reminders.

A related registry sits next to the wizard. `/lazy-core.providers` manages named LLM endpoints that expert jobs can run on instead of the Claude subscription: a base URL, a credential variable name, a four-tier (fable/opus/sonnet/haiku) model map, and how the endpoint is paid. The same skill sets the weekly dollar limit of an API account and the spent percent at which your project stops using a provider. An endpoint and its credential name are machine facts, so the registry lives only in the gitignored `.claude/lazy.settings.local.json`. The runtime reads providers only from that local overlay: a `providers` entry found in the tracked file is ignored.

## When you'd use this

- After a fresh install, when `/lazy-core.audit` reports that `agent_models` entries are missing for discovered agents.
- After installing a new LazyCortex plugin — most of its shipped agents are pre-seeded with curated tiers automatically at install time (every plugin's install runs the same shared seeding step behind the scenes), so this wizard only needs to cover the rest.
- After authoring a new project-local agent in `.claude/agents/`.
- When you want a newly discovered agent's tier recorded for this project alone rather than globally.
- When previewing what routing entries would be written before committing to them.
- When running `/lazy-core.slim-context` end-to-end — Phase 7 of that skill delegates to this wizard automatically.
- After an automated rollout leaves some agents unrouted — a run driven by `lazy-core.autosetup` only fills in curated defaults and reports the rest as needing your attention; run this wizard yourself to finish them.
- After removing a plugin or an agent it shipped — the next run cleans up that agent's now-dead tier for you.
- When an expert job needs to run on a different LLM endpoint than the Claude subscription — register it with `/lazy-core.providers add <name>` and point the expert's own `provider` field at it.
- When an expert should go back to the Claude subscription — set its `provider` to `claude` (the reserved name; it cannot be registered as a provider).
- When you want to see how much of each provider is spent — run `/lazy-core.providers list`.
- When an API account needs a weekly limit, or this project should stop earlier on a provider — run `/lazy-core.providers account` or `/lazy-core.providers limit`.

## How it fits together

Run `/lazy-core.agent-models`. The skill loads the `agent_models` sections from both your global `~/.claude/lazy.settings.json` and the project `./.claude/lazy.settings.json` (when you run it from a nested project that has its own `.claude/lazy.settings.json`, that nearest file is the project file; otherwise it is the repository root's), merges them into a single lookup, and discovers every dispatchable agent — Claude Code built-ins (`Explore`, `Plan`, `general-purpose`, `statusline-setup`), globally-authored agents under `~/.claude/agents/`, project-local agents under `./.claude/agents/`, and plugin-shipped agents. A plugin's agents are read from the copy your machine's install registry (`~/.claude/plugins/installed_plugins.json`) records for it — the highest recorded version. A plugin source tree takes precedence only when you explicitly run from sources, for example with the daemon's dev mode on. The plugin cache is never walked: it keeps every version ever installed, so its newest directory is not necessarily the one you have enabled.

Any agent whose dispatch string already appears in the merged lookup — including those explicitly set to `default` — is considered decided and stays out of the wizard. An entry can look like either a bare tier string or a small object recording the tier plus the shipped default it was seeded from — install writes the object form, this wizard always writes bare strings when you make a choice here — but both forms count as decided the same way, so an install-seeded entry never resurfaces in the wizard just because it isn't a plain string. The distinction matters beyond the wizard, too: a seeded object left untouched can still change tier on its own the next time the plugin installs (see "Relationship to install" below), while a bare string is normally your pin, which install leaves alone — the one exception is a bare value that matches a tier the plugin ships or once shipped for that agent (see "Relationship to install" below).

Plugin-shipped agents pass through two filters before they ever reach the missing list. First, an install-scope filter: the install registry on your machine is shared across every project, so the wizard only counts an agent from a plugin installed at user (global) scope, or installed at project or local scope for this repo's main checkout. A subdirectory of the repo or a linked worktree maps to that same main checkout, so a plugin installed from the main checkout counts there too. Merely carrying a plugin's source tree in the repo does not count it. An agent belonging to a plugin some other project installed locally never surfaces here — so it can't get stuck popping up as "needs interactive" in every unrelated repo you happen to run this wizard in. Second, an enablement filter: a plugin must be enabled in this repo's settings (`enabledPlugins` in `.claude/settings.json` or `.claude/settings.local.json`). The install record only says where a plugin was ever installed, not whether this repo still wants it running — without this second filter, a plugin you disabled after installing it would keep having its agents seeded back into the missing list on every run.

The remaining agents surface in three ordered batches. The first covers built-ins and LazyCortex plugin agents that have an entry in the curated tier table. For these the wizard already knows the right tier: `Explore` routes to haiku (fast, cheap navigation), `Plan` to opus (deliberate multi-step reasoning), language code reviewers to opus, and the review coordinator to sonnet. The second batch covers any other plugin agents and your global agents. The third batch covers your own project agents. Each batch is a single prompt: accept all suggestions, review each agent individually, mass-set the whole batch to `default`, or skip it for now.

Accepting a batch records every entry as planned. Reviewing routes those agents into a per-agent prompt where you can accept the suggestion, pick a neighboring tier, fall back to `default`, or skip. For agents outside the curated table the wizard applies a heuristic: names containing `log`, `distill`, `tag`, or `timeline` whose description also reads as a rewriter, formatter, or other mechanical prose job land on haiku; names hinting at review, audit, planning, or design land on opus; everything else lands on sonnet.

After the prompts, the skill writes each entry to its structurally correct file. `_user.*` agents land in the global settings file (those agents live in `~/.claude/agents/`, so their tiers belong globally). `_project.*` agents land in the project settings file. Built-ins land in the global file because they are identical across every repo. Plugin agents follow the plugin's install scope. Pass `--scope=project` to force every newly answered entry into the project file, or `--scope=global` to send them all to your global settings.

One override cuts across all of that: if an agent is dispatchable by the runtime daemon — it is wired as an expert's `agent` in the project's settings, or it is the built-in doctor dispatch — its entry always lands in the project settings file, regardless of group or `--scope`. The daemon reads `agent_models` from project scope only, so a globally-routed entry would be invisible to headless dispatches; the wizard writes where the stricter resolver actually looks, and flags the affected entries in the batch prompt so you know why they are routed that way.

Before writing anything new, the wizard also prunes stale tiers, under either of two proofs. First: a plugin-namespaced entry (`<plugin>:<agent>`) still sits in either settings file, the plugin itself is still installed (or is one this repo authors), but the copy resolved for it no longer ships that agent — you updated the plugin and it dropped an agent, or removed one yourself. This proof also catches an entry whose plugin-namespaced key never named an agent to begin with — a dispatch string that looks like `<plugin>:<name>` but `<name>` is actually one of the plugin's skills, not an agent. The routing hook only ever matches an `Agent` dispatch, so a skill-shaped key can never fire and nothing re-creates it; the wizard prunes it the same way it prunes a genuinely deleted agent. Second: the plugin behind the entry is gone from *every* registered marketplace catalog, not merely uninstalled from this repo — a plugin you disabled or uninstalled here but that another marketplace still lists keeps its entries, since you might reinstall it; one that stands nowhere at all can never resolve again, so there is nothing left to keep the entry for. Either proof deletes the dead entry automatically, in both interactive and unattended runs, and the report names which proof retired it. No prompt, no confirmation: a tier for an agent that provably doesn't exist anymore is dead config, not a decision you made. The only thing the wizard won't touch on its own is an expert in `lazy.settings.json` still pointing its `agent` field at that removed dispatch — that comes back as a warning in the report instead, so you can fix the expert config yourself.

The `lazy-core.model-router` PreToolUse hook is the runtime counterpart. It fires before every `Agent` dispatch, reads the `agent_models` section, matches the dispatch string, and injects the configured tier silently. A model named on the call itself wins over the configured tier, and the `LAZY_AGENT_MODEL_FLOOR` environment variable, when set to a tier, caps the session at that tier. Agents with no entry, or entries set to `default`, fall through to Claude Code's built-in model default. No restart is needed after the wizard writes new entries — the hook picks them up on the next dispatch.

When this wizard runs without you at the keyboard — for example when `lazy-core.autosetup` is bringing a repo's whole install chain current across a cross-project rollout — only the first batch gets applied. Its curated tiers come from a plugin-shipped table, not a guess, so they are written immediately without a prompt. The second and third batches have no curated tier to fall back on, so nothing is written for them; they are reported as needing interactive attention and reappear the next time you run `/lazy-core.agent-models` yourself, exactly as if the automated run had never touched them. The stale-tier prune runs regardless of who is driving — it is mechanical either way.

## The provider registry

`/lazy-core.providers` manages three records:

- **Providers**, in `.claude/lazy.settings.local.json`: named LLM endpoints an expert's `provider` field can point at. Each records a `base_url`, a `token_env` (the name of the environment variable holding the credential — never the credential itself), a model name for each of the four tiers (`fable`, `opus`, `sonnet`, `haiku`), and `billing`.
- **Accounts**, in `~/.claude/lazy.settings.json`: the weekly limit and prices of an API account, one record for the whole machine.
- **Stop boundaries**, in this project's settings: the spent percent at which the project starts no more jobs of a provider.

The skill takes `list` (the default), `add`, `update`, `remove`, `account` and `limit`.

`billing` is `api` or `subscription`. An `api` provider is paid per token, and the runtime counts the dollars under the `account` it names. A `subscription` provider is a ChatGPT subscription: it names a `codex_home` login directory, and the runtime asks that login for the spent percent. A provider with no `billing` is read as `api`, and an API provider with no account is neither counted nor limited. For a subscription, use a login directory separate from the one your interactive `codex` uses. When the login does not exist yet, the skill prints the commands for you to run in a terminal; it never logs in for you.

Run `/lazy-core.providers` (or `/lazy-core.providers list`) to see every registered endpoint, each account with its limit, reset and prices, and how much of each provider is spent, the `claude` subscription included. A provider row can say that the percent is unknown, that the provider has no weekly limit, that jobs wait until a given time, or show an error verbatim. An entry found in the tracked settings file is listed by name with a warning: the runtime ignores it, because a job can write that file. Nothing copies it into the overlay for you, so register it with `/lazy-core.providers add <name>` if you want it. `add`, `update` and `remove` work on the local overlay alone.

`/lazy-core.providers add <name>` walks you through the fields one at a time; `/lazy-core.providers update <name>` re-asks the same fields pre-filled with the current values; `/lazy-core.providers remove <name>` deletes an entry, warning you first if any expert's `provider` field still points at it.

If the mode and the registry disagree — `add` with a name that is already registered, or `update` with a name that is not — the skill asks whether to switch modes or pick a different name, so a typo never silently overwrites or creates an entry. `remove` run without a name asks which provider to drop (a registry with a single entry needs no answer).

Before writing a provider, the skill validates the candidate entry against the same checks the runtime applies at dispatch. The four tiers must all be present. None may hold a `claude-*` model name, and none may start with `openai/`, the proxy route of your own interactive key; name such a model by its runtime route, such as `rt-openai/<model>`. The billing fields must fit together. The token variable must resolve from your environment or `~/.claude/.env`, and a live probe of `<base_url>/v1/models` with that token must return `200`. The token value itself never appears in a tool-call transcript.

Assigning a provider is a separate, content-level decision made on an expert's own `provider` field, or on a routine (`/lazy-routine.register`). It is out of scope for this skill. A `provider` or `model` set on a routine wins over the expert's own for the jobs that routine queues.

The name `claude` is reserved. It stands for the Claude subscription itself, so `add` and `update` refuse it and ask for another name. An expert whose `provider` is `claude` — or one with no `provider` at all — runs on the Claude subscription.

### Accounts and weekly limits

Run `/lazy-core.providers account <account>` to create or edit an account. You supply every number; the skill never proposes or looks up one.

- `weekly_limit_usd` is the dollar limit per week. Leave it empty to count the spend without ever stopping the provider.
- `week_resets_at` is any one moment the week resets, in ISO 8601 with an offset. A limit needs it.
- Prices are given per model in dollars per million tokens: `input`, `cache_read`, `cache_write` and `output`. A limited account needs prices for every model of every provider that names it.

Projects that name the same account share its limit. The count covers what the runtime runs: experts, their subagents, failed and repeated runs, and preflight probes. Sessions you start by hand and spend on another machine are not counted, so the provider's own bill may be higher.

### Where a project stops

Run `/lazy-core.providers limit <name>` for a registered provider or `claude`. Give a percent above 0 and up to 100, or `default` to return to 97. The skill then asks where to write it. The tracked file reaches every checkout of the project, the daemon's included, once you commit and pull it. The local overlay covers this checkout alone, at once, and wins over the tracked value. Projects sharing an account can set different percents, so the one with the lowest percent stops first.

### Moving an expert between the subscription and a provider

- **To the Claude subscription:** set the expert's `provider` field to `claude`. A value set in the local overlay replaces a tracked one. The expert's own `model` may then be a full model name.
- **Back to a provider:** set `provider` to the provider's registered name. Its `model`, when set, must again be a tier alias (`fable`, `opus`, `sonnet` or `haiku`).

### When a provider is spent, refuses, or does not answer

A provider's stop holds only its own jobs. They stay queued with their attempt unspent, while other providers' jobs, routines without a model and git sync carry on. The daemon is not halted.

- **Spent up to your boundary:** jobs wait until the window resets, you raise the boundary, or you release the provider with `/lazy-runtime.recover`.
- **Refusal** (a provider run that fails after HTTP 429 retries: balance exhausted, quota, suspended key): the provider is held for 30 minutes, then a job tries again.
- **Outage** (no answer or a server error): the hold is 5 minutes the first time and 30 minutes when it repeats in a row.
- **Recovery:** once a run succeeds, the hold and its warning end by themselves. A run that exits zero after retrying closes its job as usual.
- **API without a weekly limit:** spend never stops it; only a refusal or an outage does.
- **Unknown percent:** it holds nobody. If a ChatGPT login does not answer, or `codex` is not installed, you get one warning. Routines with a `run_when` condition on that provider do not run while its percent is unknown.
- **A limit that cannot be judged** (an invalid boundary, an unreadable accounts file or spend ledger): that provider's jobs wait, and the fault is reported.

Two constraints are worth knowing before you register an endpoint:

- **The base URL must be `api.anthropic.com` or a local proxy.** The current `claude` CLI rejects non-`claude-*` model names against a public `ANTHROPIC_BASE_URL` before any network call is made; only `localhost` and `127.0.0.1` are exempt. A public Anthropic-compatible host that is neither will fail to spawn no matter what the wizard writes, so point such a provider at a local proxy instead. The wizard repeats this reminder in the base URL question and again if the liveness probe fails.
- **An expert bound to a provider reaches its models only through the tier map.** If that expert sets its own `model` field, the value must be one of the four tier aliases `fable`, `opus`, `sonnet` or `haiku`. Any other value — a full model id, a provider-native name, `default` — is refused at dispatch and fails `/lazy-runtime.preflight`. Put the provider's own model names into the registry's tier map, and keep the expert's `model` a tier alias (or drop it and let the agent's tier apply).

## Common adjustments

**Preview before writing.** Run `/lazy-core.agent-models --dry-run` to see exactly which entries would be written and to which file, without making any changes.

**Project-specific tiers.** Run `/lazy-core.agent-models --scope=project` to record newly answered entries in this repo's settings. A project entry takes precedence over a global one. The wizard offers only agents that have no entry in either file, so this flag does not create an override for an agent already decided globally.

**After adding new agents.** The wizard is idempotent — running it again on a fully-configured vault reports "nothing to do". Run it freely after installing a new plugin or authoring a new agent; only the new agents surface.

**Changing an existing tier.** `/lazy-core.agent-models` never overwrites existing entries; it only adds missing ones and prunes dead ones.

**Relationship to install.** Every plugin's own install skill pre-seeds curated tiers for the agents it ships, through the same shared seeding step every LazyCortex plugin install calls — it reads the identical curated-tiers table this wizard uses, so a tier never drifts between the two paths. The seeding step finds that table through the core plugin's own resolution and never by scanning the plugin cache; if it cannot find the table it stops with a `sot-missing` error telling you to install `lazycortex-core` first, rather than falling back to a guess. An entry already seeded that way, or one already set to `default`, doesn't reappear in the wizard's missing list. `/lazy-core.agent-models` fills the remaining per-agent entries — anything not curated, plus your own project agents — across all discovered sources interactively. They do not overlap — install handles the bootstrap, this wizard handles everything discovered afterwards. That bootstrap step stays live on every re-install, too: if you never touched a seeded entry and the plugin later ships a different curated tier for that agent, the next install run silently rewrites it to match — a stale shipped default isn't something you decided, so it doesn't need your say-so to catch up. Once a seeded entry's tier no longer matches what it was seeded from, that entry is your pin, and install leaves it alone, whatever the curated table says afterward.

A bare string is treated as your pin with one exception: a seed written before seeds recorded their origin. If a bare value equals the agent's current shipped tier, install converts it to the seed object and reports it `converted`; from then on it follows the plugin's curated tier like any other untouched seed. If a bare value equals a tier that agent held earlier in the plugin's tier-table history, install converts it and moves it to the current tier, reporting it `refreshed`. The history is readable only when the tier table sits in a git checkout; when it is unreachable, only a match with the current tier converts. A bare value that matches no shipped tier, past or present, stays your pin.

**Seeding tiers for a plugin's agents.** Seeding is the install-time half of the same routing. A plugin's install step seeds the `lazycortex` group of `lazy.settings.json` with the curated tiers for the agents that plugin ships, at the install scope (project or user) it already resolved. A plugin install that can run the core command-line tool does this directly through its `agent-models-seed` verb; one that cannot dispatches the `lazy-core.agent-models-seed` skill, which runs that same verb. You do not invoke the skill yourself. It is idempotent — a re-run with unchanged inputs writes nothing — and it reports one line per agent with a state: `added` (new entry), `unchanged`, `converted` (a bare value that matched the current shipped tier was turned into a seed entry), `refreshed` (an untouched seed, or a bare value matching an earlier shipped tier, moved to the plugin's new curated tier) or `kept-local` (you pinned the tier, so it was left alone). The overall outcome is `seeded-N`, `unchanged` or `no-entries`; the verb never claims a seed it did not perform.

**After an automated rollout.** If a repo was brought current by `lazy-core.autosetup` rather than by you running the install chain by hand, expect only the curated-default agents to already have tiers. Run `/lazy-core.agent-models` yourself afterward to finish routing the rest — it picks up exactly where the automated run left off.

**After removing a plugin agent.** Nothing to do by hand — the next run of `/lazy-core.agent-models` prunes that agent's now-dead tier automatically and lists it in the report as pruned, naming which of the two proofs retired it (the agent dropped from a still-installed plugin — including a plugin-namespaced entry that turns out to name a skill rather than an agent, which can never route through the model hook — or the plugin itself gone from every marketplace). If the report also warns that an expert still references the removed agent, update that expert's `agent` field yourself; the wizard reports the warning but will not edit your expert config. Uninstalling a plugin that another marketplace still lists does not prune its entries — you might reinstall it, so its tiers wait until the plugin is truly gone.

**After disabling a plugin without uninstalling it.** Nothing to do by hand either — the wizard's enablement filter keeps that plugin's agents out of the missing list for as long as it stays disabled in this repo's settings, without pruning its already-written tiers (it might come back).

**Working across multiple projects.** If the same plugin is installed project-locally (project or local scope) in more than one repo, its agents only surface in the wizard for the repo where that install happened, including that repo's linked worktrees — the install-scope filter keeps a project-scoped plugin's agents from bleeding into an unrelated repo's wizard run. Installing the plugin at user (global) scope instead makes its agents visible in every repo that enables it.

**Registering a new provider endpoint.** Run `/lazy-core.providers add <name>` and answer the base URL, token variable name, four tier model names, and the billing questions when prompted. The skill refuses to write anything until the structural checks, the token-presence check, and a live `/v1/models` probe all pass.

**Removing a provider no longer in use.** Run `/lazy-core.providers remove <name>`. If any expert's `provider` field still names it, the skill lists those experts before you confirm — the removal itself still proceeds on confirmation, but you'll want to repoint those experts afterward.

## Failure modes

**`/lazy-core.agent-models` fails immediately: "invalid --scope value".** An unrecognised flag or token was passed. Only `--scope=auto`, `--scope=project`, `--scope=global`, and `--dry-run` are accepted. Re-run with a valid flag.

**`/lazy-core.providers` fails: "mode must be one of list|add|update|remove|account|limit".** The first argument is not a mode. Re-run with a valid one, or with no argument for `list`.

**`/lazy-core.providers` fails: "provider `<name>` is not registered".** `remove` or `update` named a provider that isn't in the local registry. Run `/lazy-core.providers list` to see the actual names.

**`/lazy-core.providers` fails validation on add/update.** A `claude-*` or `openai/` model name in a tier, a missing tier, billing fields that do not fit together, a token variable that can't be found in your environment or `~/.claude/.env`, or an endpoint that doesn't answer `<base_url>/v1/models` with `200` — each aborts the write with the specific check that failed, before anything is saved. Fix the named field and re-run.

**`/lazy-core.providers` fails: "`base_url` is required" or "`token_env` is required".** The wizard left a mandatory field empty. Re-run the command and answer both.

**`/lazy-core.providers` fails: "models must cover tiers".** One or more of `fable`, `opus`, `sonnet`, `haiku` is missing or blank. Supply all four.

**"billing must be one of", "codex_home is required for subscription billing", or "does not belong to ... billing".** The payment fields do not fit together. `api` takes `account`, and `subscription` takes `codex_home`, never the other's key.

**"weekly_limit_usd needs week_resets_at", or another account error.** The account record is incomplete or holds an unknown key. Re-run `/lazy-core.providers account <account>`.

**A provider row says the account is not declared, or that a model has no price.** The provider names an account this machine has no record of, or a limited account lacks a price for one of its models. Run `/lazy-core.providers account <account>`.

**A plugin install reports `sot-missing` while seeding tiers.** The curated tier table (`default-tiers.json`) shipped with the core plugin could not be found. Install the core plugin first, then re-run the plugin's install.

**A plugin install reports `settings-unparseable`.** The target `lazy.settings.json` is not valid JSON, and the seeding step leaves it untouched. Repair the file's JSON syntax, then re-run the install.

**Seeding reports `no-entries` for a plugin that ships agents.** The plugin's `<prefix>:<agent>` dispatch strings are missing from the core plugin's curated tier table, so there was nothing to seed. Until the table gains those entries, run `/lazy-core.agent-models` to assign the tiers yourself.

**`/lazy-core.providers` fails: "provider name 'claude' is reserved for the Claude subscription".** `add` or `update` was given the name `claude`. Choose another name. To run an expert on the subscription, set that expert's `provider` to `claude` instead of registering anything.

**Jobs of one provider stay queued.** The provider is spent up to your boundary, refused requests, or did not answer. Run `/lazy-core.providers list` to see which and until when. Wait for the hold to end, refill the balance, release it with `/lazy-runtime.recover`, raise the boundary with `/lazy-core.providers limit <name>`, or point the expert at the Claude subscription.

**`/lazy-core.providers list` warns that an entry is ignored, or an expert cannot find its provider.** The entry sits in the tracked `.claude/lazy.settings.json`, and the runtime reads providers only from the local overlay. Register it with `/lazy-core.providers add <name>`.

**An expert bound to a provider fails at dispatch or in preflight with "model must be one of the tier aliases".** The expert's own `model` field, or the one its routine sets, holds something other than `fable`, `opus`, `sonnet` or `haiku`. Change it to a tier alias (or drop it), and keep the provider's own model names in the registry's tier map.

**`/lazy-core.providers` refuses to write: "`.claude/lazy.settings.local.json` is not gitignored".** The local overlay path was removed from `.gitignore`. Restore the entry before the skill will write provider entries — it never writes machine-local endpoint facts into a path git would track.

## See also

- [install-and-audit](install-and-audit.md) — bootstrap lazycortex-core and verify your configuration baseline before setting up model routing.
