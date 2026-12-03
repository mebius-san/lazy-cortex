---
description: How the runtime CONFIGURES an expert spawn — commit rights, queue priority, hermetic MCP servers / settings sources / hooks, `workspace: branch` and its linked worktree, the filesystem sandbox, and foreign providers.
---
# lazy-core.expert-runtime — how the runtime configures an expert spawn

§ 11 of `lazy-core.runtime-schema.md`, extracted and read on demand: open this file when wiring an `experts[<name>]` entry, or when explaining why a spawn behaved as it did — what it was allowed to commit, which MCP servers, settings scopes and hooks reached it, whether it ran on a job branch, what it could read and write, and which endpoint it talked to. A `§ N` cross-reference below that names no file names a section of the parent.

**Not the same file as `lazy-core.expert-runtime-contract.md`.** That one is what the expert AGENT reads: it is appended to every spawn's system prompt and tells the agent how to behave. This one is what the RUNTIME reads: the operator-facing configuration that decides how a spawn is built, before any agent exists. Two audiences, two directions — do not merge them.

## 11. Expert runtime contract

Every expert run receives `plugins/claude/lazycortex-core/references/lazy-core.expert-runtime-contract.md` via `claude -p --append-system-prompt-file ...`. The contract is loaded as a system-prompt-level rule on top of the expert's per-protocol contract.

Contract sections:
- **Working tree** — every change must be committed before exit. No push, no branch switching.
- **Input** — `request.json` schema (required `role`, plus protocol-specific fields).
- **Output** — `response.json` schema (`outcome`, `result`, `error`).
- **What you must not touch** — `DONE`, other experts' job dirs, state.json, branches.

### Commit rights — foreign-execution by default

An expert may not commit in the repository it runs against unless its own entry says so:

```
experts:
  <name>:
    can_commit_in_repo: true
```

Absent or `false`, the pump appends the foreign-execution no-commit clause to the spawn prompt: the expert must not edit the document it was given, any declared input, anything under `source/`, or any other working-tree file, and must not commit — it returns such changes as data in `response.json` and the dispatcher applies them locally. Its own persona side-channels (persona memory under `.memory/<self>/`, run logs under `.logs/`) are exempt and self-commit under their own bot identity, as `lazy-core.expert-runtime-contract.md` § Working tree also states. `true` drops the clause — but it never means "write wherever you like": which files an expert may land in the tree is decided by the destination rule in that same section, and a file landing in the spec catalog goes back through `result/` whatever this flag says. The flag is what `/lazy-experts.install` seeds for the roles that change code, data or product documentation on their own branch.

A dispatching routine may override the entry's value for its own jobs; today only `md-scan` does — see `lazy-core.routine-types-schema.md`.

### Protocol inheritance — on by default

A job's `config.json` lists the protocols its agent reads: the dispatching routine's own, followed by the ones the dispatcher names. A dispatcher whose job names its complete protocol list switches the routine's protocols off for that job with the bundle field of the `dispatch-job` verb:

```
{ "expert": "<name>", "payload": { ... }, "protocols": [ "<plugin>:<protocol>" ], "inherit_protocols": false }
```

- Field absent or `true`: the job carries the routine's protocols, then the bundle's.
- `false`: the job carries exactly the bundle's `protocols`.
- Any other value, `null` included: the verb refuses the bundle with an error and queues no job.

### Queue priority — 100 by default

An expert whose jobs should yield to the rest of the queue, or overtake it, carries a priority in its own entry:

```
experts:
  <name>:
    priority: 500
```

The pump serves one READY job per call, and a lower number is served first. Absent, the expert sits at `100`, the same default and the same direction as a routine's `priority`. The order is strict: while any READY job of a lower-number expert exists, no job of a higher-number expert is served, so a background expert at a high number waits as long as the rest of the queue keeps work coming. Within one priority, the oldest READY marker wins across all experts. The pump reads the value from settings, local overlay included, at every call rather than from the job's `config.json` snapshot, so a changed priority reaches jobs already queued. A value that is not an integer (`true`, `"low"`, `1.5`, `null`) is served at `100`, and `/lazy-runtime.preflight` warns about it.

### MCP servers — hermetic by default

Expert spawns always run `claude -p --strict-mcp-config`, so **ambient operator MCP servers are never inherited** (`~/.claude.json`, project `.mcp.json`). This is deliberate: the daemon spawns experts headless with no TTY, and an interactively-authenticated MCP server (OAuth / claude.ai connectors) blocks on initialization until the job hits its routine timeout and dies. Expert memory is file-based (`.memory/<self>/`, see `lazy-memory.persona-aspect`), not MCP — hermetic spawns lose no capability by default.

An expert that genuinely needs one or more MCP servers declares them per-expert:

```
experts:
  <name>:
    mcp_config: .claude/mcp/<name>.json          # single path
    # or: mcp_config: [.claude/mcp/a.json, .claude/mcp/b.json]
```

Each path (relative to the repo root) is passed as `--mcp-config <path>`; under `--strict-mcp-config` the spawn loads **only** those servers. The referenced files use the standard MCP-config JSON shape. Only headless-safe servers work here (token/env auth, no interactive login, launcher on `PATH`); an interactive-auth server declared this way still blocks. Validate a config's launchability with `/lazy-runtime.preflight` before wiring it into a live routine.

### Settings sources — hermetic by default

Expert spawns always pass `claude -p --setting-sources project,local`, so **operator user-scope settings are never loaded** by default. This is the settings-file analogue of `--strict-mcp-config`: user-scope (`~/.claude/settings.json` and the plugins it enables) is where interactively-oriented operator plugins and their hooks live, and a headless spawn that inherits them can hang. For example a `PostToolUse [*]` hook that blocks on a terminal/OAuth round-trip stalls every tool call until the routine timeout kills the job. Dropping `user` scope keeps the project's own skills / agents / plugins (`project`, `local`) while shedding that ambient risk.

An expert that genuinely needs user-scope settings opts back in explicitly:

```
experts:
  <name>:
    setting_sources: [user, project, local]   # or a comma string "user,project,local"
```

Valid scopes are exactly `user`, `project`, `local`; anything else is dropped (surfaced as a `warn` by `/lazy-runtime.preflight`). An absent or empty `setting_sources`, or one that leaves no valid scope, resolves to the hermetic `project,local` default — the flag is always emitted, so every expert is hermetic out of the box with no per-expert config, exactly like `--strict-mcp-config`. The default does not touch authentication: OAuth login keeps working.

### Session spend limit

Every expert spawn and every launchability probe takes the limit `model_limits.resolve_max_budget_usd` picks for the expert, its provider and its model.

- Limit resolved: the command line carries `--max-budget-usd <n>` before `--agent`; `<n>` is the number in `%g` form (`27`, `12.5`).
- No level names a limit: the flag is absent.
- `models` block or expert limit malformed: the pump closes the job with a `logical` error before the claim and spawns nothing; the probe reports the message as a spawn error.
- Pump and probe: one builder, `build_expert_argv`, so the probed command line carries the number the real spawn gets.
- Session stopped at its limit (a result frame of subtype `error_max_budget_usd`): the transcript is kept, the job is retried while `daemon.budget_max_retries` lasts (absent: 0, counter `spend_limit_stops` in the bundle), then closed as a `logical` error; the runtime never halts for it.
- Seeded limit `{"value": N, "seeded_from": N}`: the session runs under `value`.

### Lazycortex hooks — hermetic by default

`--setting-sources project,local` sheds *operator user-scope* hooks, but the project's own lazycortex hooks (`lazy-core.git-guard`, `lazy-guard.check-public`, `lazy-core.model-router`, `lazy-guard.settings`, `lazy-log.commit-recorder`) still load at `project` scope — and each one runs on every `Bash` boundary of the spawn. For a headless expert that is pure tax: `lazy-guard.check-public` and `lazy-core.git-guard` alone add tens of seconds per tool call and gate nothing the expert needs.

So the daemon exports `LAZYCORTEX_HOOKS_ALLOW_LIST` for every routine it dispatches, from that routine's own `hooks_enabled`, and each lazycortex hook consults it as its first action (`bin/hook_gate.py` for python hooks; shell hooks read the variable directly, since a git hook gets no path into the plugin tree). Expert spawns inherit it from the routine that runs the pump — the pump is itself a routine, so the setting lives in exactly one place. The variable is named for the action it exerts — "these hooks may run" — not for who set it: an operator can export the same variable in a shell to the same effect. Its **presence** flips every hook into allow-list mode; only the named hooks run, so a routine with no config runs none of them.

`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` is pinned to `3` the same way, on every headless expert spawn — daemon-driven or a manual `expert-pump-once` from `/lazy-spec.drive` alike, since both go through this same `env` construction — and on the daemon's own subprocess environment (`EnvVar.SUBAGENT_SPAWN_DEPTH_PIN`). Only the operator's own interactive session, never itself spawned by the pump, inherits whatever the ambient shell already has.

A routine opts specific hooks back in:

```
routines:
  <name>:
    hooks_enabled: [lazy-core.git-guard]   # only the git guard runs in this routine's subprocesses; the rest no-op
```

Absent or empty, the exported allow-list is empty → every lazycortex hook no-ops in anything the routine spawns (the hermetic default, mirroring `setting_sources`). On an `expert`-shape routine the key is inert: that session is spawned by the pump routine and therefore carries the pump's list.

The same gate powers the mirror-image interactive control. In a normal session (no `LAZYCORTEX_HOOKS_ALLOW_LIST`) every hook runs unless the operator silences it by short name in a root-level block-list:

```
hooks:
  disabled: [lazy-core.model-router]   # this hook no-ops in interactive sessions; the rest run
```

`hooks.disabled` reads the tracked value with the local overlay merged on top, so a personal silence can live in the gitignored `lazy.settings.local.json`. The block-list read fails open — a missing or malformed settings file silences nothing. Operator hooks outside the lazycortex tree do not read this variable; user-scope ones are already shed by `--setting-sources`, and operator *git* hooks are handled by a different mechanism — the daemon points `core.hooksPath` at a directory of symlinks to the hooks named in `daemon.git.allowed_hooks`, so an unvetted one never runs under it.

### Workspace — branch enforcement, main by default

An expert's spawn runs on the daemon's base branch by default (`workspace: main`, or the key absent — today's behavior). An expert that carries out the acceptance-cycle work `lazycortex-specs.optional-plan-and-auto-implementation.md` describes (implementer/tester classes on a launch-checkbox job and its continuations) opts into a job-scoped branch instead:

```
experts:
  <name>:
    workspace: branch   # main | branch — default main
    merge: ask           # auto | ask — default ask; consulted by the DISPATCHER's own
                          # merge logic, never read by the pump itself
```

`workspace: branch` is a CAPABILITY the expert opts into, not a mandate every one of its jobs must satisfy: it is enforced by the pump (`expert_pump._process_one`), never by the expert — the expert never runs git worktree or checkout commands itself (`lazy-core.expert-runtime-contract.md` "What you must not touch" already forbids it) — and it activates only when the job's own `request.json` carries a `branch` field. When a `workspace: branch` expert is also dispatched for work that carries no `branch` (an ordinary review-rewrite from `review.coordinator`, say, sharing the same implementer/tester expert the acceptance cycle uses), that job runs on whatever is already checked out, byte-identical to a `workspace: main` job — no refusal. The reverse mismatch — a `branch` present in the payload of a `workspace: main` (or absent) expert's job — is also never a refusal: the field is ignored (a warning line goes to the daemon log) because a main-workspace expert never branches, full stop.

**The token stays `branch`; the mechanism is a linked worktree.** When `branch` IS present and `workspace: branch` applies, the pump runs the job in an isolated git worktree at `<worktree_root>/job-<job_id>/` instead of switching the primary checkout: a fresh dispatch's branch is created off fresh base (`origin/<base_branch>` when the tracking ref exists, else the local base), a continuation's existing branch is reused as-is; fresh base is then merged into the job branch inside the worktree (Base is merged in at every claim, below); the gitignored local config (`settings.local.json`, `lazy.settings.local.json`) is copied in as regular files, never symlinked, because Claude Code drops `permissions.allow` from a symlinked `settings.local.json` in a linked worktree; every path listed in `daemon.git.worktree_links` (a venv and the like) is carried from the primary checkout as a link — a checkout symlink as a link to the same place (a relative target resolved against the checkout link's parent), a real file or directory as a link to the checkout's path, recorded as a worktree byproduct so the dirty check skips it (an entry outside the repository fails the job as `logical` before the worktree exists); `daemon.git.worktree_bootstrap_cmd` (when configured) then runs in the worktree to rebuild the gitignored execution environment (a bootstrap failure fails the job as `transient` before any spawn); the spawn's cwd is the worktree; and the worktree is removed on EVERY outcome — success, failure, crash — with the branch as the only durable product. The primary checkout never leaves base, so the operator's tree and the daemon's `_git_pre` are untouched by isolated jobs. The one refusal left in this path is a missing `daemon.git.base_branch` — a fresh job branch has nothing to fork from — so the job errors (`error`, category `logical`) rather than forking off an arbitrary point.

**Commit obligation and job-failure checks.** The isolated agent's prompt carries the obligation to commit all work to its branch (with resume wording whenever the branch already exists at that attempt: build on the existing commits, never rewrite them; a job allowed to finish without a commit is also told so, but only when its branch existed before its first attempt). After a clean exit the pump verifies the worktree with `git status --porcelain`: any reported change — modified/added tracked files, or an untracked path nothing ignores — fails the JOB (`error`, category `logical`) — never the daemon; the daemon-wide dirty-tree halt applies only to non-isolated jobs, whose spawns share the operator's tree. The paths the worktree's provisioning (`worktree_links`) and bootstrap (`worktree_bootstrap_cmd`) created are not dirt: each is recorded, exactly as git lists it, in a record file inside the worktree's private git directory, and a private excludes file beside it holds the operator's global excludes followed by one anchored literal line per recorded path. Git runs for the job — the agent spawn and the pump's own status probe — with that excludes file as `core.excludesFile`, so the recorded paths are ignored, and the probe also skips any untracked entry the record names. No `.gitignore` and no shared `info/exclude` is ever written; the record and the excludes file die with the worktree. Anything the recording did not catch — an artefact that appears during the spawn — still counts as dirt unless the repository's own ignore rules cover it. A clean tree whose branch tip still sits where the spawn found it also fails the job the same way — a continuation is judged against the tip its branch carried before this run. One per-job exception: a dispatcher whose continuation may legitimately finish with nothing to commit (a redo whose only work is re-running a check) passes `allow_no_commit: true` to `dispatch_job`, which writes the key into the job's `config.json` (absent otherwise; absent means off). For such a job continuing a branch that existed before the job's first attempt — the pump records that answer in the bundle at the first attempt and every retry reads it, so a retried first run is still a first run, and a bundle with earlier attempts but no record is judged as one — an unmoved branch is not a failure as long as its `response.json` reports a success outcome — no outcome token is `error` or `deferred`. A first run on a freshly created branch keeps its commit obligation even with the key set; a dirty tree still fails the job, and so does a commitless run that reports `error` or `deferred`. Uncommitted dirt disappears with the worktree (operator decision, 2026-08-14); diagnosis lives in the job's transcript and error record.

**Continuation reuses the same branch.** A dispatcher driving the acceptance cycle's comment-and-redo loop passes the SAME `branch` value on every continuation job as the original dispatch — the pump's create-or-reuse check (`git rev-parse --verify`) makes this idempotent; a continuation never gets a fresh branch of its own, though it does get a fresh worktree and a fresh bootstrap run. Only the coordinator ever writes the `branch` field — for a fresh launch-checkbox dispatch and every one of its continuations; every other dispatch to the same expert (review rewrites) simply omits it. The pump itself never persists the branch name anywhere — it is RECOMPUTED by the dispatcher from the asset's own identity on every dispatch (`lazy-spec.coordination-playbook.md` § 6), so a dispatcher whose naming scheme depends on a renameable asset identifier (a slug, a folder path) silently orphans an in-flight branch the moment that identifier changes underneath it; this is the dispatcher's own constraint to document, not something the pump's create-or-reuse check can catch.

**A fresh branch can start from a named branch.** A dispatcher may put `branch_from` beside `branch` in the job's `request.json`. When the job branch does not exist yet, it is created at the tip of the named branch instead of `origin/<base>` (or the local base). A name that `git rev-parse --verify` does not resolve fails the job (`error`, category `logical`) before any branch or worktree is created. When the job branch already exists — a continuation — `branch_from` is ignored and the branch is reused as-is. An absent or empty key means the base. A branch forked from `branch_from` still gets base merged in at every claim (above).

**Base is merged in at every claim.** Right after the worktree exists — on a fresh branch and on every continuation alike, before the bootstrap and before the pre-spawn tip is taken — the pump merges fresh base (the same `origin/<base_branch>`-else-local-base ref a fresh branch forks from) into the job branch, so the job always works on top of everything base already accepted, and the merge commit never counts as the job's own work. A branch that already contains base is left as it is, and one with no commits of its own is fast-forwarded. Every conflict is resolved in favour of base, which is already accepted: `git merge -X theirs` settles conflicting hunks (a binary file is taken whole from base), and each path it leaves unmerged — modify/delete, rename/delete, rename/rename — takes base's version when base has the path and is removed when base does not; the merge commit is authored under the job's `git_author`. What the merge overrode is written to `context/base-merge.json` in the job bundle: `base_ref`, `base_commit`, `pre_merge_tip` (the branch tip before the merge), `merge_commit` (null when nothing was merged or the branch was fast-forwarded) and `conflicts`, one `{"path", "kind", "pre_merge_tip"}` per path where base's side replaced the branch's, `kind` one of `both-modified`, `both-added`, `deleted-by-branch`, `deleted-by-base`, `added-by-branch`, `added-by-base`, `deleted-by-both`, and the entry's `pre_merge_tip` the branch tip before the merge that lost the path. The record is written as soon as the merge lands, at every claim. A claim that makes no merge commit keeps the record an earlier claim of the same bundle wrote; a claim that makes a new merge commit describes it in the top-level fields and lists the earlier claims' entries ahead of its own, so a retried job still sees every path it has to redo. A record that exists but cannot be read fails the job (`error`, category `logical`) before any worktree is created, and a record that cannot be written takes the merge back off the branch before the failure goes up, so the next claim merges and records it again. A base that resolves to no commit fails the job (`error`, category `logical`) before any worktree is created; a merge git refuses for any other reason, a conflict that cannot be resolved for base, or a failing merge commit (a refusing hook among the causes) aborts the merge, removes the worktree, leaves the branch at its tip from before the merge, and fails the job as `transient`.

**`merge` is dispatcher-owned, not pump-owned.** The pump never merges a branch back into base — the base merge above runs the other way — only the coordinating dispatcher does, per its own playbook judgment (see `lazy-spec.coordination-playbook.md` § 6 for the spec-system's own instance of this). `merge: auto` / `merge: ask` (default `ask`) is read by that dispatcher logic alone; it has no runtime effect inside `expert_pump.py`.

**A claimant killed mid-job leaves only an orphan directory.** The primary checkout was never switched, so there is nothing to restore; the abandoned worktree is collected by the hourly `sweep()` (every directory under `worktree_root` is an orphan by definition — a live worktree exists only inside one synchronous pump run, and the serial main loop never sweeps concurrently with one). The same holds in a no-daemon drive session (`lazycortex-specs.lazy-spec.drive` pumping `expert-pump-once` by hand): an interrupted manual pump leaves an orphan worktree and an untouched checkout, nothing more.

**A retry clears the worktree a killed session left.**

- A job claimed while its worktree directory is still in place: the pump stops every process whose command line names the job directory, saves the directory's uncommitted work against the worktree's `HEAD` — new, changed and binary files, without the recorded provisioning and bootstrap byproducts — as one patch `worktree-leftover-<n>.patch` in the job bundle, removes the directory, and creates the worktree again on the same branch. `<n>` is the number of the job's earlier claims. The pump never applies the patch: it is kept for the operator, and the retry starts from the branch's committed work only.
- A patch of that name already in the bundle: it is kept, and the new patch takes the next free name, `worktree-leftover-<n>-2.patch` and upwards.
- No uncommitted work in the directory, or a directory that is not a linked worktree of the repository: no patch is written; the directory is removed all the same.
- A symlink in the worktree's place: only the link is removed; nothing it points at is read or changed.
- Git failing while the work is saved: the pump writes one stderr line naming the job and saying no copy was kept; the directory is removed all the same.
- The directory still in place after the removal: the job fails (`error`, category `logical`) before any spawn.

**The git guard stands down inside a linked worktree.** `lazy-core.git-guard` skips both the pathspec discipline and the staging-window mutex when the invocation's `--git-dir` differs from `--git-common-dir` — a linked worktree has its own index, so the shared-index premise both rows rest on does not hold there.

### Sandbox — resolved paths, declared settings

Every expert spawn is confined by `.runtime/sandbox.settings.json` (daemon-owned, gitignored, passed as `--settings`; absent file = unconfined spawn). The confinement is checked against the path the OS **resolves**, not the path the allowlist spells: an entry naming a directory reached through a symlink permits nothing where the data actually lives, and every write there fails with `Operation not permitted` while the recorded config still reads as correct.

So the file is written by CLI, never by hand:

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-core/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync --repo-root <repo> [--allow-read <path>]... [--allow-write <path>]...
```

The repo root is granted read+write implicitly; whatever is writable is also readable. Each entry — recorded, passed, or the root — contributes the location it resolves to, plus the targets of the symlinks directly inside it (the `external_dirs` slots of `lazy-core.state-schema.md` § 15). Recorded entries are never dropped or reordered — except an entry, in either allowlist, naming a LazyCortex plugin-cache location that no longer exists on disk (a dead version pin left by a `/plugin update`), which is pruned from both lists and reported as `removed_read` / `removed_write` — and a recorded `enabled` or `allowUnsandboxedCommands` is never overwritten, so the call is idempotent; `enabled: false` comes back in the result for the caller to act on. An unrecorded `allowUnsandboxedCommands` is written `false` — Claude Code's default of `true` retries a command the sandbox blocked with the sandbox disabled, subject only to the permission check a bare `Bash` allow passes, which would let a confined spawn write outside its scope on the second try. `/lazy-runtime.preflight` reports the switch as `fail` whenever it is not recorded `false`. `sandbox-audit --repo-root <repo>` is the read-only companion: it reports `missing_read` / `missing_write` — locations the recorded entries resolve to but do not grant — and `drift`, the keys on which the file and the declaration below disagree. `/lazy-runtime.preflight` folds that audit into its checkout-level findings (`fail` on write, `warn` on read; `fail` on a declaration with no file, `warn` on a drifted key), so a symlink that moves after install surfaces as a finding instead of as a run of jobs failing on every write.

**Everything else the file carries, the operator declares.** The `sandbox` section of `lazy.settings.json` — tracked, the `lazy.settings.local.json` overlay merged in, no `_version` (like `providers`) — is Claude Code's own `sandbox` object, and the sync derives the file from it: the file's `sandbox` block is the declaration, and only the four install-managed keys — the confinement switch, the retry switch and the two path allowlists — survive undeclared, so a key removed from the settings leaves the file on the next sync and a hand edit of the file does not outlive the next spawn. The network allowlist is why the section exists. A confined spawn's Bash subprocess reaches no host the sandbox does not list, and under `dontAsk` the prompt for an unlisted one is auto-denied, so a job that fetches over `curl` runs network-blind with nothing in its config looking wrong. `WebFetch` and `WebSearch` run in-process and are the permission file's business (`/lazy-core.install` Step 13.5), not this section's.

```json
{
  "sandbox": {
    "network": {
      "allowedDomains": ["api.example.com", "*.example.org"],
      "strictAllowlist": true
    }
  }
}
```

The two path allowlists are the one exception to "declared replaces": a declared `filesystem.allowRead` / `allowWrite` entry joins the recorded list, since install derives entries nobody declared (resolved symlink targets, the plugin cache) and a declaration must not erase them. A declared `enabled` or `allowUnsandboxedCommands` does replace the recorded switch — it is the operator's decision, written where decisions live. `network.strictAllowlist` takes effect only from the CLI `--settings` layer, which this file is, so declaring it here is the one way an unlisted host fails fast instead of being retried.

The expert pump re-derives an existing file from the declaration before every spawn, so a domain added or removed in the settings reaches the next job without an install or a daemon restart; an absent file the pump never creates — that is install's step. `.claude/settings.local.json` is never the place for a `sandbox` block: that file is loaded by the operator's interactive sessions too, and install removes a `sandbox` key found there.

### Providers — Anthropic by default

Every expert job spawns against Anthropic with no configuration at all. An expert that must run against a foreign OpenAI- or Anthropic-compatible endpoint instead points at a named entry in the flat top-level `providers` section:

```
experts:
  <name>:
    provider: <provider-name>   # absent = the Anthropic default
```

The registry is a machine fact — an endpoint plus the *name* of the variable carrying its credential — not a shared team decision, so `/lazy-core.providers` writes it only into the gitignored `lazy.settings.local.json`; an entry found in the tracked file was hand-written and is flagged, never auto-migrated. `providers` carries no `_version`: it is absent from `CURRENT_VERSIONS` (see `lazy-core.settings-schema` § 2).

```json
{
  "providers": {
    "<name>": {
      "base_url": "http://localhost:4000",
      "token_env": "MY_PROXY_TOKEN",
      "models": { "fable": "…", "opus": "…", "sonnet": "…", "haiku": "…" }
    }
  }
}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `base_url` | string | **yes** | The endpoint's base URL. Note the `claude` CLI's own constraint: it rejects non-`claude-*` model names against a public `ANTHROPIC_BASE_URL` before any network call, so in practice a provider is either `api.anthropic.com` or a local proxy (`http://localhost:<port>` / `http://127.0.0.1:<port>`). |
| `token_env` | string | **yes** | Name of the environment variable holding the endpoint's credential — never the credential itself. Resolved at spawn time from the process environment first, then from `~/.claude/.env` (last assignment of the variable wins). |
| `models` | object | **yes** | One model alias per tier. All four of `fable`, `opus`, `sonnet`, `haiku` are mandatory: an uncovered tier would leak to the foreign endpoint under its Claude alias name. |

**Validation** — `provider_env.validate_entry`, disk-free and identical at wizard time and dispatch time, raises `ProviderConfigError` when: the entry's name is `claude`, which is reserved for the Claude subscription; the entry is missing or is not a dict; `base_url` or `token_env` is blank or not a string; any of the four tiers is missing or blank; any tier value starts with `claude-` (Anthropic's namespace passes through neither a foreign endpoint nor the proxy); or — for the entry named `openai` specifically — any tier value lacks the `rt-openai/` prefix, since the proxy reserves the bare `openai/*` route for the operator's own interactive key and runtime traffic must never borrow it.

**Where it fires.** `dispatch_job` resolves and validates the expert's `provider` **before** writing any part of the job bundle, so a misconfigured endpoint fails the dispatch loudly instead of queueing a job that dies at spawn. The same pre-bundle check covers the expert's own `model`: on an expert with `provider`, an explicit `model` must be one of the four tier aliases `fable` / `opus` / `sonnet` / `haiku`, so the spawn's `--model` always passes through the provider's tier map. Any other value — a full model id, a provider-native name, `default` — raises `ProviderConfigError`, and `/lazy-runtime.preflight` reports it as `fail`. An expert with no explicit `model` takes its agent's tier, which is always one of the four aliases.

**Claim-time read.** The `model` and `provider` fields of a job's `config.json` are the dispatch-time record:
- Expert has an `experts` entry in settings when the pump claims the job: the pump resolves `provider` (`provider_env.resolve_expert_provider`) and `model` (the entry's `model`, else its agent's tier) from that entry; a registry or expert edit retargets a job already in the queue.
- Expert has no entry: the pump uses the recorded `model` and `provider`.
- Provider no longer resolves, or the entry's `model` is not a tier alias for it: the job closes as `error`, category `logical`, before anything is spawned.
- Provider removed from the entry: the job runs on the Claude subscription.
- Job claimed: the spend limit, the spawn environment and the refusal check use the provider and model resolved at claim.

**The reserved name `claude`.** `provider_env.resolve_expert_provider` is the only reader of an expert's `provider` field:

- Field absent, empty or `"claude"`: the expert runs on the Claude subscription; the job's `config.json` carries `provider: null`.
- `"claude"` on an expert: `model` may be a full model name, the tier-alias rule does not apply.
- `claude` as a `providers` entry name: `validate_entry` raises `ProviderConfigError`, the name is reserved.
- Any other name: the entry is read from `providers`, and the expert's `model`, when set, must be a tier alias.

**What a provider-bound spawn's environment becomes** (`provider_env.build_spawn_env`):

- `ANTHROPIC_BASE_URL` ← `base_url`, `ANTHROPIC_AUTH_TOKEN` ← the resolved token.
- `ANTHROPIC_DEFAULT_FABLE_MODEL` / `…_OPUS_MODEL` / `…_SONNET_MODEL` / `…_HAIKU_MODEL` ← the four tier aliases, covering both `--model` tiers and subagent-frontmatter tiers.
- `CLAUDE_CODE_SUBAGENT_MODEL` ← the `sonnet` alias — a deterministic mid-tier backstop for built-in subagents that carry no `model:` at all.
- `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_API_KEY` are **removed**: neither of the operator's own Anthropic credentials travels to a foreign endpoint.

A `token_env` that resolves in neither the environment nor `~/.claude/.env` fails the job (`error`, category `logical`) before the spawn, naming the variable. A provider-bound run is also exempt from the pump's missing-`rate_limit_event` warning — a foreign endpoint emits no such frames, so silence there is not a swallowed guard signal.
