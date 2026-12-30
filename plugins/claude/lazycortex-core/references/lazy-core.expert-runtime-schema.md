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

An expert whose session can stop before it commits files it is meant to keep names their path prefixes in its entry:

```
experts:
  <name>:
    commit_after_run: [ "trials/" ]
```

- Key present: after every session of the expert, whatever its outcome — a clean exit, an error, the time limit, a cancel — the pump commits the uncommitted files under these prefixes with an explicit pathspec, under the expert's `git_author`, in the tree the session ran in, before any check of the tree.
- Files outside the prefixes: never committed by the pump; left dirty, they halt the runtime as before.
- Key absent: nothing is committed for the expert.
- A value that is not a list of non-empty path strings: refused at dispatch, no job is queued.
- A git call that fails: reported on the daemon's stderr; the files stay for the tree check.

`/lazy-experts.install` seeds `commit_after_run: ["trials/"]` for the tester, whose scenarios live under `trials/`.

### Protocol inheritance — on by default

A job's `request.json` lists, under `_inputs`, the protocols its agent works by: the dispatching routine's own, followed by the ones the dispatcher names. A dispatcher whose job names its complete protocol list switches the routine's protocols off for that job with the bundle field of the `dispatch-job` verb:

```
{ "expert": "<name>", "payload": { ... }, "protocols": [ "<plugin>:<protocol>" ], "inherit_protocols": false }
```

- Field absent or `true`: the job carries the routine's protocols, then the bundle's.
- `false`: the job carries exactly the bundle's `protocols`.
- Any other value, `null` included: the verb refuses the bundle with an error and queues no job.

### Input links — by name by default

A job's input is a list of links the runtime writes into `request.json` under the reserved key `_inputs`: one entry per protocol, then one per `source` entry and one per `context` entry of the bundle, then the guidelines list when the job has one. The pump reads the list when it claims the job and composes the spawn's user prompt from it. A dispatcher marks a `protocols`, `source` or `context` entry in the bundle of the `dispatch-job` verb:

```
{ "expert": "<name>", "payload": { ... },
  "protocols": [ "<plugin>:<protocol>", { "ref": "<plugin>:<channel-protocol>", "embed": true } ],
  "source":  [ { "path": "docs/spec.md", "embed": true } ],
  "context": [ { "path": "docs/notes.md", "optional": true },
               { "path": "context/census.md", "command": [ "<plugin>", "<verb>", "<arg>" ] } ] }
```

- Entry without a mark: the prompt names the path, and the expert reads the file when its work needs it.
- A `protocols` entry is a reference string, delivered by name, or an object `{ "ref": "<reference>", "embed": true }`, delivered as text. A protocol the dispatching routine declares is delivered by name; when the bundle names the same reference with `embed: true`, the job carries one link for it, at the routine's position, and it is delivered as text. An entry that is neither a string nor an object with a string `ref`, or whose `embed` is not a boolean, is refused at dispatch.
- `embed: true`: the pump reads the file at claim and puts its text into the prompt as a block — a header line with the path (a file of the job directory by its path inside that directory), then the text inside a backtick fence longer than any fence in the file. No single file has a size limit, only the whole prompt.
- The prompt reaches `claude -p` on standard input, never on the command line. A prompt longer than 10485760 UTF-16 code units, the most `claude` takes on standard input, closes the job as a `logical` error at claim: the expert is not spawned, the job is not retried, and the message names the prompt's size, the limit and the largest embedded file.
- A session that ends with `prompt_too_long`, since the model takes no prompt of that length, closes the job as a `logical` error on that run, with no retry. The message and the job's incident name the reason, the size of the first message and the largest embedded file.
- `embed: true` on a directory, on a file that is not UTF-8 text, or on a file that cannot be read: the prompt names the path and says on that line that it was not embedded and why; the job runs.
- `optional: true`: a path that does not exist at claim is left out of the prompt and the job runs. Without the mark a missing path closes the job as a `logical` error, unless a commit reachable from `HEAD` removed it: a removed `source` path cancels the job (`CANCELLED`, no error, no incident), and a removed `context` path is left out of the prompt and the job runs.
- `command`: a computed entry. The vector has the shape of a routine `command:`; `path` is `source/<filename>` or `context/<filename>`, the bucket the entry is listed in. The pump runs the command at claim, after the declared inputs are checked and before the spawn, in the job's working directory with the job's environment, under the job's time limit, writes its standard output to that file in the job dir and embeds it. A command that cannot be resolved or started, runs past the time limit, exits non-zero, or prints nothing but whitespace closes the job as a `logical` error whose message carries the command's standard error; the expert is not spawned. A computed entry carries neither `embed` nor `optional`, and its filename may not repeat a key of the bucket's `source_inline` / `context_inline`.
- `source_inline` / `context_inline` value given as text: the file is written into the job dir at dispatch and is not listed in `_inputs`; the prompt names the bucket's directory and the expert opens the file there.
- `source_inline` / `context_inline` value given as `{ "text": "<text>", "embed": true }`: the file is written the same way and listed in `_inputs` as `{ "kind": "<bucket>", "path": "<bucket>/<filename>", "embed": true, "inline": true }`, after the bucket's declared entries. The pump reads a link marked `inline` from the job dir, never from the work tree, does not check it against the work tree, and embeds it under the header `<bucket>/<filename>`. A value that is neither text nor such an object, an object without a string `text`, with an `embed` that is not a boolean, or with any other key, is refused at dispatch.
- `guidelines` of the payload, a list of paths: `dispatch-job` cuts the files into pieces under `guidelines/` of the job dir and lists `{ "kind": "guidelines", "path": "guidelines/index.md", "embed": true, "inline": true }`. The queued `request.json` keeps in `guidelines` only the files that could not be cut and has no such key when every file was cut; each uncut file is one line of `warnings` in the verb's answer. Rules and layout: `lazy-core.guidelines-contract.md` § 4.
- Aspects are not listed: the pump adds the expert entry's aspects at claim and always embeds them, and adds none for an agent that declares `aspects: false`.
- `request.json` is not listed either: the pump always puts its text into the prompt as a block of the same form, after the protocol and aspect blocks and before the `source` / `context` blocks. The text is the request without its top-level keys that start with `_`; the file in the job dir keeps them.
- A mark that is not a boolean, a `command` that is not a non-empty list of strings, a computed entry with a mark or with another path shape, a payload that carries `_inputs` itself: refused at dispatch, no job is queued.
- A bundle whose `request.json` has no `_inputs` list was queued before the links moved there: it is closed as a `logical` error at claim and its caller dispatches the work again.

### Dedup key — one key or a set

A bundle's `dedup_key` is a string or a non-empty list of strings; anything else is refused at dispatch. A queued job holds its one string key, or every key of its list, until its result is consumed, it is cancelled, or it dies.

- A string key answers `already-queued` when any active job holds it, whether as its own string or as a member of its list.
- A list key answers `already-queued` only when every key of the list is held by some active job, possibly different ones; the answer names the job that holds the first key. When only some keys are held, a new job is queued: leaving the held items out is the dispatcher's business.
- `list-jobs --with-dedup-key` and the finished-job reconcile return the key as written, a list as a list.
- `retire-jobs` takes one string key and retires every finished job that holds it, as its string or within its list; a key that is not a string is refused.

### Parallel mark — absent by default

A dispatch bundle may carry `parallel`, an object that names what the job is going to change. The dispatcher sets it, because only the dispatcher knows what this one job does; an `experts[<name>]` entry has no such key, since one expert both answers a chat and does long work. A routine sets it for all of its jobs (`lazy-core.routine-types-schema.md` § 8, "Parallel mark of a routine's jobs").

```json
{ "expert": "<name>", "payload": { },
  "parallel": { "paths": [ "pilot/requests/**" ], "keys": [ "mailbox:family" ] } }
```

- Object present: the job is allowed to start at once, waiting neither for the running job nor for the queue. Object absent: an ordinary job.
- `paths` — the files the job will change: paths and masks from the repository root, written with `/`.
- `keys` — free names of what the job changes besides files, such as a mailbox. The plugin gives them no meaning and only compares them.
- An empty object, or empty lists: the job changes nothing.

**Conflict.** Two marked jobs conflict when their `paths` intersect or when they share a key:

- Two `paths` intersect when some path of the repository is covered by an element of each. An element without a wildcard covers that file, or that directory with everything under it. In a mask `*` stands for any run of characters inside one path segment, `?` for one character, and a `**` segment for any number of segments, zero included; every other character is literal. `.` and `..` segments are resolved before the comparison, and the element `.` is the whole repository.
- Two keys are the same only when their texts are equal, letter case included.

**Refusal.** `dispatch-job` refuses the bundle and queues no job when `parallel` is not an object (`null` included), carries a key other than `paths` and `keys`, holds a value that is not a list of non-empty strings, or names a path that is absolute or leaves the repository root.

The object is written to the job's `config.json` as given and stays unchanged until the job ends, retries included. `list-jobs` prints it.

**The mark does not affect the launch yet.** The pump serves a marked job in the ordinary queue order, by the ordinary priority, one job at a time, and detects no conflict.

### Queue priority — 100 by default

An expert whose jobs should yield to the rest of the queue, or overtake it, carries a priority in its own entry:

```
experts:
  <name>:
    priority: 500
```

The pump serves one READY job per call, and a lower number is served first. Absent, the expert sits at `100`, the same default and the same direction as a routine's `priority`. The order is strict: while any READY job of a lower-number expert exists, no job of a higher-number expert is served, so a background expert at a high number waits as long as the rest of the queue keeps work coming. Within one priority, the oldest READY marker wins across all experts. The pump reads the value from settings, local overlay included, at every call rather than from the job's `config.json` snapshot, so a changed priority reaches jobs already queued. A value that is not an integer (`true`, `"low"`, `1.5`, `null`) is served at `100`, and `/lazy-runtime.preflight` warns about it.

A job whose provider is held (`daemon.rate_limit_guard` in `lazy-core.runtime-schema.md` § 2, `provider_holds` in `lazy-core.state-schema.md` § 9) is passed over: it stays READY and unclaimed with no attempt spent, and the call serves the next job whose provider may start. Only when every READY job waits does the call end as `deferred`.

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

The operator's user-scope `CLAUDE.md` never reaches a job either: `--setting-sources` does not govern instruction files, so the spawn's settings exclude it by absolute path through `claudeMdExcludes`. An expert with `user` in `setting_sources` gets it back together with the rest of the user scope.

### Project instructions — `.claude/EXPERTS.md` replaces the operator's

A project may carry `.claude/EXPERTS.md`: what every expert needs to work in that project with nobody to ask — how to run checks and tests, the directory map, the conventions its output follows. It never holds rules for a conversation with the operator. `.claude/templates/core/experts-template.md` is its scaffold.

- **File present** — before every spawn the pump writes the job's `spawn.prompt.md`: the runtime contract followed by the file's text, appended as the one `--append-system-prompt-file` (Claude Code honours only the last such flag). The job's `spawn.settings.json` excludes `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` and `.claude/AGENTS.md` of the job's working directory — the checkout, or the job's own worktree — and of the checkout above a worktree, by absolute path: a session also loads the instruction files of every directory above it. No key brings them back.
- **File absent** — the contract is appended as it ships and the project's `CLAUDE.md` files load as before.
- `/lazy-runtime.preflight` warns when the file is larger than 4 KB, since every request of every job carries it, and fails an expert whose probe session still loaded one of the excluded files.

### Auto memory — off by default

Claude Code keeps a per-project memory under `<config dir>/projects/<slug>/memory/`, written by the operator's sessions; `MEMORY.md` from it loads into every session. A job runs with `autoMemoryEnabled: false` in its `spawn.settings.json`, so it neither reads that memory nor writes to it, and its system prompt carries no auto-memory section. This applies to every expert without configuration and is a deliberate change of behaviour, not a migration. An expert with `user` in `setting_sources` keeps auto memory, together with the rest of the user scope. Expert memory under the project's `.memory/` (the `lazy-memory` aspect and its writer skill) is a separate mechanism and is unaffected. `/lazy-runtime.preflight` counts a loaded `MEMORY.md` as leaked user-scope instructions.

### Plugins — the `lazycortex-*` family by default

Every plugin a job loads adds its skills, agents, rules and `SessionStart` hooks to the first request, which each later turn pays again. The pump therefore writes `enabledPlugins` into the job's `spawn.settings.json`, switching off what the job leaves out:

- **No `plugins` key** — the job keeps every `lazycortex-*` plugin the loaded setting scopes switch on; every other plugin (another publisher's, written for the operator's live sessions) is switched off. This applies to every expert without configuration and is a deliberate change of behaviour, not a migration.
- **`plugins: [<name>, …]`** — the job keeps the listed plugins, whoever publishes them, `lazycortex-core` and its agent's plugin when that is a `lazycortex-*` plugin; every other plugin is switched off. Names carry no `@<marketplace>`. An empty list keeps only the agent's plugin and core. A plugin of another publisher reaches a job only through this list.
- The list lives on the expert alone. A routine carries no plugin list: a job a routine dispatches gets the plugins of its expert.
- A kept plugin keeps every plugin its `.claude-plugin/plugin.json` `dependencies` names, transitively (a bare name, `name@marketplace`, or an object's `name`): Claude Code does not load a plugin whose dependency is switched off. A kept plugin whose manifest cannot be read fails the spawn settings; a plugin that is not installed adds no dependencies.
- A plugin the project does not switch on is never switched on for a job.
- A switched-off plugin is also switched off as `<plugin>@inline`, the key Claude Code gives a plugin loaded from a `--plugin-dir` development directory, so the set holds when the daemon runs from plugin sources.
- The rules a switched-off `lazycortex-*` plugin installs into `.claude/rules/` are left out with it, through one `claudeMdExcludes` pattern per rule file the plugin ships.

```
experts:
  <name>:
    plugins: [lazycortex-wiki, lazycortex-obsidian]
```

A list names the plugins whose skills, agents or rules the expert's own texts use — its agent body, protocols, aspects and the rules that govern its output — never only those its recent runs happened to call. `/lazy-runtime.preflight` fails an expert whose probe session lacks its agent's plugin, core, a listed plugin, or a plugin one of those depends on.

A listed plugin the loaded setting scopes do not switch on, or one they switch on that is not installed for the checkout, cannot reach the job:

- `/lazy-runtime.preflight` reports a `fail` finding for the expert that names the plugin and the reason.
- The pump still runs each job of that expert without the plugin and records a `job_error` incident with severity `warn` and cause `plugin_unavailable` in the error ledger, its detail naming every such plugin and its reason.

### Session spend limit

Every expert spawn and every launchability probe takes the limit `model_limits.resolve_max_budget_usd` picks for the expert, its provider and its model.

- Limit resolved: the command line carries `--max-budget-usd <n>` before `--agent`; `<n>` is the number in `%g` form (`27`, `12.5`).
- No level names a limit: the flag is absent.
- `models` block or expert limit malformed: the pump closes the job with a `logical` error before the claim and spawns nothing; the probe reports the message as a spawn error.
- Pump and probe: one builder, `build_expert_argv`, so the probed command line carries the number the real spawn gets.
- Session stopped at its limit (a result frame of subtype `error_max_budget_usd`): the transcript is kept, the job is retried while `daemon.budget_max_retries` lasts (absent: 0, counter `spend_limit_stops` in the bundle), then closed as a `logical` error; the runtime never halts for it.
- Seeded limit `{"value": N, "seeded_from": N}`: the session runs under `value`.

### Lazycortex hooks — hermetic by default

`--setting-sources project,local` sheds *operator user-scope* hooks, but the project's own lazycortex hooks (`lazy-core.git-guard`, `lazy-guard.check-public`, `lazy-core.model-router`, `lazy-guard.settings`) still load at `project` scope — and each one runs on every `Bash` boundary of the spawn. For a headless expert that is pure tax: `lazy-guard.check-public` and `lazy-core.git-guard` alone add tens of seconds per tool call and gate nothing the expert needs.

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

**The token stays `branch`; the mechanism is a linked worktree.** When `branch` IS present and `workspace: branch` applies, the pump runs the job in an isolated git worktree at `<worktree_root>/job-<job_id>/` instead of switching the primary checkout: a fresh dispatch's branch is created off fresh base (`origin/<base_branch>` when the tracking ref exists, else the local base), a continuation's existing branch is reused as-is; fresh base is then merged into the job branch inside the worktree (Base is merged in at every claim, below); the gitignored local config (`settings.local.json`, `lazy.settings.local.json`) is copied in as regular files, never symlinked, because Claude Code drops `permissions.allow` from a symlinked `settings.local.json` in a linked worktree; every path listed in `daemon.git.worktree_links` (a venv and the like) is carried from the primary checkout as a link — a checkout symlink as a link to the same place (a relative target resolved against the checkout link's parent), a real file or directory as a link to the checkout's path, recorded as a worktree byproduct so the dirty check skips it (an entry outside the repository fails the job as `logical` before the worktree exists); `daemon.git.worktree_bootstrap_cmd` (when the local overlay `.claude/lazy.settings.local.json` configures it — a tracked value is ignored) then runs in the worktree to rebuild the gitignored execution environment (a bootstrap failure fails the job as `transient` before any spawn); the spawn's cwd is the worktree; and the worktree is removed on EVERY outcome — success, failure, crash — with the branch as the only durable product. The primary checkout never leaves base, so the operator's tree and the daemon's `_git_pre` are untouched by isolated jobs. The one refusal left in this path is a missing `daemon.git.base_branch` — a fresh job branch has nothing to fork from — so the job errors (`error`, category `logical`) rather than forking off an arbitrary point.

**Commit obligation and job-failure checks.** The isolated agent's prompt carries the obligation to commit all work to its branch (with resume wording whenever the branch already exists at that attempt: build on the existing commits, never rewrite them; a job allowed to finish without a commit is also told so, but only when its branch existed before its first attempt). After a clean exit the pump verifies the worktree with `git status --porcelain`: any reported change — modified/added tracked files, or an untracked path nothing ignores — fails the JOB (`error`, category `logical`) — never the daemon; the daemon-wide dirty-tree halt applies only to non-isolated jobs, whose spawns share the operator's tree. The paths the worktree's provisioning (`worktree_links`) and bootstrap (`worktree_bootstrap_cmd`) created are not dirt: each is recorded, exactly as git lists it, in a record file inside the worktree's private git directory, and a private excludes file beside it holds the operator's global excludes followed by one anchored literal line per recorded path. Git runs for the job — the agent spawn and the pump's own status probe — with that excludes file as `core.excludesFile`, so the recorded paths are ignored, and the probe also skips any untracked entry the record names. No `.gitignore` and no shared `info/exclude` is ever written; the record and the excludes file die with the worktree. Anything the recording did not catch — an artefact that appears during the spawn — still counts as dirt unless the repository's own ignore rules cover it. A clean tree whose branch tip still sits where the spawn found it also fails the job the same way — a continuation is judged against the tip its branch carried before this run — unless the run's `response.json` reports success with an `outcome` token `done` or `edited`: such a run found nothing to change, and it reaches `DONE` with its response intact and no incident, on any branch, first run or retry (operator decision, 2026-12-11). One per-job exception for every other success outcome: a dispatcher whose continuation may legitimately finish with nothing to commit (a redo whose only work is re-running a check) passes `allow_no_commit: true` to `dispatch_job`, which writes the key into the job's `config.json` (absent otherwise; absent means off). For such a job continuing a branch that existed before the job's first attempt — the pump records that answer in the bundle at the first attempt and every retry reads it, so a retried first run is still a first run, and a bundle with earlier attempts but no record is judged as one — an unmoved branch is not a failure as long as its `response.json` reports a success outcome — no outcome token is `error` or `deferred`. A first run on a freshly created branch keeps its commit obligation even with the key set; a dirty tree still fails the job, and so does a commitless run that reports `error` or `deferred`. Uncommitted dirt disappears with the worktree (operator decision, 2026-08-14); diagnosis lives in the job's transcript and error record.

**Continuation reuses the same branch.** A dispatcher driving the acceptance cycle's comment-and-redo loop passes the SAME `branch` value on every continuation job as the original dispatch — the pump's create-or-reuse check (`git rev-parse --verify`) makes this idempotent; a continuation never gets a fresh branch of its own, though it does get a fresh worktree and a fresh bootstrap run. Only the coordinator ever writes the `branch` field — for a fresh launch-checkbox dispatch and every one of its continuations; every other dispatch to the same expert (review rewrites) simply omits it. The pump itself never persists the branch name anywhere — it is RECOMPUTED by the dispatcher from the asset's own identity on every dispatch (`lazy-spec.coordination-playbook.md` § 8), so a dispatcher whose naming scheme depends on a renameable asset identifier (a slug, a folder path) silently orphans an in-flight branch the moment that identifier changes underneath it; this is the dispatcher's own constraint to document, not something the pump's create-or-reuse check can catch.

**A fresh branch can start from a named branch.** A dispatcher may put `branch_from` beside `branch` in the job's `request.json`. When the job branch does not exist yet, it is created at the tip of the named branch instead of `origin/<base>` (or the local base). A name that `git rev-parse --verify` does not resolve fails the job (`error`, category `logical`) before any branch or worktree is created. When the job branch already exists — a continuation — `branch_from` is ignored and the branch is reused as-is. An absent or empty key means the base. A branch forked from `branch_from` still gets base merged in at every claim (above).

**Base is merged in at every claim.** Right after the worktree exists — on a fresh branch and on every continuation alike, before the bootstrap and before the pre-spawn tip is taken — the pump merges fresh base (the same `origin/<base_branch>`-else-local-base ref a fresh branch forks from) into the job branch, so the job always works on top of everything base already accepted, and the merge commit never counts as the job's own work. A branch that already contains base is left as it is, and one with no commits of its own is fast-forwarded. Every conflict is resolved in favour of base, which is already accepted: `git merge -X theirs` settles conflicting hunks (a binary file is taken whole from base), and each path it leaves unmerged — modify/delete, rename/delete, rename/rename — takes base's version when base has the path and is removed when base does not; the merge commit is authored under the job's `git_author`. What the merge overrode is written to `context/base-merge.json` in the job bundle: `base_ref`, `base_commit`, `pre_merge_tip` (the branch tip before the merge), `merge_commit` (null when nothing was merged or the branch was fast-forwarded) and `conflicts`, one `{"path", "kind", "pre_merge_tip"}` per path where base's side replaced the branch's, `kind` one of `both-modified`, `both-added`, `deleted-by-branch`, `deleted-by-base`, `added-by-branch`, `added-by-base`, `deleted-by-both`, and the entry's `pre_merge_tip` the branch tip before the merge that lost the path. The record is written as soon as the merge lands, at every claim. A claim that makes no merge commit keeps the record an earlier claim of the same bundle wrote; a claim that makes a new merge commit describes it in the top-level fields and lists the earlier claims' entries ahead of its own, so a retried job still sees every path it has to redo. A record that exists but cannot be read fails the job (`error`, category `logical`) before any worktree is created, and a record that cannot be written takes the merge back off the branch before the failure goes up, so the next claim merges and records it again. A base that resolves to no commit fails the job (`error`, category `logical`) before any worktree is created; a merge git refuses for any other reason, a conflict that cannot be resolved for base, or a failing merge commit (a refusing hook among the causes) aborts the merge, removes the worktree, leaves the branch at its tip from before the merge, and fails the job as `transient`.

**`merge` is dispatcher-owned, not pump-owned.** The pump never merges a branch back into base — the base merge above runs the other way — only the coordinating dispatcher does, per its own playbook judgment (see `lazy-spec.coordination-playbook.md` § 8 for the spec-system's own instance of this). `merge: auto` / `merge: ask` (default `ask`) is read by that dispatcher logic alone; it has no runtime effect inside `expert_pump.py`.

**A claimant killed mid-job leaves only an orphan directory.** The primary checkout was never switched, so there is nothing to restore; the abandoned worktree is collected by the hourly `sweep()` (every directory under `worktree_root` is an orphan by definition — a live worktree exists only inside one synchronous pump run, and the serial main loop never sweeps concurrently with one). The same holds in a no-daemon drive session (`lazycortex-specs.lazy-spec.drive` pumping `expert-pump-once` by hand): an interrupted manual pump leaves an orphan worktree and an untouched checkout, nothing more.

**A job that dies on the shared checkout has its edit put away.** This applies to a claimed job with no response whose claimant is gone past the grace window, unless the job is halt-exempt or runs in its own worktree.

- Before the burial the pump stops every process of the job: one whose command line names the job directory, one whose environment carries `LAZYCORTEX_JOB_DIR` with that directory (set on every expert spawn), and every descendant of either.
- A dirty checkout that `daemon.run_here` names for this host: the pump writes the uncommitted work — new, changed and binary files — as `worktree-leftover-<n>.patch` into the job bundle, proves that the patch rebuilds the same tree from `HEAD`, and returns the checkout to `HEAD`. Files git ignores stay, except one that only the job's own edit hides or that stands where a committed path returns: it joins the patch. The queue goes on in the same tick.
- The records name the result: `dead.json` carries `leftover_patch` and `leftover_files`, and the `job:<expert>/<job_id>` incident names the files and the patch. The pump never applies the patch.
- The patch cannot be written, proven or made complete (a nested repository, a change git leaves out), a process of the job may still run, the checkout is not the one `daemon.run_here` names, or git does not ignore the job directory: the tree is not touched, `dead.json` carries `leftover_error`, and the pump raises an `uncommitted_changes` halt naming the job, the reason and the paths. A standing halt is never overwritten.
- An `uncommitted_changes` halt already stands: the edit is left for the operator who reads that halt.
- Another job is running on the checkout and the tree is dirty: the burial waits for a later tick.
- A claimant that died after its expert answered: the job is finalized with that answer, and a dirty tree raises the same halt. While the tree is dirty, the job waits for a later tick as long as another job runs there, or its own session still runs within the grace window; past the window the session is stopped.

**A retry clears the worktree a killed session left.**

- A job claimed while its worktree directory is still in place: the pump stops every process whose command line names the job directory, saves the directory's uncommitted work against the worktree's `HEAD` — new, changed and binary files, without the recorded provisioning and bootstrap byproducts — as one patch `worktree-leftover-<n>.patch` in the job bundle, removes the directory, and creates the worktree again on the same branch. `<n>` is the number of the job's earlier claims. The pump never applies the patch: it is kept for the operator, and the retry starts from the branch's committed work only.
- A patch of that name already in the bundle: it is kept, and the new patch takes the next free name, `worktree-leftover-<n>-2.patch` and upwards.
- No uncommitted work in the directory, or a directory that is not a linked worktree of the repository: no patch is written; the directory is removed all the same.
- A symlink in the worktree's place: only the link is removed; nothing it points at is read or changed.
- Git failing while the work is saved: the pump writes one stderr line naming the job and saying no copy was kept; the directory is removed all the same.
- The directory still in place after the removal: the job fails (`error`, category `logical`) before any spawn.

**The git guard stands down inside a linked worktree.** `lazy-core.git-guard` skips both the pathspec discipline and the staging-window mutex when the invocation's `--git-dir` differs from `--git-common-dir` — a linked worktree has its own index, so the shared-index premise both rows rest on does not hold there.

### Sandbox — resolved paths, declared settings

Every expert spawn is confined by `.runtime/sandbox.settings.json` (daemon-owned, gitignored; absent file = unconfined spawn). Before each spawn the pump copies it, together with the spawn's other settings, into the job's own `spawn.settings.json` and passes that file as `--settings`: Claude Code honours only the last `--settings`, so one file carries everything. The confinement is checked against the path the OS **resolves**, not the path the allowlist spells: an entry naming a directory reached through a symlink permits nothing where the data actually lives, and every write there fails with `Operation not permitted` while the recorded config still reads as correct.

So the file is written by CLI, never by hand:

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-core/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-sync --repo-root <repo> [--allow-read <path>]... [--allow-write <path>]...
```

Every call rebuilds both allowlists from their sources; nothing a previous file recorded survives on its own. The sources:

- the repo root — read and write;
- the daemon write root `${XDG_CACHE_HOME:-~/.cache}/lazy-runtime/<checkout name>/` — read and write. Core computes it from the host's cache home and the name of the checkout's own directory, never from a settings file, a project file or git's records: a job can write all of these. The worktree of a single job uses the root of the checkout whose daemon runs it. Inside it, `cache/` holds the tool caches every job of the checkout shares and `tmp/<job id>/` the temporary files of one job (see **Job environment** below);
- on macOS, the host's per-user temporary directory (`getconf DARWIN_USER_TEMP_DIR`, `/var/folders/…/T/`) in its spelled and its resolved form — read and write; `mktemp` without a template, `mktemp -t` and the system's other temp-file calls write there whatever `TMPDIR` says, so every tool a project adds may. No link inside it is followed;
- the LazyCortex plugin cache `~/.claude/plugins/cache/lazycortex` — read;
- the passed `--allow-read` / `--allow-write` grants, held until the next rebuild;
- the paths the local overlay `.claude/lazy.settings.local.json` declares under `sandbox.filesystem.allowRead` (read) and `sandbox.filesystem.allowWrite` (write);
- the external directories the local overlay confirms: `<external_dirs.root>/<name>` for every name in `external_dirs.confirmed` (`lazy-core.state-schema.md` § 15) — read and write.

Every source is recorded as spelled and as it resolves through the links above it. A link a job could have made or redirected opens nothing:

- A symlink inside a writable place, a link to a link included: never followed, for reading or writing.
- A symlink standing in the place of a writable source itself: the source is not granted at all, neither as spelled nor at the target. A job can move a directory it may write and put a link there.
- A symlink above a source, outside every writable place (`/var` on macOS, a home folder alias): followed.
- A read source and the links directly inside it: followed while they lie outside every writable place.

`sandbox-sync` and `sandbox-audit` list what stays closed in `closed_links`, one `{path, target, kind, remedy}` per item: `external_dir` is a directory the tracked `external_dirs.paths` declares and the overlay does not confirm, `named_link` is a source with a link in its place, left out once a grant the operator named reaches the target, `link` is any other link directly inside a writable place that leads outside the grants. A project's `.venv` is such a `link`: a job runs in protected mode, installs nothing and only reads the venv. To open a target, the operator confirms the external directory (`external-dirs confirm`) or names the target in `sandbox.filesystem.allowWrite` of the overlay.

Whatever is writable is also readable. A recorded entry from none of these sources is dropped and reported as `removed_read` / `removed_write`; `added_read` / `added_write` name what the rebuilt file grants that the previous one did not. A `sandbox` section in the tracked `lazy.settings.json` never reaches the file: a job can write the tracked files of its checkout, so a tracked path, like one derived from `pyproject.toml`, would let a job widen its own sandbox for the next run. For the same reason `<repo>/.claude/lazy.settings.local.json` and `<repo>/.claude/settings.local.json` are always in `sandbox.filesystem.denyWrite`, together with the sandbox file itself, after any `denyWrite` entries the local overlay declares; the rest of `.claude/` stays writable to jobs.

The confinement switch `enabled` and the retry switch `allowUnsandboxedCommands` come only from the local overlay `.claude/lazy.settings.local.json` (`sandbox.enabled`, `sandbox.allowUnsandboxedCommands`), and are written `true` and `false` when it sets none: a switch recorded in the file itself is never kept, because a job can write it. A pass that changes nothing leaves the file untouched; `enabled: false` comes back in the result for the caller to act on. The retry switch defaults to `false` because Claude Code's default of `true` retries a command the sandbox blocked with the sandbox disabled, subject only to the permission check a bare `Bash` allow passes, which would let a confined spawn write outside its scope on the second try. `/lazy-runtime.preflight` reports the switch as `fail` whenever it is not recorded `false`. `sandbox-audit --repo-root <repo>` is the read-only companion: it reports `missing_read` / `missing_write` — locations a rebuild would grant that the file does not record; an entry a rebuild would drop is never missing — and `drift`, the keys on which the file and the declaration below disagree, plus a recorded switch that differs from the local overlay's value or its default. `/lazy-runtime.preflight` folds that audit into its checkout-level findings (`fail` on write, `warn` on read; `fail` on a declaration with no file, `warn` on a drifted key), so a directory closed to jobs surfaces as a finding instead of as a run of jobs failing on every write. The file holds the `sandbox` block and nothing else: any other top-level key in it is `drift` and leaves on the next sync.

**Project paths are the operator's.** A path a job needs outside the checkout and the write root — a service-account key, a tool's own config directory, a working directory outside the tree — cannot be redirected; the operator declares it in the local overlay of the daemon's checkout, under `sandbox.filesystem.allowRead` for a path a job only reads and `allowWrite` for one it writes. Plugins derive no paths from project files.

**Everything else the file carries, the operator declares.** The `sandbox` section of the local overlay `lazy.settings.local.json` — no `_version` (like `providers`) — is Claude Code's own `sandbox` object, and the sync derives the file from it. A `sandbox` section in the tracked `lazy.settings.json` is ignored whole: a job can write it, and any key there — `excludedCommands`, `network.allowedDomains` — would loosen the next job's confinement. `/lazy-core.setup` and `/lazy-core.audit` D20 report such a section, and nothing copies it into the overlay. The file's `sandbox` block is the declaration, and the install-managed keys — the confinement switch, the retry switch and the managed path lists `filesystem.allowRead`, `allowWrite` and `denyWrite` — are filled in by the sync itself, so a key removed from the settings leaves the file on the next sync and a hand edit of the file does not outlive the next spawn. The network allowlist is why the section exists. A confined spawn's Bash subprocess reaches no host the sandbox does not list, and under `dontAsk` the prompt for an unlisted one is auto-denied, so a job that fetches over `curl` runs network-blind with nothing in its config looking wrong. `WebFetch` and `WebSearch` run in-process and are the permission file's business (`/lazy-core.install` Step 13.5), not this section's.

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

The path lists are the one exception to "declared replaces": the two allowlists are rebuilt from the sources above, which take only the local overlay's declared paths, and a declared `filesystem.denyWrite` entry joins the two local settings files the sync always denies. Only the local overlay switches the confinement. `network.strictAllowlist` takes effect only from the CLI `--settings` layer, which this file is, so declaring it here is the one way an unlisted host fails fast instead of being retried.

The expert pump re-derives an existing file from the declaration before every spawn, so a domain added or removed in the settings reaches the next job without an install or a daemon restart; an absent file the pump never creates — that is install's step.

**Job environment.** Where the pump builds a job's environment it creates `cache/` and `tmp/<job id>/` under the daemon write root and sets `TMPDIR` to `tmp/<job id>/`, `XDG_CACHE_HOME` to `cache/`, and `LAZYCORTEX_JOB_CACHE_DIR` to `cache/`. `XDG_CACHE_HOME` and `LAZYCORTEX_JOB_CACHE_DIR` reach every command of the job; `TMPDIR` serves the Claude Code process itself, because Claude Code replaces it in every sandboxed command with its own `/tmp/claude-<uid>`, which the sandbox always allows. It also sets `LAZYCORTEX_CORE_CLI` to the absolute path of the core plugin's `bin/lazycortex-core` file that runs the pump, so a job reaches core's `job-process` verb without resolving the plugin itself. The sandbox check probe builds its session's environment through the same call. A job whose directories cannot be created fails with that error before it starts; `tmp/<job id>/` is removed when the job ends, on every exit path, and a failure to remove it is reported on stderr, never fatal. Core keeps no list of tools: a plugin's wrapper that sees `LAZYCORTEX_JOB_CACHE_DIR` points its own tools' caches into subdirectories of it, and outside a job the variable is absent and the wrappers change nothing. `.claude/settings.local.json` is never the place for a `sandbox` block: that file is loaded by the operator's interactive sessions too, and install removes a `sandbox` key found there.

**A job of a `schedule` routine names it.** `config.json` of a job a `schedule` routine queued carries `routine`, the routine's name; no other job has the key. Such a job has no owner to take its failure, so a job that failed for good closes its incident as `superseded` once a later job of the same routine succeeded. An incident the job reported through `error-record` closes once a later successful job of the routine did not report it.

**A routine's job names who queued it.** `config.json` of a job any routine queued, a `command` routine's subprocess included, carries `dispatched_by`, the routine's name; a job queued by hand or by the pump has no such key. The pump reads that routine's `provider` and `model` by it. `routine` above is a separate key, present on a `schedule` routine's jobs only.

**A `reflect` job carries plugin versions.** `config.json` of a job with `kind: reflect`, queued for an expert with the persona aspect, carries `plugin_versions`: the installed version, by name, of each plugin of its agent, its aspects and the protocols its jobs are known to carry; an empty string stands for a plugin that is not installed. When the job succeeds, the runtime records them with the digest of the notes as the expert's last cleaning (`lazy-core.state-schema.md` § 9).

**A job without an agent waits.** A READY job whose recorded agent resolves runs as recorded, whether or not the settings still list its expert. When the recorded agent does not resolve, or there is none because the settings did not list the expert at dispatch, the pump reads the expert's current entry: an entry whose agent resolves replaces the job's `config.json`, all but `can_commit_in_repo`, `halt_exempt`, `allow_no_commit`, `parallel`, `routine`, `dispatched_by` and `plugin_versions` where the dispatch recorded them, and the job runs. Otherwise the job is held:

- It stays READY and unclaimed, spends no attempt, keeps its dedup key, and the next READY job gets the pump's turn.
- `hold.json` in its bundle records `job` (`<expert>/<job_id>`) and `reason`. One `job_error` incident with cause `agent_unavailable` opens on `job:<expert>/<job_id>`; it is recorded again only when the reason changes or a migration moved the bundle to another expert.
- A later pump call that finds the agent takes the expert's current entry, removes `hold.json`, closes the incident and runs the job.

An expert the settings list without an `agent` is a broken entry: its job fails with `config.json: missing agent`. A missing protocol or aspect file fails the job as before.

**A refused check blocks the job.** After every confined run — the sandbox file exists and records `enabled: true` — whatever its exit, the pump reads the transcript for calls of a plugin's check or test wrapper (`chk-<language>`, `tst-<language>`, bare or as `./cli/<name>`) whose output names an absolute path beside `Operation not permitted` (the macOS sandbox) or `Read-only file system` (the Linux one), outside the recorded `allowWrite` and the job's own worktree. A refusal is over when the same check ran clean later in the same job: the same program with the same arguments, no refusal, no failure. Two paths lead to the same program when they are one file or files of identical content, so a project's copy of an excluded command counts as that command. In a call that chained a `sandbox.excludedCommands` command, that command has to run clean later; a check beside it, or beside a refused `<(...)`, whose own output already reports success does not. When nothing explains the refusal, every check of the call has to run clean later. The job's message lists the excluded commands before it starts. A run with a refusal that still stands closes the job as blocked: `response.json` becomes `outcome: error` with category `sandbox_denied` and a message that starts with `blocked:` and names the refused paths, the check, where a project path belongs, and that once the path is granted the blocked job is released with the core `cancel-job` verb or `/lazy-expert.cancel-job` so its pipeline can dispatch the work again; whatever the expert reported is replaced, the job is never retried, and a `job_error` incident with cause `sandbox_denied` opens in the error ledger, the paths in its detail. A path is read whole, spaces and colons included, in the forms the tools print it: `<path>: <error>` after the tool's own message parts, quoted or not (`mktemp: mkstemp failed on <path>: …`, `touch: cannot touch '<path>': …`), and Python's `<error>: '<path>'` or `"<path>"`. A blocked job waits for the operator: `retire-jobs` never retires it, so it keeps its dedup key and every re-dispatch under that key — an md-scan routine's, the runtime doctor's, a plugin's through `retire-jobs` — answers `already-queued`; the operator grants the path and releases the job with `cancel-job`. A refusal another command met, one the expert recovered from, does not block the job. Claude Code marks only a refused network connection in a command's result, so a refused file write is read from the error text the tool printed.

**Probing the checks before the first job.** `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> sandbox-probe --repo-root <repo>` runs every installed `cli/chk-<language>` (as `bash ./cli/chk-<language> all`) and `cli/tst-<language>` (as `bash ./cli/tst-<language>`) of the daemon checkout in one `claude -p` session started exactly as a job's: the sandbox file rebuilt from its sources, the job settings, the command line of a job without `--agent`, and the job environment above, its own `tmp/sandbox-probe-<id>/` removed afterwards. It prints `{repo, sandbox, spawn_error, timed_out, commands}`, one `{command, status, denied_paths, output_tail}` per command, `status` one of `pass`, `fail` (the command failed for another reason — a red test, a check finding), `denied` (the sandbox refused the listed paths) or `not-run`. A checkout with no sandbox file, or one whose local overlay sets `sandbox.enabled: false`, probes nothing and reports `sandbox: false`. The probe spends model tokens and runs every check and test suite, so `/lazy-core.daemon-setup` and `/lazy-core.doctor` run it, never a routine.

### Live sessions — a Claude session for a test job

A Claude session started inside a job's sandbox cannot log in. `~/.local/share/lazycortex/lazy-live-session <repository> <request> [<key file>]` is the one command a job runs outside it. The launcher takes the core plugin the install registry records for the checkout, never the working copy, and runs its `live-session` verb, which starts `claude` in a sandbox of its own. `/lazy-core.install` Step 13.7 places the launcher and asks the operator for consent; `lazy-core.live-session` tells a tester how to use it.

The access is the `live_session` section of `.claude/lazy.settings.local.json` in the checkout the daemon runs from. A tracked section is ignored, and so is one in the test repository.

```json
{
  "live_session": {
    "enabled": true,
    "plugins": ["lazycortex-core@lazycortex", "plugins/shop"],
    "network": { "allowedDomains": ["api.example.com", "staging---shop-*.run.app"], "allowLocalBinding": false },
    "filesystem": { "allowRead": [], "allowWrite": ["~/.local/state/shop"], "denyRead": ["~/secrets"] },
    "key_env": "SHOP_KEY_FILE",
    "repo_mark": { "file": ".claude/shop.settings.json", "key": "test_shop" }
  }
}
```

Only `enabled: true` is required; a key not listed below refuses every session.

- `enabled` — the operator's consent. While it is `true`, the sandbox sync adds the launcher to `sandbox.excludedCommands`; any other value takes it out before the next job.
- `plugins` — the plugins a session loads, the ones they depend on included. `<name>@<marketplace>` is the version installed for the checkout; anything else is a path inside the working tree the job runs in. A plugin with a language server, a monitor or an `experimental` block is refused, since those run outside the sandbox.
- `network.allowedDomains` — the hosts a session may reach. `*.example.com` covers every host below the domain. A `*` inside a name covers one part without a dot; Claude Code does not know this form, so such a host is reached only when the test repository names it in full. `allowLocalBinding` lets commands listen on local ports.
- `filesystem` — `allowRead` and `allowWrite` add places to the repository, and `denyRead` adds places with keys to the ones that are always closed. Each entry is an absolute path or starts with `~`; any other entry refuses every session, so a ban never misses its place unnoticed.
- `key_env` — the variable that carries the path of the key file, the command's third argument. Without it a key file is refused.
- `repo_mark` — a JSON file of the test repository and a key in it that must be `true`. Without it any repository under `~/tmp` is accepted.

The section is the ceiling. A test repository whose own `.claude/lazy.settings.local.json` has a `sandbox` section gets exactly the hosts and write paths it names there, and one above the ceiling refuses the session.

A refused call prints `lazy-live-session: refused: <reason>` on stderr and exits 78; no session ran. Any other exit code is the session's own.

### Providers — Anthropic by default

Every expert job spawns against Anthropic with no configuration at all. An expert that must run against a foreign OpenAI- or Anthropic-compatible endpoint instead points at a named entry in the flat top-level `providers` section; a routine's own `provider` and `model` go before the expert's for the jobs it queues (`lazy-core.routine-types-schema.md`):

```
experts:
  <name>:
    provider: <provider-name>   # absent = the Anthropic default
```

The registry is a machine fact — an endpoint plus the *name* of the variable carrying its credential — not a shared team decision, so `/lazy-core.providers` writes it only into the gitignored `lazy.settings.local.json`, and the runtime reads it only from there: a `providers` section in the tracked file is ignored, because a job can write that file and would point a spawn at an endpoint of its choosing. Nothing copies a tracked entry into the overlay; `/lazy-core.providers` lists it as ignored, and `/lazy-core.setup` and `/lazy-core.audit` report it. `providers` carries no `_version`: it is absent from `CURRENT_VERSIONS` (see `lazy-core.settings-schema` § 2).

```json
{
  "providers": {
    "<name>": {
      "base_url": "http://localhost:4000",
      "token_env": "MY_PROXY_TOKEN",
      "models": { "fable": "…", "opus": "…", "sonnet": "…", "haiku": "…" },
      "billing": "api",
      "account": "<account>"
    }
  }
}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `base_url` | string | **yes** | The endpoint's base URL. Note the `claude` CLI's own constraint: it rejects non-`claude-*` model names against a public `ANTHROPIC_BASE_URL` before any network call, so in practice a provider is either `api.anthropic.com` or a local proxy (`http://localhost:<port>` / `http://127.0.0.1:<port>`). |
| `token_env` | string | **yes** | Name of the environment variable holding the endpoint's credential — never the credential itself. Resolved at spawn time from the process environment first, then from `~/.claude/.env` (last assignment of the variable wins). |
| `models` | object | **yes** | One model alias per tier. All four of `fable`, `opus`, `sonnet`, `haiku` are mandatory: an uncovered tier would leak to the foreign endpoint under its Claude alias name. |
| `billing` | string | no | `api` (paid per token) or `subscription` (a paid window). Absent = `api`. |
| `account` | string | no | `api` only: the account in `provider_accounts` of `~/.claude/lazy.settings.json` whose limit and prices the spend counts under (`lazy-core.settings-schema`). Absent = the spend is neither counted nor limited. |
| `codex_home` | string | with `subscription` | `subscription` only: the login directory of the ChatGPT account, a `CODEX_HOME` of its own; `~` is expanded. |

**Validation** — `provider_env.validate_entry`, disk-free and identical at wizard time and dispatch time, raises `ProviderConfigError` when: the entry's name is `claude`, which is reserved for the Claude subscription; the entry is missing or is not a dict; `base_url` or `token_env` is blank or not a string; any of the four tiers is missing or blank; any tier value starts with `claude-` (Anthropic's namespace passes through neither a foreign endpoint nor the proxy); any tier value starts with `openai/`, the proxy's route for the operator's own interactive key, which runtime traffic must never borrow; `billing` is neither `api` nor `subscription`; `account` is set on a subscription or `codex_home` on an API, or either is blank; or a subscription has no `codex_home`.

**Where it fires.** `dispatch_job` resolves and validates the expert's `provider` **before** writing any part of the job bundle, so a misconfigured endpoint fails the dispatch loudly instead of queueing a job that dies at spawn. The same pre-bundle check covers the expert's own `model`: on an expert with `provider`, an explicit `model` must be one of the four tier aliases `fable` / `opus` / `sonnet` / `haiku`, so the spawn's `--model` always passes through the provider's tier map. Any other value — a full model id, a provider-native name, `default` — raises `ProviderConfigError`, and `/lazy-runtime.preflight` reports it as `fail`. An expert with no explicit `model` takes its agent's tier, which is always one of the four aliases.

**Stop per provider.** A provider at its boundary holds its own jobs only (`daemon.rate_limit_guard.stop_at_percent`, `lazy-core.runtime-schema.md` § 2):

- API with a weekly limit: percent of `weekly_limit_usd` spent since the account's last reset. Every session the runtime runs on the provider is counted, failed, stopped and repeated ones, subagents and preflight probes included, into `${XDG_CACHE_HOME:-~/.cache}/lazycortex/spend/<account>.jsonl`, one ledger for all checkouts of the machine, kept five weeks. A session killed mid-answer is counted by what it had reported, and one whose pump was killed is counted by the next scan of the queue, from `spend.partial.jsonl` in the bundle, however the job closes; a record that cannot be counted stays as `spend.unrecorded.jsonl` with an incident. A model the account has no price for is paid at the price of the model the session was started on, else at the dearest price of a limited account.
- Boundary, accounts file or ledger that cannot be used: the provider's jobs wait, one incident `provider_unusable` opens, and other providers' jobs go on. With no other job to start the pump's tick fails and names the fault.
- API without a weekly limit: never stopped by its spend; `provider-usage` marks it `unlimited`.
- ChatGPT subscription: the percent of its five-hour and weekly windows, asked through `codex app-server` with `CODEX_HOME` set to `codex_home`. The question spends no tokens and goes out at most once in 15 minutes per machine; the login files are never read. No answer: jobs go on and one warning opens (`provider_usage_unknown`).
- Not counted: sessions the operator starts by hand (`cld`, `claude`, `lazy-claude`), and spend on another machine.

**Claim-time read.** The `model` and `provider` fields of a job's `config.json` are the dispatch-time record:
- Expert has an `experts` entry in settings when the pump claims the job: the pump resolves `provider` (`provider_env.resolve_expert_provider`) and `model` (the entry's `model`, else its agent's tier) from that entry, a value of the `dispatched_by` routine going first; a registry, routine or expert edit retargets a job already in the queue.
- Expert has no entry: the pump uses the recorded `model` and `provider`.
- Provider no longer resolves, its `account` is undeclared, invalid or limited without a price for each of the four models, or the entry's `model` is not a tier alias for it: the job closes as `error`, category `logical`, before anything is spawned.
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
