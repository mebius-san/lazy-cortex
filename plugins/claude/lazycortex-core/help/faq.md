---
chapter_type: faq
summary: "Answers on install, daemon setup, providers and spend limits, experts, routines, the sandbox, git staging, and MCP permissions."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-core.install
  - lazy-core.daemon-setup
  - lazy-core.setup
  - lazy-core.audit
  - lazy-core.checkup
  - lazy-core.autocheckup
  - lazy-core.autosetup
  - lazy-core.doctor
  - lazy-core.migrate
  - lazy-core.slim-context
  - lazy-core.agent-models
  - lazy-core.agent-models-seed
  - lazy-core.providers
  - lazy-core.daemon-authoring
  - lazy-core.git-status
  - lazy-core.git-unlock
  - lazy-core.iterate
  - lazy-core.scaffold-local
  - lazy-core.scaffold-sync
  - lazy-repo.mark-public
  - lazy-guard.check-public
  - lazy-guard.allow-mcp
  - lazy-routine.register
  - lazy-routine.unregister
  - lazy-routine.offer-protocols
  - lazy-runtime.recover
  - lazy-runtime.preflight
  - lazy-runtime.tick
  - lazy-expert.dispatch-job
  - lazy-expert.collect-job
  - lazy-expert.cancel-job
  - lazy-expert.list-jobs
  - lazy-memory.write
  - lazy-memory.index
  - lazy-memory.mark-persona
  - lazy-memory.reflect
  - lazy-log.bullets
  - lazy-log.clean
  - lazy-log.recall
  - lazy-log.summary
  - lazy-log.timeline
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: fd60a044c6703939616eb576073e98551c3314940cbfab420927911d1747d54f
code_sha: d0419b92e28301c19f7f6a0f07bb586137fd49170186fcc10b596608db1e78d1
---
# FAQ

## When should I run `/lazy-core.install` versus `/lazy-core.setup`?

`/lazy-core.install` installs one plugin — `lazycortex-core` — by syncing its rule templates and authoring templates into the target `.claude/` directory, and seeding `lazy.settings.json` with the built-in agent-model defaults. `/lazy-core.setup` is the meta-installer: it discovers every enabled plugin that ships a `<namespace>.install` skill (or opts in via `lazy_setup_phase:` frontmatter) and runs them all in the correct order, with `lazy-core.install` going first.

Before any plugin installer runs, `/lazy-core.setup` automatically migrates `.claude/lazy.settings.json` to the current per-section schema (Step 0). This happens transparently — you do not need to run a migration command by hand, and you do not need to know which schema version you are on. If the migration step fails, setup surfaces the reason and stops before touching any plugin files. Step 0 also records which files are already uncommitted before anything is written, so the closing `/lazy-core.migrate` stage can tell the install chain's own writes from your uncommitted work.

Use `/lazy-core.install` directly when you want to re-sync just the core plugin after a `lazycortex-core` update. Use `/lazy-core.setup` after any plugin update, after enabling a new plugin, or on a fresh project clone — it is the single command that brings all plugins current in one pass, settings migration included.

After a run in which no child failed, `/lazy-core.setup` also records which plugin versions it succeeded on, in `.state/lazy-core.setup.<plugin>.json`, and commits those stamp files with a `Lazy-Watch: skip` trailer. A rollout reads the record to decide whether setup is needed again. A failed child means no stamp, so the project still counts as needing setup. The stamp records the version whose steps really ran, so a session opened before `/plugin update` stamps the old version. A declined child does not block the stamp. If the step reports `failed: dirty` or `failed: commit-refused`, clear what the message names and run setup again. The report also lists any API provider without a weekly limit and any provider the runtime cannot read.

---

## Do I need to migrate `lazy.settings.json` by hand after a plugin update?

Almost never. `/lazy-core.setup` runs a settings migration as its first step (Step 0) before any plugin installer touches the file, and ends with `/lazy-core.migrate`, which repairs the other state an update can leave behind (see the next question). The migration ladder upgrades each section of `.claude/lazy.settings.json` to the current schema automatically. The step is transparent: if nothing needs to change, it prints `migrated: 0 sections (N up-to-date)` and continues; if sections are upgraded, it lists each one in the Step 6 report. Only if the migration itself errors (a malformed ladder entry) does setup stop and ask you to investigate.

The one case that needs you is an `unmigrated: <section> in <settings path>` line, printed beneath the Step 0 result and repeated in the Step 6 report. It means a section carries no `_version` and its data does not reveal which schema version it follows, so the ladder left it exactly as stored rather than guess. It can be the `review` section of the tracked file, or a section of your local overlay, `.claude/lazy.settings.local.json`, to which the tracked file gives no version. The line itself names the fix: stamp `_version` in that section of the named file, then run `/lazy-core.setup` again so the migration can pick it up. Until you do, the line reappears on every run; nothing else is blocked and the run is not aborted. The `review` section is treated this way so that classes and experts you removed on purpose do not come back.

---

## What does `/lazy-core.migrate` do, and what do I do when it reports `failed: dirty`?

After a plugin update your repository can still hold state in the old shape. Plugins that need that state repaired ship ordered migration steps, and `/lazy-core.migrate` applies every step that still applies to your repository, without asking questions. It runs as the last stage of `/lazy-core.setup`, so you rarely invoke it yourself. Before the first step it commits whatever the install chain just rewrote, then it commits each applied step on its own with a `Lazy-Watch: skip` trailer (so no `git` routine reacts to it), and finally stamps each fully migrated plugin with the version it reached in `.state/lazy-core.migrated.<plugin>.json`. A stamped plugin is not offered its steps again.

`failed: dirty: <paths>` means you have uncommitted work on paths a step would rewrite, so the step did not start and nothing was written. Under `/lazy-core.setup` those are paths that were already uncommitted before the setup run, since the install chain's own writes are committed first. Commit or discard the changes on those paths and re-run `/lazy-core.setup`. Other outcomes: a step reported `not-applicable` needed something your repository does not have (a feature that is not configured) — its changes are rolled back, later steps still run, and nothing needs fixing; once the plugin is stamped, that step is not offered again, even if you configure the missing piece later. A step that ends `failed` is rolled back, the plugin's later steps are `blocked`, and the plugin stays unstamped until every step ends `applied` or `not-applicable`. `failed: commit-refused` means the git guard or a hook refused the commit, typically because the index holds staged content; clear what the message names and re-run. `failed: outside-writes: <paths>` means a step changed files it did not declare; the skill rolls back everything the step changed (your earlier uncommitted work is left alone), and the step needs a fix from the plugin's maintainer. An `invalid` row in the report means a step file, stamp file, or step condition could not be read or judged. A check that crashes counts here too: the step is not skipped as if there were nothing to migrate, and it stays for the next run. A check that crashes while confirming a finished step ends that step as `failed: not-done`. For an `invalid` row, update the plugin, and a broken stamp file under `.state/` can be deleted so the next run re-judges every step. The install-chain line of the report (`committed`, `none`, `skipped`, or `failed: commit-refused` / `failed: snapshot-missing`) tells you whether the files the install chain rewrote were committed before the steps; when it failed, steps that write those files end `failed: dirty`, so clear what it names and re-run `/lazy-core.setup`. If the plan itself ends `failed`, the usual cause is a `lazy.settings.json` that is not valid JSON; fix the file and re-run. After any `applied` step, restart open Claude Code sessions and the runtime daemon so they pick up the migrated state.

---

## Do I need to re-run `/lazy-core.install` after a plugin update?

Yes. `/plugin update` refreshes the plugin cache but does not re-sync rule files into `.claude/rules/`. Your project keeps running the old rule content until you explicitly re-run `/lazy-core.install` (or `/lazy-core.setup`, which includes it). The re-run itself is silent: rule files are plugin-owned mirrors, so the install skill byte-compares each one and overwrites whatever has fallen behind, without asking. If you want different content in a rule, write your own rule file rather than editing the mirror — an edited mirror is indistinguishable from a stale one and gets replaced. A rule the plugin no longer ships is left in place, never deleted.

---

## Where did my scaffold registry go, and what happens to the old `## Registry` block in `lazy-core.scaffold.md`?

The registry that tells Claude which template to start from for a new file now lives in `.claude/scaffold.registry.json`, not inside a `## Registry` block in the `lazy-core.scaffold.md` rule. `/lazy-core.install` handles an older setup for you: before it copies any rule, it moves the old block's entries, your `_local` ones included, into the registry file and reports `migrated`; with no block to move it reports `no-block`. After that the rule is an ordinary plugin-owned mirror, refreshed like the others. If the block or the registry file does not parse, install stops that step, writes nothing, and reports the message verbatim, so fix the file named and re-run. To add or drop your own entries use `/lazy-core.scaffold-local`.

---

## Why did `/lazy-core.install` change a value in `lazy.settings.json` I already had, without asking?

Because that value is one the plugin wrote for you in the first place, and a newer version of it now writes something different. Inside files you own — `lazy.settings.json`, `settings.json`, the sandbox and permission files — most keys are yours: `/lazy-core.install` adds what's missing and leaves what's there byte-for-byte. A narrower set of values are ones this skill (or a sibling install skill it dispatches, like `lazy-core.agent-models-seed`) composed on your behalf and still owns — an agent-model tier it seeded, an expert entry's `agent` and `git_author` pointers. For those, presence on disk is not proof they're current: a step that only checked "is the key there?" would leave a stale pointer in place forever, even after the shipped default it was written from moves. So every step that seeds one of these values re-reads what's on record and compares it against what it would write today — absent gets written, matching is left alone, and a value that still matches what was originally seeded is refreshed to the new shipped form, silently.

The one case this never touches is your own edit. Agent-model entries carry this distinction explicitly: an entry the plugin seeded is recorded as `{"tier": ..., "seeded_from": ...}`, while a bare tier string is your pin — written by hand or by `/lazy-core.agent-models`'s own wizard — and is left alone, with one exception: a bare value from before seeds recorded their origin that equals the key's current shipped tier is converted to the seed object (reported `converted`, naming the bare value it replaced), and one equal to a tier the key held earlier in the shipped table's git history is converted and moved to the current tier (reported `refreshed`). A bare value that matches neither stays your pin. The moment you change a seeded entry's `tier` away from its `seeded_from`, it stops being install-managed and is reported `kept-local` on every future run. Registering an expert works the same way: a candidate already registered under its canonical key has its `agent` and `git_author` fields corrected in place if they've drifted from what the plugin would derive today, but every field you own on that entry (`model`, `workspace`, `merge`, `arguments`) is left exactly as you set it.

---

## My sandbox's recorded read paths shrank after a `/plugin update` — is that a bug?

No. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync` — run by `/lazy-core.install`, offered by `/lazy-core.doctor`'s D13 fix and by `/lazy-runtime.preflight`, and run again by the expert pump before every job — rebuilds both allowlists from a fixed set of sources on every call rather than appending to what is recorded. The sources are the repo root (read and write), the daemon write root `${XDG_CACHE_HOME:-~/.cache}/lazy-runtime/<checkout name>/` (read and write), on macOS the host's per-user temporary directory (the `/var/folders/…/T/` location, in its spelled and its resolved form, read and write, with no link inside it followed), the LazyCortex marketplace's plugin cache root as one read entry (never a versioned `<plugin>/<version>` directory), the paths the local overlay `.claude/lazy.settings.local.json` declares under `sandbox.filesystem.allowRead` / `allowWrite`, and the external directories that overlay confirms under `external_dirs.confirmed` (read and write). Each source is recorded as spelled and as it resolves through the links above it. A symlink inside a writable place, or one standing in place of a source, is never followed, because a job could have made it. A recorded entry that comes from none of them is dropped — a dead version-pinned cache directory left behind by a `/plugin update`, but also a shared cache such as `~/.cache/mypy` that someone added to the sandbox file by hand. Dropped paths are reported as `removed_read` / `removed_write` in the sync's receipt, and install carries an INFO line naming them.

If a job still needs a dropped path, it is a project path: declare it under `sandbox.filesystem` in the local overlay of the checkout the daemon runs from, and the next job picks it up. Entries under `sandbox.filesystem.allowRead` / `allowWrite` in the tracked `lazy.settings.json` are ignored, because a job can write that file and would otherwise widen its own sandbox. Tool caches need no grant at all — the plugins' wrappers and the pump send them into the write root. Temporary files need none either: on macOS the sync records the per-user temporary directory itself, because `mktemp` and the system's other temp-file calls write there whatever `TMPDIR` says.

---

## My runtime daemon still behaves like an old version after I updated the plugin — why?

This should now be rare: between cycles the daemon checks which `lazycortex-core` version Claude Code's install registry records for its repository or for you, and when that differs from the one it runs, it restarts itself in place onto it — no operator action needed. While a halt waits for you, it does not restart. If you still see stale behavior, the remaining cause is the launch shim itself: a small script at `.claude/bin/lazy.runtime.sh` resolves the cached build each time the daemon starts, and if the shim's own content is stale — drifted from the version the plugin currently ships — it can carry an outdated resolution rule. `/lazy-core.install` re-syncs the shim on content drift (state **refreshed** in its report), so re-running it after a plugin update is what gets a supervised daemon's launcher current; `/plugin update` alone only installs the new version that the shim and the daemon pick up.

---

## Which bump level requires what action from me?

A **patch bump** (e.g. `1.0.0` → `1.0.1`) is safe to drop in with no action — the plugin cache updates automatically when `autoUpdate: true` and the change is backward-compatible. A **minor bump** (e.g. `1.0.0` → `1.1.0`) means new rules, settings keys, or templates were added; re-run `/lazy-core.install` (or `/lazy-core.setup`) to pick them up. A **major bump** (e.g. `1.0.0` → `2.0.0`) means user-data migration is required — read `CHANGELOG.public.md` for the migration steps before re-installing. The README banner at the top of each plugin describes this same contract.

---

## What's the difference between `/lazy-core.audit`, `/lazy-core.doctor`, and `/lazy-core.slim-context`?

`/lazy-core.audit` is a read-only startup-context and compliance scan: it shows what actually loads into context (rule sizes, loading behavior), checks skill/agent/rule authoring compliance (Execution-Discipline preamble, no-Optional headings, narrative padding, and — for skills, agents, and commands alike — whether each `description:` states an invocation trigger rather than just a mechanism), checks help-doc coverage and staleness against each plugin's README scenarios, checks that the instructions in skills, commands, and agents are written in English (a line in another language is a WARN, unless it is data in a code span or quotes), and reports the expert-runtime config across twenty-two sub-checks. Four of them are worth knowing by name. The worktree-environment check is informational: when an expert runs with `workspace: branch`, its jobs execute in a fresh git worktree that holds only tracked files, so a gitignored environment such as a virtualenv is absent unless `daemon.git.worktree_links` or `daemon.git.worktree_bootstrap_cmd` provides it. If both are empty, the audit reports an `[INFO]` under `worktree_environment` naming those experts; a plugin install such as `/lazy-python.install` adds its own links. D20 is a WARN for every key that is read only from the local overlay `.claude/lazy.settings.local.json` yet sits in the tracked `lazy.settings.json`, where it enables nothing (the list is in the question on what is safe to commit). No skill copies such a value into the overlay: find in git who wrote it, remove it from the tracked file, and set it in the overlay yourself if you want it. D22 reports an API provider with no weekly limit (INFO) and a provider whose settings cannot be used (WARN). D21 is a WARN for an expert entry that lists `aspects` while its agent declares `aspects: false`: such an agent takes no aspects, so the runtime leaves them out of the job. Either drop the aspects from the entry or point the entry at an agent that takes aspects. The audit makes no changes.

`/lazy-core.doctor` is the broader health check: it verifies consistency across rules, agents, skills, commands, settings, memory, hooks, and CLAUDE.md files, confirms every installed plugin is at the latest marketplace version, and delegates to sibling audit skills — `lazy-guard.check-public`, plus each installed plugin's own `<namespace>.audit` skill, when that plugin is enabled and its own opt-in condition (an answer file, a configured scope, a non-empty settings section) is met. `lazycortex-core` is the only plugin in the marketplace that ships its own doctor; every other plugin — including `lazycortex-diagram`, `lazycortex-experts`, `lazycortex-observe`, `lazycortex-obsidian`, `lazycortex-pilot`, `lazycortex-python`, `lazycortex-review`, `lazycortex-specs`, and `lazycortex-wiki` — ships exactly one `<namespace>.audit` skill that `/lazy-core.doctor` folds into its own report, so this is the single health-check entry point across the whole marketplace rather than one doctor per plugin. Unlike audit, it offers targeted fixes you can accept interactively, plus a per-warning waive loop. Fixes that have exactly one correct result are applied during the run without a question and listed under `### Applied`. The spec catalog is one such case: when the specs plugin is installed and at least one product is registered, `/lazy-core.doctor` runs the specs plugin's `doctor --apply` repair with no question to you, and that repair commits its own writes. Spec-catalog repairs therefore land without being offered. Any repair that could not land comes back as a FAIL in the Spec subsection with the reason, and you re-run once the reason is cleared. The spec audit then runs read-only and names the repair route for each of its own findings, and a gate-precedence finding, which has two valid repairs, is still offered as a choice.

On the checkout the daemon runs its jobs in, `/lazy-core.doctor` also probes every check and test command inside the sandbox. It reads the open `sandbox_denied` incidents from the error ledger (one FAIL each, naming the refused paths), then runs one `claude -p` session confined exactly like an expert job that executes every installed `cli/chk-<language>` and `cli/tst-<language>` wrapper. A refused path is a FAIL; a check or test that failed for its own reasons is a WARN labelled as not a sandbox problem. The probe spends model tokens and runs every suite, so it takes minutes. The doctor never writes a grant: a project path goes into the local overlay under `sandbox.filesystem`, and a tool cache or temporary file that was refused is reported as a defect of the plugin's wrapper.

`/lazy-core.slim-context` is action-oriented: it slims oversized rule files (moving reference material into agent definitions) and audits global `settings.json` for project-specific entries that should move to local settings. Run it when startup feels slow or after adding new rules/agents — audit and doctor tell you something is off, optimize is one of the skills that fixes it.

Run `/lazy-core.audit` for a quick read on context footprint, `/lazy-core.doctor` when something in the config feels broken and you want it repaired (mechanical fixes applied, the rest offered), and `/lazy-core.slim-context` specifically to shrink startup context.

---

## When do I run `/lazy-core.checkup` instead of `/lazy-core.audit` or `/lazy-core.doctor`?

Run `/lazy-core.checkup` when you want one pass over everything and a single question at the end about what to fix. It is pure orchestration: it runs `/lazy-core.audit` and `/lazy-core.doctor` (the doctor in report-only mode, so it does not start its own fix loop), then merges every finding into one table per section — the repo-level section first, then one section per plugin in alphabetical order. Each row carries a severity (`FAIL`, `WARN`, `INFO`), a resolution, the skill that raised it, the path, the problem, and a suggested fix. Nothing is changed during this read-only pass.

The `Resolution` column tells you whether a fix is worth asking about: `mechanical` means the change follows unambiguously from what was read, `selective` means you must choose between defensible changes, and `report-only` means no change is expected. A finding that arrives without a resolution counts as `report-only`. If no finding is `mechanical` or `selective`, the run prints the table and ends without asking you anything.

Otherwise it asks once, as a multi-select, which fix-flows to run: `/lazy-core.slim-context`, the doctor's interactive fix loop, one option for each fix-flow another installed plugin publishes, or "Nothing — done". The chosen flows run one after another, each finishing before the next starts. Use `/lazy-core.audit` alone for a quick read on context footprint, `/lazy-core.doctor` alone when you want the per-finding repair loop straight away, and `/lazy-core.checkup` when you want both reads merged before deciding. The weekly `lazy-core.autocheckup` routine is the no-operator counterpart: it runs the checks on a schedule and applies only mechanical fixes.

---

## What is `lazy.settings.json` and why does it exist alongside `settings.json`?

`lazy.settings.json` is a separate config file used by the `lazy-core.model-router` hook to route subagent dispatches to model tiers (`haiku`, `sonnet`, `opus`, `fable`, or `default`). It lives alongside the Claude Code `settings.json` files but is not read by Claude Code itself — it is read by the hook at dispatch time.

The file exists separately because model-routing preferences are architectural decisions (cheapest agent for Explore work, strongest for commit-message generation) that belong in a structured config, not interleaved with per-tool permission lists. Run `/lazy-core.agent-models` to fill and update it interactively. The scope rules are: entries under `_user.*` go to the global `~/.claude/lazy.settings.json`; entries under `_project.*` go to the project `.claude/lazy.settings.json`; plugin-domain groups go to the plugin's own install scope.

---

## What is safe to commit to git, and what should stay gitignored?

The tracked `settings.json` files (global `~/.claude/settings.json` and project `.claude/settings.json`) are for enablement-only entries: `enabledPlugins`, `enabledMcpjsonServers`, `hooks` registrations, non-secret `env` vars, model selection, and status-line config. Per-tool permission entries (`permissions.allow`, `permissions.ask`), `additionalDirectories`, and machine-specific `env` values belong in the gitignored `settings.local.json` files. Committing permission lists leaks your personal risk preferences to teammates who may have different policies. The `lazy-guard.settings` PreToolUse hook enforces this split by intercepting writes to settings files that violate it.

The same split applies to `lazy.settings.json[daemon].metrics` (written by `/lazy-core.daemon-setup`): the `enabled` flag and `repo_label` are tracked (they're a shared design decision), while the allocated port lives only in the gitignored local overlay, because a port that is free on one machine can be taken on another. `daemon.run_here` is the deliberate exception to "per-machine stays local" — it is a hostname-to-checkout-path map and lives in the **tracked** file on purpose, so the pairing travels to every clone (see the Dropbox/iCloud question below). `daemon.token_env` is the opposite case: it is read only from the gitignored local overlay `.claude/lazy.settings.local.json` of the daemon's checkout, together with the whole `daemon.supervisor` block, `daemon.git.worktree_bootstrap_cmd`, `daemon.git.post_push_hook`, `daemon.git.allowed_hooks`, the `providers`, `sandbox` and `live_session` sections, `external_dirs.root`, and `external_dirs.confirmed`. The daemon runs outside the sandbox and a job can write the tracked file, so a tracked value of any of these keys is ignored. `/lazy-core.setup` names each such key it finds, and its closing migration removes them from the tracked file without copying them anywhere. Set the ones you want in the overlay of the checkout that needs them; the removed values stay in git history. A routine command of your own also counts only from the local file (see the question on refused routine commands). The files that grant rights — the two local settings files and the recorded sandbox — must never be tracked: no unattended pull, branch switch or merge takes a commit that tracks one.

---

## Why doesn't `/lazy-core.install` write a `deny` list into my permission file anymore?

Earlier versions did: a `permissions.deny` block in the checkout's `.claude/settings.local.json` blocked absolute-path `find`, recursive `grep -r`/`rg` scans, and — for one release — `ls` on any absolute or home-relative path, meant to keep a headless expert spawn from walking the whole filesystem. That block is gone. `/lazy-core.install` now writes only the `allow` list into `.claude/settings.local.json` (`Read`, `Write`, `Edit`, `Glob`, `Grep`, `Bash`, `Skill`, `WebSearch`, `WebFetch`, plus `Bash("${LAZYCORTEX_PYTHON:-python3}" *)` and the sibling `Bash(lazycortex-<short> *)` patterns other plugins' installers add) — no `deny` entries at all.

The reason is where confinement actually belongs. What an expert spawn may reach on disk is the sandbox's job: `.runtime/sandbox.settings.json`, loaded only via the expert pump's `--settings` flag for that one spawn, resolved-path aware, and OS-enforced. `.claude/settings.local.json`, by contrast, is loaded by every session in the checkout — including your own interactive one — so a `deny` rule written there ends up policing you, not the expert it was meant to confine. Permission posture in that file is your call now; install stopped making it for you.

If an older install already wrote `deny` entries into your `settings.local.json`, re-running `/lazy-core.install` does not remove them — install only adds what's missing to a consumer-owned file, it never subtracts. Delete them yourself if they're now blocking something you need in your own interactive session (a `find`, `grep -r`, `rg`, or `ls` call over an absolute or home-relative path being the usual culprit).

---

## When should I use `/lazy-core.agent-models` versus editing `lazy.settings.json` by hand?

Always use `/lazy-core.agent-models`. The skill enforces structural routing rules that hand-edits routinely miss: `_user.*` group entries belong in the global `~/.claude/lazy.settings.json`, `_project.*` entries belong in the project `.claude/lazy.settings.json`, and plugin-domain groups follow the plugin's install scope. Writing an entry to the wrong file produces a split-brain config that `lazy-core.audit` will flag as a finding. The skill also reads `default-tiers.json` to surface curated tier suggestions for every known LazyCortex agent, and it is idempotent — a second run on a fully-configured vault returns "nothing to do" immediately. If you want to see what it would write without touching anything, pass `--dry-run`.

Every entry the wizard writes is a bare tier string — your pin. An entry an install skill seeded on its own, before you ever ran the wizard, looks different on disk: `{"tier": "sonnet", "seeded_from": "sonnet"}`, recording the shipped default that was in force when it was seeded. That distinction only matters if a plugin's shipped default later moves — a seed still matching its own `seeded_from` may be silently refreshed to the new value by a later `/lazy-core.install` re-run, while a bare string is left alone, and so is a seed you've already edited (its `tier` no longer equals `seeded_from`). The one exception is an old seed written before seeds recorded their origin: if a bare value equals the key's current shipped tier (or one it held earlier in the shipped table's git history), the next install re-run converts it to the seed object.

The only time hand-editing `lazy.settings.json` is appropriate is when you are deliberately overriding a tier for a single project (using `/lazy-core.agent-models --scope=project`) and you want to inspect or revert the exact entry afterward. Even then, use the skill for the write and only read the file to verify.

When `/lazy-core.agent-models` runs as part of a non-interactive rollout chain (no wizard, no user channel), only the curated batch behaves the same as an interactive run: entries whose dispatch string is a key in `default-tiers.json` still auto-apply at their template tier, because a plugin-shipped default is a recorded decision, not a guess. Everything else — agents with no curated default — is left missing and reported `needs-interactive`; a normal interactive run of the skill picks those up afterward.

The skill also prunes automatically, on two separate proofs. First, any configured entry whose plugin agent file has since been deleted (the plugin is still installed, but its cache no longer has that agent stem) is removed with no prompt — a tier for a deleted agent is dead config, not a decision. This same proof also catches a plugin-namespaced key whose stem names a skill rather than an agent (e.g. `superpowers:brainstorming`): the `lazy-core.model-router` hook only ever matches `Agent(subagent_type: …)` dispatches, so a skill is never routed through that key and no install step re-seeds it — it is pruned exactly like a deleted agent's entry, with no exemption for being skill-shaped. Second, an entry is pruned the same way when the owning plugin itself has been retired rather than merely uninstalled: its name is absent both from your installed-plugins list and from every registered marketplace's catalog, so there is no path back to reinstalling it and no way the entry could ever resolve again. A plugin you simply uninstalled — but that still stands in its marketplace — keeps its entries, since reinstalling it would make the config apply again. Both proofs apply in interactive and non-interactive runs alike. If a pruned dispatch string is still referenced by an expert's `agent` field, the skill leaves that expert entry alone and reports a warning instead of guessing; you decide whether to repoint or remove it.

---

## When does `/lazy-core.setup` help versus running each plugin's install skill manually?

`/lazy-core.setup` is the right default after any multi-plugin change: it discovers all enabled plugins automatically (no list to maintain), migrates `lazy.settings.json` to the current schema before any installer runs, resolves dependency order (core before others, post-install configurators last), and continues even if one child fails so you get a single coherent summary rather than hunting for which installer you missed. It is also idempotent — every child skill is idempotent, so re-running setup after a partial failure is safe.

Run a plugin's install skill directly only when you want to re-sync exactly one plugin and you are certain it has no cross-plugin dependencies. The most common case is a `lazycortex-core`-only update where running `/lazy-core.install` is faster and clearer. For everything else — fresh clone, adding a new plugin, upgrading multiple plugins at once — `/lazy-core.setup` is the single command that brings the whole project current.

---

## How does `/lazy-guard.allow-mcp` decide which MCP tools to auto-allow?

It uses a 3-bucket classifier applied per tool, not per server. Read-shaped verbs (`get_*`, `list_*`, `search*`, `status*`, and similar) and low-risk writes that create easily-undone content go to `permissions.allow` — no prompt. Irreversible or hard-to-recover verbs (`delete_*`, `remove_*`, `reset`, `checkout`, force-pushes) go to `permissions.ask` — always prompt. Everything else — medium-risk tools like `git_commit` — is skipped entirely: neither list, so Claude Code's built-in per-call prompt still applies and you decide in the moment. A tool you've already pinned to a bucket yourself is never re-classified or moved by a later run.

When `/lazy-guard.allow-mcp` runs inside a non-interactive rollout chain, it never guesses at a preference. Additions at a scope that's already inferable from existing entries apply silently — that's a mechanical extension of a trust decision you already made interactively. Anything that would reverse a prior `allow` choice, resolve an ambiguous or undetermined scope, or decide whether to install the SessionStart preload hook at all is left untouched and reported `needs-interactive`, waiting for you to run the skill yourself.

By default the skill writes to the gitignored `settings.local.json` at the appropriate scope (global for servers defined in `~/.mcp.json`, project for servers defined in `./.mcp.json`) rather than the tracked `settings.json`, because permission choices are personal and shouldn't leak into commits teammates inherit. It always shows the planned diff — allow adds, ask adds, skipped tools — before writing.

---

## Do I need to enable the expert runtime, or is it on by default?

No install-time question gates it anymore. `/lazy-core.install` always writes the flat `daemon` and `routines` sections into `.claude/lazy.settings.json`, creates `lazy.settings.json[experts]`, copies the `lazy.runtime.sh` shim to `.claude/bin/`, bootstraps `.experts/`, and registers the built-in `lazy-expert.pump` routine — the only precondition is that the current directory is (or can become) a git repo, since the runtime's tracked config and commits need one. All of it is driven by `/lazy-runtime.tick` just as well as by a background daemon, so none of it waits on a daemon to exist.

What is still opt-in is `daemon.enabled` — whether a background daemon actually supervises the project, versus you ticking it by hand. Install seeds it `false` on first run, silently, and never asks about the daemon at all: a project declares itself daemon-supervised through `/lazy-core.daemon-setup`, not by answering a prompt at install time. With it `false`, every routine, expert, and runtime artifact is already in place and runnable — `/lazy-expert.dispatch-job` and the rest of the `/lazy-expert.*` skills work immediately, and you drive routines and queued jobs by hand with `/lazy-runtime.tick`.

To make a project daemon-supervised, run `/lazy-core.daemon-setup` — it offers to flip `daemon.enabled`, then asks the `run_here` question and installs the supervisor and metrics endpoint described in the next questions. A background daemon also needs its own `daemon.token_env` set before it will actually start — see the next question.

---

## Does `/lazy-core.install` set up the background daemon?

It never sets one up for a project, but it can keep an existing one current. Install seeds the whole runtime layer — the `daemon` and `routines` sections, the built-in routines, `.experts/`, the expert registry, the spawn sandbox — and none of it needs a daemon, since `/lazy-runtime.tick` drives it by hand. The daemon itself belongs to `/lazy-core.daemon-setup`: it decides whether a daemon supervises the project (`daemon.enabled`), which machine and checkout drive it (`daemon.run_here`), installs or removes the launchd / systemd supervisor unit, chooses on macOS between a start at login and a start at boot, and provisions the metrics endpoint. Run it rarely — when a project gets a daemon, when the daemon moves to another machine or checkout, or when the daemon never starts because no unit was installed. It expects `/lazy-core.install` to have run first and stops with a pointer to it otherwise. Two repairs stay with install: it removes a supervisor unit on a checkout the project does not name, and when the project's daemon is enabled and runs from another checkout on this host (the one `daemon.run_here` names), it brings that checkout's gitignored sandbox and permission files and its supervisor unit current through the `daemon-unit sync` step (Step 13.6). That step never writes a tracked file in the daemon checkout and never provisions metrics. A unit change that is due while an expert job runs is deferred, and the daemon applies it once the job ends. For a daemon that starts at boot, only you can change the unit, so the report carries a command for you to run; if the named checkout does not exist yet, install reports `daemon-checkout-missing` and you clone it there first. Its answers land in the tracked `lazy.settings.json`, so commit that file afterward. The one thing it never writes is `daemon.supervisor.dev_mode`: that is your own key, set to `true` in the local overlay to run the daemon from the checkout's plugin sources, and with it absent the daemon runs from the installed plugins. The skill reports it but never derives, asks about, or writes it. Once the supervisor is in place, daemon-setup also runs the same sandbox probe the doctor answer above describes, so a check that the sandbox would refuse shows up now rather than as a blocked job later.

---

## Can the daemon start at boot on macOS, before anyone logs in?

Yes. `/lazy-core.daemon-setup` asks once whether the daemon starts at login or at boot, and records the answer as `daemon.supervisor.start_at_boot` in the local overlay. To switch later, change that key and run the skill again. A start at login needs no password, but after a reboot the daemon waits until you log in. A start at boot runs at once, under your user. Installing, changing or removing that unit needs your password, so the skill reports `launchd-awaiting-operator` and prints one command for you to run in your own terminal. The command stops by itself, with everything as it was, while an expert job is running, and you can run it again if it broke off. Restarts and plugin updates need no password.

Before a login the daemon has less than you might expect. The login keychain is locked, so the Claude token must come from `daemon.supervisor.env_files` or `login_shell`, and git must need neither the keychain nor `ssh-agent`. Apps of the login session, such as Dropbox, are not running. With FileVault on, nothing starts until the disk is unlocked. macOS may also refuse such a service the protected folders (Desktop, Documents, Downloads, cloud folders).

---

## Why did `/lazy-core.daemon-setup` switch off plugin auto-update in my daemon checkout, and what is the lock?
 
Every expert job is a Claude Code session, and a session updates plugins on its own when it starts. Left alone, that would change the plugins under a running daemon at any moment, whereas the daemon checkout is meant to get a new plugin version only through a deliberate rollout. So once the supervisor step has run on the checkout, `/lazy-core.daemon-setup` (Step 5d) locks plugin auto-update there without asking. It writes only into gitignored local files of that checkout, so there is nothing to commit. In `.claude/settings.local.json`, `env.DISABLE_AUTOUPDATER` is set to `"1"`, `env.FORCE_AUTOUPDATE_PLUGINS` is absent, and every declared marketplace carries `autoUpdate: false`. A marketplace declared only in the shared settings is copied there, and the local lazycortex settings record the copy so it keeps following the shared declaration. Your own keys stay as they were.
 
The step reports one of four states. `autoupdate-locked` means it wrote the keys and lists what changed. `autoupdate-already-locked` means they were already in place. `autoupdate-skipped-not-run-here` means this checkout is not the one `daemon.run_here` names for this host, so nothing was written. `autoupdate-failed` means the local settings file is not a JSON object; the skill prints the error and leaves the file as it was, so fix the file and re-run `/lazy-core.daemon-setup`. If the tracked `.claude/settings.json` sets `env.FORCE_AUTOUPDATE_PLUGINS`, that setting turns updates back on and the lock cannot override it; the state carries a `-force-in-tracked` suffix, and you remove the setting from the tracked file yourself.
 
You rarely need to run anything for this. `/lazy-runtime.preflight` reports a daemon checkout without the lock as a repo-level `fail` naming the missing keys and offers to lock it, `/lazy-core.doctor` applies the same lock once per run without a question, and `lazy-core.autocheckup` applies it as one of its mechanical fixes. The expert pump also writes the lock before the next job if you answered `leave` in preflight.
 
---
 
## Why does the runtime daemon refuse to start without `daemon.token_env` set?

A daemon is a standing background process, and every LLM call it makes has to spend under some account — with no name for that account, it would silently run on whatever account the machine happens to be logged into at that moment. `daemon.token_env` closes that gap: set it, in the gitignored local overlay `<repo-root>/.claude/lazy.settings.local.json[daemon]` of the checkout the daemon runs from, to the name of an environment variable holding this daemon's own OAuth token (a plain string, e.g. `"CLAUDE_TOKEN_MYPROJECT"`). At startup the daemon resolves that variable — the real environment first, then a matching line in `~/.claude/.env` — and exports the result as `CLAUDE_CODE_OAUTH_TOKEN` to every job and routine it spawns afterward. Left absent, blank, or naming a variable that resolves nowhere in either source, the daemon exits immediately with an error naming what's missing, rather than starting anyway on the ambient login.

`/lazy-core.install` never seeds this key for you — add the token to `~/.claude/.env` (or the real environment) and point `daemon.token_env` at its variable name yourself before the daemon's first start. A value still sitting in the tracked file is not read: the daemon behaves as if the key were absent and refuses to start. `/lazy-core.audit` (D20) and `/lazy-core.doctor` report each such key as a WARN, and `/lazy-core.setup` removes it from the tracked file and names it. Nothing copies it into the overlay; you set it there yourself. `/lazy-runtime.tick`, by contrast, needs no token: it is never a standing process, so it always runs under whichever account you are already using when you invoke it by hand.

Naming an explicit token also decides which subscription readings the daemon shares: readings are kept per account (told apart by a digest of the exported token, or the machine login's account id when no token is set), so one account hitting its usage limit does not hold daemons that spend under another.

---

## How do I set up monitoring for the runtime daemon?

Run `/lazy-core.daemon-setup` — `/lazy-core.install` never touches the daemon or its metrics. Monitoring is offered only on a project that is daemon-supervised (`daemon.enabled: true` — see the previous questions) and a checkout that actually runs the daemon locally. Once `daemon.enabled` is true and the `run_here` question confirms this machine and checkout are the pair on record, and the supervisor is installed, the skill asks once whether to enable the daemon's Prometheus `/metrics` endpoint — exposing routine ticks, errors, tokens, and queue depth on a loopback HTTP port for a Prometheus-compatible scraper. Answering "No" is recorded permanently and you are never asked again on that checkout; re-running `/lazy-core.daemon-setup` reuses the recorded answer instead of re-asking.

Answering "Yes" allocates a free port sequentially starting from `9464` — reusing this checkout's already-recorded port on re-runs instead of picking a new one — and splits where the decision is written: the `enabled` flag and a human-readable `repo_label` (default: the folder name) go into the tracked `lazy.settings.json[daemon].metrics`, shared across machines, while the allocated port goes into the gitignored per-machine overlay, because a port that's free on one machine may be taken on another. The step then regenerates a host-wide Prometheus scrape-targets file so an external Prometheus with a `file_sd_configs` pointer picks up every locally running daemon with zero manual edits.

If the daemon later starts and finds its recorded port already taken by something else, it does not crash-loop — it records the conflict as an incident and keeps running without metrics until the conflict is resolved.

---

## My checkout is on Dropbox/iCloud/Syncthing and shows up on more than one machine — won't `run_here` start a daemon on all of them?

It would, if `run_here` only accepted `true`/`false` — but that shape is retired. `daemon.run_here` is now a hostname-to-checkout-path map, for example `{"nexus": "~/lazy-runtime/Money"}`, stored in the **tracked** `lazy.settings.json` so the pairing travels with the project to every clone (a gitignored overlay would never reach a machine that cloned the repo independently — exactly where a second daemon would appear). Neither half of the pair decides alone: the hostname says which machine, the path says which of that machine's checkouts drives the daemon — a single machine commonly holds more than one checkout of the same project (a working copy plus the one the daemon runs from), and naming only the host would collide between them the same way a bare `true` used to collide across synced machines. This question is only reached once `daemon.enabled` is `true`, and it is asked by `/lazy-core.daemon-setup`, never by install — see the questions above.

`/lazy-core.daemon-setup` compares the map against the machine's own hostname (lowercased) and the checkout's own resolved path (symlinks included, so a symlinked path still matches). The named pair installs the supervisor as normal. Every other machine — and every other checkout on the named machine — both skips the supervisor install AND tears down any supervisor unit it already has for that checkout, so re-running `/lazy-core.daemon-setup` anywhere that shouldn't be running the daemon self-heals a leaked one instead of leaving it running. `/lazy-core.install` keeps that repair too: it removes a stray unit on a checkout the map does not name, without asking. A unit that starts the daemon at boot is the exception, because removing it needs your password: both skills print the command for you to run. It never installs a unit on a checkout that has none, though when the map names a different checkout on this host it refreshes that checkout's existing unit to the current shipped form. The daemon itself also refuses to start on a checkout the map doesn't name, even while `daemon.enabled` stays `true`, so a leaked supervisor can't outlive the map even if you never get around to re-running `/lazy-core.install` or `/lazy-core.daemon-setup` there. An empty map (`{}`) names nothing at all — the project stays daemon-enabled but nothing drives it until you point the map at a checkout.

Edit the map by hand — add or remove a `"<hostname>": "<path>"` entry — then re-run `/lazy-core.daemon-setup` to apply it; entries recorded for other machines are left untouched. If the file still carries the retired shape (a bare boolean, or a plain list of hostnames from an install that predates the map), `/lazy-core.daemon-setup` prints the offending value and re-asks the question so your answer replaces it outright — the daemon refuses to start until the map is in the current shape.

One pairing the map can never make valid: the checkout `run_here` names must itself sit outside Dropbox. Dropbox syncs bytes outside git and can bring CRLF files or half-written files in from another machine, so the daemon checks the resolved checkout path on every start and refuses outright — printing a one-line refusal and recording a `daemon_error` incident with cause `dropbox_denied` — whenever a path component equals `Dropbox`, starts with `Dropbox` (`Dropbox (Personal)`, `~/Library/CloudStorage/Dropbox…`), or ends in ` Dropbox` (`Acme Dropbox`). This check runs regardless of what `run_here` says; naming a Dropbox-synced path there does not override it. The fix is to clone the project with git to a path outside Dropbox — `~/lazy-runtime/<repo>` is the pattern the install skill itself suggests — point this host's `run_here` entry at that clone, and re-run `/lazy-core.daemon-setup` from inside it. If the skill instead refuses with an inbox conflict, another checkout on this host already drives the same inbox directory; only you can decide which project keeps the `run_here` entry on this host.

---

## How do I run a plugin CLI verb by hand, and what does `<core-cli>` stand for?

Every plugin CLI is a Python file — `bin/lazycortex-core`, `bin/lazycortex-specs`, `bin/lazycortex-wiki`, `bin/lazycortex-review`, `bin/lazycortex-obsidian` — with no exec bit and no place on your `PATH`, so calling one by its bare name prints "command not found", and running the file by its path alone exits 126. Hand the file to the interpreter instead: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list --repo <repo>`.

Don't guess at where that file lives — the `plugin-root` verb resolves it for you: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root <plugin-name>` prints the one directory a named plugin's sources are actually read from, plus which stage resolved it. Resolution runs three stages in a fixed order, and the first hit wins: first the `$LAZYCORTEX_PLUGIN_DIRS` entry naming that plugin (the runtime daemon exports it to what it spawns, and an operator can export it by hand to point at a source tree); then the dev-vault sibling, meaning the plugin's directory next to the plugin the caller itself runs from; and only after both of those miss, the install that Claude Code's registry (`~/.claude/plugins/installed_plugins.json`) records for that plugin for this repo or for you. A checkout's own `plugins/claude/<plugin>/` sources are not a stage of their own: by default everything runs from the installed plugins, and a repo's in-tree sources are read only when an export names them or when the caller itself runs from that source tree (the sibling stage) — never merely because the repo carries them. The plugin cache directory itself is never walked: it keeps every version ever installed and open sessions pin old ones, so "the newest directory in the cache" is not the version you have enabled. In the help pages `<core-cli>` stands for wherever that same resolution lands for `lazycortex-core` itself — a source tree an export names or the caller runs from, the daemon's exported copy inside a spawned expert or routine, or the registry-recorded install otherwise. The other placeholders resolve the same three-stage way under their own plugin name: `<specs-cli>` stands for that plugin's `bin/lazycortex-specs`, `<wiki-cli>` for `bin/lazycortex-wiki`, `<review-cli>` for `bin/lazycortex-review`, and `<obsidian-cli>` for `bin/lazycortex-obsidian`. The same order applies to `/lazy-core.setup`: it reads each enabled plugin from an exported `$LAZYCORTEX_PLUGIN_DIRS` entry, then the dev-vault sibling, then the install recorded for this repo or the user, and reports an enabled plugin that no stage resolves as `skipped: plugin not installed for this repo or the user` rather than failing. Skills and the daemon's agents resolve the path themselves through this same `plugin-root` order before their first call; you never need to hardcode a guess. `/lazy-core.doctor` now scans your own `.claude/` sources for exactly this mistake — a skill, agent, rule, or hook that calls a plugin CLI as a bare command, a path-only command, or through a shell variable holding the path — and flags each occurrence with the file and line to fix.

---

## Where does `LAZYCORTEX_PYTHON` come from, and do I need to set it?

Only the daemon's supervisor unit sets it, and you never set it by hand. launchd and systemd start the shim with a minimal environment that doesn't source your shell profile (unless `--login-shell` is set), so a bare `python3` inside the unit isn't guaranteed to resolve to the same interpreter — or to any interpreter — that resolves interactively. `/lazy-core.daemon-setup` therefore derives the absolute interpreter once when it installs the unit, and substitutes it into the unit's `{PYTHON}` placeholder; the shim starts the runner through it, and everything the daemon spawns inherits the variable. The derivation prefers, in order: a `LAZYCORTEX_PYTHON` you pinned in `.claude/settings.local.json` that still names an existing file; otherwise the version-neutral `python3` on your `PATH`, when that is the interpreter actually running and it is not inside a virtualenv; otherwise the running interpreter itself. The version-neutral choice means a minor Python upgrade does not leave the unit pointing at a removed version. If the recorded path stops resolving anyway, the shim reports it and falls back to `python3` on the login `PATH` instead of failing to start.

Every lazycortex skill and hook shells out as `"${LAZYCORTEX_PYTHON:-python3}" ${CLAUDE_PLUGIN_ROOT}/bin/<file>` instead of a bare `python3 ...`, so under the daemon they run the unit's interpreter and in a plain interactive session they fall back to `python3` from your `PATH` — which is the same binary the install step would have derived there. That is why the install no longer records the value in `.claude/settings.local.json`: outside the daemon it duplicated the fallback, and in a checkout whose local settings are tracked (a dotfiles repo) it dragged a machine-specific path into git. An entry left there by an older install is harmless while it resolves (daemon-setup honors it as your pin); delete it once it stops resolving.

---

## What payload fields does `/lazy-expert.dispatch-job` require?

Every job payload must contain three fields: `kind` (the job type, e.g. `"doc-review"`), `role` (the expert role to handle it, e.g. `"designer"`), and `request` (the task description string). These are the minimum the protocol contract enforces; if any field is missing, dispatch aborts with "payload missing required field(s): `<list>`."

Optional fields — `source` (array of input file paths), `context` (array of context file paths), and `result` (array of expected output paths) — are supported but not required. The payload may also carry `guidelines`, a list of files the expert's work must obey: dispatch cuts them into pieces and puts the list of pieces into the expert's prompt. A file that cannot be cut is still passed by path, and dispatch prints a warning. Protocol-specific extras are also allowed. A `source` or `context` entry is a path the expert reads in place, and it may carry marks: `embed: true` puts the file's text into the expert's prompt at claim instead of only naming the path; `optional: true` lets the job run when the path is missing at claim, where otherwise a missing path fails the job (unless a commit removed it, see below); and `command` makes it a computed entry whose output the pump writes under `source/` or `context/` at claim and embeds. Content that exists in no file travels as `source_inline` / `context_inline`, either plain text or `{"text": ..., "embed": true}`. A protocol entry may likewise be `{"ref": "<reference>", "embed": true}` to have its text placed in the prompt. `dedup_key` (a string or a non-empty list of strings) names the key or keys the job holds against a second dispatch of the same work. The full contract is in `plugins/claude/lazycortex-core/references/lazy-core.expert-protocols-contract.md`.

Two optional per-job inputs sit beside the payload. `can_commit_in_repo` (boolean) overrides the expert's commit right for this one job. `inherit_protocols` (boolean) decides whether the job also receives the protocols of the routine or job that dispatched it. Absent or `true`, the job gets the dispatcher's protocols first and then the ones in its own bundle. With `false`, it gets only the protocols in its own bundle. Any non-boolean value, `null` included, is refused and no job is queued.

A third input, `parallel` (`{"paths": [...], "keys": [...]}`), marks the job as allowed to run beside another one and names what it will change. It does not affect the launch yet.

---

## What happens if a job's input file is deleted or renamed before the job starts?

It depends on how the file disappeared. If a commit removed a `source` path, the document the job was dispatched over is gone, so the job is cancelled quietly, with no error and no incident. If a commit removed a `context` path, that file is left out and the job runs without it. A missing path that no commit removed still fails the job with a `logical` error, unless the entry is marked `optional: true`. In that case, dispatch again with the path the file lives at now. Cancelled jobs do not count in the job-attempt metrics.

---

## What happens if I dispatch a job for an expert that is not registered?

`/lazy-expert.dispatch-job` loads `lazy.settings.json[experts]` and looks up the expert name you provided. If the key is absent, the skill aborts with "`<expert_name>` is not registered in `lazy.settings.json[experts]`" — no job directory is created. Register the expert first via `/lazy-core.install` (expert wizard) or, if the expert was recently added by enabling a plugin, re-run `/lazy-core.setup` to pick it up, then re-dispatch.

---

## How do I check on a job I dispatched, and get its result?

Run `/lazy-expert.list-jobs` to see every job in the queue, optionally filtered by `expert` or `status` (`queued`, `active`, `cancelled`, `dead`, `done`, `deferred`, `failed`), sorted oldest-first with an age in seconds. A `queued` job that the pump is not serving carries `blocked_by`: the reason of the standing halt, or `uncommitted_changes` for a dirty tree. Run `/lazy-runtime.recover` in that case. Once a job's status is `done`, run `/lazy-expert.collect-job <expert> <job_id>` — it returns `{status, response}` and, on success, lists the paths of the result files so you can `Read` them directly. If the job is still `pending`, `collect-job` reports that and you try again later; there is no blocking wait built in.

Two more statuses are not failures. `deferred` means the expert left the work undone on purpose and its input untouched; it answers neither the `done` nor the `failed` filter in `/lazy-expert.list-jobs`, so ask for `deferred` explicitly to list postponed work. `dead` means the pump killed the job as stuck: there is no response, and `collect-job` prints the forensic record from `dead.json` in the job directory (when it was queued and claimed, the claimant PID, partial output files, the likely cause). A cancelled job reports `cancelled` and has no result to collect; cancellation wins over every other marker. `missing` now means only that the job directory does not exist.

---

## Why does my job stay `queued` while the jobs behind it run?

Its expert has no agent the runtime can find yet, for example because the plugin that ships the agent is not installed or is in the middle of a rename. The job is not failed. It waits in the queue, spends no attempt and keeps its dedup key, while the next ready job gets its turn. One `job_error` incident with cause `agent_unavailable` names the job, and `hold.json` in the job directory records the reason. Once the agent is there, the job starts by itself on the expert's current settings and the incident closes. Install the missing plugin or re-run `/lazy-core.setup`, or cancel the job with `/lazy-expert.cancel-job` if you no longer want it. An expert entry that has no `agent` field at all is a broken entry, and its job fails instead of waiting. A missing agent is not the only reason to wait: a job also stays queued while its provider is held (see the question on jobs that wait for a provider), or while a halt or a dirty tree stops the queue.

---

## Why are some jobs waiting when the daemon is not halted?

Their provider is held. Each provider, the Claude subscription (`claude`) included, stops its own jobs only. Those jobs stay queued with their attempt unspent, while other providers' jobs, routines without a model and git sync go on. A provider is held for one of these reasons:

1. A window is closed, or spent up to this project's stop percent, which is 97 when you set none. The jobs wait until the window resets.
2. It refused requests with HTTP 429. It is held for 30 minutes, then one job tries again.
3. It did not answer or returned a server error. It is held for 5 minutes the first time and 30 when it repeats.
4. Its spend cannot be judged, for example because the stop percent is not a number above 0 and up to 100, or an accounts file cannot be read.

Run `/lazy-core.providers list` to see the spent percent of each provider and until when its jobs wait. To let the project use more of a window, run `/lazy-core.providers limit <provider>`; the skill asks whether the value goes into the shared settings or into this checkout only. After you refill a balance or a limit is reset, `/lazy-runtime.recover` releases every held provider of this project at once. If the limit was not really reset, the provider is held again.

If you had set the older `daemon.rate_limit_guard.warning_utilization_threshold`, it is no longer read. `/lazy-core.setup` converts it into the stop percent of `claude`.

## A job died in the middle of an edit — where did its uncommitted changes go?

In the checkout the daemon runs in, the runtime saves them as a patch in the job's own directory and returns the tree to its last commit, so the queue goes on. The job's `dead.json` names the patch and its files. The patch holds every uncommitted change of the checkout, staged ones included, and ignored files stay where they are. A retry starts from the last commit; apply the patch yourself only if you want the work back. The tree is left alone when the patch cannot be proven complete, when a session of the job may still be running, when a file that grants rights is tracked, or in any checkout other than the daemon's. The daemon then halts openly with `uncommitted_changes` and names the reason and the files, and `/lazy-runtime.recover` walks you through it.

---

## I dispatched a job to the wrong expert (or the requirements changed) — how do I stop it?

Run `/lazy-expert.cancel-job <expert> <job_id>`. If the job is still running, it sends SIGTERM (then SIGKILL after a grace period) to the executor's process group and marks the bundle `CANCELLED`; if it's already `done`, you're asked whether to mark it cancelled anyway. Either way nothing on disk is deleted — the job directory (request, response, transcript, result) stays for forensics and ages out through the normal failed-job cleanup window. Cancelling also releases the job's dedup key, so a fresh dispatch with the same key creates a brand-new job rather than getting silently deduplicated against the cancelled one. A job that's already cancelled, or one whose directory no longer exists, is reported as such with no further action taken.

---

## A job ended as `blocked:` with category `sandbox_denied` — why, and how do I release it?

After every confined run, the pump reads the job's transcript for calls of a plugin's check or test wrapper (`chk-<language>`, `tst-<language>`) whose output names an absolute path beside `Operation not permitted` (macOS) or `Read-only file system` (Linux), outside the sandbox's write scope and the job's own worktree. Such a run is closed as blocked: the job is not retried, the expert's own report is replaced by a message starting with `blocked:` that names the refused paths and the check, and a `job_error` incident with cause `sandbox_denied` opens in the error ledger. A refusal that some other command met, or one the expert recovered from, does not block the job. A refusal is also over once the same check, with the same arguments, runs clean later in the same job. This covers commands listed in `sandbox.excludedCommands`: each works only as a call of its own, never chained with another command. The job learns that list from its prompt before it runs anything.

To release it, first fix the cause. A tool cache needs no grant: the plugin's wrapper should send it into the job's cache directory, so report it as a defect of that plugin. A temporary file on macOS needs none either, since the per-user temporary directory is already granted. A project path (a key file, a tool's config directory, a working directory outside the tree) goes into the local overlay `.claude/lazy.settings.local.json` of the daemon's checkout under `sandbox.filesystem.allowRead` or `allowWrite`; the next job picks it up. Then run `/lazy-expert.cancel-job <expert> <job_id>`. A blocked job waits for you — it is never retired automatically, so it keeps its dedup key and every re-dispatch under that key answers `already-queued` until you cancel it; cancelling releases the key so the pipeline can dispatch the work again. To see which path each check hits before the next job, run `/lazy-core.daemon-setup` or `/lazy-core.doctor` on the daemon's checkout: both probe every installed check and test command inside the sandbox.

---

## Can my experts use MCP servers?

Yes, but every expert spawn is hermetic by default. When the daemon or `/lazy-expert.dispatch-job` launches an expert, the underlying `claude -p` spawn always runs with `--strict-mcp-config`, which means it never inherits your ambient MCP servers from `~/.claude.json` or the project's `.mcp.json` — even servers you already approved interactively. This is deliberate: a headless spawn has no TTY, so an MCP server that expects interactive auth at startup would hang until the job times out.

If an expert genuinely needs one or more MCP servers, declare them per-expert via the `mcp_config` field on that expert's entry in `lazy.settings.json[experts]` — a path (or list of paths) to an MCP-config JSON file whose `mcpServers` object lists only the servers that expert is allowed to use. Only servers that initialize cleanly without interactive input work in this context; a server that needs a login prompt on first use will still hang the spawn even when it is listed in `mcp_config`. Leave `mcp_config` unset for experts that don't need any servers — that is the hermetic default, and it is the safer choice unless you have a concrete reason to widen it.

---

## Jobs fail with `Operation not permitted` in an external directory that is linked — why?

The shared settings list the directory, but your local overlay has not confirmed it for jobs. A job can write the shared list, so the list alone opens nothing. When `/lazy-core.install` asks for the source root and you give one, it records the confirmation for the directories it named. A checkout whose root was already on record is never confirmed automatically. `/lazy-core.audit` and `/lazy-runtime.preflight` report each closed directory with the command that opens it. Run that command yourself in the checkout the daemon runs from. It has this shape: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> external-dirs --cwd <repo-root> confirm -- <name>`. A symlink in the checkout that leads elsewhere, such as a project's `.venv`, is reported as information only.

## Why did `/lazy-core.install` ask whether test jobs may start live Claude sessions?

A test job may need to check a skill or an agent in a real Claude session, and a session cannot log in inside the job's sandbox. The launcher `~/.local/share/lazycortex/lazy-live-session` is the one command that runs outside it. It starts a session in a sandbox of its own, for a throwaway repository under `~/tmp`, and it uses the daemon's login token. Only you can allow that, so install asks once when the daemon of the project runs from this host. `Allow` records `live_session.enabled: true` in the local overlay of the daemon's checkout. `Keep off` records `false`, and tests that need a session are reported as blocked. The same `live_session` section limits which plugins, hosts and paths a session gets; with no `plugins` listed, it loads none. A run with no operator writes nothing and reports `needs-interactive`.

---

## Does every lazycortex hook run on every `Bash` call inside an expert spawn?

No — by default, none of them do. Every core hook (`git-guard`, `check-public`, `model-router`, `settings-guard`) checks an allow-list environment variable as its first action, and the pump exports that variable on every expert spawn. When it is present but the expert's name is not on the list, the hook no-ops immediately instead of running its checks — this removes the tens-of-seconds `check-public` / `git-guard` tax on every `Bash` call inside a headless expert, since none of those interactive-commit checks apply to a spawn that never touches the operator's own commit.

An expert that genuinely needs a specific hook opts it back in on its entry in `lazy.settings.json[experts]`:

```
experts:
  <name>:
    hooks:
      enabled: [git-guard]
```

Only the named hooks run for that expert's spawns; every other lazycortex hook stays gated off.

---

## Why does the expert-spawn sandbox now record `allowUnsandboxedCommands: false`?

A confined spawn is only as strong as what happens when the sandbox actually blocks something. Claude Code's own default for an absent `allowUnsandboxedCommands` key is `true`, and under that default a command the sandbox refuses on its first try is simply retried unsandboxed — subject only to the ordinary permission check, which the bare `Bash` allow entry every expert spawn already carries in `settings.local.json` passes without a prompt. In practice this meant a confined spawn could still write or delete outside its `allowWrite` scope on the second attempt, even though the first attempt was correctly blocked.

`"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync` now records `allowUnsandboxedCommands: false` in `.runtime/sandbox.settings.json`, closing that retry path. The whole `sandbox` section, the two switches `sandbox.enabled` and `sandbox.allowUnsandboxedCommands` included, counts only from the gitignored local overlay `.claude/lazy.settings.local.json`; a value in the tracked `lazy.settings.json`, or a switch recorded in the sandbox file itself, is never kept, because a job can write both. With nothing set in the overlay the file records `enabled: true` and `allowUnsandboxedCommands: false`. A `true` that you deliberately put in the overlay is your decision and is not reversed, but the finding stays until you remove it. `/lazy-core.doctor` (D13) and `/lazy-runtime.preflight` both `[FAIL]` on a value that is not `false`, and either finding points at the same fix: `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync --repo-root "$PWD"`. If the overlay sets `sandbox.enabled: false`, install reports `sandbox-conflict` with a WARN and expert spawns on that checkout run unconfined until you remove the key.

---

## When does the runtime daemon halt, and how do I recover it?

The daemon writes one of twelve `reason` values into `.runtime/state.json[daemon_halted]`, and `/lazy-runtime.recover` branches on every one of them — there is no halt reason it leaves unhandled.

**`uncommitted_changes`** is its own family: a routine or expert job left the working tree dirty, and the daemon stops rather than proceeding on top of it. A dirty tree with no halt also holds ordinary jobs, and the skill handles it the same way. Here the skill walks you through four options: commit the dirty files (you supply the message), stash them, discard them, or abort and leave the halt in place. If the cleanup does not produce a clean tree, it reports "working tree still dirty; refusing to resume" and leaves the halt intact — inspect with `git status` and re-run the skill.

Every other reason routes through the same manual-fix path: the skill prints reason-specific guidance, then waits for you to confirm the underlying cause is actually repaired before it clears the halt.

- **`git_pull_diverged`** — local and origin each hold commits the other lacks, and `daemon.git.remote_sync` is `"pull"`, so the daemon has no publish of its own and leaves your local commits for you to place. Under `"pull_push"` the daemon replays them itself (see the question on diverged history below) and never halts for this reason.
- **`git_push_failed` / `git_remote_unavailable`** — the daemon's git sync failed against the actual remote: exhausted push retries, or stderr naming an unreachable network or host.
- **`git_local_failed`** — that same sync failed for a purely local reason instead: a held `index.lock` past its retry backoff, a bad ref, or a checkout-permission problem. A transient `index.lock` race (an expert job committing at the same moment, say) is retried in place with backoff before it is ever allowed to halt, so this reason only fires once that retry is exhausted. If the detail actually reads as a transport failure after all, you don't have to do anything by hand: the hourly doctor tick probes `git ls-remote` once a `git_local_failed` halt is an hour old and clears it on its own when the remote answers.
- **`git_rebase_not_started`** — the sync before or after a tick found commits on origin, and replaying the local commits onto them did not start, or stopped for a reason other than a content conflict. Nothing was discarded; the commits are still local and unpublished, and the halt's incident names the cause. For an untracked file in the way, move, commit, or delete it. If git could not create a commit, fix the identity or signing it names. If the discard of a conflicting replay could not be journaled, make `.logs/lazy-core/runtime/` writable. For `another rebase is in progress`, first look in `git reflog` for commits made during the pause and put them on a branch, then run `git rebase --abort` and redo that rebase. Then confirm that `git rebase origin/<branch>` goes through or stops only on a content conflict. Unlike `git_local_failed`, this halt never clears itself — a reachable remote says nothing about the cause.
- **`routine_config_invalid`** — a `routines.<name>` entry in `.claude/lazy.settings.json` (or its `.local.json` overlay) no longer matches its type's schema, so the daemon dropped the entry and stopped rather than guess at your intent. Fix the entry by hand, or re-register it with `/lazy-routine.register --force`. An entry that is broken only by its provider, or whose command is refused, is left out on its own without a halt.
- **`config_violation`** — a routine's own tick exited with output the daemon reads as a settings-invariant violation, typically raised by the plugin CLI that routine's `command` drives. It escalates to a halt because config a CLI rejects once will be rejected identically every future tick — the rejection text names what to fix, usually a setting in whatever plugin section that CLI reads rather than the routine entry itself.
- **`suspected_loop`** — one registered bot identity has committed the same diff enough times inside a recent commit window (`daemon.loop_detect_threshold` / `daemon.loop_detect_window`) to look like a stuck cycle. Resuming alone will not make this one hold: the detector re-tallies the same window on the very next iteration, so the repeated commits actually have to leave the window — land other commits, rewrite or drop the offending ones, or widen the thresholds — before a resume sticks.
- **`inbox_collision`** — two checkouts on the same host register inbox routines that resolve to the same physical directory, so both daemons would drain, and duplicate, the same files. This check runs only at daemon startup, so resuming without separating the two `inbox_dir` paths (or retiring one checkout's supervisor) puts a duplicating daemon back to work silently — it will not re-detect the collision until the daemon restarts.
- **`forbidden_commit`** — a job dispatched with `can_commit_in_repo: false` committed on the checkout anyway, under its expert's own identity. The job was closed as failed and its transcript kept under `.experts/.jobs/<expert>/<job_id>/`. Nothing was reverted, and the daemon publishes nothing until the halt is resumed, so the commits are local only. The skill lists them by full hash: inspect each with `git show --stat <hash>`, then keep or undo them yourself (`git revert <hash>`, or `git reset` while they are unpublished). Find why the expert committed — its protocol, or a sub-skill it ran — before resuming, or the next such job halts the same way. Resuming releases the publish hold for exactly the jobs the halt lists; a job found later raises it again. It never clears itself.
- **`rate_limit`** — a halt an earlier version of core wrote. Nothing is broken: the daemon lifts it itself at `resets_at` (epoch seconds, in the halt block). Today a spent window, a refusal or an outage holds only the jobs of one provider and never halts the daemon.

  `/lazy-runtime.recover` also releases every held provider of this project, when the daemon is not halted or when the cleared halt is `rate_limit`. A halt for any other reason releases nothing. A provider that still refuses is tried at once and held again.

For any reason beyond `uncommitted_changes`, the halt block itself carries no free-text detail — the skill reads the extra context (git stderr, the offending patch-id, the colliding routines and checkouts) from the halt's own incident (`Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-list --kind daemon_halt)`) or the newest matching record in the runtime journal at `.logs/lazy-core/runtime/<date>.jsonl`.

---

## An expert I wired into a routine keeps timing out or never responds — how do I find out why before it burns another wall-timeout?

Run `/lazy-runtime.preflight [<expert-name>]` before wiring a new expert or MCP server into a live routine, or as soon as one starts behaving this way. It validates every routine-attached expert without doing any real work: static checks first (unresolvable agent, missing aspect or protocol, a bad `mcp_config` path), then — unless you pass `--no-probe` for a faster structural-only sweep — an actual headless launch with a trivial prompt, using the same command line the pump itself would use, so a hanging MCP server or an auth prompt that would otherwise eat the routine's timeout shows up here in seconds instead.

The report leads with checkout-level findings that apply to every expert — most importantly a shared inbox another daemon on the same host is already draining, which the skill can't auto-fix (you decide which project keeps that `daemon.run_here` entry), and a sandbox allowlist that doesn't record a location its sources grant (the daemon write root, a path the local overlay declares, a confirmed external directory), which it can fix by rebuilding the allowlist. It also fails on a directory closed to jobs and on a refused routine command, and prints what you have to do for each. An expert whose provider is held is not probed, and an expert whose routines set another provider or model gets one row for each such pair. Per expert it then renders a verdict, static issues, and each MCP server's status (connected / timed-out / auth-required / spawn-failed / pending-approval). For anything it can fix — dropping a broken MCP server from an expert's config, repairing a sandbox path, correcting a bad `mcp_config` path — it asks you one `AskUserQuestion` at a time before applying anything; a server that needs interactive login gets you the exact `claude mcp login` command to run by hand instead, since a headless daemon spawn has no TTY to authenticate through. An expert bound to a `provider` is probed against that provider's endpoint, on the model its job would get and with the provider's token, exactly as the pump would spawn it. If the probe spawn cannot start at all — most often because the `claude` binary itself is not on `PATH`, or, for a provider-bound expert, because the provider entry does not validate or its token variable resolves nowhere — the report names the cause in place of a server table, so you know to fix that before touching any expert config. When a model tier is the problem, the skill offers `pin sonnet` / `pin opus` / `pin haiku`; the top tier, `pin fable`, is typed as a free-text answer.

---

## Can I trigger my own automation when the daemon pushes?

Yes. Set `daemon.git.post_push_hook` to a shell command in the `daemon.git` block of the gitignored local overlay `.claude/lazy.settings.local.json` of the daemon's checkout. A value in the shared settings is ignored, because a job can write that file. It fires immediately after the daemon's post-iteration push actually advances `origin/<base_branch>` — whether that push was a plain fast-forward or the result of a post-rebase retry — with `LAZY_PUSH_REPO` (absolute repo path), `LAZY_PUSH_BRANCH`, `LAZY_PUSH_REMOTE`, `LAZY_PUSH_OLD_SHA`, and `LAZY_PUSH_NEW_SHA` set in the hook's environment. That is enough to trigger a deploy, post a notification, or kick off any other automation keyed to what the daemon just pushed.

The hook is fully isolated from the daemon's own tick: a non-zero exit, a timeout past `post_push_timeout_sec` (30 seconds by default), or a spawn failure is journaled and never halts the daemon, retries the push, or fails the tick. It also never fires when nothing was actually pushed — an in-sync tick, the already-published fallthrough, and a discarded rebase-conflict retry all skip it. This only applies when `daemon.git.remote_sync` is `"pull_push"`; a `"pull"`-only daemon never pushes, so the hook never fires.

If the hook's own job is fanning those commits out into other local checkouts of the same repo — a second clone, a Dropbox-synced sibling — pull with the daemon's own `safe-pull <repo-dir> <remote> <ref> [--timeout-sec N]` primitive rather than a bare `git pull`; it is exactly what the daemon's own post-push fan-out is built to pair with. It waits out a held `index.lock` in the target checkout, refuses to touch an index that already carries staged content, and merges only a strict fast-forward — every guarded outcome (a timed-out wait, staged content in the way, a non-fast-forward) exits `0` with a JSON `{"outcome": ...}` result instead of failing your hook script, so it can never leave the kind of index residue a racing bare `git pull` would.

---

## If publishing a routine's commits hits a rebase conflict, do I lose work from other routines that ran in the same tick?

Normally no. The daemon publishes right after each routine that moved `HEAD`, not once at the end of the whole tick — so by the time a later routine's push conflicts, earlier routines in that same tick have already landed on origin. A content conflict discards every commit still unpublished on the checkout, whoever authored it (`git rebase --abort && git reset --hard origin/<base_branch>`), and that discard is not a halt — the routine simply re-runs on its next scheduled tick, on top of whatever the operator pushed in the meantime. Before the reset, the daemon writes the discarded commits and a `restore_command` (a `git branch` call) to the daily journal at `.logs/lazy-core/runtime/<date>.jsonl`, so you can get them back while git still keeps them. If that record cannot be written, nothing is discarded and the daemon halts with `git_rebase_not_started`.

The discard also winds back two side effects the discarded commits carried, so nothing is silently lost: any expert job whose `CONSUMED` marker only landed in the discarded range gets that marker removed again (tracked in `.runtime/consumed-unpushed.log`), so `/lazy-expert.collect-job` sees it as pending and the daemon lands the result again instead of retiring a result that never actually reached origin; and any `git`-routine's `last_seen_sha` cursor that only the discarded commits advanced past is rewound to the merge-base with origin, so that routine rescans from the last published commit rather than skipping events it only thought it had handled. If git itself can't determine whether a cursor is still reachable after the discard, the daemon leaves that cursor as it stands, logs a `cursor_probe_failed` incident against the routine, and resolves the incident automatically on the routine's next clean tick.

---

## The daemon restarted between a commit and its push, and origin moved on — will it halt?

Not when `daemon.git.remote_sync` is `"pull_push"`. Before the next tick the daemon rebases its unpublished commits onto the fresh branch, goes on, and pushes them. Uncommitted edits are kept. On a real content conflict it discards the unpublished commits after journaling their hashes and the restore command, as described above. It halts with `git_rebase_not_started` when the rebase cannot go through for another reason. It neither rebases nor discards while a halt stands, on a manual tick, while a tracked file has uncommitted changes, while a forbidden job commit waits for you, or while a killed job may still be running. In those cases the commits stay as they are, nothing is published, and a later iteration replays them. Under `"pull"` the daemon halts with `git_pull_diverged` instead.

---

## How do I run routines and drain queued jobs on a checkout without a live daemon?

Run `/lazy-runtime.tick [<routine-name>] [--drain]`. It runs the daemon's own primitives by hand, in the daemon's own serial order, on a checkout whose daemon is not running — including a checkout where `daemon.enabled` has never been flipped to `true` at all, since routines and experts install unconditionally (see the runtime-opt-in question above). With no arguments it runs a single iteration — every due routine in priority order, then at most one READY job through the pump (the daemon's own single-spawn ceiling). `--drain` repeats iterations, sleeping between them exactly as the daemon would, until nothing is due and the queue is empty — it stops early on a halt, a dirty tree, a queue in which every job waits for its provider, unusable spend-guard settings (`guard_invalid`), or a pass that made no progress. Naming a routine runs only that one, ignoring both its interval and `--drain`.

It refuses outright if the checkout's own supervisor unit already holds a live daemon — a concurrent manual tick would race it over the working tree, the git index, and the job queue; stop the supervisor first (or run the tick on a different checkout) rather than forcing it. Commits land exactly as the daemon's own would (per-routine, bot identities), but the push is deferred: nothing publishes during a manual tick, and the commits wait on the branch for the next pushing iteration the daemon itself runs after you restart it. If a routine halts mid-tick, `/lazy-runtime.recover` explains and clears it, same as it would for the daemon.

---

## I'm writing a new periodic process that calls an LLM — how do I avoid it getting rate-limited off my subscription?

Run `/lazy-core.daemon-authoring` before the first line of the launch command exists. Its first question is whether the work needs a new daemon at all: if the target repo already runs the lazycortex runtime (a `routines` section in `lazy.settings.json`, or a `com.lazycortex.runtime.*` supervisor unit for the checkout), the answer is a **routine** — register it via `/lazy-routine.register` and let the existing daemon drive it, since it already carries the rate-limit guard, serial scheduling, git discipline, and the error ledger. Writing a second daemon next to a running one is the wrong move. Only a genuinely standalone process — no runtime present, or a lifecycle the runtime can't host — gets a new daemon.

For a standalone daemon, every LLM call it makes must go through `~/.local/bin/lazy-claude` by absolute path, never the bare word — launchd and cron hand the process their own minimal `PATH`, which won't resolve a bare `lazy-claude`. Exit code 75 from the wrapper is not an error: it means a window of the Claude subscription is closed or at least 97 percent spent (a fixed boundary no setting changes) and the call was refused before burning tokens, so the daemon should treat it as a quiet skip and try again on the next schedule rather than retrying in a loop or alerting. Exit 69 means no real `claude` executable was found on `PATH` and is worth surfacing. Turning the guard off for one daemon means putting the bare word `claude` back in its launch command — the wrapper itself has no configuration to disable.

A periodic process also reports its failures through the runtime rather than a mechanism of its own: a failed run exits non-zero and the daemon records it in the error ledger, and a failure an exit code cannot express goes into the ledger through the core CLI verb `error-record`. It keeps no error file, error sidecar, or alerting of its own. When the failed step later succeeds, the process closes the incident itself (see the next question).

`/lazy-core.daemon-authoring` also hands over a launchd plist skeleton (a systemd user timer/service pair on Linux) encoding the practices that keep a standalone daemon debuggable: `StartInterval` over `KeepAlive` for periodic work, an explicit `PATH` in the environment so both the wrapper and any tools the daemon shells out to resolve, and fixed stdout/stderr log paths since launchd captures nothing without them. This requires `/lazy-core.install` to have already run at least once on the host — that is what creates `~/.local/bin/lazy-claude` in the first place.

---

## What closes an incident in the error ledger?

An incident closes when its cause is over or the thing it names is gone. A failed job of a `schedule` routine closes once a later job of the same routine succeeds. A failure that a `schedule` routine reports through `error-record` closes once a later clean run does not report it again, so such a routine reports the failure on every run while it lasts. A report that names a file with `--subject` closes when that file is gone. An incident about a routine or an expert that left the settings, or about a queue folder that is gone or readable again, closes too. So does one about a provider that the settings no longer list.

A report with neither a scheduled routine behind it nor a `--subject` closes only through `error-record` with `--incident <key> --resolve`, and the command says so on stderr when you record it. The `closes` field of its answer names which of these applies. A `git`, `md-scan`, `inbox` or interval routine always needs the explicit resolve for its own reports, because one run proves nothing about the items of earlier runs.

---

## What routine types does `/lazy-routine.register` support?

Five types, each suited to a different scheduling pattern:

- **subprocess** — the default. Runs a CLI command on every daemon cycle whose `interval_sec` has elapsed.
- **inbox** — watches a directory and dispatches one expert job per file it finds there. Good for ingestion pipelines.
- **schedule** — fires on a cron expression boundary, not on a fixed interval. Useful for calendar-aligned tasks (daily summaries, weekly sweeps).
- **git** — watches local HEAD for new commits, new files, changed files, deleted files, or renamed files and dispatches an expert job per matched event.
- **md-scan** — scans markdown files matching vault-relative globs, filters by frontmatter key/value, and fires in-place (no file move) on each match. Good for processing items whose lifecycle state is tracked in their own frontmatter.

All five require a dot-namespaced `name` (e.g. `acme-lint.tick`). The wizard in `/lazy-routine.register` asks for the type first, then prompts only for the fields that type needs. Registration itself never depends on `daemon.enabled` — a routine registered on a project ticking by hand (see the runtime-opt-in question above) is picked up the next time you run `/lazy-runtime.tick`, exactly as it would by a live daemon.

---

## Why does my routine not run, with `does not run` or `routine_command_refused`?

The shared `.claude/lazy.settings.json` names a command that no installed plugin declared as a routine command. The daemon runs routine commands with your rights, outside the sandbox, and a job can write that file. So such a command does not count. The routine alone is left out, the daemon goes on, and `/lazy-core.doctor`, `/lazy-core.audit` and `/lazy-runtime.preflight` name the reason.

A command of your own belongs in `.claude/lazy.settings.local.json` of the checkout the daemon runs in. Run `/lazy-routine.register` there with `--force`; it picks the file and names it in the report. The local file does not travel by git. A plugin's command is refused when the plugin is not installed or is too old to declare it, so install or update the plugin. If nobody here added the command, do not allow it: remove the routine with `/lazy-routine.unregister` and check the git history of the shared file. The program must be a full path, a `~/` path, a name on `PATH`, or an installed plugin's name. It is not a shell line, so put pipes and redirects into a script.

## Can a routine use another provider, or run only while I have quota to spare?

Yes. `/lazy-routine.register` collects three optional fields. `provider` and `model` (`fable`, `opus`, `sonnet` or `haiku`) go before the expert's own for the jobs the routine queues. `run_when` is a list of rules on the spent week: the percent spent, the day of the window, the pace against an even spend, or the hours to the reset. All conditions of one rule must hold, and one rule that holds is enough. With the percent unknown, the routine does not run. A provider paid per token has no subscription window, so `run_when` is refused for it. None of the three can be set on `lazy-expert.pump`.

## Why does a routine's command fail with "grants rights and a routine may not change it"?

The daemon marks every process it starts for a routine, and what those processes start inherits the mark. A marked process cannot change the local settings files, your user settings or the recorded job sandbox, because otherwise a routine could grant itself rights. The routine that runs the jobs keeps the few changes a job needs. Run the same command yourself, outside the daemon.

---

## How many jobs does a `git` routine dispatch when many files change at once?

One, unless the routine says otherwise. The unit of work of a file-level `git` routine (`watch: changed_files` / `new_files` / `deleted_files` / `renamed_files`) is its `group` key, and with the key absent the whole tick is one unit: every changed path reaches the expert as one job, or the command worker as one call, carrying `dir: "."` and the full `paths` list (plus `old_paths` on a rename watch). A tree-wide rename therefore costs one job, not one per directory. Set `group: "file"` for one unit per changed file, `group: "dir"` for one per parent directory, or a list of directory globs for one per matched directory — with globs, the deepest matching glob wins and list order carries nothing. A `new_commits` watch is always one unit per commit and rejects the key. A registration still carrying the retired `group_globs` key or a boolean `group` fails validation; `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-migrate --apply` rewrites it.

---

## How do I stop a `git` routine from reacting to one specific commit?

Add the git trailer `Lazy-Watch: skip` to the commit message (a trailer line at the end of the body; the value is matched case-insensitively) before you commit. Every `git`-type routine treats that commit as invisible, regardless of its `watch` mode (`new_commits`, `new_files`, `changed_files`, `deleted_files`, `renamed_files`) or dispatch shape (`command` or `expert`): a `new_commits` watch drops the commit as an item outright; a file-level watch re-keys any path the marked commit was the last to touch to the newest unmarked commit in the range that also touched it, and drops a path only marked commits ever changed. The routine's cursor still advances past the skipped commit, so a later tick never revisits it.

This is meant for a mechanical mass commit that shouldn't fire any watcher — applying one comment template across a catalog, a repo-wide formatting sweep, a bulk rename — not for hiding day-to-day work from routines you actually want reacting to it. Any other trailer value, or no trailer at all, leaves the commit visible as before.

---

## How do I stop a routine, and can I just re-register it with different settings?

Run `/lazy-routine.unregister <name>` to remove it from the `routines` section, in the shared settings and in this machine's local file, whichever hold it — it's idempotent, so unregistering a name that isn't registered is a harmless no-op reported `already-absent`, not an error. You can't just re-run `/lazy-routine.register` with a new shape over an existing name: register refuses to overwrite an existing entry unless you pass `--force`. Unregister first, then register the new shape.

Two names it won't remove without a fight are the built-in `lazy-expert.pump` — the routine that drains the expert job queue — and `lazy-runtime.doctor`, the hourly routine that repairs stuck jobs and halts. Unregistering either aborts unless you pass `--force`, and even then the skill prints a warning that its work stops until you re-register the routine or re-run `/lazy-core.install`.

Once a routine is unregistered, the daemon's hourly cleanup drops its saved state (its last run and, for a `git` routine, its place in history). It never does this while the daemon is halted, and it holds on to a `git` place while a renamed routine may still need to take it over.

---

## What are "optional protocols" on a routine, and how do I attach one?

A routine that dispatches expert jobs (any type carrying an `expert` + `request` pair) can carry a `protocols` list — reference documents its writers may consult. The routine's own install or configure step already seeds whatever protocols are mandatory for it; those are fixed by design and never touched again. `/lazy-routine.offer-protocols --routine <name> --context "<one line describing what the writers produce>"` is how you attach anything beyond that: it discovers every reference file flagged as a protocol candidate across your installed plugins, judges each one against your one-line context, and only asks about the ones that are actually relevant — you never see the whole candidate pool. Pick zero or more via a multi-select prompt; the chosen ones are unioned into the routine's existing `protocols` list, idempotently.

This is an operator-invoked skill only — no install or configure flow dispatches it, since a system routine's protocol set is fixed by design. If it reports `no-relevant-candidates`, nothing in the discovered pool matched your stated context; if it reports `routine-absent`, the named routine isn't currently registered.

---

## What happens if I register a routine whose `inbox_dir` is not gitignored?

`/lazy-routine.register` checks this for `inbox`-type routines using `git check-ignore`. If the directory is tracked rather than gitignored, the skill warns you: an inbox routine moves files between iterations, which dirties the working tree and triggers the daemon's halt protection on every cycle. You get three options — add the directory to `.gitignore` now (recommended), continue anyway and commit moves manually, or abort the registration. If you choose to add it, the skill appends the entry to `.gitignore` but does not auto-commit; you commit when you are ready to coordinate with other in-flight changes.

---

## What is a waivable WARN versus an unwaivable FAIL in the guard scanner?

The distinction is whether the finding represents a certain security boundary violation or a context-dependent judgment call.

**FAILs are never waivable.** They cover secrets that would be directly exploitable if the repo went public: private keys, AWS access keys, API key or token literals, bearer tokens, high-entropy base64 on lines that look like credential assignments, and connection strings with embedded credentials. The scanner blocks the commit or the public-repo workflow and requires you to encrypt, template-ize, or redact the value before proceeding. There is no waiver path for these — the threat model does not have a "it's fine this time" branch.

**WARNs are waivable with a documented reason.** They cover findings that are often real problems but sometimes legitimate: email addresses (yours on a public README is fine; a customer's in a config is not), service user IDs, Tailscale or public IP addresses, internal hostnames, and hardcoded local paths (`/Users/…` or `~/Dropbox/…` style). To accept a WARN, re-run `/lazy-guard.check-public` and pick the "Add waiver" option when the scanner presents the finding — the skill writes the waiver entry including check ID, scope glob, match pattern, reason, and date. Waivers live in `.guard-public.json` and are checked on every subsequent scan. A waiver with an expiry date still applies on the expiry day itself and stops applying the day after.

Author-name findings in tracked manifests (`plugin.json`, `package.json`, etc.) are also WARNs. Set your `public_author` by letting `/lazy-guard.check-public` prompt you for it on first use; it records the value in `.guard-public.json` and auto-waives matching literals on all future scans.

---

## Can I use `lazy-guard.check-public` on a private repo that has a public subtree?

Yes. The skill supports a `public_scopes` array in `.guard-public.json`. When that array is set, only files matching one of its globs are treated as the public surface — everything else is implicitly private and excluded from the scan. The pre-commit hook respects the same array, so commits that only touch files outside the public scopes are not scanned. Run `/lazy-repo.mark-public <glob>` with one or more scope glob arguments to set this up: it adds the globs to `public_scopes`, runs the audit scoped to those paths, walks you through fixes and waivers, and never touches your GitHub repo visibility.

---

## Which `Bash` commands trigger the secret scan?

The `lazy-guard.check-public` pre-commit hook and the `lazy-guard.secrets` hook detect a commit by looking for a `git commit` invocation anywhere in the `Bash` command string — not only a command that starts with it. That covers the two shapes people actually type: a chained command like `git add . && git commit -m "..." && git push`, and a flag-prefixed form like `git -C some/dir commit`. `mcp__git__git_commit` calls are always detected, since there is no command string to scan. The scan runs on this detection *before* the commit happens, against the staged diff.

Core no longer keeps a commit journal. The `lazy-log.commit-recorder` hook and its `.logs/commits.jsonl` file are gone; the history skills read run logs and git instead. After a plugin update, `/lazy-core.setup` runs a migration step that deletes a leftover `.logs/commits.jsonl` and its lock file, and leaves every other file under `.logs/` alone.

---

## Why does `/lazy-core.install` check Python version before anything else?

Every plugin in the lazycortex marketplace requires Python 3.12 or newer. The install skill runs the Python check as Step 0 — before it touches any files — because all plugin hooks (`lazy-guard.check-public.py`, `lazy-guard.settings.py`, `lazy-core.model-router.py`, `lazy-core.git-guard.py`) will fail silently at runtime if the Python floor is not met. Failing at Step 0 with a clear "install Python 3.12 via brew or pyenv" message is better than installing all the rule files and discovering hook failures later.

Note that `/lazy-core.audit` uses a lower floor of Python 3.12 for its own runtime probe — that check covers whether the Python version is sufficient for hooks' `__future__` annotations and f-strings. The 3.12 install-floor is stricter and is set as the single marketplace-wide requirement so all plugins can rely on it without per-plugin version guards.

---

## Does `/lazy-core.install` write my agent-model tiers and templates for me, or do I have to run something separately?

Both happen automatically as part of install, through two skills you never invoke directly. `lazy-core.agent-models-seed` is dispatched by every plugin's own install skill to seed that plugin's curated model tiers (haiku/sonnet/opus) into `agent_models.lazycortex` in `lazy.settings.json`, reading the tier values from `lazycortex-core`'s own `default-tiers.json`. Every entry it writes is a seed, recorded as `{"tier": ..., "seeded_from": ...}` rather than a bare string, so a later re-run can tell whether the entry is still what it seeded. It never touches a seed you've since edited (`tier` no longer equals `seeded_from`) or a bare string that is plainly your own pin — both are reported `kept-local`. The exception is a bare string that equals the key's current shipped tier (an old seed from before origins were recorded): it is converted to the seed object and reported `converted`; if it equals a tier the key held earlier in the shipped table's git history, it is converted and moved to the current tier, reported `refreshed`. An untouched seed whose shipped default has since moved is rewritten to the new default and reported `refreshed`, since nobody's decision is being overridden there — only the shipped recommendation changed. `lazy-core.scaffold-sync` is dispatched the same way to copy a plugin's authoring templates into your `.claude/templates/<group>/` directories and register their path globs in the project's scaffold registry, `.claude/scaffold.registry.json`, overwriting a stale copy of a plugin-owned template on every re-run (a template you want to customize belongs in a `_local` entry instead — see the next question — not a hand-edited copy of the plugin's own file).

Both are idempotent and silent when there is nothing new to seed. If either fails because `lazycortex-core` itself is not installed or its `default-tiers.json`/CLI is missing, the reporting install skill surfaces that as a step failure rather than continuing silently.

---

## What is the `models.max_budget_usd` value that install wrote into my `lazy.settings.json`?

It is a spend limit for one expert session, in dollars as Claude Code estimates them. `/lazy-core.install` seeds `models.max_budget_usd` as `{"value": 27, "seeded_from": 27}` and prints one line, `models: <state>`. The state is `added` when the key was absent, `unchanged` when the seed already carries the shipped default, and `refreshed` when an untouched seed followed a moved shipped default. It is `kept-local` when the number is your own or an edited seed, and install then leaves it as it is. If the `models` section is not an object, install prints `error <message>` and writes nothing to it. Fix `models` in `.claude/lazy.settings.json` and re-run install.

A more specific level overrides this base limit. The pick runs from the most specific level to the base, and the first level that names a number wins: the expert's own `max_budget_usd`, then the provider's tier, then the provider, then `models.max_budget_usd`. A provider means the expert's `provider`, or `claude` when it has none. The tier level applies only when the session's model is one of the four tier aliases. With no number at any level, the session has no limit. A valid value is a positive finite number. A string, `0`, a negative number, a bool, `null`, and a list are refused. `/lazy-experts.install` seeds a separate limit of 57 on every expert whose role is `developer`.

---

## Why do the `runtime.doctor` and `core.autocheckup` expert entries in `lazy.settings.json[experts]` carry `can_commit_in_repo: true`?

`/lazy-core.install` registers two built-in experts you never dispatch by hand — `runtime.doctor` (the agent behind the hourly `lazy-runtime.doctor` routine, itself seeded by install) and `core.autocheckup` (behind the weekly `lazy-core.autocheckup` schedule routine). Unlike every other expert entry install seeds or discovers, these two are written with `can_commit_in_repo: true` on creation, because committing is the entire point of the job: the doctor commits the reverts and system-noise cleanups it decides on, and autocheckup commits the mechanically-derivable fixes it applies. Without the flag, the expert pump appends a no-commit clause to the job and every fix either of them makes strands uncommitted in your working tree instead of landing.

This field is seeded once, when the entry is first created — install never re-asserts it on a later re-run. If you deliberately set either entry's `can_commit_in_repo` to `false` (to review their proposed changes by hand instead of letting them commit automatically), that choice is yours and stays untouched by every future `/lazy-core.install` run.

---

## Does `/lazy-core.install` connect my experts to alternative LLM providers automatically?

No. Install never asks about providers and never writes a `providers` entry. Every expert job keeps running against the Anthropic default until you connect something yourself, since providers are opt-in. Run `/lazy-core.providers add <name>` any time to register a non-Anthropic endpoint for expert jobs; that wizard is the only way a provider gets added, and a re-run of install leaves whatever entries you already have alone.

---

## What is `/lazy-core.providers` for, and what does it check before writing an entry?

It manages the `providers` block: named LLM endpoints (base URL, credential env var, a four-tier model map for `fable`/`opus`/`sonnet`/`haiku`) that an expert's own `provider` field in `lazy.settings.json[experts]`, or a routine's `provider`, can point at instead of the Anthropic default. Because a provider entry is a machine fact — a specific endpoint and a specific credential name — it's written only to the gitignored `.claude/lazy.settings.local.json`, never the tracked settings file; the skill refuses to write at all if that local overlay isn't gitignored. The runtime reads providers only from that overlay, because a job can write the tracked file and could otherwise redirect its own spawn to an endpoint of its choosing.

Before writing an `add` or `update`, it runs the same structural validation the runtime's own dispatch-time resolver applies — so a wizard-approved entry can never diverge from what actually works at spawn time — plus a token-presence check (the named environment variable must resolve via the real environment or `~/.claude/.env`) and a liveness probe (`GET <base_url>/v1/models` with the resolved token must return `200`). Any failing check aborts with no write. Run `/lazy-core.providers list` any time to see registered entries and their source (`tracked` entries are flagged as a WARN: the runtime ignores them, and nothing copies them into the overlay; register the provider with `add` if you want it). `list` also shows how much of each provider is spent.

An entry also says how the provider is paid. For `api` (per token) you can name an account. `/lazy-core.providers account <account>` sets the account's weekly limit, reset moment and prices, stored in `~/.claude/lazy.settings.json` and shared by every project of the machine. With no account or no limit, spend never stops the provider. For `subscription` (a ChatGPT login) you give a separate `codex_home` directory and log in there yourself. `/lazy-core.providers limit <provider>` sets the percent at which this project stops starting its jobs. Sessions you start by hand are not counted in an API's spend, so the provider's bill can be higher than the percent shown.

---

## Why did `/lazy-core.doctor` flag one of my providers, and what do the different findings mean?

`/lazy-core.doctor` re-runs the same validation `/lazy-core.providers` applies at write time against every entry currently on record in the local overlay (a `providers` section in the tracked file is ignored by the runtime and reported separately by `/lazy-core.audit`), so a provider that passed the wizard once but was later hand-edited (or whose upstream requirements changed) doesn't go unnoticed. `provider_unknown` (FAIL) means an expert's or routine's `provider` is neither `claude` nor a name in the local `providers` block — register the provider or fix the entry. `provider_billing_invalid` (FAIL) means the payment fields do not fit together. `provider_endpoint_incomplete` (FAIL) means `base_url` or `token_env` is missing or blank. `provider_tier_gap` (FAIL) means the `models` map is missing one of the four required tiers. `provider_claude_literal` (FAIL) means a tier value is a `claude-*` model name, which can't pass through a foreign endpoint. `provider_reserved_route` (FAIL) means a tier value starts with `openai/`, the proxy route for your own interactive key; name the model by its runtime route, such as `rt-openai/<model>`. `provider_unusable` (WARN) covers any other provider whose spend cannot be read, and `provider_unlimited` (INFO) an API with no weekly limit. `provider_token_missing` (WARN, non-blocking) means the named credential variable doesn't currently resolve in the environment or `~/.claude/.env` — the entry is still structurally valid, but a job dispatched against it will fail at spawn time until the variable is set. Fix any of these by re-running `/lazy-core.providers update <name>`, which re-validates before writing. One related failure shows up at dispatch or in preflight rather than in the doctor: an expert bound to a provider whose `model` is not one of the tier aliases `fable` / `opus` / `sonnet` / `haiku`. Set the expert's `model` to a tier alias (or drop it and let its agent's tier apply), and put the provider's own model name into the provider's tier map instead.

A provider-bound expert job never receives your own Anthropic credentials — every job dispatched against a provider strips `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_API_KEY` from its spawn environment before the provider's own token is set, so neither of your Anthropic credentials can travel to a foreign endpoint.

---

## Why does `/lazy-core.doctor` warn that a routine "is missing its mandatory protocol"?

A routine whose jobs write markdown into your vault must carry the protocol that fixes the shape of that prose. Without it the job still runs, but nothing catches prose in the wrong shape. The plugin that owns the routine seeds the protocol when you install it, so the protocol goes missing only when a routine entry was edited by hand, or when a settings file was restored from before the plugin shipped the seed. The doctor checks only routines your merged registry actually contains; a routine that is absent means its plugin is not installed here and is never a finding. The checked routines and their protocols are:

- `lazy-review.coordinator-watch` carries the review coordination playbook.
- `lazy-spec.asset-coordinator-watch`, `lazy-spec.asset-coordinator-deletes` and `lazy-spec.release-plan-watch` carry the specs coordination playbook.
- `lazy-wiki.scan`, `lazy-wiki.relink-weekly`, `lazy-wiki.domain-scan` and `lazy-wiki.domain-full` carry the core markdown prose protocol.

The finding is a WARN naming the routine and the missing protocol. The repair follows mechanically from what the doctor read, so the doctor applies it without a question: it adds the missing protocol to the routine's `protocols` list and keeps every protocol you attached yourself. A coordinator's own markdown part is not stored on the routine at all; it travels with each coordinator job from the dispatch code, so you never need to add it. Optional protocols are never checked or offered by the doctor; attach those with `/lazy-routine.offer-protocols`.

---

## Why does `/lazy-core.doctor` warn that one of my language settings "is not an ISO 639-1 code"?

`lazy.settings.json` carries several language keys — the root `language`, `spec.language`, `wiki.language`, `wiki.domains.language`, and each `products[<key>].language` — and every one of them is meant to hold a plain two- or three-letter code (`ru`, `en`), never a free-form name. The code that reads these values compares them directly against codes; a value like `"russian"` or `"english"` doesn't match anything, and the language setting silently stops taking effect anywhere downstream, with no error to tell you.

`/lazy-core.doctor` scans every one of those keys in the project's `lazy.settings.json` and flags `settings.language-not-a-code` (WARN) on any value that isn't a code. The finding names the offending key and its current value, plus a `detail:` line giving the ISO 639-1 code of the language the value plainly names (`russian` → `ru`, `english` → `en`) — or `no known mapping` if the value doesn't name a language at all. There is no fixed lookup table behind this; the doctor reads the value and names the language it means. Only a value with a known mapping is offered as a fix during the doctor's per-finding walkthrough; an unmapped value is reported and left for you to correct by hand, never guessed at. An absent key is never a finding — every place that reads these keys falls back to a default.

A separate `settings.language-review-key` (INFO) fires if `review.language` is still present anywhere in your settings — that key is inert now, since review derives its working language from the document itself rather than a setting. The fix is simply to remove it.

---

## How do I add a template for my own repo-specific file type?

Run `/lazy-core.scaffold-local` rather than hand-editing the scaffold registry, `.claude/scaffold.registry.json` — its plugin-owned entries are `lazy-core.scaffold-sync`'s territory (see the previous question), and the reserved `_local` key is where repo-specific entries live instead. The wizard asks for a `group` (the subdirectory under `.claude/templates/`), a `kind` (the template name), and — for `mode=add` — a list of glob patterns that should start from this template; it creates the template file at `.claude/templates/<group>/<kind>-template.md` if it doesn't exist yet and upserts the registry entry. `mode=remove` deletes both the entry and its template file after confirming it exists. A `_local` entry wins over a plugin-shipped entry at equal glob specificity, so this is also how you override a plugin's own template for one path pattern.

---

## Which skills support `--dry-run` and what does it do?

Two skills covered in this block accept `--dry-run`:

- `/lazy-core.setup` — builds and previews the install plan (which skills would run, in what order) without executing any of them. The settings migration step (Step 0) still runs in dry-run mode so the preview reflects the post-migration state.
- `/lazy-core.agent-models` — walks the wizard and reports what tier assignments would be written, without touching either `lazy.settings.json` file.

In both cases, `--dry-run` is purely read-only: no files are created or modified, and the skill exits after the preview. It is safe to run at any time and does not require undoing anything afterward.

---

## When should I reach for `/lazy-core.iterate` instead of just fixing things by hand?

`/lazy-core.iterate` is for a bounded do-verify-fix loop: fixing round after round against a single automatic verification (a test suite, an audit, a spec read) until nothing is left to fix, or one of six stop conditions catches a run that would otherwise loop forever. Reach for it when the target is a single file/spec/test-suite/diff, "clean" has a concrete verification you can name up front, and the fixes are the kind you'd do in a loop anyway — not for a one-off fix where you already know the exact change.

Before the loop starts, it locks three things: the **target** (a concrete file, PR, spec, or test-suite — never a vague topic), the **done-state** (what "clean" means — zero issues, no FAIL findings, all tests passing), and the **verification action** (the exact command or read that produces an issue list each cycle). All three are asked via `AskUserQuestion` if not already clear from your request.

The loop then runs verify → decide → fix cycles under six stop conditions, checked in priority order every cycle: a hard cycle cap (default 5), a clean run (success), a severity floor (stop once only minor findings remain), repeat detection (the same issue survives a fix attempt twice in a row — stop and escalate rather than keep guessing), a regression spiral (a cycle makes more new issues than it resolves — stop and suggest a revert), and an optional budget. These caps exist so the skill cannot run away chasing a target that isn't converging; it reports what was fixed, what remains, and which condition stopped it.

---

## Why does `git commit` now refuse a bare commit and ask me to name paths?

The git-guard hook's default behavior changed: **pathspec discipline** is now the default mode (`lazy.settings.json["git"]["pathspec_enabled"]` defaults to `true`), and it replaces the staging-window mutex as what most sessions actually hit. Under pathspec discipline the shared git index is treated as the operator's own space — a Claude session never leaves content parked there for a later commit to accidentally sweep up. Concretely: a bare `git commit` (or `-a`/`-am`/`.`/`:/`/a directory pathspec) is refused; every commit must name explicit paths, e.g. `git commit -m "..." -- <path> <path>`. A new file is registered with `git add -N <path>` (no content staged) rather than a plain `git add`; renames and deletes go through Bash `mv`/`rm`, never `git mv`/`git rm` (both auto-stage); `git reset` still works normally if something needs un-parking. The only exceptions are a bare commit mid-merge (git itself refuses a partial commit there) and `--amend` when a pathspec is given or the index is already clean.

If a session's own tooling staged content for you (a skill, a pre-commit pipeline step), fold the paths it reports into your commit pathspec rather than falling back to a bare commit. You don't need to change anything to opt in — the hook enforces the new default and tells you the pathspec form to use whenever it refuses a bare commit.

---

## Why did my commit get denied even though I named explicit paths?

Naming paths is necessary but not sufficient under pathspec discipline — a session commit also requires an index that is otherwise clean. A session never stages content itself, so anything already sitting in the index belongs to someone else: the operator's parked work, an intentional `git rm --cached` untrack, or (rarer) a shared index left in a bad state by an earlier failed partial commit. When a commit fires and finds staged content, the hook polls briefly — 15 seconds by default, overridable via the `LAZYCORTEX_GIT_GUARD_WAIT_SECONDS` environment variable — in case the dirt is just the tail end of the operator's own staging burst, then denies if it's still there once the window closes.

The denial deliberately does not prescribe a fix, because a session has no way to tell the three causes apart: stop and escalate to the operator, and do not retry until `git diff --cached` comes back empty. Never run `git reset` on the operator's behalf to clear the way. Intent-to-add registrations (`git add -N <path>`, the only kind a session may create) never count as staged content and never trigger this denial.

Separately, if a commit succeeds but the index is non-empty again immediately afterward — even though it started clean — that is the signature of a partial commit's temporary index getting written into place as the real one, typically from a crash or a race mid-commit. The hook raises an ALARM for this case instead of blocking, since the commit already landed; surface it to the operator, who runs `git reset` to rebuild the index from `HEAD` (worktree untouched) — never something a session does on its own.

The same index-health check also watches `pull`, `merge`, and `rebase`, not just `commit`. When the staged content it finds afterward is a **lagging index** — every staged path's worktree file already matches `HEAD`, meaning an index write simply lost a race to a fast-forward — it alarms with that specific diagnosis rather than the generic swap message, because that signature is provably lossless rather than ambiguous. The runtime daemon applies the same check to its own pre-tick pull and repairs a proven-lossless lagging index automatically with `git reset`, journaling the repair; anything that isn't provably lossless is left alone for the operator, exactly as a session would.

---

## `git status` briefly showed staged content nobody staged, right after a Dropbox/iCloud sync, and then it cleared on its own — what happened?

That is a sync-displaced index healing itself, not a swap the git-guard hook needed to alarm on. A cloud-sync client (Dropbox, iCloud, Syncthing) can race git's own atomic rename of `.git/index`, lose, and resolve the "conflict" by leaving an older index under the real name while parking the version git actually wrote last beside it as `index (<owner>'s conflicted copy <date>)`. The resurrected old index is what makes `git status` show phantom staged content.

`/lazy-core.install` registers a `lazy-core.index-guard` routine alongside the built-in expert pump, doctor tick, daily `lazy-core.runtime-gc` sweep, weekly autocheckup, and weekly memory cleanup — it runs every 5 minutes, independent of `daemon.enabled`, and `/lazy-runtime.tick` drives it on a checkout with no daemon exactly as it would any other routine. The git-guard hook also runs the same heal as a pre-flight check on every commit-related tool call. Either way, the heal decides by content against `HEAD`, never by file timestamp: it restores the newest conflicted copy over the live index only when that copy carries a valid index signature, differs from the live index, and stages nothing beyond `HEAD` (the copy is the one git actually wrote last, and a live index that disagrees with `HEAD` is the resurrected stale one). A copy that itself disagrees with `HEAD` while the live index also disagrees is two staged states nothing here can rank — both are left in place for the operator, reported `skipped: ambiguous`. No `index.lock` may be present either — a git operation mid-flight is left alone and retried on the next pass. The worktree, `HEAD`, and refs are never touched, and a repository with no conflicted copies is a silent no-op.

Because the heal runs automatically on this cadence, you should rarely see the phantom state persist past a minute or two. If you want to trigger it immediately rather than wait for the next tick, run `/lazy-runtime.tick lazy-core.index-guard`. Separately, both the daemon and `/lazy-runtime.tick` now run their own git calls with `GIT_OPTIONAL_LOCKS=0`, so a background `git status` they perform no longer rewrites the shared index on every pass — fewer index rewrites means fewer chances for a sync client to race one in the first place.

---

## What is the git staging lock, and when do I need to touch it?

The staging-window mutex is the previous default and is now dormant on a fresh install — it only takes over when you flip `lazy.settings.json["git"]["pathspec_enabled"]` to `false` and `["mutex_enabled"]` to `true`. In that mode, multiple Claude Code sessions sharing one checkout serialize the staging window — from the first `git add` that makes the index non-empty to the `git commit` that empties it again — so only one session stages at a time, with the same auto-break heuristics as before (holder process dead, on a different host, or idle for a while).

`/lazy-core.git-status` and `/lazy-core.git-unlock` only have something to act on under mutex mode; on the pathspec-discipline default no session ever opens a staging window, so there is nothing to inspect or break. Run `/lazy-core.git-status` to check the lock (holder, age, liveness, whether it's currently breakable) without changing anything, and reach for `/lazy-core.git-unlock` — which asks for confirmation before deleting the lock file — only when status shows a lock the automatic heuristics won't break on their own. Setting `lazy.settings.json["git"]["enabled"]` to `false` silences the hook entirely, in either mode.

---

## Does `/lazy-core.install` do anything about CRLF/LF line endings, and what does `/lazy-core.audit` check for it?

Yes. Step 7.5 of `/lazy-core.install` (folded into `/lazy-core.setup` too, and it runs unconditionally on every install/setup) ensures `<repo>/.gitattributes` carries `* text=auto eol=lf` as its **first** rule, so git on every machine — any OS, any local `core.autocrlf` setting — stores and checks out text files with LF. This is what keeps a checkout synced between Windows and macOS (or just cloned fresh on either) from picking up CRLF from git itself. The step reports `created` / `updated` / `already-present` and never removes or reorders a rule you already added below it; a re-run when the line is already first leaves the file byte-identical.

The rule only governs new writes, not content already committed. If your existing tracked files were stored as CRLF before this line was added, the step also reports `renormalize: needed` (checked via `git ls-files --eol`) — that's your cue to run `git add --renormalize .` once yourself and commit the result; the install skill never stages or commits that for you, since the index is yours.

`/lazy-core.audit` checks the same thing independently, as its L5 logging-and-hygiene finding: a missing `.gitattributes`, or one whose first matching rule isn't `* text=auto eol=lf`, is reported `[WARN] .gitattributes does not pin LF — git may store or check out CRLF text files on some machines`. The fix named in the finding is to run `/lazy-core.setup`, which inserts the rule; the audit itself only reports, it never writes.

---

## How do I write or update an expert's memory note, and why can't I just edit `.memory/` files directly?

Run `/lazy-memory.write` rather than `Write`/`Edit`ing under `.memory/` by hand. The skill is the only blessed writer of that directory: a direct edit changes the note but leaves the `.tags/` index pointing at stale content, since nothing else regenerates it. `/lazy-memory.write` validates the note's frontmatter (`title`, `tags` — every entry prefixed `memory/` — `type` one of `persona | rule | example | warning | fact`, and `summary`), picks a non-colliding slug, regenerates every `.tags/` file for a topic in either the note's old or new tags, and commits the change as a single atomic commit under a `memory.<expert>` identity — never your own or the expert's own git author.

The skill only accepts a note for an expert already marked persona (carrying `lazycortex-core:lazy-memory.persona-aspect` in its `aspects[]`); run `/lazy-memory.mark-persona <expert>` first if it isn't. A note is one rule or fact with its reason, and the write is refused, before any file changes, when it breaks that form. The whole note file may hold at most 1024 bytes, its title, summary and text must be in English (a foreign word goes in backticks), and an expert keeps at most 17 notes. To make room, `--drop <slug>` removes an older note in the same commit, and `--slug` with an existing slug replaces that note. The refusal names its cause (`note-too-long`, `memory-full`, `note-not-english`, `slug-missing`), so shorten, merge, drop or translate and write again. An optional `--consolidate <path>` list deletes ephemeral source material (a run-log entry, an older memory file) in the same commit once its content has been distilled into the new note — every path must live under `.logs/` or `.memory/`, so a memory write can never be used to delete unrelated repo content.

If the write reports `commit-failed` (a pre-commit hook rejected the change, or git was busy with another session's lock), the note and its regenerated `.tags/` files stay changed in your worktree, unstaged — nothing of the write is left in the index. Resolve the cause and re-run the write (idempotent when the note body is unchanged), or commit those paths yourself with an explicit pathspec.

---

## What does the weekly `lazy-memory.cleanup` routine do, and can it delete my experts' notes?

It runs every Monday at 05:00 and keeps expert memory small and current. It queues a cleaning job for an expert only when there is a reason: the memory was never cleaned, its notes changed, or a plugin the expert works by was updated. Without a reason no model runs. The cleaning job drops notes that are wrong, outdated or already said by the expert's instructions, merges duplicates, and brings the rest into the current form. A successful `/lazy-memory.reflect` job counts as a cleaning too. The routine also rebuilds the tag index, where each tag file holds one short line per note (path, type, title). If you do not have the routine yet, re-run `/lazy-core.setup`; `/lazy-core.doctor` also reports it as missing.

It also deletes memory. A registered expert that is no longer marked persona would never read its notes again, so the routine removes its whole memory in one commit, and git history keeps it. A folder with uncommitted or ignored files is left alone and reported. A folder under a name no expert is registered by is only reported, because the expert may be in the middle of a rename. To keep an expert's notes, keep it marked with `/lazy-memory.mark-persona <expert>`.

---

## Can I exclude vendored or third-party directories from the public-repo scan?

Yes. When `/lazy-repo.mark-public` audits your repository and spots vendored or third-party directories, it records them as skip paths in `.guard-public.json` together with your waivers and scopes; the skill writes the file, you do not edit it. A skip path is relative to the repo root and matches like a scope glob: `**` covers any depth, `*` stays inside one path segment, and an entry ending in `/` means that directory and everything under it. `/lazy-guard.check-public` never scans a skipped path, and its report shows how many files were left out by skip paths, by public scope, and as encrypted.

---

## What do `/lazy-core.autosetup` and `/lazy-core.autocheckup` do, and how do they differ from the interactive skills?

They are agents for a cross-project rollout loop (one agent per project) or for bringing exactly one repo current with no operator in the loop. Each receives `repo=<absolute path>` and optionally `ignore=<prefix>` entries naming your work in progress that the run must leave alone. `lazy-core.autosetup` executes every applicable install skill (and the closing migration stage) against that repo under a no-questions discipline: derivable or already-recorded decisions apply, and question-gated steps are skipped and reported as `needs-interactive`, so it is not a substitute for first-time setup. `lazy-core.autocheckup` runs the read-only checks and applies only fixes that follow mechanically, such as regenerating an install-managed mirror, creating a missing directory or registration, pinning an unpinned agent model whose tier is in `default-tiers.json`, or pruning agent-model entries whose agent was deleted. Content-shaped and preference-shaped findings are reported, never applied. When an install skill's step chains into another skill of the same plugin, `lazy-core.autosetup` runs that child in place, under the same no-questions rules and against the same repo, and reports the parent's step as `chained: <child>`; a child that cannot be read closes only that parent step as failed. The dirty-tree snapshot it records is removed at the end of the run (and on a `skipped-dirty` refusal), so no snapshot file outlives it. When the run reaches `/lazy-core.agent-models`, that skill works on the `repo=` target's `lazy.settings.json`, never on the repository the dispatching agent happens to be running in. Both commit only their own writes and refuse only when your dirty tree overlaps what they would write. For `lazy-core.autosetup` the refusal is decided up front: a guard sorts every dirty path into one the install chain would write to (the run stops with `skipped-dirty` and touches nothing), one under an `ignore=` prefix, or unrelated work of yours, which becomes a boundary the run is checked against afterward. If it finds that a file of yours changed during the run, it commits nothing and reports the paths. It also stops with `skipped-identity` when the repo has no git identity, or one that obviously mismatches the remote's owner. The settings migration runs before any installer, as in `/lazy-core.setup`, and a failure there ends the run before anything is installed. The closing `/lazy-core.migrate` stage gets the same pre-run snapshot, so it commits the install chain's writes first and refuses only paths that were already dirty; if its planning fails, only the migration stage ends `failed: plan: <reason>` while the installs and the commits already made stand. Everything a question would have gated is reported as `needs-interactive`, and the final report lists what was migrated, applied, already current (with the receipt counts behind each claim), skipped, failed, and the commit. It also lists tracked keys that enable nothing, directories closed to jobs, and providers without a weekly limit or with errors; neither agent writes any of those settings. When a daemon that starts at boot needs a unit change, `lazy-core.autosetup` reports the command for you to run. After installs with no failure it stamps the plugin versions, as `/lazy-core.setup` does, and a refused commit ends as `failed: commit-refused` with the stamps taken back. The weekly `lazy-core.autocheckup` routine that install registers runs the second one on a schedule. When it runs under the expert runtime, it dispatches each check in the foreground and collects every report within the same turn, so the run always ends by writing its response. A check whose subagent ended without a final report is recorded as `not returned`: it contributes no findings, the run still completes as `checked`, and the report's `not-returned:` line names each such check so you know to re-run it.

---

## Which log skill answers which question: `/lazy-log.recall`, `/lazy-log.summary`, or `/lazy-log.timeline`?

Pick by the shape of the answer. `/lazy-log.recall` answers "why was X changed?" or "what commit removed Z?" with ranked individual matches and git SHAs to jump to; it searches run logs, git history (commit messages and diff content), and memory. `/lazy-log.summary` answers "catch me up on this feature" with multi-paragraph prose clustered by sub-theme, deliberately not by date. `/lazy-log.timeline` answers "what changed last week" with one date-ordered list for a date range and/or topic. `/lazy-log.bullets` is different in kind: it drafts the user-visible bullets of a release block for a plugin's public changelog from a commit range.

---

## Does `/lazy-log.clean` save anything to memory before it deletes a log folder?

No. It classifies every folder under `./.logs/claude/` against the live skill, agent, and command names, then offers `merge`, `delete`, or `leave` per folder (or per cluster of anonymous `task-N` folders) before anything is touched. Nothing is distilled into memory any more, so a log you want to keep must be left or merged. All changes are deferred until you have answered every prompt, and the final pass runs every merge before any deletion and never leaves `./.logs/claude/`; a folder it refuses (invalid name, missing, or already present in the merge target) is reported by name and left on disk.
