# Changelog

User-visible changes per plugin release. Each plugin in this marketplace is versioned independently via SemVer.

## lazycortex-core

### 17.0.0 — 2026-12-30 UTC

- **Breaking:** The update removes machine-only keys from the shared `.claude/lazy.settings.json`, where a job could write them, and names every removed key. Nothing is copied into `.claude/lazy.settings.local.json`, so write each setting you still want there yourself, in the checkout the daemon runs from. `/lazy-core.setup` applies this change.
- **Breaking:** The update replaces `warning_utilization_threshold` with a per-provider `stop_at_percent.claude`, converting the share to a percent in both settings files, and adds `billing: "api"` to local provider entries that lack it. An unusable old value is removed and reported, and the default of 97 percent applies. `/lazy-core.setup` applies this change.
- **Breaking:** `post_push_hook` and `allowed_hooks` are now read only from the local settings file `.claude/lazy.settings.local.json`. A value in the shared settings is ignored.
- **Breaking:** A routine `command` in the shared settings now runs only when an installed plugin declares it in its `.claude-plugin/routines.json`. Put your project's own routine commands into the local settings file. A refused command is reported as an incident and by the doctor, audit and preflight checks.
- **Breaking:** Routine commands can no longer write the files that grant rights, such as local settings and the sandbox settings. A commit that tracks one of a checkout's rights files is neither pulled in nor published by the daemon.
- **Breaking:** A symlink that a job could create or redirect no longer opens any sandbox access. An external directory reaches jobs only after you confirm it with `external-dirs confirm`, and each linked worktree now has a daemon write root of its own.
- Spending is now controlled per provider, with weekly limits and prices for API accounts and spent-percent tracking for Claude and ChatGPT subscriptions. A held provider stops only its own jobs, and each project stops at its own boundary. Routines can name their own provider and model, or run only while enough of the subscription week is left.
- `lazy-core.providers` now also answers requests to set an API account's limit and prices, change this project's stopping percent, or show what is spent. `lazy-runtime.recover` now also answers when jobs wait for a provider whose limit was reset or refilled.
- On macOS the daemon can now start at boot, before anyone logs in, and `lazy-core.daemon-setup` answers that request. Manual tick, audit and doctor also find the running daemon correctly.
- Test jobs can now check a skill or agent in a confined live Claude session on a throwaway repository, once you allow it.
- You can now tell which projects need setup again after a plugin update.
- A job that dies mid-edit no longer silently blocks the queue. Its uncommitted work is saved as a patch and the checkout is restored, or the daemon halts with the reason if that is unsafe.
- The runtime doctor no longer reruns a dead job that its owner has already let go, or reopens its closed incident.
- Experts now handle large documents without failing with `Argument list too long`. A job too long for the model stops on its first run and says what to cut.
- Expert guidelines now arrive cut into sections with a table of contents, merged with your project's own overrides.
- Jobs can now be marked as safe to run in parallel and list what they will change. The job list shows the mark, which does not yet affect scheduling.
- The daemon's auto-update lock now follows a marketplace source that your project changes or drops, instead of keeping a stale copy.
- Sandboxed jobs no longer depend on `ps` to check which processes are running.
- Routine filters now treat a document kept in a folder of its own name as a document, not as a folder note.
- `/lazy-core.checkup` now offers repair flows for every plugin your project enables. Checkup and `lazy-core.scaffold-local` also find plugins the same way the rest of core does.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 16.2.0 — 2026-12-25 UTC

- Expert memory now stays small: a note is at most 1024 bytes of English text, an expert keeps at most 17 notes, and one write can drop older notes. A new weekly `lazy-memory.cleanup` routine has experts review their notes when the notes or their plugins change, and deletes the memory of experts without the persona aspect. Run `/lazy-core.setup` to get the routine.
- A daemon set to pull and push no longer stops at startup when its branch and the remote have diverged; it replays its unpublished commits onto the remote branch. On a content conflict it discards those commits, after journalling their hashes and a restore command.
- Open incidents now close by themselves once their cause is over or the file, expert or routine they concern is gone.
- A background job whose expert has no agent installed yet now waits in the queue instead of failing, and starts once the agent is available.
- A background job whose source file was removed by a commit is now cancelled rather than failed. A removed context file is left out and the job still runs.
- A sandbox refusal no longer blocks a background job when the same check later runs clean in that job.
- The daemon now clears the saved state of unregistered routines, and a new git watch records the commit it started from.
- A migration check that crashes is now reported as a broken step instead of being read as "nothing to migrate". Migration steps may also update `package.json` and `tsconfig.json` in the repository root.
- Setup no longer restores deliberately removed review classes and experts when the tracked `review` settings section lacks `_version`. If the version cannot be determined, the section is left unchanged and the file to stamp is named.

### 16.1.1 — 2026-12-25 UTC

- A `command` routine that runs past its time limit is now asked to stop and gets up to 60 seconds to commit or restore what it is writing before it is killed. The hourly runtime doctor also restores review documents left half-written by a killed step, so the daemon can resume.
- A git-watch worker stopped at its timeout can now report which documents it did not handle, and only those are retried. Retries follow the reported order, so a document that keeps failing can be put behind the rest.
- Incidents of background jobs now close once the job is settled, whether it was cancelled, failed for good and had its result collected, or succeeded on a retry. Before, they could stay open until the job folder was removed.
- A check blocked by the sandbox because its own command uses shell process substitution now says so and advises temporary files, instead of blaming a plugin wrapper.
- New metric `lazycortex_runtime_critical_incident_opened_timestamp` reports when each open critical incident began, so an alert can report each one once.
- A daemon stop caused by a subscription rate limit is now recorded as `info` instead of `crit`, because the daemon lifts it by itself.
- The default model tier, the doctor's routine check and the callout reference now use the specs plugin's new coordinator name, `spec.asset-coordinator`. The doctor also checks the new `lazy-spec.release-plan-watch` routine.

### 16.1.0 — 2026-12-22 UTC

- Agent callouts in reviewed documents now carry their author's signature, and the audits warn about unsigned ones. An operator `[!todo]` callout with a body is a command by its type alone, and the watch worker settles mechanical operator edits and review entries itself, journaling each decision.
- Runtime incidents now close themselves once the problem is gone. Daemon failures, worktree sweeps, unpinned experts, routine entries and failed jobs each close with the matching reason, and legacy open incidents are retired automatically.
- Every failure that plugin code catches now reaches the error ledger, and each failed job is recorded as a single incident. The audit also catches an error outcome that closes the work silently.
- A run lost to a network or provider outage halts the daemon for 5 minutes, or 30 on a repeat, and keeps its attempt. A job now gets two transient attempts instead of five.
- A rate-limit flag raised during a job's run defers the queue instead of halting the daemon. `/lazy-runtime.recover` releases a deferred queue and wakes a halted daemon at once.
- An isolated job with a clean tree and an unmoved branch now counts as successful when the expert reports done or edited.
- A migration step marked `wake: true` is committed without `Lazy-Watch: skip`, so git watches wake on it.
- Migration steps may now write to the project structure map, so a plugin's step can move its entries.

### 16.0.0 — 2026-12-20 UTC

- **Breaking:** Core no longer keeps a commit journal. The `lazy-log.commit-recorder` hook is gone, and the history agents `lazy-log.recall`, `lazy-log.summary` and `lazy-log.timeline` now read the run logs under `.logs/claude/` and git instead. After updating, `/lazy-core.setup` applies migration step 005, which deletes `.logs/commits.jsonl` and `.logs/commits.jsonl.lock` from your repository. Every other file under `.logs/` stays.
- Incidents now carry one of four severities: info, warn, error or crit. Every writer sets the severity, and older events get one derived. Open-incident gauges are labelled with it, and the runtime dashboard shows it as a coloured column. An inbox quarantine counts as info, and a failed supervisor unit reload counts as crit.
- Inbox quarantine now splits into `errors` and `duplicates` subfolders. Duplicates get their own outcome and are purged after 30 days.
- Expert jobs no longer end a turn while their subagents are still running.
- A job whose input file a commit removed is now cancelled instead of failed.
- When a command chain kept an excluded command sandboxed, the job is now told to run that command alone.
- A session whose launch macOS quarantine holds is now stopped and recorded in the error ledger.

### 15.1.1 — 2026-12-18 UTC

- An expert's `plugins` list now keeps a listed plugin from any publisher, and reports a plugin its job cannot load instead of failing silently.
- A coordinator-dispatch worker that times out now commits its note write or puts it back, so the working tree is no longer left dirty.
- Every config file core writes under `.claude/`, plus `.guard-public.json`, now uses the data canon's JSON layout.

### 15.1.0 — 2026-12-11 UTC

- New `job-process` verb lets an expert job stop its own background processes in a way that works inside the sandbox. The expert runtime contract now documents it.
- An isolated job forked from carried-over work can now finish successfully without making new commits.
- Expert jobs that carry `.claude/EXPERTS.md` no longer pick up the project's `AGENTS.md`.
- Expert signals for a red run's defect: the search now covers the bugs of every product. A new bug gets three choices and an existing bug gets two.

### 15.0.3 — 2026-12-10 UTC

- Expert sessions that have produced a final answer now end at once, and the files an expert declares in `commit_after_run` are committed after every session.

### 15.0.2 — 2026-12-10 UTC

- On the shared checkout, expert jobs now commit each piece of work as soon as it is finished when their agent or a job protocol says so, instead of waiting for the end-of-job commit, so a stopped session keeps its finished work.

### 15.0.1 — 2026-12-10 UTC

- A daemon checkout no longer updates plugins on its own: the pump, preflight, doctor and daemon-setup lock plugin auto-update in its local settings.
- The stale-routine alert no longer fires after a pause, because daemon service records are no longer counted as routine ticks.
- The worktree sweep now removes a directory that git refuses to treat as a worktree, and records a locked worktree in the error ledger.

### 15.0.0 — 2026-12-09 UTC

- **Breaking:** The scaffold registry no longer lives as a `## Registry` block inside `.claude/rules/lazy-core.scaffold.md`. It moves to the tracked file `.claude/scaffold.registry.json`, and the rule is replaced by a short text with no registry. Your update moves every key of the block, your `_local` entries included, into that file, and keys the file already holds win. `/lazy-core.setup` applies it.
- **Breaking:** The whole `sandbox` settings section is now read only from the local overlay `.claude/lazy.settings.local.json`. A `sandbox` section in the tracked `.claude/lazy.settings.json` is ignored, so a job can no longer loosen its own confinement. Your update merges the tracked section into the local overlay, and into the overlay of a daemon checkout on this host if there is one. Keys an overlay already sets are never overwritten. It then removes the section from the tracked file of this checkout. `/lazy-core.setup` applies it.
- The scaffold registry is a file of its own, and a new lookup command finds the template for a new file.
- A job's input is now a list of links in `request.json`, and the runtime embeds the entries marked for embedding when the job is claimed.
- An inline entry of a job bundle can be marked for embedding.
- The request reaches the expert as text, and a protocol can be marked for embedding.
- Memory notes of an expert are written in English, and the memory persona aspect asks for no command. A note in another language is rewritten in English when a job updates it.
- A service agent can declare `aspects: false`, and an agent's `tools` may list the subagent types it dispatches.
- Every expert job caps skill descriptions in its listing at 512 characters, and the runtime reads an agent's `tools` aware of parentheses.
- Install registers a repository's own agent under its bare name, the form the runtime reads.
- The orphan sweep reports a worktree directory as removed only when git actually removed it.

### 14.0.1 — 2026-12-06 UTC

- Fixed expert jobs failing to load their agent: a job now also keeps enabled every plugin that its kept plugins depend on, so Claude Code can find the expert's agent.

### 14.0.0 — 2026-12-06 UTC

- **Breaking:** The `lazy-core.markdown-style` reference is removed and split into form-only parts (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). Any `protocols` list in `.claude/lazy.settings.json` or `.claude/lazy.settings.local.json` that still names the old reference would fail when its job is queued. `/lazy-core.setup` rewrites those lists in place: review classes and routines get the parts they need, the coordinator routines drop the old name because dispatch now adds the callouts part itself, and nothing else in the files changes.
- Expert and review jobs now read only the markdown rules that fit their task, instead of one large style reference.
- The runtime daemon exports a new gauge for the case where its pump defers the queue because a rate-limit window is closed.

### 13.0.1 — 2026-12-05 UTC

- Expert jobs on macOS can now write to the per-user temp directory inside the job sandbox, so jobs that need temp files no longer fail on sandbox denials.

### 13.0.0 — 2026-12-05 UTC

- **Breaking:** the daemon now reads its dangerous settings only from the local overlay `.claude/lazy.settings.local.json`, and a value left in the tracked `.claude/lazy.settings.json` is ignored. The keys are `sandbox.enabled`, `sandbox.allowUnsandboxedCommands`, `daemon.git.worktree_bootstrap_cmd`, the whole `daemon.supervisor` block, `daemon.token_env` and the whole `providers` section. On update, `/lazy-core.setup` copies each such value into the local overlay (and into the daemon checkout's overlay when `daemon.run_here` names one), never overwriting what an overlay already holds, then removes the keys from the tracked file of this checkout. Where the daemon runs on another machine, run `/lazy-core.setup` in that checkout on that host.
- A check the daemon sandbox refuses now blocks the job as `sandbox_denied` instead of failing obscurely. A blocked job is never retired for a re-run, and the message tells the operator to release it with `cancel-job`. Refused paths containing spaces, colons or quotes are handled too, and `daemon-setup` and `doctor` probe every check inside the sandbox.
- Daemon jobs write temp files and tool caches to a write root core computes, and every sandbox sync rebuilds the allowlists from fixed sources.
- A project's `.claude/EXPERTS.md` now replaces its operator instructions in expert jobs, and jobs run without auto memory.
- Expert jobs load only the lazycortex plugins their expert works with.
- Expert jobs no longer start with the operator's user-scope `CLAUDE.md`.

### 12.5.0 — 2026-12-03 UTC

- Expert jobs now read their inputs in place from the working directory instead of copying them into the job bundle. The pump checks that the inputs exist when it claims a job.
- A job queued before this change fails at claim and is dispatched again, instead of being copied.
- Headless autosetup now runs an install step whose command also writes `.gitignore`. It also commits the root config files that the js, html and data installs create.
- Migration steps may write the consumer's `cli/` directory, where install deploys wrappers and helpers.
- Agent model tiers now cover the `lazycortex-data` plugin, and `lazy-core.doctor` delegates to it.

### 12.4.1 — 2026-12-02 UTC

- Plugin migration steps can now write `project.toml` and the `lazy.settings.json` of a nested subproject, so an update can repair those files too.
- The plugin locator now resolves to the nearest directory upward that holds the requested path, and every plugin's copy of the locator picks up the change.

### 12.4.0 — 2026-12-02 UTC

- Runaway session guards: expert sessions now die with their pump, carry per-session spend and time limits, and halt on a budget stop or a provider refusal. The provider is fixed at claim time, `claude` is a reserved provider name, and a switch controls protocol inheritance.
- Limit stops now retry within their own daemon budgets instead of halting the daemon, and install seeds the session limits.
- New `language-providers` verb lists the enabled language plugins from their manifests. It also finds an enabled plugin in the sibling source tree, and the language provider contract states how an unanswered file is treated.
- Default model tiers ship for the six `lazycortex-js` agents and for the HTML plugin's reviewer and knowledge writers.
- `lazy-core.doctor` now runs the audits of the `lazycortex-js` and `lazycortex-html` plugins.
- Audits write no file at all: the run-log exemption is gone and the audit skill declares no write tool.
- Fixed: a plugin manifest nested too deeply to parse is reported as unreadable instead of crashing the listing.
- Fixed: a template target the file system refuses to write is reported as failed instead of crashing the sync.

### 12.3.0 — 2026-11-29 UTC

- An expert entry can now carry a `priority`. The expert pump serves ready jobs of the lower-numbered expert first, then the oldest job, so a background expert can wait until nothing else is ready. Experts without the key count as 100, so existing queues behave as before. A changed value reaches jobs already waiting, and the runtime preflight warns about a value that is not a whole number.
- The runtime dashboard shows a table of open error-ledger incidents grouped by repo, kind, cause, source and state, with the total above it. The daemon exports these incidents, including those waiting for the operator, as metrics, and a closed group drops out of the export. Metrics scrapes no longer race the daemon's own writes.

### 12.2.0 — 2026-11-29 UTC

- An inbox routine now takes a whole folder as one item once its manifest says it is complete, and moves items that fail for good into a quarantine folder with an incident.
- A branch job now starts on top of the base branch; conflicts resolve to the base, and the job is told what it must redo.
- Plugins run from their installed copies unless dev sources are explicitly requested.
- Daemon-unit sync waits for the old daemon to exit before loading the new unit.
- The autosetup guard ignores plugin sources, and `setup` is available as a verb on the core CLI.
- `/lazy-core.migrate` skips the dirty-tree check for a step that writes nothing.
- Always-loaded rules shipped with the plugin are trimmed under 3 KB, and rule files can carry a per-file size waiver for path-scoped rules.

### 12.1.1 — 2026-11-28 UTC

- An isolated expert job's own error is no longer lost when its branch did not move, and it now reaches the error ledger.
- Daemon-unit sync retries a launchd load that was refused and falls back to `load -w`. A daemon left unloaded is now recorded as an open error-ledger incident.
- The bare-CLI-call check now also covers the `experts` and `python` CLIs, so unwrapped calls to them are flagged.

### 12.1.0 — 2026-11-27 UTC

- A language plugin can now declare the canon each role reads. Every expert job receives it, guidelines accept plugin keys, and Python overlays move to `docs/guidelines/python/`.
- Every command finds its repo root and settings through one checkout lookup, so it works from any subdirectory, worktree or branch and never picks up another project's install.
- A job works only in the environment it was given and never repairs it. A failed check now fails the build, and reports list newest first and keep no environment.
- Install refreshes a stale virtual environment and names the cause. It also brings the daemon checkout on this host current: it seeds the expert permissions there and refreshes the supervisor unit only when the unit changed.
- A job barred from committing that commits on the shared checkout now fails and halts the daemon. This also catches killed jobs and commits made while an orphaned spawn was still alive. The halt lists every offending job by full hash, publishing is held until you resume, and a later job is never blamed for a barred job's commits.
- `dispatch-job` takes a per-job commit right from the bundle.
- A job branch can start from a named branch. The start point must be a commit, a non-string or dash-led value fails the job, and a continuation ignores the start point.
- A release build or test continuation that only re-runs checks may finish without a commit, and a re-approved release plan keeps its fresh approval stamp.
- The audit's D19 check reports routine code that carries a failure past the error ledger, including code in plugins the repo authors.
- Agent-model fixes: an entry that is an object without its seed fields is treated as your pin and never refreshed, and `agent-models-seed` converts a pre-provenance bare tier in a plugin group into a refreshable seed.
- Setup verify judges only the install chain's write scope, which now covers every root install writes. Install skills check paths with `ls` instead of an unreported test exit code and describe the new verify and seed outcomes.

### 12.0.4 — 2026-11-23 UTC

- The commit recorder now journals each commit in the repository that actually received it. It follows a `git -C` option, a preceding `cd`, or the repository an MCP commit call names, and that repository's own `hooks.disabled` decides whether it records. A commit whose repository can't be read leaves a one-line diagnostic instead of vanishing.
- A renamed or copied file now reaches routines that watch added, changed or deleted files. A rename arrives as a deletion of the old path plus an addition of the new one. A routine that handles renames through its own rename watch can opt out with the new `pair_renames` key.
- A settings section kept only in `lazy.settings.local.json` is now brought to the current format, even when the shared file has no such section or only a version stub. When the section's age can't be told from its data, `/lazy-core.setup` names it on every run and says which `_version` to add, instead of silently leaving it unread.

### 12.0.3 — 2026-11-22 UTC

- Jobs that run in an isolated worktree can now reuse the project's Python virtualenv. A new `daemon.git.worktree_links` setting lists checkout paths to carry into the worktree, so `chk-py` and `tst-py` no longer break there. `lazy-core.audit` notes an expert that has neither links nor a bootstrap command.
- `lazy-core.autosetup` runs unattended without failing on steps that need file listing or skill chaining. The core CLI gains an `agent-discover` verb, and a chained child install skill now runs in place and removes its snapshot file.
- `lazy-core.autocheckup` and the install and audit steps now name the target repository when they resolve plugin CLIs, so they no longer resolve against the wrong checkout.
- `lazy-log.clean` no longer aborts on an unreadable or undecodable `installed_plugins.json`. It skips that file instead.

### 12.0.2 — 2026-11-21 UTC

- Expert jobs running in isolated worktrees now start with your local permissions. Local settings files are copied into the worktree rather than symlinked, so Read, Write and Bash calls are no longer denied.
- Install runs inside a background `lazy-core.autosetup` agent now work. Writes under `.claude/` go through new core verbs (`ensure-dirs`, `move-file`, `settings-set --value-file`), and install skills take the target repo from `repo=` and pass it to every core verb. `lazy-experts.install` reports agent refs that a pending migration will rename as pending-migration instead of FAIL.

### 12.0.1 — 2026-11-21 UTC

- A job that writes a stray copy of its own result under the repository-root `result/` no longer halts the daemon. The pump deletes the identical copy, records a warning naming the expert and the job, and carries on; any other dirt still halts. The runtime doctor gets the same clean-up as a new `drop-stray-copies` recovery verb, for halts raised before this version.
- One malformed job config or one failing item no longer stops the pump or a routine. Each job and each matched file is handled on its own, and a per-item failure makes the routine exit non-zero so it shows up as a visible `routine_error` incident. A worktree bootstrap no longer writes the shared exclude file or a tracked `.gitignore`, and git output or file names that are not valid UTF-8 no longer crash the daemon. The runtime doctor also ignores the `...` markers in a halt's dirty-path list and reports an unreadable working tree as the cause.
- Memory notes are committed under the memory-bot identity of the expert they belong to, including when written from another expert's session or for an expert registered only in the local settings overlay. A settings file whose top level is not a JSON object is reported as unreadable instead of crashing the writer.
- `lazy-expert.dispatch-job` now requires `source`, `context` and `result` entries as `{"path": "..."}` objects; a bare string is refused with an explicit error. Migration steps may now write the Obsidian vault manifest `.obsidian.manifest.json`, so other plugins can clean it during migration. The reference-writing rule now names the `<type>-type.md` and `<job>-job.md` suffixes, and the default agent-model tiers follow the agent renamed to `lazy-experts.developer`.

### 12.0.0 — 2026-11-18 UTC

- **Breaking:** Terms settings move to the dictionary-directory shape. The new `terms` settings-ladder rung (version 1) converts existing terms settings automatically when settings load.
- Migration steps can now write inside a repository's terms scopes. A `.git` path segment never grants that access.
- The markdown-style protocol now says how a term is written. Every use of a dictionary term is a link to its term file. A new term is defined once, at first use. Headings, callout titles, code, comments, checkboxes, folder notes and verbatim documents take no term links. A link on part of a compound is not allowed. A link-only change earns no edit marker.
- The `daemon-run-here` check now prints JSON. It never reports a non-string path, and an unusable `run_here` entry no longer counts as this checkout.
- `lazy-core.migrate` unregisters in one call and skips an empty rollback call.
- A settings section that exists only as an overlay now walks its migration ladder.
- `settings migrate` given a directory now exits with code 2 and one stderr line instead of a traceback.
- Routine items keep non-ASCII paths as they are and no longer shift fields when a commit subject contains a tab. Git older than 2.22 still sees `Lazy-Watch` skip trailers.

### 11.1.3 — 2026-11-15 UTC

- `/lazy-core.doctor` now repairs the spec catalog on its own through the specs plugin's `doctor` verb, instead of only listing the audit's findings for you to fix by hand. A gate orphaned by gate precedence is still asked about per finding.

### 11.1.2 — 2026-11-15 UTC

- The audit no longer fails the installed scaffold rule for a registry it did not write. The rule is now judged on its authored text alone against the 3 KB budget, and its full size still counts toward the always-loaded total. `lazy-core.audit` and `lazy-core.slim-context` both use this.
- A migration step's verb now runs with the repository root in its environment, so a verb that needs the root finds it without a flag. This overrides any root inherited from the caller.

### 11.1.1 — 2026-11-13 UTC

- A git-watch routine whose worker fails to start, for example on a timeout, no longer loses finished work. The unit that failed and every unit not yet attempted are recorded for retry, finished units are not replayed, and the cursor still advances. A worker that keeps timing out no longer makes the scanned range grow tick after tick.
- Every routine subprocess now receives `LAZY_ROUTINE_TIMEOUT_SEC`, the routine's timeout in seconds. Workers handling a large batch can use it to stop early and report the remainder for retry.
- `list-jobs` accepts `--with-dedup-key` to add each queued job's dedup key to its entry.
- Question callouts now follow a new rule. Each option row names what it wins on, an option with no advantage is left out, and a lone surviving option is written as settled text instead of a question.

### 11.1.0 — 2026-11-12 UTC

- `lazy-core.audit` now grades every skill, agent and command description by length, so oversized descriptions that load into every session show up. Descriptions over 400 characters, single-caller ones over 150, and any carrying an `<example>` block warn. Descriptions over 1024 characters fail. The report also gains a `descriptions_total` line. A description that states no invocation condition now warns too.
- Shortened the descriptions of the core agents `lazy-core.autocheckup`, `lazy-core.autosetup`, `lazy-log.recall`, `lazy-log.summary`, `lazy-log.timeline` and `lazy-runtime.doctor`. The same applies to the commands and skills `lazy-core.checkup`, `lazy-core.help`, `lazy-core.agent-models-seed`, `lazy-core.daemon-setup`, `lazy-core.doctor`, `lazy-core.install`, `lazy-core.providers`, `lazy-core.scaffold-sync`, `lazy-core.setup`, `lazy-guard.allow-mcp`, `lazy-routine.register`, `lazy-runtime.preflight` and `lazy-runtime.recover`. Each now says when to invoke it and what sets it apart from its siblings. The mechanism, inputs and outputs it used to list are gone.
- The markdown style reference now describes launch-checkbox `[!gate]` callouts as one callout per verb. The verb is the title, each row is a checkbox line, and a single footer follows.

### 11.0.0 — 2026-11-10 UTC

- **Breaking:** The `repos` settings section is retired, and the `products` section moves to version 3, which drops `source.repo` from every product record and removes every `repo`-kind dependency, since a product's code always lives in the repository that holds its spec catalog. The settings migration applies this to `lazy.settings.json` and to the local overlay `lazy.settings.local.json`; run `/lazy-core.setup` once after updating.
- New `lazy-core.migrate` skill applies the consumer migration steps that plugins ship. Autosetup runs these steps under a write guard, and `/lazy-core.setup` snapshots the repo first and removes the snapshot at the end. A dry run takes no snapshot.
- Migration is sturdier. It names its repo root and commits install-chain writes first. It skips steps that no longer apply and resumes an aborted release. If a step's commit is refused, the step is rolled back. Only steps that are still unresolved and empty are marked applied.
- New `settings-rungs` verb lists the settings-ladder keys added since a given revision.
- Failures of routines, daemons and the agents they run now go to the error ledger only. The ledger prunes old entries and tolerates late incidents. A halt is opened and counted exactly once, however it is written.
- A rebase that cannot start now halts until the operator clears it. Fail-open read paths no longer raise, and scheduled spawns carry a git author.
- Job retention moved to a new `runtime-gc` verb and a daily routine. It also clears misplaced job folders and runtime files with no owner. Job collection reports clearer statuses, and a new `retire-jobs` verb retires finished jobs.
- The git guard releases its lock after a failed MCP commit or reset. It also acts on a failure that arrives with a payload session, never raises on a malformed `git` settings section, and honours waiver expiry. A new `guard-public-files` check covers public repos.
- `guard-public-write` keeps recorded scopes unless `--scope` or `--whole-repo` states the mode. `permission-edit` keeps the file's layout and fails rather than drop an MCP tool held by both lists.
- New mechanics verbs for install flows: `agent-models-seed`, `permission-edit`, `guard-public-write`, `mcp-config-drop`, `context-scan` and `gitignore-ensure`. Scaffold gets `sync-plugin`, `set-entry` and `drop-entry`, and the scaffold-sync skill runs `sync-plugin`. Missing `--prefix` or `--scope` is now refused with a clear message, and verbs write to the checkout root when run from a subdirectory.
- Audit now checks that skills, commands and agents are written in English. Audit and doctor measure always-loaded context with the same numbers `slim-context` reports, and doctor reads the context-budget grade from the verb's level.
- `resolve-language` takes `--section`, so a plugin's own language key overrides the repo-wide one.
- Model tiers: new `fable` tier and provider model rules, plus a default tier for the spec coherence checker.
- The per-asset architecture review class is removed. Recover gains a `revert-retry` verb, and doctor no longer makes a dead revert commit.
- `offer-protocols` finds installed candidates through the plugin registry instead of walking the cache. The daemon unit is pinned to a version-stable interpreter, and its shim survives a removed one.
- `log-clean` no longer distills logs into memory. Agents, skills and the memory writer now commit by explicit pathspec, with no plain `git add`. The review audit reads merged settings, and update-plugin failure modes are clearer.

### 10.6.0 — 2026-10-24 UTC

- `lazy-core.audit` now warns about any agent whose `tools:` list has `Write` but not `Edit`, and the agent-writing rule now requires both together.
- The shipped `lazy-core.autosetup`, `lazy-log.bullets` and `lazy-runtime.doctor` agents were adjusted to match: `lazy-log.bullets` and `lazy-runtime.doctor` gain `Edit` (and `lazy-runtime.doctor` gains `Write`), while `lazy-core.autosetup` drops `Skill`.
- The always-loaded git rule now says one logical change per commit, so a diff that mixes a feature and an unrelated fix is split in two. Its wording is also tightened.

### 10.5.6 — 2026-10-21 UTC

- Settings migration now admits draft and deferred specs into the wiki: a scope still on the old default stage filter (approved and stageless only) is widened to include them, and gains an `index_badges` entry so the topic index shows each document's stage. Customized stage filters and an existing `index_badges` value are left untouched.
- Review settings migration drops the retired per-class `concerns_decision_threshold` key from every review class, and leaves classes it doesn't apply to untouched.
- The daemon entry points now print usage for `-h`/`--help` instead of creating a stray `--help/.runtime/` directory, and exit with an error on any other dash-prefixed argument.

### 10.5.5 — 2026-10-09 UTC

- The markdown-style guidance on the expert-authored `[!question]` callout now says only where the callout lands and what shape it takes. When an expert may raise one is left to that expert's own discipline.

### 10.5.4 — 2026-10-08 UTC

- Expert jobs no longer hang at startup on macOS. The runtime now strips privacy-protected folders from the checkout's local `additionalDirectories` before each spawn, and the preflight fails when they appear in the tracked or user settings. Orphaned spawns are cleaned up when a daemon restarts.

### 10.5.3 — 2026-10-07 UTC

- Jobs queued from inside an expert job's run now inherit that job's protocols; previously a chained dispatch, such as a curator queuing its link phase, produced jobs with an empty protocol list.

### 10.5.2 — 2026-10-06 UTC

- Fix: sibling plugins and newer copies of core are now found through the installed-plugins registry (`~/.claude/plugins/installed_plugins.json`) instead of picking the highest directory in the plugin cache. This used to select a stale version that was installed but not enabled. The runtime daemon and shim, the `lazy-core.install` and `lazy-core.agent-models-seed` skills, and the reference resolver all use the registry now.

### 10.5.1 — 2026-10-05 UTC

- Audit now flags contradicting aspects composed into one expert, and the doctor reports the same finding.
- The daemon restarts itself when its Python install is deleted underneath it, instead of staying broken.
- `[!decision-candidate]` callouts are now raised only by executing experts (implementer, debugger, tester, data implementer, docs writer) for product calls made mid-job. Experts writing a document under review ask a `[!question]` instead, or settle document-level choices silently.

### 10.5.0 — 2026-10-01 UTC

- A `sandbox` section in `lazy.settings.json`, in Claude Code's own shape, now configures the sandbox of every expert spawn, so a network allowlist survives and confined jobs can fetch. The runtime re-derives the sandbox file before each spawn; preflight, audit, doctor and autocheckup report and repair drift.

### 10.4.2 — 2026-10-01 UTC

- `lazy-core.install` finds expert candidates through the plugin registry instead of scanning every cached plugin version, so stale old versions no longer show up. It also removes stray daemon units with a simpler, more reliable check and compares the `lazy-claude` wrapper before syncing it.
- The core CLI gains `--cwd` on `detect-scope` and `plugin-root`, `--check` on `permission-allow` and `--dry-run` on `reconcile-routine`. Re-running install no longer rewrites the scrape-targets file or the observe answer file when their content already matches.

### 10.4.1 — 2026-09-30 UTC

- `lazy-core.install` no longer runs a providers step; provider setup now lives solely in `/lazy-core.providers`.
- The external-dirs status check now reports correctly when run inside the source checkout itself.
- The routines bootstrap now prints whether each routine was registered, refreshed or unchanged.
- The shipped `lazy-core.git`, `lazy-core.hygiene` and `lazy-guard.security` rules are trimmed to under 3 KB each, which lightens the context they load at session start.

### 10.4.0 — 2026-09-30 UTC

- New `lazy-core.shell` rule, mirrored into every repo by install, keeps commands in a shape that allow-list permission modes accept. Daemon expert jobs, which never see your global shell guidance, no longer get compound commit commands denied: no `cd` into the current directory, one plain command per call, pathspec commits, one plain retry after a denial.
- Windows support: install probes `python3` / `python` / `py -3` and records a non-`python3` interpreter as `LAZYCORTEX_PYTHON` in `.claude/settings.local.json`. Locks and process checks now work on Windows, and all text file and subprocess I/O is explicitly UTF-8. The `hook-template.sh` template runs under bash and no longer needs `jq`.
- **Breaking:** daemon setup moved out of `lazy-core.install` into the new `/lazy-core.daemon-setup` skill. Run it separately to wire the daemon.
- `lazy-core.install` removes a stray daemon supervisor unit again, without asking.

### 10.3.0 — 2026-09-28 UTC

- Install now pins LF line endings in the repo's `.gitattributes` (`* text=auto eol=lf`, added once, after any leading BOM) and reports when the index needs a one-time renormalize; audit warns when the rule is missing.
- The runtime daemon refuses to start in a Dropbox folder and records a `dropbox_denied` incident.
- md-scan routines gain a `change_gate` key: set to `false`, the consumer runs on every tick instead of being skipped when its folder looks unchanged. The skip signature now also covers the resolved command, its plugin version and the routine config.
- The daemon exports only the dev plugin directories to the processes it spawns, and cached plugins resolve to their newest version at the moment of use, so a long-running daemon no longer hands jobs a stale plugin version.
- An operator-provided daemon token now wins on every tick, and provider-bound jobs no longer receive the token variable or its digest. The daemon re-reads its token and the git-hook allow-list on every tick.
- Revocation is reliable: removing or emptying the `daemon` section, or deleting the settings file, stops the daemon again, while a file caught mid-save, a momentarily empty file or an empty local overlay no longer stops it by mistake.
- Frontmatter parsing reads block scalars, nested maps and quoted values correctly.
- History, gitignore, settings and scaffold writes are atomic, keep the file's mode, symlink and CRLF line endings, and close an unclosed code block before appending.
- A writable file in a read-only folder is rewritten in place, and the original bytes are restored if that write fails; a write-only file that cannot be read back is refused instead of risking truncation.
- The remote-mirror plan treats a CRLF copy of an unchanged source as unchanged instead of rewriting it.

### 10.2.1 — 2026-09-24 UTC

- Fixed a bug where a routine raising an exception during dispatch (a stale template, a bad config) silently stalled every routine scheduled after it for the rest of that tick — including `lazy-expert.pump` — with no record of what happened. The failing routine now gets its own failed-tick result and its own error entry, and the daemon moves on to the rest of the queue; a config-related failure (e.g. a template referencing a missing field) now names the problem clearly and retries automatically once fixed.

### 10.2.0 — 2026-09-24 UTC

- **Breaking:** Run logging is now opt-in — skills, agents, and commands only write a run log under `.logs/claude/<name>/` when their frontmatter declares `logging: true`; the `logging-waiver:` key is retired (and flagged by `lazy-core.audit` if still used), and the `lazy-log.distill` changelog agent is removed. Only `lazy-diagram.draw` ships with logging enabled by default.
- `lazy-log.clean` now correctly finds artifacts that no longer log and offers their leftover log folders for deletion, archiving, or keeping — previously this bucket was always empty.

### 10.1.1 — 2026-09-24 UTC

- The unattended checkup agent (`lazy-core.autocheckup`) now automatically repairs a structure-scan routine whose path filter has drifted from what the wiki install derives, instead of leaving it as a manual finding; a routine that's missing entirely still surfaces for the operator to register.

### 10.1.0 — 2026-09-24 UTC

- New `Lazy-Watch: skip` commit trailer drops a commit out of every git watch entirely — no item, and any path it last touched re-keys to the next ordinary commit — so a comment sweep, formatting pass, or mechanical rename no longer wakes a watcher.
- **Breaking:** File-level git routines now take one `group` key (`all` / `file` / `dir` / a list of directory globs) instead of the old boolean `group` + `group_globs`, for both `command` and `expert` routines. Old-shape registrations fail validation with a message naming the fix; run the new `routine-migrate --apply` verb, then `/lazy-runtime.recover`.
- `lazy-runtime.preflight` now reports a `claude` binary that fails to spawn as a proper verdict (with a `spawn_error` field) instead of crashing with a traceback and leaving a stray debug file behind.
- The `daemon_halted` metric now updates the moment a halt is declared, instead of lagging up to an hour behind the queue-wait window.

### 9.8.0 — 2026-09-23 UTC

- Two new expert roles ship with `lazycortex-experts` and are seeded here: an editor for technical documents and a fiction editor for literary text, both on the opus tier.
- A new `plugin-root` command answers where a plugin's sources live, preferring the authoring checkout over the install cache. Every install, audit, tier seed and stale-agent prune now uses it, so a role, rule, template or tier row added in a checkout is seen before it is published.
- The two headless maintenance agents no longer refuse a repo just because its tree is dirty. Only a conflict with what the install chain writes stops a run; an operator-declared prefix is left alone, and each agent commits strictly its own writes.
- A paused daemon keeps its dashboard honest: queue-depth, token, job and incident gauges are republished from disk on every paused iteration.
- The job pump records the work tree's commit when it claims a job, so the guard defers only an edit the job never saw.
- The commit journal is safe against concurrent writes — two runs on one commit leave one entry, and a journalling failure opens an incident instead of vanishing.
- The review settings ladder attaches the document-height protocol to every existing tech class, so a vault installed earlier receives it on its next setup run.

### 9.7.0 — 2026-09-21 UTC

- Fixed a quota-burning bug in expert-waking routines — a routine no longer re-triggers on its own commit, directory exclusions are honored, and same-directory file changes are grouped into one task instead of firing one task per file.
- Routines now group a directory's changed files into one task by default (`group: false` opts a routine out); a new reconciliation step keeps already-registered routines in sync with a plugin's declared shape on every update, without touching protocols the operator added by hand.

### 9.6.0 — 2026-09-20 UTC

- Git-watch routine grouping (`group_globs`) now picks the deepest matching directory glob, regardless of list order — previously the first-listed glob won a depth tie.
- New `history-append` core verb: catalog and status note history is now written by one shared verb, grouped under day headings with single-line entries instead of a flat run of per-call dated lines.
- Document templates can mark a section comment `Optional.` so a writer drops that section (heading and comment together) when there's nothing to say, instead of leaving it empty or padded with filler.

### 9.5.1 — 2026-09-18 UTC

- Fixed the shared markdown-authoring canon: a `[!question]` callout now requires the `#review/question` tag to be recognized — an untagged one was silently treated as ordinary prose and never blocked or surfaced — and `[!decision-candidate]` callouts are documented as always stripped before a document reaches approved state, ticked or not.

### 9.5.0 — 2026-09-17 UTC

- New `resolve-language` command resolves every language setting to an ISO 639-1 code, with the root `language` key as the shared fallback across the resolver chains; `lazy-core.doctor` now flags a free-form language name and offers the fix. `review.language` is retired — review now takes its language from the document it reviews.
- The doctor's own triage job now runs through a dirty-tree halt instead of getting stuck behind it, and a halted job's response is preserved and collected once the halt lifts, instead of being overwritten with an error.
- Recovery after an interrupted commit now correctly parses `git status` for renamed files and filenames containing spaces or Cyrillic characters, and no longer relies on `git add -A` anywhere in the runtime — every write goes through explicit paths.
- The decision-callout style guide drops the `Why` / `Rejected` label pair. A decision now states its thesis and its justification as plain prose, a list of rejected alternatives is a style violation rather than a required line, and `Supersedes` stays as it was.

### 9.4.4 — 2026-09-14 UTC

- `lazy-core.agent-models` no longer treats a skill-shaped plugin key (e.g. `superpowers:brainstorming`) as exempt from staleness pruning — since the model router only matches dispatched agents, never skills, the five `superpowers:*` entries are dropped from the shipped `default-tiers.json` seed and any surviving copy gets retired like any other unreachable key.

### 9.4.3 — 2026-09-13 UTC

- Installing or scaffolding a plugin now resolves the core CLI from the registry entry with the highest recorded version instead of the last one written, so a stale entry left behind by another project no longer sends the install chain to an old cached copy.
- The CLI-call scanner behind `/lazy-core.doctor` now also flags a bare `<x-cli>`-style placeholder run without the interpreter, which caught ten such calls still left in the install and scaffold-sync/scaffold-local skills — all now go through `"${LAZYCORTEX_PYTHON:-python3}"` instead of failing with exit 126 on checkouts without the exec bit.
- `/lazy-core.agent-models` now seeds tiers only for plugins the repo's `enabledPlugins` actually turns on, instead of every plugin a stale registry record still lists as installed.
- macOS install now unloads the launchd unit before reloading it (`bootout` + `bootstrap` instead of `load`), so re-running `/lazy-core.install` on an already-running daemon actually picks up the updated plist instead of silently keeping the old one.

### 9.4.2 — 2026-09-12 UTC

- Fixed CLI plugin calls that skipped the Python interpreter and failed with exit 126 when the executable bit was missing — this could silently drop install steps during `lazy-core.autosetup`.
- `lazy-core.doctor` now warns when a CLI call bypasses the interpreter, in your local `.claude/` config and (in the dev repo) plugin sources.
### 9.4.1 — 2026-09-11 UTC

- `/lazy-core.install` no longer writes `LAZYCORTEX_PYTHON` into your `.claude/settings.local.json` — the absolute interpreter path now surfaces only for the daemon's launchd/systemd unit, so a tracked `settings.local.json` no longer picks up a machine-specific path.

### 9.4.0 — 2026-09-11 UTC

- Install chain discovery now runs through a dedicated `lazy_setup.py discover` step instead of `Glob`/`Grep`, and setup no longer seeds a `find`/`grep -r` deny list into the consumer's permission file — sandbox enforcement covers that instead.

### 9.3.1 — 2026-09-11 UTC

- `lazy-core.install` now seeds bare `WebSearch` and `WebFetch` allow rules for headless expert spawns (enables the new researcher role to reach the web under `dontAsk`), and the curated agent-model tier table gains that role on the opus tier.
- `/lazy-core.autosetup` and `/lazy-core.autocheckup` run the settings-migration ladder before installs, refuse every disguised retry of a denied command instead of working around it, and now run on the opus model tier — more reliable unattended repairs.
- `lazy-core.install` records `LAZYCORTEX_PYTHON` unconditionally before the daemon gate, so a checkout the `run_here` map doesn't name still gets the interpreter set; plugin-cache discovery in `lazy-core.agent-models-seed` moved from `ls` to `Glob` to avoid permission denials.
- Fixed the installer writing `ls`-deny rules broad enough to block a session from listing its own plugin cache — sessions can reach a plugin's help via shell again.

### 9.3.0 — 2026-09-11 UTC

- New hooks now scaffold from the shipped template — the scaffold registry never listed the two hook templates it copies, so authoring one started from a blank file instead of the intended starting point.
- Installer-seeded model tiers can be corrected by a later release again — seeding used to write a bare string that the ownership rule read as a permanent operator pin, freezing every tier on the day it was seeded.
- The runtime schema reference no longer contradicts the validator — a stray routine field it rejects is gone, and the provider subsystem, rate-limit guard, daemon enable flag, and loop-detection threshold are documented for the first time.
- `/lazy-core.audit` and two sibling skills now actually write the run log their own step ledger promised; three thin delegators got the waiver that defers to the skill they call.
- The 91 KB runtime schema reference is split into five focused files (expert-runtime, metrics, routine-types, state, plus a trimmed core doc) — every existing citation still resolves via numbered stubs.
- A reference genuinely meant to be read whole can now declare a `size-waiver:` in its own frontmatter instead of silently breaking the size budget with no honest way to say so; `/lazy-core.audit` enforces that budget for the first time.
- `/lazy-core.doctor` now delegates to all nine plugins instead of five of eight, so "check everything" actually checks everything again.
- The runtime daemon no longer needs a file's execute bit to start — launchd and systemd units launch the shim through `/bin/bash`, so a git client that strips file mode (mobile Obsidian sync, for one) no longer leaves the daemon dead at launch.

### 9.2.2 — 2026-09-09 UTC

- Service directories created during bootstrap now carry their own `.gitignore`, and the runtime pump ignores bootstrap artifacts instead of queuing them as jobs.
- Agent-model tier assignments now track provenance, prune dead grants, and auto-complete incomplete records.
- Fixed `lazy-core.install` / `lazy-core.agent-models` to compare the actual content of install-managed values instead of just checking whether the key exists, so reruns correctly detect and repair drifted settings.
- Fixed `lazy-runtime.doctor` retrying stale work forever — a job whose target document was deleted, deferred, or already reviewed now goes straight to permanent-fail instead of being retried hourly, and a job whose dispatch died before its marker was written is now recovered instead of silently lost.
- Fixed a stuck job queue: an abandoned dispatch that never wrote a job marker is now detected and cleared instead of hanging forever across metrics, the pump, and the doctor.
- Fixed a stuck `REBASE_HEAD` file permanently blocking commits and hook auto-commits; cancelled jobs no longer show up as queued on the runtime dashboard.

### 9.2.1 — 2026-09-08 UTC

- **Breaking / security fix**: a command refused by the sandbox could previously retry unsandboxed and succeed; the sandbox lockout is now enforced correctly even when the setting was absent, closing that hole.
- Fixed the CLI running a stale cached binary after `/plugin update` in long-lived sessions — it now forwards to the newest cached version instead of whatever was on `PATH` at session start.
- Fixed index-guard skipping recovery of a corrupted git index (now compares content against `HEAD` instead of relying on file mtime), and consolidated granted directory/read permissions to a single shared cache root instead of one per plugin version.
- Fixed `git add` being blocked during a merge/rebase/cherry-pick, which made it impossible to resolve conflicts — resolving conflicted paths now works as expected.

### 9.2.0 — 2026-09-07 UTC

- Fixed cross-plugin resolution on consumer installs — the daemon now exports every installed plugin's newest cached version (dev trees still take priority, versions compared numerically), so routines find sibling plugins without needing a dev vault present.
- Every `AskUserQuestion` a skill raises now leads with a context block — where it's asking, what it found, why it can't decide alone, what each answer does — before the question itself; also fixes several skills (`lazy-core.doctor`, `lazy-core.slim-context`, `lazy-guard.allow-mcp`, `lazy-log.clean`, and others) that couldn't call `AskUserQuestion` at all due to a missing tool declaration.
- `/lazy-core.agent-models` now pins the new `lazy-spec.catalog-coordinator` agent to `sonnet` by default, so it doesn't prompt for a model choice.
- New `routine-ensure-filter` CLI verb lets a sibling plugin seed a frontmatter filter predicate into an existing routine — only filling in absent keys, never touching an operator's own settings, and reporting rather than creating an unregistered routine.


### 9.1.1 — 2026-09-06 UTC

- Fixed: a routine hitting a rebase conflict no longer strands the commits of routines that ran before it — the daemon now pushes right after each routine that moves HEAD, instead of once at the end of the tick.
- Fixed: a tick reset now rolls back the state the aborted tick had already claimed — jobs marked consumed after the last push are un-marked, and git-watch routine cursors rewind to the merge-base. A cursor whose SHA cannot be resolved is treated as unreachable; a failed probe leaves the cursor in place and logs a `cursor_probe_failed` incident.

### 9.1.0 — 2026-09-05 UTC

- Expert jobs can now run on alternative LLM providers (Kimi, OpenAI, or any Anthropic-compatible endpoint) — a machine-local provider registry maps base URL, token variable, and per-tier models, with a per-expert `provider` key, tier-alias remapping (subagents included), and validation before dispatch.
- New `lazy-core.providers` skill — an operator wizard to add, update, remove, and list provider entries, with a liveness probe and token-variable lookup.
- `lazy-core.install` and `lazy-core.doctor` are provider-aware — install can seed the providers registry, and doctor validates the same schema.
- Fixed: the operator's `ANTHROPIC_API_KEY` is now stripped before dispatching to a foreign provider endpoint, and doctor checks each provider's endpoint reachability.
- Fixed: edit markers no longer wrap the first content written into an empty template section — only edits to existing text get annotated, so freshly filled sections parse cleanly downstream.

### 9.0.1 — 2026-09-02 UTC

- Fixed a false `inbox-conflict` FAIL from the shared-inbox guard in checkouts that would never run a daemon — install and audit now skip the check when `daemon.enabled` is off or `daemon.run_here` maps the host elsewhere.

### 9.0.0 — 2026-09-02 UTC

- New `daemon-pause` / `daemon-resume` CLI commands and a local `.runtime/daemon.pause` semaphore let you pause the daemon; the Daemons dashboard now shows a PAUSED state and reports it via the paused gauge.
- Existing `lazy.settings.json[review]` config now auto-migrates on upgrade: `design`/`system-design` classes gain the document-height protocol, `use-cases` classes gain a `use-cases.md` content-root path, and new `vision` / `system-vision` review classes are seeded where a source class exists.
- Document-authoring conventions refined: template section explainers are written as HTML comments (never rendered as text), and `Why`/`Rejected` discussion belongs only in decision records — not inline design prose.
- Fix: the daemon pump's Runs counter no longer mirrors its Ticks count — an idle stdout tick now counts as zero work.
- New audit check `D16` — a review class can no longer be validated by its own main writer.
- Fix: agent discovery now filters the plugin cache by install scope.
- Fix: `lazy-core.audit`, `lazy-expert.dispatch-job`, and `lazy-routine.register` failure/reference messages now point at the installed plugin path instead of a dev-only path.
- **Breaking:** `lazy-core.doctor` no longer folds Observe or Specs self-audit findings into its report, and its Obsidian coverage narrows to vault-manifest drift only.
- **Breaking:** the `lazy-core.optimize` skill/command is renamed to `lazy-core.slim-context`.
- Network-caused git halts now self-heal — the doctor-tick probe clears `git_local_failed` halts raised by sync steps.
- Audit and doctor checks no longer judge the content of a skill's description-trigger wording — only whether the `description` field is present.
- The markdown-style canon pins decision callouts to the prose that owns them, defines the reference forms a promote leaves behind, and makes weaving leftover reference lines into their owners part of the writer's ordinary round.

### 8.1.0 — 2026-08-30 UTC

- New `lazy-core.index-guard` routine heals a `.git/index` displaced by a cloud-sync conflict (the phantom "staged content nobody staged" symptom) — registered by `/lazy-core.install` alongside the expert pump and doctor tick, runs every 5 minutes during halt, with the same heal also available via a pre-flight check in the git-guard hook and as a standalone CLI subcommand.
- Daemon and `runtime-tick` git calls now set `GIT_OPTIONAL_LOCKS=0`, so background `git status` runs stop rewriting the shared `.git/index` — the displacement this guards against gets rare instead of merely repaired, for every daemon-supervised checkout.

### 8.0.1 — 2026-08-27 UTC

- New `safe-pull` command backs the daemon's post-push sync — a guarded fast-forward pull that waits out a locked index and never touches staged content, replacing a bare `git pull` that could race the shared git index.
- The daemon no longer misreports local git contention (e.g. a locked index during a concurrent commit) as "remote unavailable" — it retries locally with backoff and, if it genuinely fails, halts with an honest local-failure reason instead.
- The daemon's per-tick branch checkout is now skipped when already on the target branch, stopping runaway `.git/logs/HEAD` growth under Dropbox-synced repos.
- **Breaking:** every daemon must now set `daemon.token_env`, naming its own OAuth token in `~/.claude/.env` — the rate-limit guard is scoped per account, and a daemon without a dedicated token refuses to start.
- The daemon detects and self-repairs a "lagging index" alarm after its own pull/merge/rebase, instead of mistaking its own caught-up worktree for someone else's stray stage.
- The git-guard's dirty-index refusal no longer prescribes `git reset` as the fix — it escalates to the operator instead, since staged content could be parked work, an intentional untrack, or a swapped index, and a session can't tell which.
- Structure-scan no longer queues a job for every file whose content merely changed — only genuinely new files trigger a rescan, cutting a queue that was mostly noise.
- `lazy-log.distill` now backs up the changelog before its first write and edits sections in place, instead of a rebuild-via-map approach that could silently drop a repeated theme header.

### 7.1.1 — 2026-08-24 UTC

- `lazy-core.git-guard`: a commit over a dirty shared index now waits then denies instead of proceeding, and staged content that reappears right after a commit raises a swap alarm; the deny message escalates to the operator without prescribing `git reset`.
- The same guard now also catches a lagging index after `pull`/`merge`/`rebase` — staged content whose worktree already matches `HEAD` — and the runtime daemon self-repairs a provably lossless lag after its own fast-forward pull, without ever touching genuinely parked operator content.
- `lazy-log.distill` snapshots `changelog.md` before its first edit and now edits in place instead of rebuilding through a keyed collection, fixing silent data loss when a theme header repeats.
- `/lazy-core.install` no longer asks whether the project runs a background daemon — routines, runtime sections, and the expert-spawn sandbox now install on every checkout; `daemon.enabled` (seeded `false`) only gates the supervisor unit and the metrics endpoint.
- Skills, commands, and agents now track execution steps via a self-written step ledger in their own output instead of the retired Task-checklist tool.
- Default agent-model tiers ship for `lazy-wiki.tag-curator`, `lazy-experts.use-case-writer`, and `lazy-experts.ui-designer`, so a fresh install seeds them without asking.
### 7.0.1 — 2026-08-21 UTC

- Fixed the default repo label to use the checkout folder's exact name, casing preserved, instead of prefixing it with `local-`; a directory with no origin remote and no other way to name it now falls back to `unnamed`.

### 7.0.0 — 2026-08-21 UTC

- **Breaking:** `workspace:branch` expert jobs now run in isolated git worktrees — one linked worktree per job, with a bootstrap command and commit-obligation checks — replacing routine-side branch isolation; every workspace-enforced job gets its own branch, and routines gained an OR-filter plus a retry cursor for git-watch items.
- **Breaking:** expert job directories now materialize their `source`/`context` files at claim time, after the worktree is created, instead of at dispatch time — a job starts from the tree as it looks when work begins, not when it was queued. Experts can also carry declared file attachments; a wiki-dispatch bug that silently wrote an unusable bare filename outside the repo now surfaces where the caller can see it.
- **Breaking:** hook short names, expert keys, and skill/routine identifiers move to their canonical `<namespace>.<name>` form across the marketplace — e.g. hook `git-guard` → `lazy-core.git-guard`, expert key `lazy-review.coordinator` → `review.coordinator`, `spec.*` skills → `lazy-spec.*`. Existing `lazy.settings.json` entries and bot identities migrate automatically on next run; `lazy-core.doctor` gained a naming-canon-drift check for anything it can't safely migrate itself.
- **Breaking:** the canonical `[!type]` callout / `#tag` / checkbox literal forms are now defined once in `lazy-core.markdown-style` instead of scattered across per-plugin protocols — includes new review-callout styling and vault-safe tag/checkbox conventions for Obsidian, plus angle-bracket placeholders now required in backticks so they aren't parsed as HTML. `[!decision-candidate]` also flips polarity: it now requires an explicit operator accept/reject verdict instead of defaulting to accepted until objected.
- **Breaking:** `daemon.run_here` is now a `{hostname: checkout-path}` map instead of a boolean, and the daemon verifies it itself at startup, not just the installer — prevents two daemons racing dispatch on the same project.
- **Breaking:** the secrets scan is split out of the public-only PII check into its own always-on `lazy-guard.secrets` hook (blocks real secrets in every repo, no opt-in file needed), and now also runs by default inside expert-spawned sessions, not just interactive ones. Hook gating moves from per-expert to per-routine config so routine-triggered git operations are covered too; the daemon only runs operator git hooks explicitly allow-listed in `daemon.git.allowed_hooks`, `lazy-core.doctor` flags any that never got a decision, and `git-guard` now also catches `checkout`/`restore` forms that silently write to the index.
- **Breaking:** cross-repo expert dispatch (`expert@<repo-key>` addressing) is removed — it never saw real use, and the surface it required is gone.
- New multi-stage rate-limit guard: the daemon halts around Anthropic API rate-limit windows and auto-resumes when they reopen, with a `lazy-claude` wrapper, an install step, and preflight probe capture. Fixed: a rate-limit warning now only halts the daemon at real utilization at or above the configured threshold — previously any warning status halted it regardless of usage.
- The review-class settings ladder advanced several versions this cycle: `plan` split into `dev-plan`/`test-plan`, later renamed to `code-plan`/`code-report` (the retired `historian` class is dropped), a new `architecture` class was added, request routing points at `spec.coordinator`, and design/bug requests carry their source request into the writer's job context. `products.handoff` and `spec.imports[]` settings sections are retired. Every step migrates existing `lazy.settings.json` files forward automatically.
- git-watch routines gained directory-level grouping (`group_globs`, one worker run per changed directory), automatic retry of failed items so a wake is never lost, author metadata (`author_name`/`author_email`) on file-watch triggers, and a `filter.any_of` / basename filter for more precise routing, with stricter validation of unknown filter keys and empty `any_of` lists.
- New `remote-mirror` primitive is now the single transport for mirroring external repos, replacing the old handoff/imports path; supports `skip_fetch` to reuse an existing clone without hitting the network, and surfaces mount-overlap and postpone state directly on the source note.
- Fixed the daemon killing live long-running jobs: the stream-idle watchdog timeout is raised from 90s to 900s (an existing seeded 90s value migrates automatically), a transient-error retry no longer gets silently marked done by the dead-job scanner, and a transient job now stays queued for retry, only marked DONE after its retry budget is exhausted.
- Fixed several daemon-halt causes: loop-detection now keys on the patch instead of the touched file set, so a bot that legitimately re-commits the same files no longer halts the daemon for being productive; branch checkout/restore on workspace jobs is wrapped in try/finally; a broken `lazy.settings.json` at startup lands in the error ledger instead of crashing with a bare traceback; and an individually invalid routine entry is rejected at load instead of halting every routine in the repo.
- Smaller reliability fixes: the inbox reconciler no longer deletes a freshly-dropped file that reuses a dedup key from an already-processed job (bank exports, trash restores); `remote-mirror`'s CLI reports malformed JSON as a structured error instead of a raw traceback; symlinked checkouts resolve consistently across every job-dispatch path again; and expert spawns now pin subagent recursion depth.
- `lazy-core.doctor` gained checks for Agent-tool presence on agents, `allowed-tools` on skills, plugins enabled without a marketplace declaration, decisions-rule usage, and a new research-marker convention for flagging verify-before-answering points (also checked by `lazy-core.audit`) — and now auto-applies many findings directly (install-managed rule drift, stale template pointers, hardcoded paths, and more) instead of only reporting them.
- New weekly `lazy-core.autocheckup` LLM-tier sanitizer pass backstops stuck drafts and drifted state across plugins, layered on top of each plugin's own deterministic sanitize step.
- New headless `cancel-job` CLI lets a sibling plugin cancel a running expert job across the plugin boundary, mirroring `consume-job`'s stdin/stdout JSON shape, without importing the expert runtime directly.
- New `/lazy-runtime.tick` skill and `runtime-tick` CLI let an operator force one named routine to run immediately, with `--drain`, push-deferral, and a refusal when a live daemon already owns the repo.
- Install no longer offers optional protocols to system routines (those are seeded mandatorily); it now backfills routine keys an older install missed; and install-managed rule/template mirrors are byte-compared and overwritten rather than treated as a hand-merge target.
- New `lazy-core.iterate` skill drives a fix-until-clean loop — audit, fix, repeat — with hard caps on cycle count and repeated findings.
- Routine-spawned commands now run with `GIT_AUTHOR_*` set to the routine's configured author, and loop-detection is scoped per-routine rather than globally.
- Default model tier for the `doc_doctor` role is raised to sonnet on new installs — repairing a broken document structure needs more than haiku.
- `dispatch_job` now folds a routine's declared protocols into every job it queues automatically, so a `command:`-shape routine's plugin binary doesn't have to parse the environment itself.

### 6.2.1 — 2026-08-07 UTC

- `lazy-log.bullets` now always calls out a changed skill / agent / command `description:` as a release note, rather than leaving it to a heuristic that could silently drop it — the description decides what the artifact matches, so a reword is a user-visible change even when nothing else in the artifact does.

### 6.2.0 — 2026-08-07 UTC

- `lazy-core.audit` and `lazy-core.doctor` now judge **command** descriptions alongside skills and agents — a command is routed by its `description:` exactly as a skill is, and every lazycortex-core command got a trigger-first one. Doctor also offers a per-finding rewrite: it proposes the replacement line and edits only that line on confirmation, never in bulk.
- `lazy-log.bullets` no longer drops a repo-wide commit from a plugin's release notes because the subject did not name that plugin — it reads the commit's diff scoped to the plugin being released.
- `lazy-core.doctor` runs the `lazy-obsidian.audit` and `lazy-python.audit` checks it had never been told to run.

### 6.1.0 — 2026-08-06 UTC

- `lazy-core.audit` and `lazy-core.doctor` now flag skill/agent descriptions that describe their mechanism instead of the request that should trigger them, and doctor offers a per-finding rewrite you review and accept inline.
- `lazy-core.doctor` also runs the `lazy-obsidian.audit` and `lazy-python.audit` checks it previously never reached.
- Runtime monitoring gets teeth: error-ledger incidents now export as a `lazycortex_runtime_incidents_total` counter, with new alerts for failing expert jobs, a growing dead-letter queue, and freshly opened incidents, plus a Deferred column on the dashboard.

### 6.0.0 — 2026-08-05 UTC

- **Breaking:** The response envelope now fails closed — a job that omits `outcome` (or sends a malformed response) counts as failed everywhere instead of silently succeeding, and a violated envelope is rejected and retried rather than accepted. Adds a `deferred` outcome for work an expert deliberately postpones without losing its input. Any protocol defining its own status field in place of `outcome` must be rewritten.
- New `lazycortex_runtime_incidents_total` metric and alerts (failing jobs, growing dead-letter queue, fresh incidents) surface failures and parked bundles without anyone having to open the error ledger by hand; the dashboard gains a Deferred column.
- Fixes `Operation not permitted` writes for expert sandboxes reached through a symlink — the sandbox scope now resolves symlinked paths so the allowlist matches what actually gets written to.
- Stale transient inbox bundles are now retried instead of being parked forever.
- Inbox tick cleans up empty harness bookkeeping directories instead of leaving them behind.
- Fixes a metrics-port collision — a daemon that inherited a port via copied config no longer clashes with another daemon already using it; it gets allocated a free port instead.
- Removes false-positive install/audit/preflight warnings about "ambiguous" checkouts that fired on any repo with `external_dirs` configured, even plain local repos that were never file-synced.

### 5.20.4 — 2026-08-03 UTC

- New `lazy-python.code-reviewer` agent gets a default model tier (opus) in the canonical model-tier table, so a fresh install seeds it consistently instead of falling back to the harness default.

### 5.20.3 — 2026-08-02 UTC

- Fixed unbounded log growth on the runtime daemon: metrics scrape requests no longer flood the access log, the daily journal no longer records routine ticks that did nothing, every dated `.logs/` journal (not just the built-in ones) is swept on the retention schedule, and oversized supervisor capture files are trimmed in place instead of growing forever.

### 5.20.2 — 2026-08-01 UTC

- `/lazy-core.install` now catches `.gitignore` rules that only cover a linked external directory as a directory (`Data/`), which can't match the symlink the repair plants — it offers to append the missing anchored line, fixing daemons that halted with `uncommitted_changes` even though `.gitignore` looked complete. `/lazy-core.audit` reports the gap as its own warning instead of lumping it with "not gitignored at all".
- `/lazy-core.install` now derives a daemon-enabled repo's `git` block (`base_branch`, `remote_sync`) from the checkout instead of leaving it `null` — no more repos that silently never push their daemon's commits. `/lazy-core.doctor` and `/lazy-core.audit` gained a matching fix/check for installs that predate this.
- Cleaned up the lazycortex-core troubleshooting page: removed a stray leftover line and simplified the diagnostic flowchart to a top-level router instead of one that had started silently drifting out of sync.

### 5.20.0 — 2026-07-30 UTC

- New `external_dirs` support: declare a working directory that lives outside the repo tree (symlinked in); the daemon diagnoses broken or missing links and repairs them without touching operator content, with on-demand restore/audit.
- Preflight now fails fast when a declared inbox doesn't resolve, and the daemon refuses to run two instances against the same physical inbox — catches misconfiguration before it silently breaks routing.
- Hardened the external-dir path per review: a broken external dir fails its tick cleanly instead of crash-looping and closes its incident on the first clean tick after; declared paths that climb outside the repo are dropped; inbox-ownership reports no longer show invented path suffixes.
- Faster daemon ticks: the repo file walk now runs once via `git ls-files`, the markdown-scan walk is shared across checks, and command dispatch is skipped when the parent directory hasn't changed.
- Fixed doctor check 11b (logging-waiver validation), silently broken since the lazy-log plugin merged into core; install-failure pointers now correctly point to `/lazy-core.install`.
- Incident reports now surface real subprocess stderr/stdout instead of a blank detail, and a stale "git remote unavailable" halt is automatically re-probed and cleared once the remote answers.

### 5.19.1 — 2026-07-29 UTC

- An ordinary commit whose message body spans several paragraphs is no longer refused by the git guard. The guard could not read a message containing a blank line and fell back to denying the command, so the only commit form that worked was the heredoc workaround.
- A failing scheduled routine now records what its command actually printed. Previously the incident detail was blank for the most common failure — a command that simply exited non-zero — which is exactly the case where the message matters.
- A daemon halted because the git remote was briefly unreachable now resumes on its own once the remote answers again. Until now that halt was permanent: nothing re-checked the remote, so a momentary network blip took the runtime down until someone noticed.

### 5.19.0 — 2026-07-28 UTC

- **Breaking:** `lazy-core.git-guard` now defaults to pathspec commits — the git index belongs to you, not the agent. A bare `git commit`, `commit -a`, `git add` with content, `git rm`, and `git mv` are all refused; the agent registers new files with `git add -N` and commits explicit paths (`git commit -- <path> <path>`). Nothing you park in the index can ride along in an agent's commit any more. Roll back to the previous staging-window mutex with `git.pathspec_enabled: false` in `lazy.settings.json`; `git.mutex_enabled` controls the mutex itself.
- Fixed: a single unreachable-remote blip no longer halts the runtime daemon for up to an hour. Remote fetches, pulls, and pushes retry with a 2s/5s/10s backoff first, so a brief outage costs seconds instead of downtime. Real divergence and a push the remote rejected still halt immediately, as before.

### 5.18.1 — 2026-07-26 UTC

- Fixed daemon leaking onto other machines sharing a Dropbox/iCloud/Syncthing-synced checkout: `daemon.run_here` now accepts a list of hostnames, and `/lazy-core.install` tears down any stray daemon it finds on a host not in the list.

### 5.18.0 — 2026-07-26 UTC

- Cancelling an expert job now stops the running headless-Claude process instead of just marking it, and keeps the job bundle on disk as `cancelled` instead of deleting it — forensics survive cancellation, and `list-jobs` reports the new status.
- Fixed the background daemon not restarting itself after a newer version was installed via cache — it used to keep running the old version until manually restarted. Dev-mode now correctly runs the in-repo runner instead of the cached copy. Re-run install to pick up this fix.

### 5.17.1 — 2026-07-25 UTC

- Runtime now tracks per-Expert job metrics — attempts logged to `jobs.jsonl`, new Prometheus counters/histograms for job counts and duration, and a new Expert health table on the dashboard.

### 5.17.0 — 2026-07-23 UTC

- Plugin installs now seed their subagents' model tiers from a single canonical source via a shared helper, instead of each install hand-rolling the lookup. The catalog now covers the diagram, python, and specs agents too, and `lazycortex-core`'s own install seeds every one of its agents (previously only the runtime doctor).

### 5.16.3 — 2026-07-20 UTC

- Error ledger now runs bounded during a crash loop — duplicate events within the same hour are deduped and pruning caps each incident at 200 kept events, preventing multi-GB journals and multi-minute freezes.
- The runtime daemon's runner now refuses to start on Python older than 3.12 (the marketplace floor) with a clear one-line error, instead of crash-looping under an unsupported interpreter.

### 5.16.2 — 2026-07-19 UTC

- Fixed a false-positive nag from the git-guard Stop hook — it now blocks only when your own session left files staged, not when a peer session or a manual terminal `git add` left the shared index non-empty.

### 5.16.1 — 2026-07-16 UTC

- Fixed: chained and flag-form `git commit` invocations (e.g. `git add x && git commit -m "..." && git push`, `git -C dir commit`) are now correctly recognized by the commit-recorder and public-repo secret-scan hooks — previously only bare `git commit` calls were detected, so most real commits were silently dropped from commit history and chained commits could bypass the pre-publish secret scan.
- Fixed: a commit that succeeded inside a chain whose later segment failed (e.g. a rejected `git push`) is no longer lost from the commit feed — on a non-zero exit code the recorder now records when `HEAD` is fresh and not yet recorded, and skips only genuinely failed commits.

### 5.16.0 — 2026-07-15 UTC

- `md-scan` routine `paths` patterns containing `**` now match recursively across any directory depth (e.g. `<root>/**/*.md`) instead of requiring an exact glob per directory; character classes like `[abc]` inside such patterns are treated as literal text, not wildcards.
- New `routine_runs_total` metric counts non-idle routine runs, giving visibility into how often each routine actually fires versus sits idle.

### 5.15.0 — 2026-07-15 UTC

- Install and scaffold-sync steps now detect current vs. diverged mirrored files via deterministic byte-comparison instead of agent judgment, catching drift more reliably.
- Runtime dashboard gains a dirty-tree gauge (surfaces when the daemon silently pauses on uncommitted changes) and per-expert labels on token-spend metrics.
- Fixed: autosetup no longer fails on skills requiring a live session — they're now correctly skipped as live-session-only.

### 5.14.0 — 2026-07-14 UTC

- Fixed the daemon-runner version lookup in `lazy.runtime.sh`: a lexicographic (not version-aware) sort meant any daemon on 5.10+ still resolved back to the stale 5.9.0 cache dir. Run `/lazy-core.install` to re-render the shim and pick up the fix.

### 5.13.0 — 2026-07-12 UTC

- `lazy-core.agent-models` wizard now automatically prunes stale tier entries left behind by deleted agents, in both interactive and non-interactive runs; `lazy-core.autocheckup` treats the prune as a safe auto-fix, while an expert still referencing a deleted agent is still surfaced as a warning, never auto-edited.
- Default `agent_models` tiers updated: planner now defaults to the opus tier, and stale `lazy-review` agent tier entries were removed from the shipped defaults.

### 5.12.0 — 2026-07-12 UTC

- Planner-tier agents now default to Opus instead of the previous lighter tier; stale tier overrides for removed `lazy-review` roles were cleaned up.
- `lazy-core.install` gained a new step to opt a checkout into `/metrics`: allocates a port, writes the setting, and regenerates the host's scrape-targets file.
- Multiple runtime daemons on one host can now expose metrics side by side — sequential port allocation avoids conflicts, and a taken port no longer crash-loops a daemon (it just runs without metrics). New CLI: `daemon-list`, `metrics-alloc-port`, `metrics-scrape-file`.

### 5.11.2 — 2026-07-11 UTC

- Fixed `autosetup`/`autocheckup` reading enabled plugins from the machine-wide registry instead of the target repo's settings — commands run against one project no longer see or install plugins that are only enabled in other projects.
- Fixed the `daemon_halted` Prometheus gauge staying stuck at 1 after a halt cleared — it's now reconciled against on-disk daemon state every iteration, so recovery shows up in Grafana without a manual daemon restart.

### 5.11.1 — 2026-07-10 UTC

- Non-interactive runs (`lazy-core.autosetup`) now auto-apply the curated default model tiers in `lazy-core.agent-models` instead of skipping them as needs-interactive; agents outside the curated defaults table still come back needs-interactive.
- `lazy-guard.allow-mcp` now resolves inferred-scope tool additions and preload-hook list growth non-interactively, as mechanical extensions of prior recorded decisions — reversals, leak removals, and first-time choices still require operator confirmation.

### 5.11.0 — 2026-07-10 UTC

- New `lazy-core.autosetup` and `lazy-core.autocheckup` agents enable non-interactive, cross-project rollout — autosetup runs every applicable `<ns>.install` skill under a no-questions discipline, and autocheckup applies only mechanically safe fixes (mirrors, missing registrations, drifted derived files, unpinned models) after a read-only checkup pass.
- **Breaking:** Daemon-dispatchable agents (the runtime doctor, dispatched experts) must now resolve an explicit model — preflight FAILs with a proposed pin-model fix instead of silently falling back to the operator's CLI default, and unpinned dispatches are logged as an `unpinned_model` incident. The doctor now pulls its model from installer-seeded config (repair via re-running install), the agent-models wizard routes these agents to project scope, and finished doctor bundles no longer block the dedup slot behind errored jobs.
- Fixed a race where a routine timeout killing a job mid-spawn could make the dead-scan mark it DEAD moments before its response landed, leaving it stuck reporting active forever — job classification now uses a grace window before marking DEAD and finalizes orphaned jobs whose response already arrived.

### 5.10.0 — 2026-07-08 UTC

- New `lazycortex-core detect-scope <plugin@marketplace>` subcommand resolves a plugin's install target from where it is actually *enabled* — the project's `enabledPlugins` first, then the user's — falling back to the install record's own `scope` only when neither settings file enables it. Sibling plugin install skills use it so their generated config lands where the plugin is active, not wherever `/plugin install` last ran.

### 5.9.0 — 2026-07-06 UTC

- New `daemon.git.post_push_hook` config lets the runtime daemon run a shell command after every successful push, passing repo/branch/SHA details via env vars; hook failures are isolated and never block a tick.
- Default model-tier config now covers the new `fiction-writer` agent (lazycortex-experts), so tier resolution works out of the box once both plugins are installed.

### 5.8.3 — 2026-07-05 UTC

- New idle-stdout watchdog detects frozen expert-spawn (`claude -p`) runs and kills + retries them instead of hanging the job queue forever, with each stall recorded to the runtime log; retry limit and timeout are tunable via `daemon.stream_idle_timeout_sec` / `daemon.stream_max_retries` (sane defaults, no config required, and a negative retry count no longer breaks the retry loop).

### 5.8.2 — 2026-07-04 UTC

- Expert spawns now skip the ~40s per-Bash-call overhead from core hooks (git-guard, model-router, check-public, settings-guard, commit-recorder) by default — opt individual hooks back in per expert via `hooks.enabled`. Interactive sessions can also silence any hook for themselves with a root `hooks.disabled` block-list.

### 5.8.1 — 2026-07-04 UTC

- Removed the `--bare` minimal-mode option for expert spawns that shipped in 5.8.0; expert spawns now only use the hermetic `--setting-sources project,local` default (and its explicit per-expert opt-in). No change for the default spawn path.

### 5.8.0 — 2026-07-04 UTC

- Expert spawns are now hermetic on settings scope too: by default only project/local settings load (`--setting-sources project,local`), so a stuck user-scope plugin hook can no longer hang a headless expert job the way an interactive-auth MCP server used to. An expert opts back into user-scope settings per entry under `lazy.settings.json[experts]`; `/lazy-runtime.preflight` reports each expert's effective settings scopes.

### 5.7.0 — 2026-07-03 UTC

- Expert spawns now run fully isolated from ambient MCP servers (`--strict-mcp-config`), fixing headless expert jobs that hung on an interactive-auth MCP server's initialization until they timed out. An expert that genuinely needs specific MCP servers declares them via a new per-expert `mcp_config` field under `lazy.settings.json[experts]`; ambient operator servers (`~/.claude.json`, project `.mcp.json`) are no longer inherited.
- New `/lazy-runtime.preflight` skill validates that every routine-dispatched expert is actually launchable — static config checks plus a trivial-prompt launch probe that catches hanging or auth-blocked MCP servers before a job runs — and proposes operator-confirmed fixes.

### 5.6.0 — 2026-07-01 UTC

- Expert spawns now load their sandbox from a daemon-owned `.runtime/sandbox.settings.json` (passed via `--settings`) instead of the session-wide `settings.local.json`, so the interactive session in the same checkout is no longer sandboxed — fixing `git push` over SSH being blocked by the HTTP/HTTPS proxy the sandbox injects.
- Inbox `expert` and `request` routines now pass the input file's path to the expert rather than reading and inlining its content, preventing binary inputs from being corrupted by UTF-8 decoding. Failed jobs are parked as dead-letters whose dedup key blocks re-dispatch until the operator triages; succeeded jobs drain their input automatically.

### 5.5.0 — 2026-06-24 UTC

- Headless daemon installs can now get a login-equivalent environment via two new `daemon.supervisor` options: `login_shell` re-execs the startup shim through `$SHELL -lc` so `.zprofile`/`.zshrc` export `CLAUDE_CODE_OAUTH_TOKEN` and a full `PATH`; `env_files` sources named env files for token-only injection. Both default off — existing installs are unchanged.

### 5.4.0 — 2026-06-14 UTC

- New `lazy-routine.offer-protocols` skill and `lazycortex-core add-protocols` CLI verb discover optional protocol references and interactively offer them during routine setup — `lazy-review.install` and `spec.install` both use it, so operators are prompted to attach relevant protocols (e.g. `markdown-style`, `doc-review-protocol`) at install time rather than wiring them manually after the fact.

### 5.3.0 — 2026-06-10 UTC

- The "run the daemon here?" decision is now correctly **per-checkout**, not per-machine. `daemon.run_here` lives in each working copy's own gitignored local settings, so several checkouts of the same project on one machine each decide independently — the daemon runs only on the checkouts you opted in.
- Supervisor units are named per checkout (`com.lazycortex.runtime.<dir>-<path-hash>`), so two checkouts that share a directory name no longer overwrite each other's launchd / systemd unit. Re-running install migrates a legacy single-name unit when it belongs to the current checkout.
- The two install questions are reworded so they can't be confused: the project-policy gate ("does this project use the daemon at all?") carries no "run / here" wording, while the per-checkout gate ("start the daemon for this checkout now?") owns it.

### 5.2.0 — 2026-06-10 UTC

- Install and setup are now quiet and idempotent. Two remembered daemon gates — project-level `daemon.enabled` and machine-level `daemon.run_here` — replace the old runtime/supervisor confirmations: asked once, then honoured silently on every re-run. Install scope, supervisor kind, and dev-mode are derived rather than asked; rule and template sync follow a 3-case file-sync policy (write/merge silently, prompt only on a genuine conflict, orphans left in place). `lazy-core.setup` drops its run-the-chain confirmation.
- Expert and agent-tier registration no longer waits on the daemon being enabled — they are dispatch-routing config used by interactive flows too, so an enabled plugin always registers them. Expert-class selection is asked only when the experts list is still empty; on a populated list the install completes silently.

### 5.1.0 — 2026-06-02 UTC

- New `lazycortex-core settings-get` and `lazycortex-core settings-set` subcommands let sibling plugins read and write named sections of `lazy.settings.json` from the shell without importing lazycortex-core Python directly.
- Fixed a daemon restart storm: change-detection now compares only the fields shared between the baseline and the current observation, so lazy-loaded imports no longer trigger spurious self-restarts on every iteration.
- Fixed expert-queue starvation: ready jobs are now processed oldest-first across all expert queues instead of alphabetically, so a slower expert no longer blocks jobs that arrived later.

### 5.0.0 — 2026-06-01 UTC

- New error ledger tracks every daemon and job failure as a structured incident — records job deaths, job errors, routine failures, daemon halts, worktree start/finish failures, and doctor triage outcomes, each with a ULID-keyed entry, cause classifier, and resolution state (including `auto_recovered`, `reverted`, `resolved:gone`).
- New `error-record` and `error-list` CLI subcommands on `lazycortex-core` let operators inspect, filter, and close error incidents from the command line; `error-list --since <cursor>` supports incremental polling.
- New `lazycortex-core resume [<repo>]` CLI subcommand clears a daemon halt directly from the terminal; reason-aware — skips the dirty-tree gate for halt causes where a clean tree is not the prerequisite (e.g. `suspected_loop`, `git_pull_diverged`).
- Fixed: the daemon no longer mutates the tracked settings file as a side effect of reading it — `load_section` is now a pure read, eliminating the self-halt loop where every schema bump dirtied the daemon's own tree (Bug 104).
- Fixed: when an agent process exits cleanly (rc=0) but does not write `response.json`, the pump now recovers the response payload from the stream-json stdout transcript, breaking the retry loop that previously re-dispatched the same job indefinitely (Bug 99).
- Fixed: the daemon's loop-detection now keys on the full commit file-set rather than any individual file — a regenerated index committed alongside distinct node edits no longer triggers a false-positive halt.
- Fixed: state.json writes are now atomic — a `runtime_state.update(repo, mutator)` primitive reloads from disk, applies the mutation, and saves, closing a read-modify-write clobber where `dispatch_git` and the main loop overwrote each other's `git_watch` baselines.
- Fixed: worktree `start()` now raises `WorktreeStartError` on a non-zero `git worktree add` exit (e.g. branch or directory collision) instead of silently registering a broken task; the daemon iteration guard wraps the full iteration so any uncaught exception records a `daemon_error` rather than silently crashing.
- Fixed: resolved-and-gone job incidents are now garbage-collected, `resolved:retried_ok` is emitted for clean-DONE jobs that still carried an open incident, and the `lazycortex-review` routine now exits non-zero on error so the daemon's error-ledger emit fires correctly (previously exited 0, suppressing the event).

### 4.0.0 — 2026-05-23 UTC

- **Breaking:** `dispatch_job` redesigned as an atomic primitive — callers no longer pass agent/protocols/git_author; those are derived from `settings.experts[<name>]` inside core. New CLI subcommands `lazycortex-core dispatch-job` and `lazycortex-core collect-job` replace direct Python API calls across plugins.
- **Breaking:** Pump now processes at most one Claude spawn per invocation. Previously all ready jobs in the queue fired in a single tick; now each job lands on its own tick (default cadence 5 s). In-loop retries are removed; transient failures retry on the next tick. Three settings keys removed: `daemon.default_routine_timeout_sec`, `daemon.expert_pump.claude_spawn_timeout_sec`, `daemon.expert_pump.retry_delays_sec` — migrate any customized values to per-routine `timeout_sec` entries.
- **Breaking:** Unified routine-types schema — every routine type now accepts either `command:` or `expert: / request:`. The `agent:` field on md-scan routines is removed; migrate to `expert:` + `request:`.
- **Breaking:** `lazy-recover.dead-jobs` routine renamed to `lazy-runtime.doctor`; CLI subcommand `recover-dead-jobs` renamed to `doctor-tick`. The replacement is a Claude agent that reasons over failure context (request, error output, git status, attempts counter) and decides per case whether to retry, revert-and-retry, or permanently fail.
- New `expert@<repo>` syntax dispatches routines and CLI jobs to a different registered repo. All five routine types (subprocess, inbox, schedule, git, md-scan) support the syntax. The local side writes a `.remote-jobs/` tracker; `list_jobs` and `doctor-tick` surface stuck trackers in triage context. New `lazycortex-core lookup-expert` CLI subcommand validates expert registration in a target repo before dispatch.
- New `lazy.settings.local.json` personal-overlay layer lets each machine supply absolute repo paths and machine-specific config without touching the tracked `lazy.settings.json`. Install sets it up automatically and migrates any required keys.
- New per-routine `priority` key (integer ascending, default 100) lets fast mechanical routines run before slow Claude pumps each tick. New `ignore_halt` flag (default: `false`) allows recovery routines to run while the daemon is halted or the working tree is dirty.
- New `experts.<name>.model` setting overrides which Claude model the pump spawns for a given expert. Omit to inherit the global default.
- Expert spawns now run under `dontAsk` mode with a per-repo filesystem whitelist (worktree + plugin dirs), preventing experts from ranging outside their designated paths.
- Routines' declared `protocols:` list is now correctly forwarded to command-shape subprocess invocations via environment variable. Previously only expert-shape bundles carried protocols; command-shape subprocesses always received the hardcoded default.
- Daemon reliability fixes: halted state no longer busy-loops at 100% CPU; dirty-tree halts clear automatically when the working tree becomes clean; loop-detect halts the daemon when N consecutive recent commits share a single bot author email (configurable via `daemon.loop_detect_threshold`, default 5, set 0 to disable).
- Job queue fixes: dedup key lookup now treats DONE-without-CONSUMED jobs as active, preventing unbounded queue growth when a consumer was broken. md-scan tick no longer aborts on a broken candidate file — per-file errors accumulate and remaining files are processed. New `consume-job` CLI primitive marks a completed job consumed so dispatchers do not re-dispatch stale results.
- Install now automatically removes the legacy `!.memory/` line from `.gitignore` on existing repos; git-guard hook fires on `Stop` and `SubagentStop` events for lock cleanup on session end; md-scan routines use `os.walk` + `fnmatch` instead of `glob.glob`, avoiding mismatches or failures on Python 3.12+.

### 3.2.0 — 2026-05-16 UTC

- The daemon now halts with a specific reason when remote-sync fails during a tick — diverged history raises `git_pull_diverged`, repeated push refusal raises `git_push_failed` — instead of silently continuing in a broken state. `lazy-runtime.recover` gains a `manual-fix` mode that prints reason-specific repair steps and clears the halt block once resolved.
- Duplicate expert jobs dispatched from symlinked repo paths (e.g. macOS Dropbox surface vs. real path) are eliminated: job IDs are now derived from the resolved canonical path. Stale DEAD-marked job slots are renamed out of the way before a fresh dispatch, preventing new jobs from becoming invisible to the pump.
- The daemon supervisor shim accepts a new `--dev-mode` flag; when set, it discovers plugin sources directly from `claude/*/.claude-plugin/plugin.json` in the host repo and injects them before the plugin cache. `lazy-core.install` Step 13 now prompts once whether to enable dev-mode and persists the choice.
- A `projectPath` mismatch encountered during `lazy-core.install` Step 1 is no longer treated as an abort condition — the installer clarifies that this state is recoverable and continues.
- Default model-tier assignments for `lazycortex-experts` agents are now seeded on install; the `lazy-experts.designer` agent is tiered to the Opus model class to match its heavy-reasoning workload.

### 3.1.1 — 2026-05-13 UTC

- `lazy-core.setup` now runs a settings-migration pass (via `lazy_settings.py migrate`) as its first step before installing any plugin; if migration fails, the setup run halts with `aborted-by-migration-failure` rather than proceeding on a stale settings layout.

### 3.1.0 — 2026-05-13 UTC

- **Breaking — `lazycortex-log` absorbed.** The separate `lazycortex-log` plugin is retired and its surface area now ships inside `lazycortex-core`. Consumers must remove `lazycortex-log` from `enabledPlugins`, then re-run `/lazy-core.install` — the install skill migrates the old `lazycortex-log:` settings.json hook entries, drops the absorbed `lazy-log.commit-recorder` hook + `lazy-log.logging` rule into the right places, and bootstraps `.logs/` and `.memory/` directories. The `lazy-log.{clean,distill,recall,timeline,summary,bullets}` skills/agents and the `lazy-log.logging` rule are now plain `lazycortex-core` members — no namespace change in invocation.
- **Per-expert long-term memory subsystem.** New `memory` block ships four skills: `/lazy-memory.mark-persona` opts an expert into the memory pipeline; `/lazy-memory.write` is the only blessed note writer (atomic write + tag-index regen); `/lazy-memory.reflect` dispatches a `kind=reflect` job that synthesises notes from accumulated run logs; `/lazy-memory.index` rebuilds `.memory/.tags/` from frontmatter as a recovery path. Notes live under `.memory/<expert>/` and stay in git. The new `/lazy-memory.reflect-all` CLI verb fans reflect jobs out across every persona-marked expert.
- **Expert aspects + arguments.** Experts now carry two new config-time blocks: `aspects` (composable behavior fragments — the new `persona` aspect is the seed) and `arguments` (named parameters surfaced into the expert prompt). `/lazy-expert.dispatch-job` writes both into per-job `config.json`; the pump renders them alongside the protocol body when spawning the expert. `/lazy-core.audit` Agent D gains three new phases — D8 (aspects), D9 (arguments), D10 (memory hygiene) — and `/lazy-core.optimize` Phase 5.5 prunes stale expert memory directories.
- **Routine `md-scan` type for frontmatter-driven sweeps.** A new routine kind walks markdown files matching a path glob, parses YAML frontmatter via the bundled `frontmatter_parser` primitive, optionally filters on field values, and dispatches a job per matching file. Wizard support lands in `/lazy-routine.register`.
- **Dead-job detection + dispatch deduplication.** The pump now writes a per-job PID file at pickup; the dead-job detector classifies jobs whose owner process has vanished and moves them through a `dead` state. `dispatch_job` accepts an optional `dedup_key` so re-dispatch of in-flight or recently-completed jobs is a no-op rather than a duplicate. New `cleanup_dead_after` settings knob bounds dead-job retention.
- **Per-job `config.json` decouples routines from the pump.** Routines no longer mutate the pump's globals to pass parameters; each dispatched job carries its own `config.json` containing the protocol path, expert config, aspects, and arguments. `PROTOCOL_PATH` and `JOB_DIR` env vars are gone from expert spawn.
- `experts.settings.json` and the `lazy-core.runtime` block are consolidated into the existing `lazy.settings.json` under top-level `experts`, `daemon`, and `routines` keys. The old paths are migrated automatically by `/lazy-core.install`.
- Daemon now passes `--no-optional-locks` to read-only git operations so concurrent terminal `git` commands no longer block on the daemon's `.git/index.lock` lookups.

### 2.1.1 — 2026-05-09 UTC

- Expert subprocess runs now save their full output to `transcript.jsonl` inside the job directory, giving you a post-hoc audit trail whenever an expert behaves unexpectedly. Transcripts are retained for 7 days (the default `cleanup_completed_after` window).

### 2.1.0 — 2026-05-08 UTC

- The runtime daemon no longer clobbers in-progress operator edits: iterations now skip entirely when the working tree is dirty at the start of the cycle, and the halt-on-unexpected-dirt check fires only on paths that became dirty _during_ a routine — not on pre-existing changes from concurrent terminal work.
- Dev-vault daemon startup accepts repeatable `--plugin-dir <path>` flags, and `reference_resolver` now inherits those paths via the `LAZYCORTEX_PLUGIN_DIRS` environment variable — fixing agent and protocol references (e.g. `lazycortex-review:lazy-review.historian`) that previously failed with "plugin not in cache" when the daemon was launched against a local plugin checkout.

### 2.0.1 — 2026-05-08 UTC

- `lazy-core.install` now probes for Python 3.12 at the start of installation and aborts with a homebrew/pyenv upgrade prompt if the floor is not met; runtime glob calls in `reference_resolver.py` and `runtime_daemon.py` are rewritten with `os.walk` to fix a silent failure on Python 3.12.
- `lazy-expert.list-jobs` and `lazy-core.git-status` no longer write a run log when invoked — both are read-only status queries and the log entries were noise with no diagnostic value.
- Fixed: all `lazy-expert.*` skill probes and help docs were pointing at `.claude/experts/` for the expert queue and settings file; the runtime reads from `.experts/` at the repo root. Skills that dispatch or query expert jobs now resolve the correct path.
- `lazy-core.checkup` drops the author-side tool menu (audit, doctor, optimize, pub.status) and runs only `lazy-core.audit` + `lazy-core.doctor` in Phase 1; `lazy-core.doctor`'s budget finding now correctly identifies always-loaded rules by byte contribution rather than mislabeling them as frontmatter violations.
- `lazy-core.skill-writing.md` shipped rule slimmed by 40% (15.8 KB to 9.5 KB, clears WARN threshold); `lazy-core.git` rule's stage-then-commit discipline tightened — plan all edits before any `git add`, run add/pre-commit/commit back-to-back, prefer `mv` over `git mv` for multi-file refactors.

### 2.0.0 — 2026-05-06 UTC

- **Breaking:** All `lazycortex-core` reference files were renamed with type-alignment suffixes (`-schema`, `-contract`, `-protocol`). Consumers using `lazycortex-review` must re-run `/lazy-review.install` or manually update `experts.settings.json`, changing the doc-review resolver key from `lazycortex-review:doc-review` to `lazycortex-review:lazy-review.doc-review-protocol`.
- The `lazy-core.git` rule now enforces a strict stage-then-commit sequence: plan all edits before any `git add`, then issue `git_add` → `/pub.pre-commit` → `git_commit` as a back-to-back triple with no writes in between.

### 1.3.0 — 2026-05-06 UTC

- **Breaking:** The model-routing hook is now registered as `lazy-core.model-router`; the previous name `lazy-core.agent-model-router` no longer exists. Update any local `settings.local.json` entries that reference the old name.
- New `lazy-core.git-guard` hook prevents two Claude sessions from racing on the git index: the first session to call a git tool acquires an exclusive lock; others wait with jitter, detect dead or stale holders, and break the lock automatically. An always-loaded advisory rule (`lazy-core.git`) keeps the mutex protocol in context.
- New `lazy-core.git-status` skill inspects the guard lock and git state without touching the index; `lazy-core.git-unlock` provides a one-step confirmed manual break when the lock is stuck.
- The runtime dispatcher now supports three routine trigger types — `inbox` (watches a drop folder), `schedule` (cron-style interval), and `git` (fires on `new_commits`, `new_files`, or other git events) — replacing the single polling loop with type-aware dispatch.
- The runtime daemon now halts on an uncommitted working tree (both daemon-wide and per-job), preventing expert runs from dirtying the tree without checkpointing. An expert runtime contract is injected into every job so experts know the halt rules.
- New `lazy-runtime.recover` skill restarts a crashed or stalled daemon without manual process management.
- `lazy-routine.register` wizard is now type-aware: it prompts for routine type and configures the correct trigger fields instead of emitting a generic skeleton.
- Opt-in runtime metrics: token usage is now captured per expert job from `claude -p` output; the metrics module uses stdlib only (no extra dependencies); the log directory has file-count retention.
- New `lazy-core.hook-writing` authoring rule and shell hook template give contributors a structured starting point for `PreToolUse`/`PostToolUse` hooks, including the no-foreign-staged constraint.
- `lazy-core.skill-writing` and `lazy-core.agent-writing` authoring guides now codify the no-dirty-working-tree constraint. `lazy-core.audit` gained an Agent B check that flags files written in a session without a subsequent commit.
- New `lazy-core.reference-writing` rule and three Markdown templates (protocol, schema, contract) for documenting plugin reference artifacts.
- Help documentation overhauled: 13 per-skill walkthroughs replaced by 6 topic blocks (install-and-audit, guardian, runtime, experts, agent-models, git-coordination) and 4 focused walkthroughs (setup-runtime, setup-routine, setup-expert, make-repo-public), each with flow or sequence diagrams.
- `lazy-core.install` no longer runs runtime daemon setup steps when installing a non-runtime plugin scope, preventing unintended side effects during scoped installs.

### 0.6.4 — 2026-05-03 UTC

- **New expert runtime system.** Four new `lazy-expert.*` skills (`lazy-expert.dispatch-job`, `lazy-expert.collect-job`, `lazy-expert.list-jobs`, `lazy-expert.cancel-job`) let you submit work to background expert agents and retrieve results. Two new `lazy-routine.*` skills (`lazy-routine.register`, `lazy-routine.unregister`) manage the routines the daemon runs on each iteration.
- **Serial runtime daemon ships with the plugin.** A per-repo daemon runs registered routines one at a time, syncs the repo with git at each iteration boundary, and writes structured logs under `.logs/lazy-core/runtime/`. launchd (macOS) and systemd (Linux) supervisor templates are included so the daemon can run as a background service.
- **`lazy-core.install` bootstraps the runtime.** Re-running `lazy-core.install` now creates the daemon shim, offers supervisor setup, and walks the expert-system configuration wizard.
- **`lazy-core.audit` and `lazy-core.doctor` cover the runtime.** `lazy-core.audit` gained expert-runtime and daemon health checks; `lazy-core.doctor` gained targeted fix offers for runtime issues and a corrected root-version check.
- **Breaking: CLI subcommand and supervisor units renamed `loop` → `runtime`.** Invoke the daemon CLI as `lazycortex-core runtime …` (was `loop`). Supervisor unit names updated to `com.lazycortex.runtime.*`. Re-run `lazy-core.install` to land updated units. Skills `lazy-core.routine-register` / `lazy-core.routine-unregister` are now `lazy-routine.register` / `lazy-routine.unregister`. The `lazy-core.loop` settings key auto-migrates to `lazy-core.runtime` on first read — no manual edit needed.
- **Breaking: runtime shim relocated.** The per-repo daemon shim moved from `<repo>/.experts/run.sh` to `<repo>/.claude/bin/lazy.runtime.sh`; the job queue moved from `.claude/experts/.jobs/` to `.experts/.jobs/`. Re-run `lazy-core.install` to land the new paths. Supervisor units now reference the shim directly and survive `/plugin update` without re-rendering.
- **Runtime daemon stabilized.** Fixed 9 bugs found during live testing: pump invocation now passes `-p` and `--permission-mode bypassPermissions`; `unregister_routine()` refuses to remove the protected `lazy-expert.pump` routine; git `pull`/`push` now pass `origin <branch>` explicitly so they work on branches without upstream tracking. Also fixed routine-command and reference-resolver cache resolution, both of which previously skipped the version directory and could silently resolve the wrong binary.
- **`lazy.settings.json` hook no longer writes on every read.** The `load_section` helper now tracks a dirty flag and skips the atomic write when nothing changed, eliminating spurious file writes on every pre-tool-use hook invocation. The config tier value `"inherit"` is renamed to `"default"` in `lazy.settings.json`; a per-section `_version` migration ladder auto-upgrades settings on read for this and future schema changes. Malformed settings now emit a one-line diagnostic instead of failing silently.

### 0.3.0 — 2026-04-30 UTC

- `lazy-core.audit` now warns when help-doc chapters are missing (scenarios without a walkthrough) or stale (source skills updated since the chapter's `last_regen` timestamp).
- `lazy-core.agent-models` ships default tiers for lazycortex-review agents, removing the need for manual configuration after enabling that plugin.

### 0.2.49 — 2026-04-28

- `default-tiers.json` is now the single source of truth for per-agent model tiers. The previous `lazy.settings.recommended.md` rule duplicated each plugin's tier block; it has been rewritten as a schema-only document (group definitions, floor cap, tier-choice heuristic, pointers to the canonical JSON). `/lazy-core.install`, `/lazy-log.install`, and `/lazy-obsidian.install` now read tier seeds from `default-tiers.json` at runtime via the cross-plugin cache (`~/.claude/plugins/cache/lazycortex/lazycortex-core/...`) and fail fast if the SOT is missing — no more hardcoded tables to drift.
- Tier flips in `default-tiers.json`: `statusline-setup` haiku → inherit (cheap built-in should not be pinned), `lazy-log.distill` haiku → sonnet, `lazy-log.summary` opus → sonnet. New canonical entries: `lazy-log.bullets` = sonnet (release-block drafting), plus explicit tiers for `superpowers:code-reviewer`, `claude-code-guide`, `memory.optimise`, and `plugin.extractor`.
- `claude/lazycortex-core/references/scaffold-registry.md` renamed to `lazy-core.scaffold-registry.md` so the filename matches the dot-namespace convention already used by its siblings (`lazy-core.parallel-scan.md`, `lazy-core.setup-phases.md`) and the existing log directory. The pointer in `lazy-core.scaffold.md` was updated.

### 0.2.47 — 2026-04-28

- `lazy-core.scaffold` reshaped into a cross-plugin **registry**: a single always-loaded fenced YAML block keyed by plugin directory name (`<plugin-dir>: → template-path → [globs]`). Each plugin owns exactly one top-level key and mutates only that key during install; the reserved `_local:` key carries customer-authored entries and is never touched by install skills. Replaces the previous "every plugin needs its own scaffold" pattern. Structural-keys shape was chosen so ownership is data-level (no comment markers, no out-of-band annotations) and so other plugins' keys survive any install/uninstall cycle byte-for-byte.
- `lazy-core.rule-writing § 3` ("No large code blocks") gains an explicit exemption for fenced data blocks (`yaml`, `json`, `toml`) that are the rule's primary payload — the 10-line cap was written for embedded runnable templates and should not block a registry/schema rule from publishing its content. `lazy-core.audit` rule-writing-compliance check 5 now honors the exemption.
- Template paths in the registry are consumer-relative (`.claude/templates/core/...`) — once the rule is copied into the consumer's `.claude/rules/`, plugin-root expansion no longer applies. Plugins copy their templates into `.claude/templates/<group>/` during install and point their registry entries at the local copies; customers can edit those copies freely.
- Each `lazy-core.*-writing` rule's `paths:` now also covers its own template path under `.claude/templates/core/`, so reading a template at create-time auto-loads the matching authoring contract — the chain (always-loaded scaffold → Read template → path-scoped contract loads) closes without taxing every turn.
- `lazy-core.rule-writing § 1.2` rewrites the `paths:` shape clause: the inline-array form `paths: ["a", "b"]` is **silently ignored by the Claude Code loader** (rules don't fire, no error). Block-list (`- "<glob>"` per line) is the only form that loads. Audit detection unchanged; doc text now matches runtime behaviour.
- Plugin rules `lazy-core.skill-writing`, `lazy-core.agent-writing`, `lazy-core.setup-phases`, and `lazy-diagram.authoring` migrated from inline-array `paths:` to canonical block-list — they were silently not loading at runtime before this fix.
- `/lazy-core.install` gains Step 4 ("Sync authoring templates"): copies `<installPath>/templates/core/*` into `<consumerScope>/templates/core/`, per-template New / Unchanged / Drift handling with diff-shown overwrite prompts. Step list grew from 7 to 8; existing steps renumbered.
- New `claude/lazycortex-core/references/scaffold-registry.md` documents the registry contract end-to-end: schema, plain-scalar policy, install-skill responsibilities (upsert own key, never touch `_local` or other plugins' keys), and `lazy-core.audit` validation hooks (single fenced YAML block, parses valid, no orphan plugin keys). Other plugins' install skills read this when they need to register Class A authoring-contract templates.
- Authoring-notes block in core templates (`{rule,skill,agent,command}-template.md`) renamed from "delete before shipping" to "delete before saving" — there is no shipping step; the file is just `Write`-saved.
- Frontmatter on `lazy-core.scaffold` slimmed to one-line `description:` + terse `always_loaded:` (matching `lazy-core.hygiene` / `lazy-guard.security` shape) — every byte counts in always-loaded context.

### 0.2.46 — 2026-04-28

- New `lazy-core.scaffold` always-loaded index points new artifact creations at copy-pasteable templates under `${CLAUDE_PLUGIN_ROOT}/templates/core/{rule,skill,agent}-template.md`. Closes the create-time gap where path-scoped authoring rules (`lazy-core.{rule,skill,agent}-writing`) only fire on `Read` of an existing matching file — now Claude composing a brand-new rule/skill/agent has a structural pointer to the contract before writing the first line.
- Four new templates under `claude/lazycortex-core/templates/core/`: `rule-template.md` carries canonical block-list `paths:` and the rule-writing clause skeleton; `skill-template.md` carries the Execution-Discipline preamble and phase scaffolding; `agent-template.md` carries the single-response model contract and structured-report block; `command-template.md` carries the multi-phase coordinator shape with an alternative verbatim-output (help-style) shape documented in authoring notes. Each authoring rule (`lazy-core.{rule,skill,agent}-writing`) now opens with a `**Template:**` pointer at the canonical path so the Read-time path also surfaces the link.
- `/lazy-core.audit` rule-writing compliance gains check 9: authoring contracts (`*.writing.md` filenames, or bodies with an "authoring" `## ` heading) WARN when they don't reference a template path under `<plugin>/templates/`. Files matching `**/templates/**/*-template.md` are excluded from all rule-writing checks (skeletons, not rules).
- `/lazy-core.doctor` Phase 4 offers a two-step templated fix for the new WARN: copy the base template to `<plugin>/templates/<group>/<derived-name>-template.md` and prepend a `**Template:**` pointer to the rule body, both shown as a diff before any write.

### 0.2.39 — 2026-04-26

- New `/lazy-core.setup` meta-installer brings the current project up-to-date with every enabled plugin's install + post-install configurator chain in a single run. Discovery is convention-based: any `<namespace>.install` skill in an enabled plugin participates automatically, and any skill that opts in via `lazy_setup_phase:` frontmatter (e.g. `lazy-guard.allow-mcp`, `lazy-core.agent-models`) joins the plan in the right phase (pre-install → per-plugin → post-install) without an edit to the meta-installer. Use after `/plugin update`, on a fresh clone, or after enabling a new plugin. Idempotent. Optional `--dry-run` previews the plan without executing.
- New `lazy-core.setup-phases` rule documents the `lazy_setup_phase:` frontmatter contract — allowed values, ordering, and the anti-pattern for skills already chained from inside another install flow (so they don't double-run).
- `/lazy-core.audit` Agent B gains a fourth skill-writing check: WARNs when a `SKILL.md` declares `lazy_setup_phase:` with a value outside `{pre-install, per-plugin, post-install}`.

### 0.2.38 — 2026-04-26

- New `/lazy-core.checkup` unified read-only health command that orchestrates every audit/doctor skill this repo ships (`lazy-core.audit`, `lazy-core.doctor`, `tool.audit`, `tool.doctor`), merges findings into a per-plugin table, and prompts for which mutating fix-flow to run next (`lazy-core.optimize`, `tool.optimize`, doctor fix loops, or `pub.status`). Gracefully handles consumer-only repos by probing for author-side skills before invoking them.
- **Fix:** `/lazy-core.doctor`'s destructive-command guard now explicitly excludes `mcp__git__git_commit` from the `ask` bucket, preventing future drift. Doctor agents had been extending the `ask` bucket by analogy and misclassifying git-commit; the exclusion is now locked down in code.

### 0.2.34 — 2026-04-24

- `/lazy-core.agent-models` is now batch-mode: three grouped prompts (curated defaults / system + other plugins / project agents) each let you accept-all, review one-by-one, mass-set every entry in the batch to `inherit`, or skip the batch — instead of one prompt per agent. The per-agent picker (now only fired when you explicitly choose "review each individually") offers four choices: suggested tier / `inherit` / next-closest tier / skip — restoring the previously-missing `inherit` option that the prior six-option layout dropped.
- New canonical-tier template at `claude/lazycortex-core/skills/lazy-core.agent-models/default-tiers.json` records the recommended tier per known dispatch string — built-ins (`Explore=haiku`, `Plan=opus`, `general-purpose=inherit`, `statusline-setup=haiku`), LazyCortex agents (`lazy-log.summary=opus`, `lazy-log.distill=haiku`, `lazy-log.recall=sonnet`, `lazy-log.timeline=haiku`, `obsidian.gen-tag-pages=sonnet`), and `superpowers:code-reviewer=opus`. The wizard's first batch is built from this template, so accepting it routes ~10 agents in one prompt.
- New `lazy-core.agent-writing § 8`: when creating a new agent in a repo where `lazy.settings.json` exists, the author MUST register its model tier (consult `default-tiers.json` first, heuristic fallback) — and promote canonical defaults back to the template when the dispatch is one every install should get. `lazy-core.audit` Agent B coverage extended to enforce.

### 0.2.32 — 2026-04-24

- New `/lazy-core.agent-models` standalone wizard for assigning per-agent model tiers (`haiku` / `sonnet` / `opus` / `inherit`) without paying for the full `/lazy-core.optimize` pipeline. `--scope=auto` (default) routes each entry to its structurally-correct file: `_user.*` and `_builtin.*` go global, `_project.*` goes project, plugin-domain groups follow the plugin's install scope. `--scope=project|global` overrides; `--dry-run` previews. A single run can write to both global and project `lazy.settings.json` files. `/lazy-core.optimize` Phase 7 now delegates here.
- `/lazy-core.install` per-rule prompts now surface each rule's `description:` from frontmatter as **Purpose:** so you can decide install / overwrite / delete on a New, Drift, or Orphan rule without remembering what the file does. Drift prompts show the full diff inline with What-changed and Why-you-are-seeing-this framing; orphan prompts explain that the plugin no longer ships the rule. Step 5 (`lazy.settings.json` seed) now prints scope, structure, auto-routing, and precedence context above the permission prompt.
- Stripped narrative padding from the `lazy-guard.security` rule — removed a glob-syntax tutorial and a `claude/**` example that was triggering cosmetic drift on every consumer install of the rule and bloating an always-loaded file.

### 0.2.30 — 2026-04-24

- New `lazy-core.agent-model-router` PreToolUse hook routes every `Agent` dispatch to a configured model (`haiku` / `sonnet` / `opus` / `inherit`) via a shared `.claude/lazy.settings.json`. Agents that ship with `model: inherit` can now be cheap-by-default per project without plugins having to hardcode a tier. Set `LAZY_AGENT_MODEL_FLOOR=haiku|sonnet|opus` for a session-wide cap (wins over caller-supplied `model`). Config uses a grouped schema: `_builtin` (Explore, Plan, general-purpose), `_user` (`~/.claude/agents/*.md`), `_project` (`./.claude/agents/*.md`), and per-vendor domains for installed plugins.
- `/lazy-core.install` now seeds `.claude/lazy.settings.json` with defaults for the three built-in dispatch names (`Explore`→haiku, `Plan`→opus, `general-purpose`→inherit) plus empty `_user` / `_project` slots for `/lazy-core.optimize` to fill.
- `/lazy-core.audit` and `/lazy-core.doctor` gain a **Model routing** section: merged-with-provenance view across project + global scopes, orphan/gap detection, invalid-value reporting, env-var status, and a WARN when no `lazy.settings.json` is found at either scope.
- `/lazy-core.optimize` gains a Phase 7 wizard: enumerates every dispatchable agent (built-ins, user-authored, project-authored, plugin-shipped) and fires one `AskUserQuestion` per missing entry — heuristic-driven default tier, or pick haiku/sonnet/opus/inherit/skip. When the config is missing entirely, the wizard first offers to create it (project / global / skip).
- New `lazy.settings.recommended.md` reference doc with copy-paste entries for well-known third-party agents (superpowers, claude-code-guide, statusline-setup, etc.).
- **Rule reorganization:** the authoring-contract rule was split three ways — `lazy-core.skill-writing` (scoped to `.claude/skills/**` and `.claude/commands/**`), `lazy-core.agent-writing` (`.claude/agents/**`), and `lazy-core.rule-writing` (`.claude/rules/**`). Each scope is loaded only when editing the matching artifact type, so authoring a skill no longer drags the agent-frontmatter contract into context (and vice versa). Re-run `/lazy-core.install` to pick up the new rule files.

### 0.2.28 — 2026-04-24

- (Internal release catch-up; no user-facing changes since 0.2.13 — these autobumps accumulated during development. See `docs/changelog.md` for commit-level detail.)

### 0.2.13 — 2026-04-21

- `/lazy-core.optimize` now ships the Phase 2.5 LLM-readability audit: it scans rules, skills, agents, commands, and references for human-oriented constructs (decision-logic tables, narrative preamble, restated cross-references, decorative markers, long explanatory prose) with per-finding Apply / Skip / Waive prompts. Waivers share `lazy-core.doctor`'s `doctor.waivers/` store under the `llm-readability.*` check_id namespace so suppressions carry across both skills.
- `/lazy-core.doctor` gains a permanent WARN-waiver system so reviewed findings can be suppressed across runs. Waivers live in file-based auto-memory by default (reviewable, version-controlled) with a memory-MCP fallback as opt-in; the MCP server name is discovered from the environment rather than hardcoded. Also demotes two "filename lacks dot separator" checks from FAIL to WARN.
- `/lazy-guard.allow-mcp` now infers scope automatically when existing `mcp__<server>__*` entries already pin the server to one scope (global vs. project), eliminating the redundant "which scope?" prompt in the common case. The prompt still appears for first-time server registration or when entries are split across both scopes.

### 0.2.12 — 2026-04-19

- `/lazy-core.doctor` Phase 2.5 no longer WARNs on plugins with unrecorded versions — neither `installed_plugins.json` entries showing `"unknown"` nor marketplace manifests without a `version` field (e.g. GCS-distributed tarballs). Reinstalling doesn't change the manifest format, so the finding was noise. The comparison is now skipped silently when either side lacks a comparable version, and the Phase 2.6 outdated-plugins set is narrowed to match.
- The standalone `no-hardcoded-dynamic-content` rule was folded into `lazy-core.hygiene` as a new "Dynamic content in agents/skills" section — one less always-loaded rule file for consumers. The old file had no dot-namespace prefix and was orphaned; `/lazy-core.install` will prompt to remove it on the next run.

### 0.2.11 — 2026-04-19

- `/lazy-core.doctor` now tracks an **always-loaded context budget**: the summed byte size of `CLAUDE.md` + every rule file without a `paths:` scope. WARN over 20 KB, FAIL over 40 KB. The finding lists per-file sizes largest-first so you can see what's costing tokens on every turn.
- New WARN in `/lazy-core.doctor` for rule files whose frontmatter has neither a `paths:` folder scope nor an `always_loaded: <one-line reason>` waiver. Every unscoped rule without a waiver burns tokens on every turn for every user — the waiver makes the intent explicit. The plugin-shipped `lazy-core.hygiene` and `lazy-guard.security` rules now carry the waiver.
- `/lazy-core.doctor` detects **MCP permission entries with wildcards** (`*`, `?`, `{…}`) and flags them as silent no-ops. Claude Code matches MCP permissions as exact strings, so `mcp__github__*` never matches — the allow/ask never takes effect and every call falls through to the per-call prompt. Fix points at `/lazy-guard.allow-mcp <server>` which enumerates concrete names.
- `/lazy-core.doctor` now distinguishes **local-tool mode** (this repo authors plugins under `claude/**`) from **release mode** (consumer repos). In release mode, if a plugin is outdated per the marketplace-version check, content-level findings on its owned rule files are suppressed — upgrade the plugin first, then re-run to surface any remaining issues. A per-plugin INFO line reports the suppression count.
- `/lazy-core.doctor` trims several never-firing or low-signal checks (Meta-rule mandatory, missing model field, `.claude` allowed-set whitelist, medium-risk-pinned, project `CLAUDE.md` missing, and a handful of others) so the report stays focused on real hygiene issues. Broken-artifact-reference and hook-imports checks are reformulated to reduce false positives.
- `/lazy-core.optimize` thresholds now match the doctor's summed-budget WARN/FAIL so running both in sequence produces consistent verdicts.
- The plugin-shipped `lazy-core.hygiene` and `lazy-guard.security` rule files were slimmed (Meta-rule sections removed, prose compressed) to fit well under the per-file cap with the waiver line added.

### 0.2.9 — 2026-04-19

- **Breaking:** `/lazy-guard.allow-mcp` now uses a 3-bucket classifier. Safe/reversible tools go into `permissions.allow` (no prompt), truly destructive tools go into `permissions.ask` (always prompt), and medium-risk tools stay out of both lists so Claude Code prompts once per call and you decide each time. Default write target flipped to `settings.local.json` (gitignored) so personal permission choices don't leak to teammates through tracked settings. For globally-defined MCP servers the skill asks whether to register at global or project scope. Phase 6.5 strips leaked `mcp__*` entries from the paired tracked `settings.json`.
- `/lazy-core.doctor` now flags per-tool permissions sitting in tracked `settings.json` as leakage and offers an in-place migration to the paired `settings.local.json`. Its MCP hygiene check switched to the same 3-bucket logic — flags destructive tools mis-pinned in `allow`, flags medium-risk tools pinned into either list, and no longer warns about "missing" tools (since `skip` is a valid choice).
- New Phase 2.5 in `/lazy-core.doctor` verifies installed plugins are at the latest marketplace version. Reads `installed_plugins.json`, refreshes each referenced marketplace with a 5s `git fetch` timeout, and WARNs on outdated or unrecorded installs. Transient refresh failures surface as non-blocking INFO.
- The `lazy-core.hygiene` rule's settings-split policy now applies uniformly at both `~/.claude/` and project `.claude/` scopes: tracked `settings.json` owns only enablement flags (`enabledPlugins`, hooks, env, model, statusLine, marketplace registrations) while gitignored `settings.local.json` owns the entire `permissions` block plus machine-specific paths. The `lazy-guard.settings` PreToolUse hook dropped its obsolete "global `settings.local.json` must stay empty" block and now emits a non-blocking warning when per-tool permissions are added to tracked `settings.json`, nudging the edit toward the paired local file.

### 0.2.5 — 2026-04-19

- **Breaking:** `/lazy-guard.allow-mcp` no longer silently allows every tool of an MCP server. It now classifies each `mcp__<server>__*` tool and splits the entries between `permissions.allow` (read-only — get/list/search/recall/…) and `permissions.ask` (destructive — create/update/delete/write/commit/push/retain/…). Ambiguous tools default to `ask` for safety. Re-running the skill after a previous "allow everything" run will **promote** destructive tools from `allow` to `ask`; the Phase 7 report shows `→ allow`, `→ ask`, and `allow→ask` counts so the promotions are explicit.
- `/lazy-guard.allow-mcp` now also strips redundant `mcp__*` entries from `./.claude/settings.local.json` after writing the same entries to the project-tracked `settings.json`. No more stale duplicates accumulating from one-off click-through approvals.
- `/lazy-core.doctor` gains an MCP permissions completeness scan: for every enabled MCP server, it WARNs when a runtime tool is missing from both `permissions.allow` and `permissions.ask`, and WARNs again when a destructive tool is mis-placed in `allow` instead of `ask`. Both findings point at `/lazy-guard.allow-mcp <server>` for the fix.

### 0.2.3 — 2026-04-19

- `/lazy-core.doctor` now cross-references installed rules in `.claude/rules/` against the source files in each owning plugin. Drift (byte-level mismatch) and orphans (namespaced rules the plugin no longer ships) are flagged as WARN and point you at `/<namespace>.install` for reconciliation. Missing rules are intentionally not flagged — the install skill's per-rule prompt lets you skip them deliberately.
- `/lazy-core.install` now asks per rule on install (accept / skip) instead of silently copying every template, shows a diff on drift, and offers to delete orphaned `lazy-core.*` / `lazy-guard.*` rules left over from older plugin versions.
- The coordinator-pattern reference (`lazy-core.parallel-scan`) no longer loads as a rule — it moved under `references/` and is read on-demand by scan skills at dispatch time, shrinking the always-loaded rule set to `lazy-core.hygiene` + `lazy-guard.security`.

### 0.2.2 — 2026-04-18

- New **B4 Author identity in manifests** check in `/lazy-guard.check-public` flags literal author name/email in tracked package manifests (`plugin.json`, `package.json`, `pyproject.toml`, `Cargo.toml`, `CITATION.cff`, `README*.md`) and auto-waives matches equal to a new `public_author` block in `.guard-waivers.json`. Setting `public_author` records the approved public identity for a repo so every scan — and every collaborator — sees the same answer without scattering per-match waivers.
- `/lazy-core.doctor` now reads `~/.claude/plugins/installed_plugins.json`, checks each installed plugin's declared dependencies against the actual install set, and WARNs when a required sibling plugin isn't installed.
- `/lazy-core.doctor`'s meta-rule WARN is now scoped — it only fires on rules that actually benefit from a `## Meta-rule` section (size > 3 KB, a paired `<namespace>.config.md` agent, or reference-style structure). Pure-constraint rules under those thresholds no longer produce spurious findings.
- Shipped rules (`lazy-core.hygiene`, `lazy-core.parallel-scan`, `lazy-guard.security`) each carry a one-line `## Meta-rule` section for consistency.

### 0.2.1 — 2026-04-18

- `/lazy-core.install` now installs every rule file shipped by the plugin, discovered via glob. Previously only `lazy-core.hygiene` and `lazy-guard.security` were copied, so new rule files added upstream silently never reached the target project.
- Heavy scan skills (`lazy-core.audit`, `lazy-core.doctor`, `lazy-core.optimize`, `lazy-guard.check-public`) now dispatch parallel Explore subagents internally — scans run faster and consume less main-thread context. User-visible output and interaction are unchanged.
- New `lazy-core.parallel-scan` rule documents the coordinator pattern shared by the refactored scan skills.

### 0.2.0 — 2026-04-17

- New `/lazy-core.help` slash command prints the plugin's purpose and a one-line summary of every skill it ships. Output is verbatim — no tool calls, no log write.

### 0.1.0 — 2026-04-17

- Initial release.
- **Context management** — `lazy-core.audit`, `lazy-core.doctor`, `lazy-core.optimize` measure and slim what Claude Code loads at startup.
- **Security** — `lazy-guard.check-public` scans for leaked secrets, PII, and local paths; `lazy-repo.mark-public` walks a repo through the full public-release flow; a pre-commit hook blocks new leaks.
- **Permissions** — `lazy-guard.allow-mcp` allows every tool of an MCP server in one step, routed to the settings file at the matching scope.
- **Settings protection** — `lazy-guard.settings` hook blocks dangerous edits to `settings.json` / `settings.local.json`.
- **Install** — `lazy-core.install` drops the hygiene and security rule templates into the target project.

## lazycortex-log

### 0.4.0 — 2026-05-08 UTC

- Skills, agents, and commands can now opt out of run logging by declaring `logging-waiver: "<reason>"` in their frontmatter. Empty or boolean values (`true`, `yes`) are rejected; ephemeral subagents dispatched by a coordinator are exempt by class without per-file declarations.
- `lazy-log.audit` now FAILs on malformed `logging-waiver` values and surfaces a "Waiver candidates" section in its report — listing artifacts that should declare a waiver (or have a suspicious one) so you can apply or fix them interactively.
- `lazy-log.install` gains a Step 7 waiver-candidate scan that walks through every installed skill, agent, and command and prompts you to add `logging-waiver:` to any that qualify; pass `--no-scan` to skip.
- `lazy-log.clean` now classifies log folders whose artifact has since been waivered into a dedicated `waivered` bucket and prompts per-folder with the waiver reason, offering delete / distill-then-delete / leave / delete-all-waivered options before moving on to other orphans.

### 0.3.12 — 2026-05-06 UTC

- The `/lazy-log.help` command now surfaces a complete help tree: six topic chapters (install & audit, change history, changelog, housekeeping, troubleshooting, FAQ) plus a `cut-a-release` walkthrough.

### 0.3.5 — 2026-04-28

- New `lazy-log.bullets` agent — converts one plugin's commit range into a user-facing release block (filters internal/refactor/chore commits, rewrites the rest as outcome-led bullets grouped by scope). Dispatched at sonnet tier from `pub.publish` Step 1 so the heavy rewriting doesn't consume opus tokens in the parent session.
- **Fix:** `lazy-log.distill` Stop-hook gate is now per-session — it scans the current session's own transcript for a `git commit` tool call before invoking the distill agent, instead of comparing `.logs/commits.jsonl` mtime (which was shared across all concurrent sessions in the repo and could fire false-positive nudges, including from a Dropbox-sync mtime bump). The standalone `lazy-log.distill-trigger` hook is gone; the replacement lives inside the plugin's `Stop` hook config. The `.logs/.distill-trigger-last-mtime` marker is also gone — no shared state remains.
- **Fix:** `lazy-log.distill` agent's `tools:` allowlist now includes `TaskCreate`. Previously the agent fell back to writing its 7-step checklist into `/tmp/tasks.txt` via Bash heredoc, popping a permission prompt on every distill run.
- The distilled prose changelog moved from `docs/changelog.md` → `.logs/changelog.md`, joining the raw commit log and run logs as a per-contributor local artifact under `.logs/`. `lazy-log.install` migrates the existing `docs/changelog.md` to the new path automatically on next run.
- Per-agent model-tier defaults moved out of `lazy-log.install` into the central `default-tiers.json` shipped by `lazycortex-core` (read at install time from the cross-plugin cache, fail-fast if missing). Tier flips: `lazy-log.distill` haiku → sonnet, `lazy-log.summary` opus → sonnet; new `lazy-log.bullets` entry added at sonnet.

### 0.3.1 — 2026-04-26

- New `/lazy-log.clean` skill — interactive housekeeping for `./.logs/claude/`. It classifies every subdirectory against the live set of canonical skills, agents, and commands; surfaces orphans (renamed skills, anonymous subagent runs); and offers per-orphan choices (merge, distill-to-memory, delete, leave) with anonymous subagent clusters batched by pattern so a folder of 25 `task-N` runs becomes one prompt instead of 25. Read-first — every action waits for explicit approval; nothing is mutated until you confirm. Re-run `/lazy-log.install` after upgrade to register the new skill.
- **Fix:** `lazy-log.distill-trigger` Stop hook now stays silent on first run. When `.logs/.distill-trigger-last-mtime` didn't exist (fresh checkout, first install, or never-distilled repo), the hook's gate trivially passed and it fired regardless of whether commits were actually recorded. Bootstrap now writes the current `commits.jsonl` mtime as the baseline and exits silently; only real future advances trigger the distill nudge.

### 0.2.12 — 2026-04-26

- The `lazy-log.distill-trigger` Stop hook no longer fires on every turn — it now activates only on turns where a commit was actually recorded. Two gates must both pass: `.logs/commits.jsonl` mtime advanced this turn, and pending commits exist beyond the `last-distilled-sha` marker. No-commit turns are silent, killing the per-turn distill noise that hit dev-heavy repos hardest. Commits made outside Claude (terminal, cron) don't trip the hook — invoke the distill agent manually to catch up. The mtime is tracked in `.logs/.distill-trigger-last-mtime` (gitignored under `.logs/`).

### 0.2.11 — 2026-04-24

- (No user-facing changes; version autobumped during a publish-state reconciliation commit. See `docs/changelog.md` for commit-level detail.)

### 0.2.10 — 2026-04-24

- `/lazy-log.install` per-rule prompts now surface each rule's `description:` from frontmatter as **Purpose:** so you can install / overwrite / delete a rule on first sight, without remembering what the file does. Drift prompts show the full diff inline with What-changed framing; orphan prompts explain that the plugin no longer ships the rule. Same UX as the polished `/lazy-core.install`.

### 0.2.9 — 2026-04-24

- New `lazy-log.distill-trigger` Stop hook: at session end, compares `.logs/commits.jsonl` against the `last-distilled-sha` marker in `docs/changelog.md` and, when commits are pending, asks Claude to run `lazycortex-log:lazy-log.distill` before the turn ends. Loop-safe via `stop_hook_active`. You no longer need to remember to run distill manually.
- The `lazy-log.logging` rule's "distill after commits (MANDATORY)" section was rewritten to describe the Stop-hook-driven flow. The hard-skip override ("user says don't distill") still applies.
- `/lazy-log.install` seeds four routing entries into `.claude/lazy.settings.json` under the shared `lazycortex` domain group — `lazy-log.distill` and `lazy-log.timeline` default to `haiku` (mechanical rewriters); `lazy-log.recall` and `lazy-log.summary` default to `sonnet` (ranked retrieval / synthesis). Paired with `lazycortex-core` 0.2.30, this cuts distill cost to a fraction of what it was when subagents inherited Opus from the caller.

### 0.2.7 — 2026-04-22

- `/lazy-log.install` now gitignores `docs/changelog.md` in addition to `.logs/`. The distilled changelog is a per-contributor local cache feeding Claude's change-history recall — tracking it in git would cause merge conflicts between teammates, since every distill run rewrites the same file with a single `last-distilled-sha` marker. Existing installs: re-run `/lazy-log.install` to have the skill add `docs/changelog.md` to `.gitignore`. The file stays on disk; only git-tracking changes.

### 0.2.5 — 2026-04-19

- **Breaking:** the `lazy-log.logging` rule now **mandates** running `/lazy-log.distill` after any non-trivial commit. Previously this was worded as "consider" / "guidance, not a hard rule", and in practice distill was skipped and `docs/changelog.md` stayed empty. Trivial commits (typos, formatting, dep bumps) and explicit per-turn user opt-outs still skip.
- The `lazy-log.logging` rule now carries an `always_loaded: <reason>` frontmatter waiver — a new `/lazy-core.doctor` check (see `lazycortex-core` 0.2.11) requires every unscoped rule to justify being in context every turn. No behavior change for existing installs beyond the waiver line.

### 0.2.3 — 2026-04-19

- `/lazy-log.install` now asks per rule on install (accept / skip), shows a diff on drift, and offers to delete orphaned `lazy-log.*` rules from older plugin versions. Matches the new `/lazy-core.install` flow.
- `lazy-log.audit` now reads `lazy-core.parallel-scan` from `lazycortex-core`'s on-demand `references/` directory, matching the core plugin's rule-slimming pass.

### 0.2.2 — 2026-04-18

- `lazycortex-log` now declares `lazycortex-core` as a dependency in `plugin.json`. Users installing only this plugin will see `/lazy-core.doctor` WARN pointing them to install the required sibling.
- The `lazy-log.audit` skill's cross-plugin reference to `lazycortex-core`'s `lazy-core.parallel-scan` rule now explicitly names the owning plugin.

### 0.2.1 — 2026-04-18

- `/lazy-log.install` now installs every rule file shipped by the plugin, discovered via glob. Future-proof for additional rules.
- `lazy-log.audit` now dispatches parallel Explore subagents internally — runs faster and consumes less main-thread context. User-visible output and interaction are unchanged.

### 0.2.0 — 2026-04-17

- New `/lazy-log.help` slash command prints the plugin's purpose and a one-line summary of every skill and agent it ships. Output is verbatim — no tool calls, no log write.

### 0.1.0 — 2026-04-17

- Initial release.
- Per-commit run logging: every skill, agent, and command writes `./.logs/claude/<name>/YYYY-MM-DD_HH-MM-SS.md` with the current `git_sha`.
- `lazy-log.distill` agent turns raw commits into a readable `docs/changelog.md`.
- `lazy-log.recall`, `lazy-log.timeline`, and `lazy-log.summary` agents search across run logs, changelog, git history, and memory.
- `lazy-log.install` bootstraps the logging rule, `docs/changelog.md`, and the commit-capture hook into a project.
- `lazy-log.audit` verifies the logging rule is installed and coherent.

## lazycortex-specs

### 25.0.0 — 2026-12-30 UTC

- **Breaking:** The request intake folder `requests/.incoming` is no longer used. The update removes its `lazy-spec.request-incoming` routine and the `spec.request_incoming_dir` setting, and deletes the folder when it holds no file. A folder that still holds files stays and is reported; `/lazy-core.setup` applies this.
- **Breaking:** A release version is now composed of the previous version's first number, the release number and the build number, and the build writes it into your product's files. The update renames `release.manifest` to the list `release.version_files`. A product whose version would go down keeps the old content-based numbering through `release.version_scheme: "delta"`; `/lazy-core.setup` applies this.
- **Breaking:** A document with further files, such as mockups or markdown attachments, is now a folder of its own, for example `ui-design/ui-design.md`. The update moves existing documents and attachments into these folders and rewrites links to them. A document under open review or used by an unfinished job moves later, one whose place is taken stays, and both are listed; `/lazy-core.setup` applies this.
- **Breaking:** Released bugs and changes now live in `released/` folders and cancelled ones in `cancelled/`. The update moves the finished ones you already have and rewrites links to them. Those under open review or with an unfinished job move later, and those whose place is taken stay; `/lazy-core.setup` applies this.
- **Breaking:** The `Publish` checkbox that ends a release is now `Close release`, and it still sends nothing anywhere. The update renames the row in your release status notes and keeps any tick already set; `/lazy-core.setup` applies this.
- **Breaking:** The `# History` section of status notes now keeps only what you need, such as commands, answers, halts, test launches and releases. The update removes old coherence-check lines and tooling warnings from your notes; `/lazy-core.setup` applies this.
- **Breaking:** The `system-architecture` review class now includes the rule for what an architecture document covers: modules, boundaries, dependencies and public contracts. The update adds that protocol to the class and its product variants in your settings; `/lazy-core.setup` applies this.
- **Breaking:** Requests and the mirror of outside design sources moved out of this plugin into the new `lazycortex-pilot` plugin. Enable it in your project before the next setup so it can move your requests and mirrored sources under `pilot/`. The skills for creating and routing requests and running upstream now come from `lazycortex-pilot`.
- `lazy-spec.add-asset-type` now answers when `lazy-pilot.request-classify` has no asset type to route a request into.
- A design, plan or architecture document that exceeds its size limit is now split into parts before its next edit, and every link follows. The audit reports files that are still too large.
- A report now keeps each build in a file of its own.
- Jobs on spec assets now receive their guidelines as short pieces, with a list that says when to open each one.
- A proposal for a new asset added in a later review round of an approved document is no longer missed.
- An incident from a dead launch job now closes once its halt is over, and a dead job stays on record until it is properly retired.
- A continued build now adds tasks it had not yet reported to its report, and a returned file that is not text is refused.
- Links in returned and moved files now keep their section and follow the file. A link that leads outside the checkout is refused.
- `lazy-spec.drive` now also detects a daemon started at boot and refuses to run alongside it.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 24.0.0 — 2026-12-25 UTC

- **Breaking:** The update adds an icon to the frontmatter of every existing release plan (`releases/plan.md`) that names none, creating the frontmatter block where there is none. The text of each plan stays as it is, and `/lazy-core.setup` applies the change.
- New release plans now have a template that gives each release its own section. Plans written as free text are read as before.
- Another repository can now send a request to your catalog by leaving a note and its attachments in the incoming folder, and its review opens by itself. Run `/lazy-core.setup` after the update to prepare the folder and register the routine.
- Syncing the specs with the code no longer skips an asset in silence. The run refuses to finish until every unreleased asset it covered is marked done or kept for a stated reason.
- Reported incidents now close once the matter is over, either when the failed step later succeeds or in a daily cleanup pass.
- The move to the coordinator's new name no longer loses commits when routine records exist under both the old and the new name.

### 23.0.0 — 2026-12-25 UTC

- **Breaking:** A request can now be a folder, so the update edits your tracked `.claude/lazy.settings.json` and, if you have one, `.claude/lazy.settings.local.json`. It teaches the request routines and review classes to pick up folder requests and to hand experts the list of attachments; `/lazy-core.setup` applies it.
- **Breaking:** Applied requests now live in `requests/archive/`, so the update moves your accepted and rejected requests there and rewrites the links to them. Drafts and requests you put back under review stay where they are; `/lazy-core.setup` applies it.
- **Breaking:** The asset coordinator is renamed from `spec.coordinator` to `spec.asset-coordinator`, along with its agent and its two routines. The update renames them in project, local and user-level settings, re-signs open questions in your notes, and carries over routine state and queued jobs; `/lazy-core.setup` applies it.
- A request can be a folder, `requests/<name>/`, holding a note of the same name plus screenshots, PDFs, tables and other attachments. `lazy-spec.create-request` builds the folder when you hand it files, and experts receive the attachment list.
- An applied request, accepted or rejected, moves to `requests/archive/`, so `requests/` shows only what still waits. Routing can give it a clearer name on the way, and links to it follow.
- You can now plan releases in plain text in a product's `releases/plan.md`. Each release takes only what is planned for it, and you are asked about assets the plan does not mention; products without a plan work as before.
- With a release plan, a release now waits for features it needs from other products. The product note says what it is waiting for and asks you to resolve circular waits.
- The `lazy-spec.coherence-checker` agent now answers to any run the plugin starts after a spec document is approved, which includes the new search for needed features of other products.
- The `lazy-spec.flip-gate` skill now names `spec.asset-coordinator` as the caller that flips gates without a confirmation question.
- Release builds now receive every checker your project declares and run each one over the whole project before reporting.

### 22.0.0 — 2026-12-22 UTC

- **Breaking:** Updating changes every product's level note on disk. Each one gets or loses the `spec_signal: waits-operator` key, according to whether any of its assets or releases waits on the operator. Run `/lazy-core.setup` to apply it.
- **Breaking:** Updating removes every unticked `Rebuild` row from the `# Gates` of release status notes, and the commit wakes each changed release's coordinator. The coordinator then hangs `Rebuild` again only for a build reason and `Test` for a test reason. Run `/lazy-core.setup` to apply it.
- A product folder turns orange (`#fdba74`) while any of its assets or releases waits on the operator. Before, a waiting asset in `bugs/` left the product folder grey.
- A test reason now hangs `Test` for the same build. It no longer hangs `Rebuild`, which only raised the build number without rebuilding anything.
- A revised change design reopens its cascade, and convergence waits for every target.
- Agent callouts now carry their author's signature, and the audits warn about unsigned ones. A `[!todo]` callout with a non-empty body counts as the operator's command by its type alone. The watch worker settles mechanical operator moves itself and journals each decision.
- A test run gives every file in the scenarios folder its header, older files included. Its report names the files it headed and those it left.
- A checker finding in another expert's file, a catalog attachment included, now keeps a build open. It no longer turns into a send-back review problem.
- A plan sent to source now reaches its documents, because the source-sections step finds the plan's validation sections.
- Every failure the plugin's code catches now reaches the error ledger, and every failed job is recorded as one `job_error` incident. The audit catches an error outcome that closes work silently.

### 21.0.0 — 2026-12-20 UTC

- **Breaking:** Assets that an earlier version created from a `create` proposal as bare status notes are repaired on disk. Each one gets a link to the document its proposal came from, in `spec_source_requests` and `## Source requests`, and its coordinator is woken to fill in `# Summary` and `# Status brief`. Run `/lazy-core.setup` to apply it.
- An asset made from a `create` proposal now links its source document and opens `# Summary` with the proposal's description. Its coordinator is woken after the commit, also across products, so the asset no longer stays an empty folder.
- The routing option you tick on a request now becomes the routing-decision line that apply runs. A rejected request re-opens by its hint.

### 20.0.0 — 2026-12-18 UTC

- **Breaking:** Releases no longer deploy. A product's `release.deploy` and `release.test` settings and the `Deploy staging` gate rows in release notes are removed, because `Publish` deploys nothing and the tester always works on a local instance. `/lazy-core.setup` removes them from `.claude/lazy.settings.json`, from the local overlay `.claude/lazy.settings.local.json` and from release status notes.
- **Breaking:** A defect in a red test run that names an existing bug now carries a clickable `link` to that bug beside its `target`. `/lazy-core.setup` adds the missing `link` line to proposals in test reports still under review and changes nothing else.
- **Breaking:** A test reason now offers `Test` on the same build instead of `Rebuild`, and `Rebuild` is offered only when the code needs a new build. `/lazy-core.setup` drops the unticked `Rebuild` rows that earlier versions left in release status notes, and the coordinator hangs the right row again.
- **Breaking:** Non-markdown attachments now live in a folder named after the document that owns them, for example `ui-design/`. A test report's attachments live in `test-report/build-<k>/`, so a later build no longer overwrites an earlier build's screenshot. `/lazy-core.setup` moves the files that lie flat beside the documents and rewrites their links. Files no document claims stay where they are and are listed.
- **Breaking:** The `code-plan` class now has the architect as a validator, which checks that the plan's decisions about the shape of the code stand in `architecture.md`. The three plan classes also gain `source_verdicts: true`, so a plan validator can send its own document back to be fixed. `/lazy-core.setup` adds both to existing classes in `.claude/lazy.settings.json` and in the local overlay. It leaves anything you already set as written.
- A change's three cascade jobs now get their input assembled by rule rather than ad hoc.
- A change's completed cascade now wakes the open release, whether or not the change is a member of it.
- Approving a target's document now wakes the change whose cascade is waiting for it.
- A collection folder now shows the signal colour of its most urgent asset.
- The doc-type backfill now types a legacy document by its role and its place, and refuses a document that no rule types.
- A coordinator-dispatch worker that times out now commits its note write or puts it back, so the tree is no longer left dirty.
- A build that leaves a checker finding now fails, and a data file that code writes may keep its findings.

### 19.0.1 — 2026-12-11 UTC

- When the operator leaves a defect to a bug, the current run's red tests that failed on that defect now count as cleared, so the tests-passing gate closes without a Rebuild or a new run.

### 19.0.0 — 2026-12-11 UTC

- **Breaking:** Test-report defect proposals that are still waiting for you are rewritten on disk by the update. A proposal still in the old shape offered a new bug for a defect another product already tracks. It is now turned into a link to the open bug, or a reopen of a released or cancelled one. It names that bug's product and carries the current choice lines, in the report's language. `/lazy-core.setup` applies this. Ticked choices and reports no longer under review stay as they are.
- For a red test run's defect, the tester now searches the bugs of every product in the catalog. It offers three choices for a new bug and two for an existing one.
- A test that fails only on a defect already left to a bug no longer blocks `spec_tests_passing`.
- The next build continues from a failed build's branch. The branch stays until it is continued or you discard it.
- Testers now see what `trials/` already covers, through scenario headers and a trials-index summary.
- Coordinator wakes load only the gate rules their note needs, which makes them lighter. The gate rules are split by reader.

### 18.0.1 — 2026-12-10 UTC

- A release's test report now shows a failed run in red even after its review approves it. The tester records the run's result in the report, and each flip of the tests-passing gate updates it to match.
- The release tester now runs committed scenarios from `trials/<product key>/` first, then writes, updates or deletes scenarios as the product changes and commits them at once. A new release-testing canon limits a release's regression to the parts the release changes and what directly depends on them.
- Each rule the plugin used to retell in many files now has one source. The gate rules are in a new reference that every coordinator receives as text, and the audit warns about files that retell a rule.
- `flip-gate` now finishes a cancel or un-cancel that was made by hand, in one call in the same direction. It refuses to un-cancel an asset that was never cancelled. A content or research design can no longer be cancelled apart from its asset.

### 18.0.0 — 2026-12-09 UTC

- **Breaking:** Review classes that write or validate spec documents get a new `product-chain.json` context entry, and the `code-plan` class gets a `runners.json` entry. Experts run without a shell, so they need these files to see the project's check and test commands and the system documents of the whole product chain. Install seeds them on new classes only. `/lazy-core.setup` adds the missing entries to existing classes in `.claude/lazy.settings.json` and in `.claude/lazy.settings.local.json` if it exists. Entries you wrote yourself are left as written.
- **Breaking:** The report, test plan, system test plan and bug review classes now name the `lazycortex-experts:lazy-experts.work-journal-job` playbook in their `protocols`. It gives the writers of these records their wording rules. Install names it on new classes only. `/lazy-core.setup` adds it to existing classes in `.claude/lazy.settings.json` and in the local overlay if it exists. Other protocols and keys stay as written.
- **Breaking:** The `code-plan`, `test-plan` and `system-test-plan` classes now carry the design authors as validators, so a plan is checked against the approved design. The designer validates all three, and the ui-designer validates `code-plan` when the product has ui-design material. Install seeds them on new classes only. `/lazy-core.setup` adds the missing validators to existing classes in `.claude/lazy.settings.json` and in the local overlay if it exists. Validators you wired yourself stay as written, and no document changes stage.
- Every role in a release now gets the whole design material, and the plan has to cite the attachments. Before this, a plan that named the design in one general line could be approved, and the build then made its own interface instead of the approved one.
- A release's Build and Test jobs, and their continuations, now get their protocol, source, work journal and computed input as ready text. The test run also gets the test protocol, and these jobs name the experts' work-journal protocol.
- The request review class now names the project's single interpreter.
- A spec coordinator now gets its playbooks, the trigger's slice and the note as text, and the coherence check gets its document and protocol as text. The coordinators and the coherence checker list the subagent types they dispatch and declare `aspects: false`, and both coordinators issue their independent reads in the first message of a wake. Together these make wakes cheaper.
- An operator's edit that changes only a document's text no longer wakes the spec coordinator.
- The signals protocol declares the three outcomes of a coordinator job, and the coordinator writes exactly those.
- Plan and research writers now get the project's runners and the product chain as job context. Every seeded review class carries the product chain, and the skills read settings through CLI verbs.
- A document seeded at the empty stage now carries the `spec/empty` tag instead of its template's stage tag.
- `/lazy-spec.sync-with-code` now marks fully implemented assets as done. Its gate and key writers can leave their writes uncommitted for you to review.
- The audit now reports an asset whose state contradicts its documents or gates, and a parked asset whose state disagrees with them. The doctor queues a coordinator recheck for these assets. The coordinator also keeps the `spec_state` table in its own body, and `note-set-key` now takes the note path.

### 17.1.1 — 2026-12-06 UTC

- Spec coordinators now receive the shared playbook plus only the slice for the event that woke them, and read the split protocol parts, so each job runs on less context.
- An operator commit to a document under review no longer wakes the spec coordinator.
- Coordinator questions state what each option means, so options are written in the note's language.
- The recommendation star is stripped from an option label before the operator's tick is matched, so ticking a recommended option is recognised.
- A build that follows a red accepted test run now gets the test report and starts from the defects the operator chose to fix.
- After the seventh review round a build still fixes bug findings and leaves only guideline violations open.
- A build's guideline review repeats only while a FAIL is open.
- Build, test and research reports are written in the language resolved for the report.
- A decision's rationale no longer names a rejected option, in the playbooks, the decisions rule and the design templates.
- An upstream history line no longer carries an author prefix, matching every other History line.

### 17.1.0 — 2026-12-05 UTC

- The install now limits the spec coherence checker's jobs to the specs plugin, so they no longer load other plugins' skills, agents and rules on every turn. Re-running the install adds this to an existing entry and never rewrites a list you already set.
- A release's build registry file now travels in the coordinator's own commit on each wake, instead of being left uncommitted in the working tree.
- `lazy-spec.drive` now reads `daemon.supervisor.dev_mode` from the local settings overlay, the only place the daemon reads it.

### 17.0.5 — 2026-12-03 UTC

- Registering a new product no longer fails when a note sits in a folder that does not exist yet: its language is taken from the nearest existing folder.
- Coherence checks now always read their inputs in place; a job queued before this change fails at claim and is dispatched again.

### 17.0.4 — 2026-12-02 UTC

- Fixed an import cycle between the status-note module and the gate tick, so the status-note module now writes list keys through the frontmatter module.

### 17.0.3 — 2026-12-02 UTC

- Coherence checks now run with only their own protocols, including the signals protocol, instead of inheriting the coordinator's playbooks. `lazy-spec.coverage` and `lazy-spec.install` read their settings through the core CLI, so they get the merged `structure`, `wiki` and `products` sections.

### 17.0.2 — 2026-11-29 UTC

- The coherence checker now writes each conflict's summary in the language of the document it checks, not a fixed one.

### 17.0.1 — 2026-11-29 UTC

- Release builds now start on top of the accepted product: the base branch is merged into the build's branch each time the build's job is claimed, conflicts resolve in favour of base, and the implementer gets a record of every replaced path so it can re-apply the build's intent. Build reports are diffed against the base branch, so they show only what the release adds.
- The plugin now runs from its installed copy by default; a checkout's own plugin sources are used only when dev mode is explicitly requested.
- `lazy-spec.install` runs its catalog backfills and migrations against the target repo instead of the agent's working directory.
- `lazy-spec.install` no longer gives the test-plan writer the right to commit; the tester delivers its documents through the job result.

### 17.0.0 — 2026-11-28 UTC

- **Breaking:** A product's `releases/releases.md` note gains two sections for operator-written rules, `# Build rules` and `# Test rules`. Notes written before this version have neither. `/lazy-core.setup` runs the `migrate-release-rules` migration, which adds each missing section with its tag right after `# Coordinator rules`. It keeps existing sections and every other byte of the note, and never commits. Headings inside code fences are ignored. A note that is unreadable, not UTF-8, or has an unclosed code fence is refused with exit 2 and an error naming the note. Headings with trailing whitespace are matched correctly.
- Release builds and test runs now follow the operator's rules from the `# Build rules` and `# Test rules` sections and from the `spec.build_rules` and `spec.test_rules` settings. The coordinator hands them to the build and test jobs.
- New releases group notes are created with the `# Build rules` and `# Test rules` sections already in place. `lazy-spec.audit` now accounts for them.

### 16.0.0 — 2026-11-27 UTC

- **Breaking:** Spec notes still carry launch rows the plugin no longer declares in their `# Gates` section (retired `Start implementation`, `Start testing`, `Start coding`, `Start data entry` and `Start documentation` rows, plus leftover per-tool plan, `Write architecture` and `Publish` rows on non-release assets), and research notes carry release-ladder keys they never use. The update removes those rows and keys, so a stale tick no longer raises an extra wake. Current rows keep their ticks. `/lazy-core.setup` applies it.
- **Breaking:** The update adds the settings a `code-report` review class needs for build reports to be discussed and accepted, sent back or replanned. It adds `report`, the build-job protocol and the `build-branch.json` context entry to an existing class, in the shared settings and in the local overlay when one exists. It also deletes the retired per-test branches (`spec/*/releases/*/test-*`). A branch checked out in a worktree blocks the step until that worktree is moved. The build registry for a release that built earlier is created later, in the daemon's checkout. `/lazy-core.setup` applies it.
- **Breaking:** Existing `code-report.md` and `test-report.md` files list build entries oldest first. The update reverses them so the newest entry stands first under the title, as new runs now write them. Reports whose order cannot be told are left as they are and named. `/lazy-core.setup` applies it.
- Builds are now recorded in a per-release registry with each build's branch and start point. A new build starts from the previous unmerged build, a release that predates the registry is backfilled on first use, and a build that is not accepted is closed in its report and registry. A rejected build's branch is deleted only after its replacement is merged.
- A build report is now a review: you discuss it with the implementer, then accept the build, send it back for rework or send it to a new plan. Each open problem in a report has its own checkbox for sending it back to be fixed.
- Reports are tighter: the research report opens with its conclusion and carries no record of the walk. The testing stage writes only a report and nothing into the repository. Only the build report expert gets a workspace branch and merge.
- A coordinator question or conflict callout with contradicting ticks now applies nothing, clears the ticks and says to tick one. Launch rows that contradict each other fire neither. Several non-contradicting ticked rows run top to bottom in note order. Ticks on two level documents, or on the same path in two products, no longer read as a contradiction.
- Build and test continuations that only re-run checks can now finish without a commit. A re-approved release plan keeps its fresh approval stamp. A finished job's document lands under any outcome word other than `error` and `deferred`, so a successful build no longer halts its release over the word.
- Every command now finds this repo's install, root and settings through one locator. It works from any subdirectory, worktree or branch and never picks up another project's install.
- A job works only in the environment it was given and never repairs it, and a failed check fails the build. Install refreshes a stale virtualenv and names the cause.
- A language plugin can declare the canon each role reads, and every expert job receives it. Guidelines accept plugin keys, and Python overlays move to `docs/guidelines/python/`.
- Spec writers keep cases out of rules, ask on contradictions and mark product calls. Term files follow their language's case.
- The audit no longer asks a level note for a doc-kind pin its template never carries. It no longer reports its own example decision tokens as code decisions.
- A test plan whose tests depend on order now states each test's starting state and runs as written. Install skills check paths with `ls` instead of an unreported test exit code.

### 15.0.1 — 2026-11-23 UTC

- A launch-row tick is no longer lost when it lands while a coordinator job woken for another reason (such as `release-start`) is queued or running. The coordinator now enacts every ticked row on each wake, and a job that ends with a ticked row still standing triggers another wake.
- A code plan's `Verification` section now excludes manual, live, smoke and functional checks. Those belong to the release's test plan, so the planner no longer hands post-merge checks to a human.

### 15.0.0 — 2026-11-22 UTC

- **Breaking:** release build and test journals (`code-report.md`, `test-report.md`) that landed without the spec frontmatter keys (`spec_role`, `spec_doc_type`, product tag, `wiki_pinned_topics`, `iconize_icon`) get them added in place, keeping every key already there and leaving the body untouched. Run `/lazy-core.setup` to apply it.
- Build and test journals now land with their spec frontmatter, so a journal waiting for the operator shows its icon and appears in tag and topic views.
- Seeded documents of a type without stages no longer carry a stage or source requests.
- Install no longer needs file listing or skill chaining that a background setup run cannot do; the document-type template check runs through one verb, so a headless setup finishes cleanly.
- Install and audit resolve the core plugin against the repository they work on, so a setup run started from another checkout no longer runs that checkout's unreleased core sources.
- A build journal lists only real departures from the plan as deviations; outcomes the plan itself predicted, such as a first test run failing before the code exists, are no longer listed.

### 14.0.1 — 2026-11-21 UTC

- `lazy-spec.install` now works when it runs inside a background `lazy-core.autosetup` agent. Writes into `.claude/` go through the core file verbs instead of direct Bash or Write/Edit calls, which Claude Code auto-denies in that context. The skill also takes the target repo from `repo=` rather than the current directory, and passes it to every core verb it calls.

### 14.0.0 — 2026-11-21 UTC

- **Breaking:** assets and asset types no longer say who builds them, so the update strips that data from your repo. It removes `spec_tools` from status folder-notes and drops any tool-set question from `# Status brief`. It drops the asset-type settings `default_tools` and `tools`. It drops the `data-report` and `docs-report` review classes that have no documents left. Your own `tool_types` declarations and any report class that still has documents are left in place and reported for you to settle. Run `/lazy-core.setup` to apply it.
- **Breaking:** the `code-plan` review class needs a new field, `context_from_verbs`. Without it the planner gets no list of specialists and names none on tasks whose material code does not make. The update adds the field to every `code-plan` class in `.claude/lazy.settings.json` and in the local overlay `.claude/lazy.settings.local.json`. A field you already set is kept. Run `/lazy-core.setup` to apply it.
- **Breaking:** the shipped playbooks have new names. The asset-type playbooks now end in `-type` (feature, change, bug, content, research, release). The job playbooks are now `build-job`, `test-job` and `research-job`. The update renames the old `lazycortex-specs:lazy-spec.*` keys in asset-type declarations and review-class `protocols`, in both settings files. Without it an old key no longer resolves and the coordinator or job runs with no playbook. Run `/lazy-core.setup` to apply it.
- A product now builds its release with specialists. The release implementer builds the whole product and hands work that code does not make to the product's specialists, and an asset no longer carries build info.
- A routine or pump pass no longer stops on one bad item, and every per-item failure is reported.

### 13.0.0 — 2026-11-18 UTC

- **Breaking:** the review classes of the plan documents (`code-plan`, `test-plan`, `system-test-plan`) no longer carry validators. Updating removes the `tester_review`, `architect_review` and `developer_review` validator blocks that an earlier release seeded into `.claude/lazy.settings.json`, so they stop being dispatched. Product-scoped classes you wired yourself are left alone. `/lazy-core.setup` applies this.
- A release's test plan now covers the deployed product, and the plan validators it relied on are gone.
- Spec templates no longer carry a `## Terms` section. Term links now follow the markdown-style protocol, and the create-from-code, create-asset and sync-with-code skills point their writers at it. The audit no longer flags a link into a terms dictionary as a broken target.
- Install seeds the request exclusion for terms once, and the install report states the scope and request-exclusion outcomes. The audit reads term settings with the tracked and local layers merged key by key, so a local scope entry without `dir` keeps the tracked one.
- Fixed: commits marked `Lazy-Watch: skip` are no longer mistaken for operator edits when the coordinator looks up who last changed a document. This also holds on git older than 2.22. When there is no cursor, that lookback reads only the ten most recent unskipped commits, up to a fixed ceiling.
- Fixed: decision de-duplication now reads a bare link the way the wiki terms curator leaves it. It uses the link's last segment and keeps any heading anchor, so a re-recorded decision is no longer treated as new.

### 12.1.0 — 2026-11-15 UTC

- New `doctor` command in the `lazycortex-specs` CLI lists the spec catalog's mechanical drift (missing `spec_doc_type` or `spec_asset_type`, level notes without a role, stale `spec_conflicted` flags, missing doc-kind pins, dangling upstream request links) as JSON findings. `doctor --apply` repairs it. `lazy-spec.audit` now names this command as the fix for those findings.
- Fixed: approving or restamping a document that already carries its approved stage on a closed asset now works instead of failing.
- Fixed: the cancel sweep now finishes the cancel of an asset whose release was published or archived later.
- Fixed: `spec.coherence-checker` is now declared among the plugin's provided experts, so it is registered alongside the two coordinators.

### 12.0.0 — 2026-11-15 UTC

- **Breaking:** Assets cancelled by an earlier version still have their documents at the old stages. Their reviews, banners and expert job may still be running, and none of their documents carries the mark an un-cancel reads. The update sweeps every such asset: it stops the reviews, cancels the job, moves each staged document to `cancelled` and records the stage it had. It makes one commit per asset under the flip-gate bot identity and leaves the `spec_cancelled` flag as it is. Run `/lazy-core.setup` to apply it.
- Cancelling an asset now cascades into all of its documents. It stops every review in the asset folder, cancels the asset's running expert job, and moves each staged document to `cancelled`. Each document keeps its previous stage, so an un-cancel brings it back.
- Releases now run the plan, test and publish stages. Their coordination, versioning and summary handling were reworked, and the audit and flip-gate skills were updated to match.

### 11.1.1 — 2026-11-14 UTC

- Release folders are now numbered with five digits. Creating the next release moves every closed release into `releases/archive/`, re-padding old three-digit folders and renaming their notes. Release numbering and the previous published version read across the archive. The archive gets its own group note. The step refuses before writing anything if an archive slot is taken, two releases would claim one slot, or the archive note's template does not resolve.
- The spec coordinators write widely known English terms in their original form when the surrounding prose is not English. This covers the catalog coordinator's summary and status brief.
- The releases folder note now counts its releases: a total, with the released, open and cancelled ones beneath it. A product's own totals are unchanged.
- A cancelled release keeps its `spec_state`. The release playbook no longer tells the coordinator to overwrite it on cancellation.
- A cancelled note stays grey in the file tree whatever `spec_state` it still carries. Halted, conflicted and failing-upstream notes now show in the error colours.

### 11.1.0 — 2026-11-13 UTC

- A release now starts from a current architecture and a settled plan, and builds on the operator's tick.
- Cancelling an asset or a release now reaches both the product and the note's own coordinator.
- When a finished job's result cannot be landed, the asset halts and records the reason, so it no longer stalls without explanation.
- Start, Rebuild and Publish gates now carry a fixed footer in the note's language.

### 11.0.0 — 2026-11-12 UTC

- **Breaking:** spec documents in the catalog that link into your repository's code through a forge, where the git remote is an ssh config alias such as `<alias>:owner/repo.git`, were skipped by the earlier source-link step. The migration now resolves the alias and rewrites those links to root-relative `[<name>](/<path>)` links. It edits the spec documents on disk; `/lazy-core.setup` applies it.
- **Breaking:** spec folder notes written by an earlier release hold one `[!gate]` callout per launch row in their `# Gates` section. The migration folds them into the new grouped shape, one callout per verb. It edits the status, product and catalog notes on disk; `/lazy-core.setup` applies it.
- Launch rows in `# Gates` now group into one callout per verb, with one shared footer line, in place of a block per row.
- A level document written from below now takes its Write row down once its review opens.
- A finished job now wakes the coordinator directly and leaves no History line.
- `lazy-spec.sync-with-code` now keeps the product's `tech.md` true to the code.
- Unit tests now belong to the build, and the test tool covers the deployed product. The release and tool playbooks and the product `architecture.md` and `tech.md` templates reflect this.
- Shortened `description:` text on the plugin's skills and agents to fit the length limits, so routing for `lazy-spec.*` requests may shift slightly.
- `lazy-spec.catalog-coordinator` description now names the `asset-approved` wake by its trigger value, so it is picked for that wake.

### 10.0.0 — 2026-11-10 UTC

- **Breaking:** The old `spec.decisions.md` rule is renamed to `lazy-spec.decisions.md` (plugin namespace), so the update deletes the stale `.claude/rules/spec.decisions.md` copy that would otherwise load twice; `/lazy-core.setup` applies it.
- **Breaking:** A spec document's product tag now reads `product/<spec_path>` (the product's full tree path), so the update rewrites tags on existing documents, fixes `wiki/product/` pins on documents moved into nested products, and adds the missing `wiki_pinned_topics` block; `/lazy-core.setup` applies it.
- **Breaking:** The middle asset gates (`spec_plan_done`, `spec_develop_done`, `spec_tests_passing`), asset dependencies (`spec_depends_on`, the `blocked` state) and the level-note `Revise design` row are retired, so the update strips these keys and rows from existing spec notes; `/lazy-core.setup` applies it.
- **Breaking:** The product-root `architecture.md` review class is now `system-architecture`, so the update renames the old settings entry; `/lazy-core.setup` applies it.
- **Breaking:** The `experts=` field on `spawn-product` decision lines is retired, so the update removes it from open spec requests, which would otherwise fail on apply; `/lazy-core.setup` applies it.
- **Breaking:** Source links to product code now point at files in the catalog's own repository (`/<path>`) instead of the forge web view, and the `spec_source_branches` key is retired, so the update rewrites existing links and drops that key; `/lazy-core.setup` applies it.
- **Breaking:** Upstream unit-note `# History` sections are now grouped under one date heading per day, oldest day first, so the update reformats existing flat histories; `/lazy-core.setup` applies it.
- **Breaking:** Implementation now happens per product release, not per asset. New release ladder with release scaffold, version, delta, deploy and publish steps, a release owner who is woken after Publish, and design-only asset types plus product-level architecture and test-plan documents.
- **Breaking:** Product code now lives in the catalog's own repository.
- **Breaking:** `spec_released` is the readiness flag, with a new `spec_built` gate, and un-cancelling returns an asset to draft and retracts its review verdict. Per-asset plans, per-asset architecture documents and the build-time design check are removed.
- Review classes now come from configuration. `product-config` no longer generates role-expert classes, and it asks for a docs-writer role. The release implementer resolves from `release.implementer`, a product `implementer_chain`, or the repo-level `spec.release.implementer_chain`. A request applies whole or not at all.
- Every approval now triggers a coherence check by a checker agent. Conflicts appear in a separate `Conflicts` group of `# Gates` with "Resolve here" / "Not a conflict" actions. `# Gates` has two groups with a fixed row order.
- Vision is a living document that decisions are promoted from, and is opt-in for features.
- `lazy-spec.sync-with-code` reconciles every spec document with the code, for the whole tree, one product or one asset. It writes the born-deferred stage itself and asks before rewriting a reviewed target design the code has not reached.
- Approval is checked against the decision registry first, so a refused approval leaves the document untouched. A document left in the wrong stage by its own job wakes its coordinator once, then warns.
- Wake failures now reach the error ledger, and a daily sweep prunes stale runtime sidecar rows.
- Spec-note commits go by explicit pathspec and never leave a dirty path or sweep the index. Install seeds tiers through the core verb and reports the step as seeded or unchanged.
- `lazy-spec.audit` judges type/role agreement by family, so level documents no longer raise false WARNs. It lists findings as plain bullets and reads stage, tag, attachment and gate-shape findings from a new `spec-check` verb.
- Superseding now stamps the old record on a dedup match and refuses a self-supersede. `lazy-spec.drive` close never switches branches over uncommitted work.
- `add-asset-type` resumes a declaration left without a playbook instead of refusing it. `release` is never used as an alias base.
- Fixed `spec.vault_root` being treated as the repository root. An empty language answer from core is now an error rather than a language.
- Stats blocks render as a nested markdown list, and the catalog root counts its products.
- Failed icon repaints now reach the error ledger, and the coherence job names neighbours by path.

### 9.13.0 — 2026-10-24 UTC

- Every reviewable document that sits outside a review now gets a `Review` row on its asset or level note, in any stage except cancelled and excluding append-only report journals. Ticking the row on an empty or deferred document first moves it to draft, then opens its review. A tick on a document that is still the untouched template launches nothing and the status brief says so. An operator edit alone never opens a review.
- New `review-rows` verb on the specs CLI computes and rewrites those rows on every coordinator wake. It never removes a block you have ticked, and the coordinators no longer hang or remove the rows by hand.
- A level whose `vision.md` is still empty now says so in its status brief and tells the operator to write the vision and then tick `Review vision.md`.
- A ticked `Write` or `Review` row on a level note no longer adds a line to the note's history, matching the asset coordinator.
- Every member of a constant container in the shipped Python modules now carries a comment naming its purpose.

### 9.12.3 — 2026-10-21 UTC

- `lazy-spec.install` now seeds the spec-catalog wiki scope to include draft, approved and deferred documents. Rejected documents, empty scaffolds, the request inbox and plan/report working papers stay out. The topics index shows a `[spec_stage: <stage>]` badge beside each entry, so you can tell a draft from an approved document without opening it. The seed only fills in what the scope lacks, so any filter, exclude list or badge list you set yourself is kept on re-runs.

### 9.12.2 — 2026-10-09 UTC

- Document writers now settle forks themselves from the approved documents and record the choice in the text. The `spec.decisions` rule gains a fourth duty: a `[!question]` is raised only for a contradiction between inputs, an unclear purpose, or a product fork no approved document answers. Failure behaviour, defaults, wording and similar calls no longer reach the operator as questions.

### 9.12.1 — 2026-10-06 UTC

- Fixed `lazy-spec.install` and the other plugin-lookup paths picking a stale cached plugin version. They now resolve the installed version recorded in `installed_plugins.json` instead of the highest version directory in the cache.

### 9.12.0 — 2026-10-05 UTC

- Deleting a spec document now wakes its coordinator, so the asset or product status updates without a manual nudge; `lazy-spec.install` registers the new routine.
- Review now opens immediately on every document write, whether or not the document came from a source request.
- Decision candidates are drafted only for product forks taken mid-job, no longer for choices made by document writers.
- Wikilinks between spec documents are unambiguous, nested products keep their own ownership, a deferred document can move to cancelled, and code sync follows files moved in the tree.
- `lazy-spec.sync-with-code` now applies design rewrites and waits for your explicit yes before committing.

### 9.11.2 — 2026-10-04 UTC

- `/lazy-spec.install` no longer asks whether to register a first product. It only reports whether one exists, and registration is done through `/lazy-spec.product-config`. The install skill description, help text and FAQ are updated to match.

### 9.11.1 — 2026-10-01 UTC

- Content design template now asks for one bullet per decision, each naming the schema fields it settles, instead of one line per group of fields in schema order. The content playbook describes the document the same way.

### 9.11.0 — 2026-10-01 UTC

- Asset types can declare their own `guidelines`, and every job on an asset of that type receives them whatever its role, whether launched from a checkbox or dispatched by the coordinator.
- The content playbook now declares the record schema once through those guidelines, so the content design template no longer asks where the data lives.

### 9.10.1 — 2026-10-01 UTC

- `lazy-spec.install` is now safe to re-run: it targets the right repo when detecting install scope, skips the first-product question when products are already registered, and checks the CLI permission before writing, so an existing setup sees no settings write.

### 9.10.0 — 2026-09-30 UTC

- New catalog-wide `spec.guidelines` setting declares role-keyed guideline paths once for the whole catalog. Every product inherits it, in the order catalog, enclosing products, then its own. The catalog-root coordinator reads its coordinator guidelines from it, and audit warns when a declared catalog path is missing.
- Content assets (characters, scenes and similar) get their own `content-design` document type and review class. The designer and editor write it and the data writer validates it. The data implementer takes the data schema from product guidelines and chooses the values itself. Audit flags content designs still typed `design`. Also fixes a product override that replaced the editor with the designer.
- Fixed spec tooling decoding markdown, settings and JSON through the Windows code page. All text reads, writes and subprocess output now use explicit UTF-8.

### 9.9.1 — 2026-09-29 UTC

- Fixed incorrect install guidance for `review.classes[]` globs — they are right-anchored and match at any folder depth, not relative to `review.watch_root` as previously documented.

### 9.9.0 — 2026-09-28 UTC

- Fixed the daemon continuing to run a stale cached version of the specs CLI/protocols after another plugin was updated — it now always resolves the newest installed version instead of the one frozen at daemon start.
- Fixed numerous frontmatter and body-edit bugs that could corrupt spec notes: comments inside flow lists, quote-aware YAML values, BOM handling, CRLF preservation, fence-aware edits, column-0 lists and comments, trailing YAML comments, Unicode line separators, and a bug where dropping a key could eat the note's closing frontmatter fence. All spec writes now go through a shared frontmatter helper and atomic writes.
- The gate-tick routine now defaults `change_gate: false` so finished jobs always land, with an automatic fallback for older cores that don't support the setting. Re-run install to pick it up.
- Fixed spurious upstream drift warnings caused by line-ending differences in text files.
- Fixed install's product-coverage probe wrongly marking products under review, deferred, or not yet approved as uncovered, which had caused their `tag_axes` check to be skipped.

### 9.8.0 — 2026-09-26 UTC

- New optional product-level use-cases document, gated by its own level in the product ladder.
- Fixed `lazy-spec.create-asset` for asset types with a mandatory vision: it now seeds only the vision document, and the start document (e.g. the design) is seeded later, once the vision is approved — instead of scaffolding both up front.

### 9.7.3 — 2026-09-25 UTC

- Fixed the request routines (`lazy-spec.request-open`, `lazy-spec.request-apply`) matching any `requests/` folder in the repo instead of only the vault's `<vault_root>/requests/` folder — previously a manual fix would even get overwritten on the next install/autosetup run.

### 9.7.2 — 2026-09-24 UTC

- `lazy-spec.*` skills and agents stopped writing run logs on every invocation — logging is now opt-in and this plugin's artifacts don't use it, so runs are a couple of tool calls leaner.

### 9.7.1 — 2026-09-24 UTC

- **Breaking:** Product routine registration drops `group_globs` in favor of a single whole-repo watch item; an existing install must run the core CLI's `routine-migrate --apply` followed by `/lazy-runtime.recover` after upgrading.
- Spec-document templates got a cleanup: plainer section comments, a purpose note under each document's heading, an optional Value Proposition in vision docs, and removal of the duplicate `spec.change` architecture template and the Decisions section (now owned by `decisions.md`).

### 9.6.0 — 2026-09-23 UTC

- The level tech document is now a narrow statement of the technologies a level is built with. Its template keeps Terms, Stack and Platforms and drops the constraints, infrastructure-decision and boundary sections that pulled architecture into it.
- The editing pass joins the review chain. The install seed and the product configurator put the domain's editor second in the main-writer list of seven prose classes, so a main round ends with the prose brought to the writing canon before the operator reads it.
- Every expert writing a spec document is now forbidden to restate or quote another spec document — material another document owns is linked, never copied.
- Four documentation contracts rejoined the code: a parked document may be abandoned where it sits, a research report travels through the job's result directory like every other catalog document, the content-root use-cases document is declared an opt-in level document, and the enumerations of stage-bearing documents name the research pair.
- A queued job now covers its own wake, so the coordinator does not stamp a status note again after its own commit.

### 9.5.0 — 2026-09-21 UTC

- Routine registrations `lazy-spec.install` writes (`lazy-spec.gate-tick`, `lazy-spec.coordinator-watch`, `lazy-spec.request-open`, `lazy-spec.request-apply`, `lazy-spec.collect-tick`, `lazy-spec.upstream-tick`) are now reconciled on every run instead of being left alone once present — the path mask, filter predicates, dispatch shape, and worker are corrected to the shipped shape, while operator-tuned cadence keys are left untouched. A registration made before any of those changed used to keep its old shape forever.
- A registration whose recorded routine type no longer matches what's shipped (e.g. an install predating the coordinator-watch git-watch conversion) now fails loudly at install with a question for the operator, instead of being silently merged into an unrunnable mixture.
- Fixed a product spawned from a request never joining the coordinator's watch — the step adding its directory globs was reading the routine registry from a settings section nothing writes, so it silently found nothing to update.

### 9.4.1 — 2026-09-20 UTC

- Fixed gate timestamps (e.g. `spec_approved_at`) being written unquoted by code but demanded quoted by the skill, lifecycle protocol, coordination playbook, and walkthroughs — prose now matches the code's unquoted ISO 8601 form.
- Fixed the level-note template placing `# Attachments` last, after `# History`, instead of right after `# Gates` like asset notes — template, backfill order, and note check now aligned.

### 9.4.0 — 2026-09-20 UTC

- `lazy-spec.create-from-code` no longer re-runs the interactive scaffold wizard when deriving feature or product candidates from code — each candidate is now scaffolded empty and its documents authored straight from the code scan, with at most one question left for a genuine fork the code didn't resolve.
- Design templates are now tailored by asset type: content assets get a data-record design (overview, intent, field definitions, relations) instead of the feature's arc42 shape, the generic default for untemplated types is trimmed to overview/glossary/intent with optional bounds, product design drops the unused Behavior section, and duplicate asset-note/vision/tech template copies were removed.

### 9.3.0 — 2026-09-20 UTC

- Spec products can now nest inside each other: features, content, and research default to the product root (bugs and changes still get their own folders), nested products inherit their ancestors' settings, and the catalog, coordinator, and audit tooling track the hierarchy end to end — rollup statistics, spawn and resolve at any depth, cycle protection, and reapproving a nested product's vision or design wakes its parent.
- `spec.create-from-code` now sorts discovered features into semantic areas and spins up nested products for them, instead of flattening everything into one product.
- `create-asset` and `lookup` now resolve the owning product through the plugin CLI instead of hand-parsing settings, fixing a stale permission-era restriction that had been blocking the call.
- Spec templates support optional sections — an inapplicable section now renders empty instead of being padded with filler text.
- Folder-note history is now grouped by day, each entry written with a single verb, with approval moments called out in the header.
- A corrupted `lazy.settings.json` now fails cleanly instead of crashing with a raw traceback.

### 9.2.1 — 2026-09-18 UTC

- `lazy-spec.set-stage` now refuses to promote a document to `approved` while a `[!decision-candidate]` callout is still unfolded in its body, ticked or not — fold it through the document's review first.
- `lazy-spec.audit` gained two new checks: an unfolded `[!decision-candidate]` left in an approved document (FAIL), and an `[!asset-proposal]` callout the coordinator never materialized in an approved document (WARN).

### 9.2.0 — 2026-09-17 UTC

- Large spec document templates (architecture, design, research, UI design, use cases, tech) now open with a `## Terms` section right after the overview — one line per term with its definition — so every glossary term the document uses is declared up front.
- New `land-result` command lands an expert's finished document and its attachments from a job's `result/` folder into the catalog with path-checked, explicit commits — cascading edits land the same way via `--target`, and the old "stuck draft" detection heuristic is gone.
- Spec coordinators and the request/decision skills now resolve the document's language before writing a single line, keeping catalog documents in a consistent language.
- **Breaking:** recording a decision takes its justification as one positional argument instead of the `--why` and `--rejected` flags. The decision callout drops its separate Why and Rejected lines for plain-text justification; the Supersedes line is unchanged.

### 9.1.1 — 2026-09-15 UTC

- Product and asset folder-note descriptions no longer get stuck on an empty placeholder — each note's own coordinator now writes its description directly, instead of relying on the sources-update skill, which never ran for products without any asset.
- Category and incoming-request notes dropped their description slot entirely — those are counted collections, not described ones, so only the counter remains.

### 9.1.0 — 2026-09-14 UTC

- New product-level `ui-design.md` document type captures the product's shared design system, screen patterns, navigation shell, and mockups above individual asset-level `ui-design.md` docs — seeded automatically by install and product registration, with the `ui-design` folder name now reserved for the product root and consistently documented across audit, install, and troubleshooting guides.
- Fixed review-class installation for repos without a literal `products/` folder — install previously seeded path patterns that matched zero documents there; existing repos with stale paths still need manual cleanup.
- Fixed the icon-colour callback dropping a product's own configured colour on reconcile — it now keeps the colour install/registration saved instead of reverting to the type default.

### 9.0.0 — 2026-09-13 UTC

- **Breaking:** Product-level, catalog-root, and research-design template overrides move out of the shared `spec.docs/` base into their own context folders (`spec.research/`, `spec.product/`, `spec.vault/`); install now migrates any existing composite-named overrides automatically and reports conflicts instead of overwriting. A new `template resolve` CLI verb resolves a document's template by context and target filename, and doc-type rename now retypes context templates declaring the old type, not just files named after it.
- Research documents no longer require a companion vision doc — the `research` type declares `vision: none` — and `## Question` becomes `## Questions`, so one research-design can carry several questions, each with its own hypothesis and its own answer paragraph in the report.
- Fixed `catalog-note backfill` ignoring `--cwd` / `LAZY_REPO_ROOT`, which could seed the catalog into the wrong checkout when invoked headlessly from another repo.

### 8.1.2 — 2026-09-12 UTC

- Fixed skills, agents, commands, and installer steps that called plugin CLIs in bare form, which crashed with exit 126 whenever the executable bit was missing — install no longer silently drops steps.
### 8.1.1 — 2026-09-11 UTC

- Fixed `lazy-spec.drive`, `lazy-spec.install`, and `lazy-spec.sync-with-code` stalling in permission modes without `Glob`/`Grep` (e.g. Claude Code's `auto` mode) — they now resolve notes, the wiki binary, and diagram fences via `find`/`ls`/`grep` instead.

### 8.1.0 — 2026-09-11 UTC

- New `research` document type: a two-zone `research.md` (operator states the question and scope, researcher writes findings and conclusion) that starts life as `research-design` and graduates to a `research-report`, each with its own review class, stage tracking, and playbook.
- Coordinators now catch a source document being re-approved after a document that depended on it was already approved — the dependent document reopens (approved → draft) instead of keeping a stale sign-off.
- Fixed product- and catalog-level notes to seed through the same path as every other document, so they pick up the right product tokens, template layer, and icon instead of a hand-copied, generic template.

### 8.0.0 — 2026-09-11 UTC

- **Breaking.** `/lazy-spec.doctor` is now `/lazy-spec.audit` — no compatibility stub, and it no longer repairs. It only reports read-only findings for the marketplace's single core doctor to act on; the one repair that had no other home became `lazycortex-specs upstream-doctor --apply`, releasing an upstream unit frozen behind a since-closed request.
- The catalog coordinator now recognises an asset's document by its declared type instead of a fixed list of eight filenames — a freely-named `vision`, `use-cases`, `ui-design`, or any other typed document now reliably wakes it instead of being silently dropped.
- The wiki-pin backfill now covers every role whose template carries a pin, including `vision`, `use-cases`, and `ui-design`, which it previously skipped.
- Request routing is now correctly attributed to the catalog coordinator rather than the asset coordinator in both docs and code, closing a gap where a pre-launch rollback's document list could go missing.
- The gate that blocks an out-of-order forward flip is enforced again — the coordinator's own invariant list had drifted to describe a precondition check the code no longer performed.
- Each of the sixteen shipped document types now has its own icon in the file tree, instead of seven types sharing one generic glyph.
- The layout protocol was split into three focused protocols (file roles, status-note structure, layout proper), and the lifecycle protocol shed its narrated example and pre-launch rollback chapter into their own docs — existing `Part N` references still resolve.
- Several stale counts and cross-references were corrected across the docs: the document-type count, the spawnable asset types, the upstream mirror location, and misdirected chapter pointers.

### 7.6.0 — 2026-09-09 UTC

- Typed documents (design, vision, tech, etc.) are now icon-painted correctly in Obsidian — previously only the three folder-marking notes had a matching rule, leaving every other document type unpainted.
- New `note-drop-key` coordinator verb removes an unrecognized `spec_*` key from a folder note, closing a gap where an unknown key could only be reported, never fixed.
- Doc-type backfill no longer mistypes level notes (product and catalog-root notes), and now strips a `spec_doc_type` key it had written on them in error on earlier runs.

### 7.5.2 — 2026-09-09 UTC

- **Breaking:** The `upstream/` mirror tree now lives at the repository root instead of under the spec content-root — mirrored source units sit outside `specs/` (or your configured `spec.vault_root`) since they aren't vault content until a request accepts them in. Existing mirrors move location.
- `lazy-spec.install` now silently repairs a stale `terminal.routing` writer slot on the `requests/*.md` review class instead of asking, fixing installs where `lazy-core.autosetup` skipped the question and left the `# Routing` section never written.
- The plugin manifest now declares the `spec.coordinator` and `spec.catalog-coordinator` experts it provides, so the agent-model tier installer can correctly provision and prune their model grants.

### 7.5.1 — 2026-09-08 UTC

- Fixed `deferred` asset-state detection to be judged by document stages alone — stray note lines or open questions no longer block it, and a single live document alongside deferred ones now correctly returns the asset to normal gate tracking instead of miscomputing its state.

### 7.5.0 — 2026-09-07 UTC

- New `deferred` asset state (grey) for assets whose documents are all parked with only pending Review rows — distinguished from `waits-operator` (orange), since parked work isn't an operator queue item.
- Folder notes with no matching state now fall back to a type-based color instead of losing their icon.

### 7.4.0 — 2026-09-07 UTC

- Fixed `# Gates` accumulating a duplicate "flipped" record on every gate flip — the reason for a flip now lives only in the run log, so the section holds just the launch checkboxes.
- Fixed checkbox-callout hints and attribution collapsing into the checkbox line in Obsidian's task view — a blank quote line now separates them so the whole line renders.
- New `deferred` spec stage lets a document (e.g. one freshly created by `lazy-spec.sync-with-code`) sit aside until a `Review` checkbox promotes it to draft, without the coordinator touching it in the meantime.
- Level gates for optional documents (`design.md`, `ui-design.md`, `tech.md`) now correctly close when the document is simply absent, not only when it's approved.
- Folder icons are now driven by document type alone — dropped the separate "all gates done" and per-drift-state icons.
- `spawn-product` no longer requires the catalog root's vision gate to be closed first.
- **Breaking:** `lazy-spec.sync-with-code` no longer touches the product tech doc — `tech.md` is fully hand-written now; the skill only ever surfaces user-visible behavior candidates for the design doc.
- Fixed a coordinator wake bug where a dependency-ready or release crossing landing with no other trigger on the same tick could be silently dropped instead of waking dependents.
- The two tech document templates (`system-tech`, `vault-tech`) now carry verbatim canonical text with attribution in every section comment (arc42, IEEE 1016, ISO 25010).
- New `lazy-spec.catalog-coordinator` agent handles product- and repo-level system documents (vision/design/tech), separate from the asset-level coordinator.
- `lazy-spec.install` now seeds the request inbox into the spec catalog's wiki scope automatically, without asking.
- Every question a `lazy-spec.*` skill raises now shows a context block — what's being asked and why — before the question itself.
- Fixed gate dispatch, upstream ticks, and inline icon repaint failing on a consumer install with no dev plugin directories — sibling-plugin resolution now falls back to the installed plugin cache, picking the newest cached version.


### 7.3.1 — 2026-09-05 UTC

- The vision templates' Requirements guidance now separates a goal from a requirement: a goal names the state the operator wants, a requirement names what the system is obliged to do to reach it. A line that restates the goal with the system as its subject belongs in Goals.

### 7.3.0 — 2026-09-05 UTC

- New `vault-tech.md` template gives the vault root and its Products section a tech document of their own, separate from a single product's system tech doc.
- The `system-tech.md` template was rewritten around a canonical section set, each section carrying its definition verbatim from arc42 and IEEE Std 1016-2009 with attribution.
- `[!decision]` is now the single decision callout every design, architecture, bug, and system-tech writer uses, so a recorded fork reads the same wherever it lands.

### 7.2.0 — 2026-09-05 UTC

- Vision documents' Design Concept section is no longer capped at one paragraph — length now follows the actual substance — and a vision no longer references its own design, since a source document doesn't cite what's built from it.
- Section explainers across every spec template now quote the classic canon verbatim (Wiegers, IREB, ISO/IEC/IEEE 29148, arc42, ISTQB, Cockburn, Osterwalder) with attribution, replacing the previous home-grown wording.
- Vision's Requirements section now carries the canonical requirement definition (ISO/IEC/IEEE 29148 §3.1.19/§5.2.4, INCOSE); the constraint definition it used to carry moved into a new Constraints section on the design templates.
- The doc-height protocol governing how much content belongs in each spec document now applies as one uniform ladder across every document kind, keyed to asset level rather than feature level; obligations are stated only at their own height, with references running strictly upward — a lower document cites the one above it, never the reverse.
- Fixed the `ui-design` template's Mockups section, which had stopped linking to its HTML mockup attachments.

### 7.1.0 — 2026-09-02 UTC

- Vision templates gain a `Requirements` section: hard constraints the solution must not violate, owned by the vision alongside its goals — the sibling design works within them and never restates them.
- Vision documents drop their `Risks` section — risks now live only in design documents, worked rather than raw; a raw risk that constrains the solution is a vision requirement instead.

### 7.0.0 — 2026-09-02 UTC

- **Breaking:** New `vision` document kind — products and the vault now get a `vision.md` (plus `system-vision.md` / `vault-vision.md`), with doc types, per-asset-type contracts, class seeds, and playbook wiring anchored to it in place of the previous design anchor.
- **Breaking:** The `/lazy-spec.audit` skill has been removed from the shipped plugin — its checks now live only in this project's own dev tooling, with no replacement command for consumers.
- **Breaking:** The `decide` skill is renamed to `record-decision`.
- **Breaking:** The `finalize-branch` skill is renamed to `rebase-pins`.
- `create-from-code` and `create-asset` now author a vision document up front, offer optional docs, and mark decision forks explicitly; project-level pins no longer carry a stray product axis.
- New project-level `decisions.md` at the content-root, so decisions no longer have to be recorded per individual asset.
- `use-cases.md` is now allowed at the product root and the vault content-root, not only per asset.
- New doc-height protocol governs where content belongs across design classes — Why/Rejected reasoning now belongs only in decision records, never inline in design prose.
- Template section explainers are now HTML comments (no longer visible in generated docs), and the product-level design template is retyped `system-design`.
- The promote primitive replaces a `[!decision]` block with a self-describing line — the record link followed by the thesis — instead of a bare wikilink, so an unwoven replacement still reads on its own.
- Fix: the coordinator-dispatch worker derives the commit sha and author for a path-only wake item, so a manual (no-daemon) wake no longer re-fires forever on operator commits it has already handled.

### 6.3.0 — 2026-08-30 UTC

- New mandatory vault spec (`design.md`) at the catalog root — `lazy-spec.install` now seeds a draft, and `lazy-spec.product-config` refuses to register the first product until it exists.
- Fixed a bug in the upstream-sync tick that fired a spurious commit for every unrelated upstream-repo commit, even ones outside a unit's mounted path — the revision now advances only when the synced content actually changed.

### 6.2.0 — 2026-08-27 UTC

- `lazy-spec.upstream-run` no longer leaves an uncommitted, icon-less unit note behind if the daemon is killed mid-write — the note write is now folded into the same commit step during advance, accept, and release.
- Documents seeded from a request via a launch checkbox now inherit the request's attribution correctly: the folder-note's `spec_source_requests` frontmatter list and its `## Source requests` body section stay in sync, and the inherited attribution is quoted like every other writer produces it.
- Container folder-notes (product/category groups) can now carry their own group-level coordinator-rules layer.
- **Breaking:** Spawning from a request now creates only the folder-note — every document, including `design.md`, is seeded empty and opened for review individually by ticking its own launch checkbox, instead of every document being created and opened at once.
- The coordinator's wake dispatch now tracks a per-note dispatch cursor, cutting duplicate wakes and keeping daemon bookkeeping out of the note's operator-facing `# History` section.
- Generated section explainers on spec notes now render as HTML comments instead of italic text — visible while editing, invisible in reading view.
- `lazy-spec.doctor` no longer false-flags valid iconize/wiki-pin frontmatter keys, and its design-section check now matches the current design template (`Overview`/`Behavior`) instead of the retired `Requirements`/`Changes` roster.
- New opt-in `use-cases.md` and `ui-design.md` document types, each with its own template and review class, wired into the feature/change definition chain — architecture writing now waits on ui-design when the step is opted in.
- Fixed review-verb selection so the coordinator opens `lazy-review.start` for a fresh writer round and uses `carry` only to legalize an already-reviewed candidate into a finalized document.

### 6.1.0 — 2026-08-24 UTC

- New opt-in `use-cases` and `ui-design` document types can now join a spec's definition chain, with their own templates, dedicated review classes, and installer/config wiring — refined through several follow-up fixes to stale enumerations, note-check keys, and the architecture write precondition.
- Fixed review-verb selection so a writer round now starts correctly, with candidates legalized into the finalized document via `carry` + `lazy-review.start`.
- Installing no longer asks about the daemon — spec routines register unconditionally instead of being silently dropped when `daemon.enabled` was unset.
- The document writer now resolves a document's language via the `resolve-language` verb before writing prose, fixing documents that mixed the vault's language with leftover English template boilerplate.
### 6.0.1 — 2026-08-21 UTC

- Fixed the draft-stage document icon in Obsidian: newly created spec documents no longer trigger an Iconize error from a nonexistent icon.

### 6.0.0 — 2026-08-21 UTC

- **Breaking:** Documents in the spec catalog are now typed (`feature`, `change`, `bug`, `dev-plan` → `code-plan`, etc.) instead of loosely categorized — each type declares its own tools and playbook, `spec.doctor` validates assets against their declared type, `create-asset` takes a type and starter document, and a new `add-asset-type` wizard registers custom types.
- **Breaking:** Document templates no longer ship a head "explicator" block and the designer no longer extends the skeleton — the template is the whole starting document.
- **Breaking:** Catalog folder structure is free-form now — the `subsystem` layer and breadcrumb trail are gone.
- **Breaking:** `decision-candidate` requires an explicit operator verdict before it can proceed. A new decisions registry (`decisions.md`, the `spec.decide` verb) assigns approved decisions a `D-NNN` id and moves them into the registry on approval.
- `spec.upstream` replaces the old split-repo handoff/import for pulling in external design sources, with its own config schema, a doctor scan, an automatic fetch/detect worker, and postpone/cancel toggles for units still in flight.
- New architecture stage: a dependency graph between assets, an acceptance cycle, and `spec.drive` — a session orchestrator that drives one spec through review end to end. The planner can now mark a request "already covered," and the architect's decomposition links back to its design doc.
- **Breaking:** The coordinator now drives asset sequencing directly — the old `gate_tick` decision layer is gone. It reads each asset's declared type and tools and loads only the playbook chapters that type needs.
- New `spec.lookup` (search the spec tree without spinning up an agent) and `spec.coverage` (gap-scan code against the spec tree) skills; `sync-with-code` now reconciles one asset at a time instead of a whole product.
- Change assets now cascade their delta into the feature docs they touch, with a "Send to dev" handoff checkbox and a `push-question` verb for routing a design question back upstream through review.
- Requesting a change against a feature that hasn't launched yet now offers a pre-launch rollback (cancel, stop, drop pending plans, walk gates back down) instead of forcing a full change cycle.
- Dev-plan/test-plan/dev-report/test-report become an opt-in quartet — a request can scaffold with no plans at all, `gate-tick` promotes plans/reports directly, and test plans/reports now lead with their verdict.
- New launch-checkbox ladder in `# Gates`: ticking a checkbox dispatches the right expert job with guidelines context, gates reconcile downward automatically, and a job that dies now halts the asset (with a plain-English halt reason) instead of leaving it stuck.
- New automatic backstops for stuck state: a `sanitize` routine, `doctor --apply`, and a weekly autocheckup that find and repair stuck drafts and similar drift on their own.
- **Fixed:** a completed launch job could get stuck "already queued" forever because its dedup key was never released, `gate-tick` could miss job completions outright, and a failed dispatch could silently lose its wake — a new `spec.collect` routine now wakes `gate-tick` on every finished job, and the git-watch routine retries failed items instead of dropping them.
- Coordinators now detect when they're stuck cycling with no progress and stop instead of spinning forever.
- Coordinator, upstream, and playbook bot commits now repaint status icons inline, and out-of-the-box iconize registries ship for every spec status.
- `# History` lines and halt callouts are now localized to the product's configured language, driven by a single repo-wide language chain.
- New alias categories (`alias_of`) — a category can point at another and inherit its templates and semantics.
- New top-level `system-design`/`system-tech` asset types for system-level specs, with review roles regrouped to match.
- Catalog container folders follow a three-tier coloring canon, and upstream/intake/product folders get default icons out of the box.
- **Breaking:** `spec.default_language` is gone — only `spec.language` and the root `language` key control document language now.
- **Breaking:** `spec_handoff_ready` is replaced by `spec_draft` — an asset is ready by default unless `spec_draft` says otherwise.
- **Breaking:** Diagrams are now something an expert can choose to draw, not something every skill is obligated to produce.
- **Breaking:** Every artifact was renamed from the old `spec.*` prefix to `lazy-spec.*` — commands, skills, and agents invoked by the old names no longer resolve.
- Coordinator bookkeeping (busy-guard "declined" markers, job-completion markers) moved out of document frontmatter into internal runtime sidecars — spec documents stay clean of bot bookkeeping.
- `spec.doctor` now checks the terms dictionary for consistency, and install seeds the mandatory terms aspect automatically.

### 3.6.3 — 2026-08-07 UTC

- `/spec.help` is now found when you ask which verb creates or advances a spec, or how the readiness gates work, not just by an exact match on its own output.

### 3.6.2 — 2026-08-06 UTC

- Skill and agent descriptions rewritten to lead with the trigger that should invoke them, so `spec.*` skills get matched more reliably to the request that needs them.

### 3.6.1 — 2026-08-05 UTC

- Fixed the spec-apply worker committing arbitrary unrelated worktree changes alongside its own edits — it now stages only the files its own pass touched.

### 3.6.0 — 2026-07-30 UTC

- New `/spec.import` skill imports exported spec designs from another repo, read-only — fetches by ref, lets you pick which exported assets to land, and auto-registers the import only when something was actually exported.
- Import runs are now resilient: ref switches on an already-cached checkout are handled, a bad entry in `spec.imports[]` no longer aborts the whole run, and `spec.doctor`'s drift check for imported docs no longer false-positives.
- `handoff.stop_after` now reliably drops post-stop docs from the scaffolded layout, fixing a default mismatch between the scaffolder and the option.

### 3.5.2 — 2026-07-28 UTC

- Fixed asset creation being refused at the précis step under lazycortex-core 5.19.0: it staged the folder-note before committing it, which the git guard's new pathspec discipline rejects. It now names the folder-note in the commit pathspec instead, leaving your index alone.

### 3.5.1 — 2026-07-26 UTC

- New design-doc skeleton for products, features, and changes — captures Overview/Goals/Principles/Design/Behavior/Known Limitations/Boundaries, adds a conditional UI-layout section, and drops the old Roadmap section.
- Fixed a hard failure from the dead `c4-container` diagram kind (spec steps now request `architecture` diagrams); a new mechanical check also catches hand-written diagram fences that skipped the drawer, which previously could pass review silently.

### 3.4.0 — 2026-07-23 UTC

- Review classes are now shared across the whole spec vault: one design / plan / tech / bug set serves every product, so registering additional products no longer duplicates the class set. A product whose review experts differ still gets its own per-product override.
- Install now seeds the request-router agent's model tier automatically.

### 3.3.0 — 2026-07-23 UTC

- Repo entries can set `local_path: "."` to mean the current checkout — same-repo products now resolve correctly across dev and runtime checkouts, with no hardcoded absolute paths needed. Re-run `/spec.install` (or `/plugin update`) to pick up the new resolver.

### 3.2.0 — 2026-07-21 UTC

- Fixed `spec.request-open` / `spec.request-apply` routines re-dispatching every 5 seconds forever; they now default to a 60-second interval and correctly exclude the requests folder-note. Re-run `/spec.install` to apply the fix to existing vaults.

### 3.1.1 — 2026-07-15 UTC

- `spec.product-config` and `spec.install` now write coarse, recursive `**` scope-root masks for `lazy-review.scan` — one per-product mask with an active-only filter, replacing the old per-class glob-union generator, so new categories, doc-kinds, and nesting depths reach discovery with zero config edits.
- Fixed generated sieve masks missing the content-root prefix, which could silently blind `lazy-review.scan` under the default `specs/` layout.

### 3.1.0 — 2026-07-12 UTC

- `spec.product-config` review-class generation now produces four behavior-keyed classes (design/plan/tech/bug) with wildcard globs covering every asset category, migrates legacy per-category classes automatically, and verifies expert names before saving — closing a gap that could leave testers unregistered.

### 3.0.2 — 2026-07-08 UTC

- The install skill now derives its target scope from where the plugin is actually enabled (via `lazycortex-core detect-scope`) instead of the install record's `scope` field, so its config lands at the correct project-vs-user scope even when the two have drifted.

### 3.0.1 — 2026-06-28 UTC

- Spec designs now describe intended behavior, not current code state — `spec.create-asset` and the feature/change design templates forbid writing existing gaps or unimplemented branches in as limitations unless an explicit operator decision narrows scope.

### 3.0.0 — 2026-06-23 UTC

- **Breaking:** Product-level `design.md` and `tech.md` now live directly at the product root instead of under a `docs/` subfolder. Existing vaults must move `<product>/docs/design.md` and `<product>/docs/tech.md` up one level and delete the empty `docs/` directory. `spec.doctor` flags stray `docs/` folders and the now-reserved product slugs `design` and `tech`.
- **Breaking:** Asset notes now have a structured three-section body — `# Summary`, `# Gates`, `# History` — owned and protected by the plugin (no more `# <slug> — status` title or H2 `Gates`/`History`). `spec.doctor` validates this shape and reports notes still using the old form; existing vaults re-author note bodies into the new shape.
- **Breaking:** New `spec.vault_root` setting (default `specs`) keeps your spec tree in a subfolder separate from the repo root. Subsystem folders and the shared `requests/` inbox are created under `<vault_root>/`, the inbox is always tracked even when empty, and path resolution strips the vault-root prefix when callers pass repo-root-relative paths. Existing vaults move their subsystem folders and `requests/` under the chosen root.
- Category and product-root folder-notes now carry a `# Summary` with an LLM-written précis and a live asset-count statistics line that refreshes automatically after every child-mutating skill (`spec.create-asset`, `spec.set-stage`, `spec.flip-gate`, …). A new `render-container-stats` CLI subcommand refreshes a container note on demand.
- `spec.refresh-sources` regenerates the `# Summary` précis (and container stats) alongside the existing source-attribution re-projection.

### 2.1.1 — 2026-06-15 UTC

- `/spec.install` now seeds review-class writers in the correct schema shape — single-object `history` / `terminal.routing` writers carrying `section` + `position`, with the deprecated `repo` field dropped — and references the `review.historian` expert. Fixes new spec installs producing review classes the audit rejected.

### 2.1.0 — 2026-06-14 UTC

- During `spec.install`, a new sub-step offers relevant routine protocols for the spec routines and merges the operator's chosen ones into the routine config automatically.
- Fixed `spec.product-config` incorrectly scaffolding a per-product `requests/` folder — the request inbox is vault-wide (`<vault-root>/requests/`) and is now set up there; `spec.doctor` and the layout / config / sources protocols were updated to match.

### 2.0.0 — 2026-06-10 UTC

- **Spec-conformance rebuild (breaking).** Gates are now flat, products live in `lazy.settings.json`, and assets are organized by category with per-category template folders. Re-run `/spec.install` after updating.
- Request handling split into two writers — a routing writer that owns the `# Routing` section and a consumer-supplied interpreter that handles content questions — with every operator tick-list always marking at least one recommended option (`★`).
- The request apply transition is now a deterministic Python primitive instead of an LLM agent: it parses a structured `<!-- routing-decision -->` block, scaffolds spawned assets via the new `scaffold-asset` CLI, distributes the request body, maintains `# Sources` projections, and opens a review cycle on every populated document — in one atomic commit.
- New `# Sources` model: `spec_source_docs` and `spec_source_requests` frontmatter render into `## Docs` / `## Requests` projections with shape-aware default displays; new `/spec.refresh-sources` primitive re-projects them.
- `request_status` collapsed to `{draft, accepted, rejected}`; adapted to the lazy-review v4 review contract throughout.
- Gate cascade hardened — `/spec.gate-tick` promotes `spec_stage` draft→approved and `/spec.flip-gate` auto-promotes an empty `plan.md` to draft, each landing as a single atomic commit.
- `/spec.install` adopts the quiet-install model: scope derived, drift resolved by the file-sync policy, daemon-gated routines, read-first questions only for genuine project config.

### 0.1.7 — 2026-04-26

- (No user-facing changes; internal autobumps from cross-cutting commits — versioning callout sync and a logging-rule description sync. See `docs/changelog.md` for commit-level detail.)

### 0.1.5 — 2026-04-24

- (No user-facing changes; internal plumbing — execution-discipline waiver added to the `lazy-specs.help` command and plugin-dev folder-note gitignore cleanup.)

### 0.1.4 — 2026-04-19

- Internal plumbing — seeded `.claude-plugin/overview.md` so the plugin meets the minimum marketplace surface required by `tool.doctor`. Still a namespace placeholder with no shipped skills; downstream plugins and the marketplace can now depend on the namespace ahead of the first real skill landing. No functional changes.

### 0.1.2 — 2026-04-19

- Internal plumbing — removed an empty `settings.json` stub. No functional changes.

### 0.1.1 — 2026-04-18

- Internal manifest metadata update; no functional changes.

### 0.1.0 — 2026-04-17

- Initial release.

## lazycortex-obsidian

### 8.0.3 — 2026-12-30 UTC

- The icon repaint that follows a commit no longer leaves your working tree dirty with its own changes. A note without frontmatter now gets its icon committed, and a note that cannot be committed gets its previous text back, with a warning that names it.
- Large icon repaints after a commit are faster and survive being cut off. Notes are committed in parts of 25, and the next run picks up the ones left over.
- An icon callback that does not answer within 10 seconds now costs a run one wait instead of one per note. Notes that depend on it keep their current icons and are named in the result.
- `/lazy-obsidian.iconize-config` can now run the validation of a new icon entry, which its permissions previously did not allow.
- The plugin now declares its icon repaint command, so the current `lazycortex-core` can run it from your shared routine settings.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 8.0.2 — 2026-12-25 UTC

- Icon incidents now close on their own once their cause is gone, such as a removed icon-map, a registry file no plugin ships any more, or a callback that was deleted or is no longer used, instead of staying open for good.
- An icon registry file that is not valid UTF-8 is now skipped and reported by name, instead of stopping all icon painting and blaming a healthy icon-map.

### 8.0.1 — 2026-12-25 UTC

- `lazy-obsidian.install` no longer stops on permission prompts while syncing CSS snippets, so unattended rollouts get past this step; locally edited snippets are still merged as before.

### 8.0.0 — 2026-12-22 UTC

- **Breaking:** Iconize keeps its recently used icons inside its `settings` block, and earlier releases looked for them at the top level. Manifests that an earlier release already processed still carry that list, so every icon pick on any device shows up as manifest drift. Running `/lazy-core.setup` applies a migration step that strips the list from `.obsidian.manifest.json`. It leaves every other key, its value and its order unchanged, and it never touches `.obsidian/`.
- Iconize's recently used icons are now found inside its settings block. Capture and drift checks leave them out, the personal-state strip removes them, and deploy keeps each device's own list.
- The vault manifest and the merged Iconize icon map are now written in the canonical JSON layout. Short lists of plain values sit on one line, and the data check finds nothing in them. Obsidian's own config files keep the layout Obsidian writes.
- Icon sync now reports an icon map, plugin registry file or callback that exists but can't be read to the error ledger as a warning, and it closes the incident once the file reads again. A rejected sync path is reported the same way. A vault with no icon map stays silent.

### 7.1.2 — 2026-12-20 UTC

- Fixed plugin installation and snippet enabling in the diagram and iconize install skills: they now pass the vault's `.obsidian` folder as `--vault`, so the Obsidian CLI targets the right vault.

### 7.1.1 — 2026-12-20 UTC

- Fixed parallel Obsidian plugin installs failing with `FileNotFoundError`. Installs in different repositories shared one temporary file in the bundle cache and removed each other's files. Each write now uses its own temporary file.

### 7.1.0 — 2026-12-09 UTC

- The icon-map merge is now three-way. It compares your map and the shipped template against a snapshot of the template your map was last merged from. A value only the template changed is taken, and a key the template dropped that you never touched is removed. You are asked only about keys both sides changed. A map with no snapshot yet merges the old two-way way and gets its snapshot once the merged map is in place.
- A plugin directory that the environment exports but that is no longer on disk no longer hides the installed copy of that plugin. Its icon rules apply again, and the run names each stale directory on stderr.
- The tag-page agent lists the subagent types it may dispatch, so a session started for it no longer loads the listing of every other agent.

### 7.0.7 — 2026-12-06 UTC

- `lazy-obsidian.iconize-sync` now tells a broken plugin resolve (no plugin directory found) apart from a normal vault whose plugins ship no icon registry. The diagnostic gives per-stage directory counts, and paths that no longer exist on disk are not counted.

### 7.0.6 — 2026-12-02 UTC

- The iconize protocol now documents that `stage_colors` is read only through a matcher's lookup spec (`{"from": "stage_colors", "key": "{{frontmatter.stage}}"}`). A table that no matcher names paints nothing, and a stage missing from the table gets no colour.

### 7.0.5 — 2026-12-02 UTC

- The iconize reloader no longer misbehaves on a shared debounce timer, an unguarded file watcher, folder notes with CRLF line endings, `$` in folder names, or icons stripped while you type.
- The diagram-fit (`ascii-fit`, `mermaid-fit`) and callout CSS snippets now follow the same styling as the `lazy-html` plugin, so diagrams and callouts look the same in Obsidian.

### 7.0.4 — 2026-11-29 UTC

- Install skills now run against the installed copy of `lazycortex-core`, even when the current repository carries plugin sources. The in-repo sources are used only when you export them explicitly or the calling plugin itself runs from them.

### 7.0.3 — 2026-11-27 UTC

- Icon sync, tag-page generation and vault-manifest commands now find this repo's install from any subdirectory, worktree or branch, and never pick up another project's install.
- An authored `paint_roots` in the icon map now survives the merge with the shipped map and no longer raises a conflict.
- Installing an Obsidian plugin and enabling a CSS snippet now refuse a git working-tree root passed as the Obsidian config directory, so they no longer write into the repository itself.

### 7.0.2 — 2026-11-22 UTC

- The icon install now merges the shipped icon map into the vault's own through a new `icon-map-merge` verb. Your entries are kept, new shipped ones are added, and a conflicting value is asked about once per key. The routine registration goes through the core reconcile verb, so a background setup run can complete the install without an operator.
- The install now resolves the plugin root against the repository being installed. A background setup run started from another checkout reads the installed plugin, not that checkout's sources.

### 7.0.1 — 2026-11-21 UTC

- Install and Iconize install no longer fail when run as a background setup agent: writes into the protected `.claude/` tree now go through core CLI verbs, and every settings call names the target repository instead of the agent's working folder.

### 7.0.0 — 2026-11-21 UTC

- **Breaking:** The vault manifest `.obsidian.manifest.json` no longer carries per-user state: Obsidian bookmarks and Iconize's recently used icons. Updating strips both entries from an existing manifest, and `/lazy-core.setup` applies it. Each device keeps its own `.obsidian/bookmarks.json`, which is never touched.
- Bookmarks and recently used icons now stay per device. Capture no longer records them, deploy never writes them (even from an older manifest), and drift no longer reports them.
- Icon sync and tag-page generation no longer stop at the first bad item. They carry on with the rest and report every per-item failure.

### 6.2.3 — 2026-11-14 UTC

- Iconize icon priority gains a terminal-state band (500-599), and the error band moves to 600-699. A cancelled note now stays grey whatever `spec_state` it still carries, while halted, conflicted and failed-upstream-fetch states move to the error band.

### 6.2.2 — 2026-11-13 UTC

- _no user-visible changes_

### 6.2.1 — 2026-11-12 UTC

- Shorter skill and agent descriptions across the plugin (audit, capture, deploy, diagram-install, iconize-install, iconize-sync, install, and the tag-pages agent). Each now states only when to invoke it and what sets it apart from its siblings, which cuts the context the plugin costs in every session. The tag-pages agent no longer carries example dialogues.

### 6.2.0 — 2026-11-10 UTC

- `tag-pages apply --templated` writes descriptions for new tag pages from a template, with no agent run needed. The tag-pages agent and the plugin skills now go through the `tag-pages`, `plugin-install` and `snippet-enable` commands.
- A failed `plugin-install` write now restores the whole bundle, and a dry run writes nothing. An offline run with no cached catalog installs the cached bundle, the same way deploy resolves it.
- `lazy-obsidian.install` again reports the tier-seed step as seeded or unchanged.
- `lazy-obsidian.update-plugin` documents its failure modes more clearly.

### 6.1.3 — 2026-10-06 UTC

- Icon sync now finds icon registries shipped by other installed plugins through Claude Code's install registry (`installed_plugins.json`) instead of walking the plugin cache. Previously it could pick up a stale older copy, not the version you have enabled.

### 6.1.2 — 2026-10-02 UTC

- Fixed Iconize file icons reverting to their old colour on mobile: `iconize-reloader` no longer re-reads `data.json` after its own folder writes, so Iconize's pending in-memory icons are kept. External changes and the manual reload command still re-read.

### 6.1.1 — 2026-09-30 UTC

- `lazy-obsidian.update-plugin` no longer downloads and searches the ~4 MB Obsidian community registry by hand. A new `lookup` command in the vault-manifest script fetches the registry once a day, caches it, and prints the plugin's GitHub repo, so headless installs no longer stall on that step.

### 6.1.0 — 2026-09-30 UTC

- Iconize settings now survive a manifest deploy. Capture keeps Iconize's settings block (settings, rules, recently used icons) and drops only the per-path icon entries. Deploy restores that block like any other plugin's settings.
- The bundled `iconize-reloader` (2.4.2) re-asserts the frontmatter field names whenever Iconize rewrites its `data.json`, and never creates that file itself.
- Iconize sync and plugin update no longer need `jq`, and text I/O is explicitly UTF-8, which helps on Windows.

### 6.0.2 — 2026-09-28 UTC

- Iconize registry discovery now also includes the newest cached version of every plugin the dev directories do not cover, resolved at call time, instead of seeing no cached plugin at all whenever dev directories are set.
- Frontmatter rewrites no longer corrupt notes with an empty, CRLF, or end-of-file frontmatter block, and icon values that broke YAML are now quoted; file mode, symlinks, and line endings are preserved on write.
- Frontmatter writes are safer on read-only vault folders: a leading BOM no longer duplicates the block, temp files use unique names instead of a fixed name that could clobber a user file, and the in-place fallback now restores the original note if the write itself fails.
- Vault capture now recognizes a shipped CSS snippet even when saved with CRLF line endings, instead of treating it as a vault-modified copy and pinning its contents.

### 6.0.1 — 2026-09-24 UTC

- This plugin's skills and agent no longer write a run log on every invocation — logging is now opt-in per artifact, so a typical run costs fewer tool calls.

### 6.0.0 — 2026-09-23 UTC

- The audit no longer offers to repair the vault. It used to ask the operator to pick between two routes and then run the chosen one; now it names both routes in the finding and runs neither.
- The plugin publishes both repair routes through its manifest, so the checkup command offers them alongside the core ones.
- The audit writes a run log again, having previously opted out of logging.
- The install and the vault-plugin updater resolve this plugin's own sources from the authoring checkout before the install cache.

### 5.4.0 — 2026-09-21 UTC

- Re-running the Obsidian install (or `lazy-obsidian.iconize-install` on its own) now repairs an existing repaint-routine registration instead of leaving it frozen at whatever shape it was created with — the watch mode, worker command, and commit identity are brought up to the current shipped values automatically, while your own interval, branch, and halt-behavior tuning is left untouched.

### 5.3.1 — 2026-09-20 UTC

- The vault-safe markdown rule now calls out ISO 8601 timestamps (e.g. `2026-09-07T00:00:00Z`) as the one frontmatter value with a colon that's safe to leave unquoted — everything else with a colon still needs quoting to avoid Obsidian silently dropping the frontmatter block.

### 5.3.0 — 2026-09-14 UTC

- Vault deployment now installs the actual theme files, not just the theme's name — resolved through Obsidian's community theme catalog and cached locally so a later redeploy works offline too.
- Theme files are now overwritten on every deploy, just like settings, snippets, and plugins already were, so a stale or broken theme copy in the vault gets replaced automatically instead of needing manual deletion.

### 5.2.4 — 2026-09-14 UTC

- Dry-run for every repaint command (`sync-paths`, `reconcile`, `reconcile-plugin`, `reconcile-dirty`, `reconcile-commit`) now only lists notes whose frontmatter would actually change, instead of listing every candidate note.
- A repaint's callback now runs from the resolved vault root, not the worker's launch directory, so it reads the right vault's settings and operator overrides when invoked from elsewhere.

### 5.2.3 — 2026-09-12 UTC

- Fixed the install skill invoking the core CLI as a bare command, which failed with exit code `126` on a checkout without the executable bit set — calls now route through the Python interpreter.
### 5.2.2 — 2026-09-11 UTC

- Fixed `lazy-obsidian.install` aborting silently before syncing anything in sessions without a `Glob` tool (e.g. Claude Code's `auto` permission mode) — rule, target-directory, and CSS-snippet listings now use `ls`, so installs complete again.

### 5.2.1 — 2026-09-11 UTC

- Iconize callbacks now run by their own shebang instead of relying on the file's execute bit, so a callback stripped of exec permission by mobile sync (or any mode-blind git client) produces its icon again instead of failing silently; a callback with no shebang is now refused out loud instead of failing dark.
- Notes get type-specific icons instead of a generic fallback (design, architecture, code-plan, test-plan, bug, and system-tech previously all showed the same icon), and the reconcile step no longer gets stuck re-applying a note's own stale icon when it should be correcting it.
- The iconize installer can now actually finish installing — it was missing permission to dispatch the skill that registers the repaint routine, so that step always failed silently.
- Iconize-sync skill docs now match its real behaviour: previously-undocumented subcommands and exit codes are listed, the false claim that it clears icons on unmatched notes is corrected, and the personal icon-map's version key is now documented where the file format is specified.

### 5.2.0 — 2026-09-09 UTC

- Fixed icon-status rules with no icon name (colour-only) swallowing the whole match — colour now falls through to the first rule that actually names an icon, instead of leaving the note stuck with a null icon.
- `/lazy-obsidian.iconize-install` now sets the repaint routine's bot identity directly on the routine and prunes the legacy duplicate identity entry it used to leave in `experts`, which could permanently fail the expert preflight.

### 5.1.2 — 2026-09-09 UTC

- `lazy-obsidian.iconize-install` now verifies the registered repaint routine's content, not just its presence — a routine left over from an older install (drifted `command`, `watch`, or `ignore_halt`) is refreshed in place instead of silently kept stale.
- Unattended installs (e.g. via `lazy-core.autosetup`) no longer stall on a CSS-snippet merge conflict during `lazy-obsidian.install` — local edits are kept and reported instead of leaving the run stuck on `needs-interactive`.
- `lazy-obsidian.install` now retires dead `enabledCssSnippets` entries left in `appearance.json` when a snippet this plugin used to ship is no longer shipped.

### 5.1.1 — 2026-09-07 UTC

- Icon-map `resolve` callbacks now receive the candidate note's vault-relative path alongside its frontmatter, letting a callback answer from where a note lives (which product or content root owns it) instead of frontmatter alone.

### 5.1.0 — 2026-09-07 UTC

- Icon painting now stays inside declared vault roots (`paint_roots`, defaulting to the specs directory) instead of repainting the whole vault.
- Fixed icon repaint dropping a note's existing icon (or its colour entirely) when a state rule supplies only a colour and borrows the icon from the note itself.
- Fixed sibling-plugin icon rules being invisible outside a dev checkout — icon registries from other installed plugins are now picked up from the plugin cache on a normal (consumer) install too.
- `lazy-obsidian.audit`'s drift fix-loop drops the `waive` option, which never actually persisted anything.


### 5.0.3 — 2026-09-03 UTC

- Iconize Reloader bumped to 2.4.1: it now hides the wrong second icon Iconize was rendering on the alias part of aliased wikilinks in live preview, while leaving the correct path-side icon and reading view untouched.

### 5.0.2 — 2026-09-03 UTC

- New callout palette for `decision`, `gate`, and `asset-proposal` types — muted base colors with brighter same-hue variants for candidate and proposal callouts. Background, border, and title color are now painted explicitly, so themes that take only the icon color from `--callout-color` no longer render these blocks grey.

### 5.0.0 — 2026-09-02 UTC

- **Breaking:** `/lazy-obsidian.audit` now checks only vault-manifest drift (live `.obsidian/` config vs. the captured manifest) — the plugin-artifact coherence checks it used to run (version coherence across worker/hook constants, icon-map schema validity, two-writer cross-artifact coherence, protocol-doc sanity, skill cross-references, shipped CSS-snippet checks) are gone from this skill.

### 4.0.0 — 2026-08-27 UTC

- **Breaking:** `/lazy-obsidian.deploy` no longer bundles or restores a vendored theme — it only records the theme's name in the manifest; a vault missing that theme now shows `theme <name>: not installed`, and the operator installs it once by hand from Obsidian's Appearance settings.
- Fixed vault discovery for headless checkouts (CI, runtime clones) — it now resolves via the git repo's toplevel instead of requiring an untracked `.obsidian/` marker, so icon repaint works again; a missing `git` binary or a non-repo working directory now surfaces a clear error instead of failing silently.

### 3.1.0 — 2026-08-24 UTC

- New `lazy-obsidian.capture` / `lazy-obsidian.deploy` skills track a vault's whole Obsidian configuration as one file — `capture` snapshots `.obsidian/` into `.obsidian.manifest.json`, `deploy` rebuilds it on a clean checkout with every plugin at its latest release, and `lazy-obsidian.audit` now reports how far a live vault has drifted from its manifest. Credentials, per-device state, and Iconize's own database are left out.
### 3.0.0 — 2026-08-21 UTC

- **Breaking:** icon repainting no longer runs from a pre-commit hook — `.githooks/pre-commit` and its `sync-staged`/`install-hooks` subcommands are gone; a `lazy-obsidian.repaint` daemon routine repaints on each commit instead, fixing halts caused by leftover unstaged icon writes under automation. Upgrading from 2.x: rerun `/lazy-obsidian.iconize-install`, which now detects and removes the old shim automatically.
- **Breaking:** shipped hook short names moved into the plugin's namespace (`iconize-sync` → `lazy-obsidian.iconize-sync`, `HOOK_VERSION` 4.0.0) — any `hooks_enabled`/`hooks.disabled` entry still using the old token silently stops matching.
- Repaint commits now land under a dedicated `lazy-obsidian.repaint` bot identity and touch only notes whose sole working-tree change is the icon, so a repaint can no longer be mistaken for an operator edit or sweep up unrelated work; a new `sync-paths` op lets other coordinators fold repainting into their own commits.
- The end-of-turn icon repaint (Stop hook) is gone — it could cost tens of seconds on a dirty vault for a result the next commit recomputes anyway; repainting still happens on write and on commit, with `reconcile-dirty` available as a manual command.
- `/lazy-obsidian.install` no longer offers to merge a locally-edited rule against the shipped version — rule files are byte-compared and overwritten when they differ, while the tag-page template is seeded once on first install and never touched again.
- The tag-page template moved to the plugin's own namespace (`.claude/templates/lazy-obsidian.tag-page-template.md`); a vault already carrying the old name is migrated automatically, so an existing customisation isn't orphaned.
- New vault-markdown rule ships with every install: guidance on markdown constructs Obsidian silently reads as structure — bare `#` tokens, unquoted frontmatter values, `::` dataview fields, and angle-bracket placeholders.
- `/lazy-obsidian.install` now installs the shared CSS snippets in one step (previously only wired by `/lazy-obsidian.diagram-install`), and ships a new `callouts.css` snippet styling `[!decision]` / `[!decision-candidate]` callouts.
- Iconize fixes and additions: spec template trees are no longer painted; plugin-shipped icon registries can layer with priorities, a keep-on-no-match option, and new `when` predicates; a red matcher marks specs flagged `spec_halted`.

### 2.2.7 — 2026-08-07 UTC

- The iconize pre-commit hook no longer stages its own frontmatter repaints — it rewrites the working tree and reports what it touched, so an icon-colour update shows up in your *next* commit instead of the one in flight. In exchange nothing is left staged in your index behind a commit you did not ask for.

### 2.2.6 — 2026-08-07 UTC

- `/lazy-obsidian.help` is now found when you ask which verb handles folder icons, tag pages, or a community plugin, not just by an exact match on its own output.

### 2.2.5 — 2026-08-06 UTC

- Skill and agent descriptions rewritten to lead with the symptom that should send you to them — unpainted icons, mermaid fences overflowing the note column, a stale icon after a bulk frontmatter change — instead of listing what each one installs.

### 2.2.4 — 2026-08-05 UTC

- _no user-visible changes_

### 2.2.3 — 2026-07-23 UTC

- Install now seeds the tag-page agent's model tier from the shared canonical catalog.

### 2.2.2 — 2026-07-22 UTC

- The iconize install skills now target the repository they are dispatched against explicitly instead of inferring it from the current directory, so an automated multi-repo setup run scaffolds each vault's icon hooks and config into that vault rather than into whichever repo the run was launched from.

### 2.2.1 — 2026-07-08 UTC

- The install skill now derives its target scope from where the plugin is actually enabled (via `lazycortex-core detect-scope`) instead of the install record's `scope` field, so its config lands at the correct project-vs-user scope even when the two have drifted.

### 2.2.0 — 2026-06-10 UTC

- The vault installers (`lazy-obsidian.install`, `iconize-install`, `diagram-install`) drop their per-file create / overwrite wizards for the 3-case file-sync policy (write/merge silently, prompt only on a real conflict, orphans kept) and run the full hard-dependency plugin and chained-installer setup without per-step opt-ins.

### 2.1.1 — 2026-06-01 UTC

- `lazy-obsidian.install` no longer aborts when `installed_plugins.json` has a `projectPath` mismatch — only a missing or empty entry array stops the install. The skill also now resolves `lazycortex-core`'s `default-tiers.json` via `$LAZYCORTEX_PLUGIN_DIRS` before falling back to the plugin cache, matching the install convention used by all other `lazy-*.install` skills.
- Fixed latent crashes in `iconize_sync`: a `bytes + str` concatenation on the callback-timeout path now decodes correctly, a `Path|None` value is properly guarded before reuse, and a non-dict icon registry no longer causes an unhandled error.

### 2.1.0 — 2026-05-09 UTC

- `iconize-reloader` 2.4.0: when Notebook Navigator is installed alongside Iconize, the reloader now automatically aligns Notebook Navigator's frontmatter settings (`useFrontmatterMetadata`, `frontmatterIconField`, `frontmatterColorField`) to match the Iconize configuration on load — no more manual alignment of the two plugins. Re-run `/lazy-obsidian.iconize-install` to deploy the updated reloader.

### 2.0.0 — 2026-05-08 UTC

- **Breaking:** The tag-pages agent has been renamed from `obsidian.gen-tag-pages` to `lazy-obsidian.gen-tag-pages` to match the plugin's namespace convention. Update any dispatch strings, `lazy.settings.json` entries, or code references that use the old name `lazycortex-obsidian:obsidian.gen-tag-pages` to `lazycortex-obsidian:lazy-obsidian.gen-tag-pages`.

### 1.1.5 — 2026-05-06 UTC

- Fixed a bug in the frontmatter rewriter that dropped the blank line after the closing `---` fence, which could produce malformed note output when rewriting Obsidian frontmatter.

### 0.3.0 — 2026-04-26

- **Fix:** the bundled `iconize-reloader` companion plugin now survives Folder Notes' class-strip race condition. When a folder and its folder-note were created simultaneously, Folder Notes' CSS-class management would strip the icon classes that iconize-reloader had just applied, leaving the note rendering as a sibling until you restarted Obsidian. v2.0.8 polls for elements with a 6-second timeout and attaches MutationObservers that revert any class strips instantly. Re-run `/lazy-obsidian.iconize-install` (or `/lazy-obsidian.update-plugin iconize-reloader`) to pick up the new bundle.
- **Fix:** `/lazy-obsidian.update-plugin` no longer silently resets your Iconize plugin toggles on every update. The shipped `obsidian-icon-folder` settings override was inherited wholesale from an older `data.json` snapshot and re-asserted every Iconize default each run — including `iconsInLinksEnabled: true`, which would clobber any user-set value. The override is now pruned to the three keys iconize-sync actually requires (`iconInFrontmatterEnabled`, `iconInFrontmatterFieldName`, `iconColorInFrontmatterFieldName`); all other user choices survive updates. Re-run `/lazy-obsidian.install` to pick up the slimmer override.
- Removed two `lazy-obsidian.audit` Phase 2 WARNs that scanned the icon-map template for matcher coverage. The template ships with empty matchers by design — consumers author their own in their vault's local `icon-map.json` — so those WARNs always fired on a clean release with no fix path. Matcher-coverage auditing now belongs only to a consumer-side audit of the actual vault's icon-map.

### 0.2.53 — 2026-04-24

- (No user-facing changes; version autobumped during a publish-state reconciliation commit. See `docs/changelog.md` for commit-level detail.)

### 0.2.52 — 2026-04-24

- `/lazy-obsidian.install` Dataview-install prompt and `/lazy-obsidian.iconize-install` protocol-doc prompts now include pre-write context — what the artifact is, why it's being installed, and what you're approving — so per-file decisions during a fresh vault bootstrap have the surrounding rationale instead of just a path.

### 0.2.51 — 2026-04-24

- `/lazy-obsidian.install` seeds `obsidian.gen-tag-pages=sonnet` into `.claude/lazy.settings.json` under the shared `lazycortex` domain group — the tag-page generator blends mechanical indexing with curated summaries, so sonnet is the appropriate default tier.
- **Fix:** `/lazy-obsidian.iconize-install` now enforces structural checklist discipline and installs all three hard-dependency plugins (`obsidian-icon-folder`, `folder-notes`, `iconize-reloader`) up front in a single pass. Previously the dependency installs could be silently skipped mid-run, leaving an inconsistent iconize setup that failed to sync icons on save.

### 0.2.49 — 2026-04-24

- (No user-facing changes; version autobumped during an internal plugin README re-sync.)

### 0.2.48 — 2026-04-24

- **Breaking:** `/lazy-obsidian.config` is removed. Vault-plugin install/update behaviour is now factored into a reusable primitive `/lazy-obsidian.update-plugin <id>` and invoked from two entry points: `/lazy-obsidian.install` (installs Dataview for tag-page rendering; offers to chain into `/lazy-obsidian.iconize-install`) and `/lazy-obsidian.iconize-install` (installs the three iconize-sync hard-dependency plugins itself — `obsidian-icon-folder`, `folder-notes`, and the bundled `iconize-reloader`). `/lazy-obsidian.install` is now the root entry point for the plugin family: a single run bootstraps rules, the tag-page template, Dataview, and optionally the iconize-sync system. The deleted skill's opinionated override merges survive unchanged in `templates/obsidian/plugin-settings.json` — `update-plugin` is the new applier. Templates only referenced by the old config skill (`.lazy-obsidian.manifest.json`, `templates/obsidian/community-plugins.json`) were removed. If you relied on running `/lazy-obsidian.config` directly, switch to `/lazy-obsidian.install` or invoke `/lazy-obsidian.update-plugin <id>` for a single plugin.

### 0.2.7 — 2026-04-22

- (No user-facing changes; version autobumped during an internal plugin README re-sync.)

### 0.2.6 — 2026-04-22

- **Fix:** the bundled `iconize-reloader` companion plugin no longer toggles Iconize on every `data.json` change. The previous toggle behavior raced with Iconize's `onunload` writeback — whenever the icon-map worker wrote fresh entries, the reloader fired, Iconize unloaded, and its stale in-memory state clobbered the fresh write (in Dropbox-synced vaults this also produced `(conflicted copy)` files). It also defeated manual disables: turning Iconize off in Settings sprang it back on within ~250ms. The new reloader refreshes Iconize in place via its `loadData()` + `handleChangeLayout()` API and strips stale icon DOM nodes so folders re-paint correctly. If you manually disable Iconize, it now stays disabled.

### 0.2.5 — 2026-04-22

- **Breaking:** `folderNoteName` in the `folder-notes` plugin override (`templates/obsidian/plugin-settings.json`) changed from `"_folder"` to `"{{folder_name}}"`, matching the existing `newFolderNoteName` / `oldFolderNoteName` templates. After the next `/lazy-obsidian.config` run, the `folder-notes` plugin recognizes `<FolderName>.md` inside each folder as the folder note instead of `_folder.md`. If you have existing `_folder.md` files, rename them to the folder's own name to restore folder-note behavior.

### 0.2.4 — 2026-04-22

- New **Stop-hook safety net** closes a gap in the PostToolUse `Write|Edit` hook: edits that land through `Bash`, shell scripts, bulk renames, or `rg | xargs sed` no longer leave Iconize's `data.json` drifting from your icon-map. At the end of every agent turn, a new `iconize_sync.py reconcile-dirty` subcommand scans `git status` for dirty Markdown files and reconciles each dirty prefix in one batched write. Silent no-op on clean trees, non-git vaults, or when the icon-map isn't installed.
- **Fix (regression in 0.2.0):** the plugin-shipped PostToolUse hook wasn't actually writing icons on agent-initiated edits. Claude Code always supplies an absolute `file_path`, but the worker rejected anything starting with `/` — and the hook swallowed stderr, so the failure was invisible. The worker now relativizes absolute paths against the vault root and silently no-ops for paths outside the vault; the hook stopped discarding stderr so future worker errors surface.
- **Breaking:** `/lazy-obsidian.iconize-configure` is renamed to `/lazy-obsidian.iconize-config`. Update any references in your notes or shell history.
- `/lazy-obsidian.config` is now plugin-scope only — it no longer manages top-level Obsidian settings, `.gitignore`, the vault nickname, or MCP wiring. `vault-nickname`, `obsidian-git`, and `obsidian-linter` were dropped from the musthave list. If you relied on any of these phases, manage them separately.
- Community-plugin binaries are no longer vendored with the plugin. `/lazy-obsidian.config` now fetches the latest `manifest.json` / `main.js` / `styles.css` from each plugin's GitHub release at runtime, and only when the installed version is older than the remote. Plugin updates are always fresh; first-run installs don't download binaries they won't use.
- New opinionated per-plugin override blocks in `templates/obsidian/plugin-settings.json` are deep-merged onto each vault's `<plugin-id>/data.json` after every binary sync via `jq`. Any user keys outside the override block are preserved.
- Companion `iconize-reloader` Obsidian plugin (bundled) watches `obsidian-icon-folder/data.json` and soft-reloads Iconize when the worker writes to it, so new icons appear without restarting Obsidian or toggling the plugin.

### 0.2.0 — 2026-04-21

- **Breaking:** the iconize-sync PostToolUse hook is now shipped by the plugin itself (auto-loaded from `hooks/hooks.json`) instead of being written into your `.claude/settings.json` with a hardcoded plugin path. Consumers upgrading from 0.1.23 or earlier **must re-run `/lazy-obsidian.iconize-install` once** — the install wizard detects and offers to delete the stale PostToolUse entry and migrate the icon-map to the new schema.
- The `.githooks/pre-commit` shim now resolves the worker's plugin path at runtime instead of baking in an absolute `/Users/.../plugins/cache/.../<version>/bin/` path. The shim survives plugin upgrades and machine-to-machine moves, and no longer leaks a local user path into your tracked git hooks.
- New bilateral version handshake between the worker's `SCHEMA_VERSION` / `HOOK_VERSION` constants and the vault's `icon-map.json` — on incompatible drift the hook self-disables silently (exit 0 + stderr diagnostic) so git commits and editor writes never block. `/lazy-obsidian.iconize-sync check-versions` reports the handshake state.
- `/lazy-obsidian.audit` (Phase 1) now cross-checks the schema-handshake constants instead of the deleted PostToolUse snippet template.

### 0.1.23 — 2026-04-21

- `/lazy-obsidian.iconize-install` now scaffolds the protocol doc at the correct path `.claude/protocol/obsidian.iconize.md`. Previously a typo in the skill's artifact table and orphan-detection note misspelled the filename as `obsidian.iconizeize.md`, so the install would have dropped the protocol at the wrong path.

### 0.1.22 — 2026-04-21

- **Breaking:** Removed `/lazy-obsidian.iconize-file`. Its set/clear/get/list/bulk-apply/reconcile surface over the Iconize plugin's `data.json` is now covered by the new iconize-sync system described below.
- New **iconize-sync** workflow for declarative, frontmatter-driven Obsidian icon assignment, backed by a standalone worker at `bin/iconize_sync.py` and three user-facing skills:
  - `/lazy-obsidian.iconize-install` — per-file scaffolding wizard that drops the protocol doc, local icon-map, pre-commit shim, and PostToolUse hook entry into the vault's git repo. Asks before creating, shows diffs on drift, offers orphan deletion; idempotent.
  - `/lazy-obsidian.iconize-configure` — interactive wizard for adding, editing, or removing registry entries (roles, steps, requests, or any custom registry) in the vault's local `.claude/obsidian-iconize/icon-map.json`. Validates `iconName` / `iconColor` through the worker at prompt time so invalid entries never land.
  - `/lazy-obsidian.iconize-sync` — wraps the worker with five subcommands: `sync <path>`, `sync-staged` (pre-commit), `reconcile [--prefix]`, `install-hooks`, `check-versions`. Concurrent-safe writes into `obsidian-icon-folder/data.json` via mtime-guarded compare-and-swap; preserves `settings`, `rules`, and `recentlyUsedIcons`. Callable standalone, from `.githooks/pre-commit`, or from Claude Code's PostToolUse hook.
- New `obsidian.gen-tag-pages` agent that regenerates Obsidian tag pages from `tags:` frontmatter across every `.md` file in the vault. Six-phase flow (collect → compute parent tags → inventory → diff → delete stale → create new → report). Reads its page template from the consumer repo at `.claude/templates/obsidian.tag-page-template.md` (scaffolded by `/lazy-obsidian.install`), substituting `{{TAG_PATH}}` and `{{SUMMARY}}`. Never overwrites existing tag pages; cleans up empty directories after stale deletions.
- New `/lazy-obsidian.audit` semantic self-check (delegated from `lazy-core.doctor` Phase 3). Verifies iconize-sync coherence: worker `PROTOCOL_VERSION` / `HOOK_VERSION` constants match the `HOOK_VERSION:` markers in the pre-commit shim and post-tool-use snippet; the icon-map template parses and covers at least one authored-doc + one status-file matcher; the protocol template's `owner_skill` points at an existing skill. Read-first; presents findings, then asks which to fix.

### 0.1.2 — 2026-04-19

- Internal cleanup only: dropped two stale doc references to a legacy dotfiles agent in `/lazy-obsidian.config`. No functional changes.

### 0.1.1 — 2026-04-19

- Initial public release.
- **`/lazy-obsidian.config`** — 10-phase greenfield/audit flow that aligns a project's `.obsidian/` with a curated snapshot. Detects greenfield vs existing; syncs musthave and optional plugins with per-plugin diff prompts (overwrite / keep-local / merge-missing-keys); regenerates `community-plugins.json` in dependency-aware load order; drops in the canonical Obsidian `.gitignore` block; prompts for a vault nickname; optionally wires `obsidian-mcp` into project `.mcp.json` with `OBSIDIAN_VAULT_PATH="."` so it travels cleanly across machines.
- **`/lazy-obsidian.iconize-file`** — mechanics-only Python primitive for the Iconize plugin's `data.json` (`obsidian-icon-folder`). Supports `set` / `clear` / `get` / `list` / bulk-apply / `reconcile`. Concurrent-safe via mtime guard + retry. Callable standalone or as a primitive from other skills.
- **`/lazy-obsidian.install`** — per-rule-ask + orphan-delete install flow consistent with `lazy-core.install` / `lazy-log.install`. Currently ships no rules; primary job is cleaning up orphans from earlier plugin versions.
- **`/lazy-obsidian.help`** — one-line summary of every skill the plugin ships.
- Depends on `lazycortex-core`.

## lazycortex-diagram

### 2.1.6 — 2026-12-30 UTC

- The diagram instructions now state that a Mermaid layout or scheme request needing a different kind fails and names that kind. No other kind is picked for you, so run the request again with that `kind=`.
- The documentation now states the limits of the checks. The audit does not report unused values in a style file, and nothing in the plugin verifies colours under dark-theme inversion, so style and template authors check both themselves.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 2.1.5 — 2026-12-09 UTC

- Both diagram drawing agents (mermaid and ascii) now list the only subagent types they may dispatch, so a session started for one of them no longer loads the listing of every other agent and starts lighter.

### 2.1.4 — 2026-12-06 UTC

- The diagram writer guide now points at the split markdown protocol parts, so the draw and fix writers find the rules they are told to follow.

### 2.1.3 — 2026-12-02 UTC

- The `lazy-diagram.audit` skill no longer has the Write tool, so the read-only audit of the plugin's templates and schemes cannot modify files.

### 2.1.2 — 2026-11-27 UTC

- Drawing or fixing a diagram now checks that the colour scheme and the template exist by listing their paths. A missing one fails with a clear "not found" error instead of an unreported exit code. The install report also recognises the new `converted` state of a seeded agent model tier.

### 2.1.1 — 2026-11-22 UTC

- `lazy-diagram.audit` now looks up the plugin root against the repository it is checking, so an audit started from another checkout judges the installed plugin instead of that checkout's sources.

### 2.1.0 — 2026-11-21 UTC

- `lazy-diagram.draw` and `lazy-diagram.fix` now split a section that is too dense for one picture into parts on their own, with a heading, the matching prose and one diagram per part, and no question asked. Both also accept an anchor heading of any level, not only H2 or H3.
- `lazy-diagram.install` now installs into the repo named by `repo=` when run headless, for example under `lazy-core.autosetup`. Before, it used the coordinator's working directory.

### 2.0.4 — 2026-11-12 UTC

- Shorter descriptions for `lazy-diagram.draw`, `lazy-diagram.fix`, `lazy-diagram.audit` and the `lazy-diagram.draw-mermaid` agent. Each now says only when to use it and how it differs from its sibling (`draw` for a new diagram, `fix` for re-conforming an existing one, `audit` for the plugin's own templates). Mechanism, input and output details are dropped, so the plugin costs less context in every session.

### 2.0.3 — 2026-11-10 UTC

- `/lazy-diagram.install` seeds the drawer agents' model tiers through the core plugin's seeding verb. It reports that step as `seeded` or `unchanged`, and relays a missing core tier table instead of inventing seed lines.
- `/lazy-diagram.audit` finds the plugin root in a fixed order: the `$LAZYCORTEX_PLUGIN_DIRS` entry, then the dev-vault sibling, then the repo's own copy, then the recorded install path.

### 2.0.2 — 2026-10-06 UTC

- `lazy-diagram.install` and `lazy-diagram.audit` now locate the installed plugin and the core CLI from the highest-version record in `installed_plugins.json`. They no longer pick the last record or the newest cache directory, so they act on the version actually enabled on the machine rather than a stale cached copy.

### 2.0.1 — 2026-09-24 UTC

- Run logs are now opt-in: `lazy-diagram.audit`, `lazy-diagram.fix`, and `lazy-diagram.install` no longer write to `.logs/`; only `lazy-diagram.draw` keeps logging its runs, since other tooling verifies drawn diagram seams against its log.

### 2.0.0 — 2026-09-23 UTC

- The audit no longer fixes anything. It used to ask which findings to repair and then edit the shipped templates; now it reports and stops, and each finding names the route that repairs it.
- The plugin publishes its own repair flow through its manifest, so the checkup command offers it alongside the core ones.
- The audit resolves this plugin's own templates and colour schemes from the authoring checkout before the install cache.

### 1.2.5 — 2026-09-13 UTC

- Fixed a plugin-install failure: the install skill's core-CLI call could exit 126 on a checkout without the exec bit and could resolve to a stale cached copy of the core CLI; it now runs through the interpreter and always picks the highest-version registry record.

### 1.2.4 — 2026-09-12 UTC

- Fixed the install skill's core-CLI call, which failed with exit 126 because it invoked `lazycortex-core detect-scope` as a bare command with no exec bit; it now resolves the core CLI's path and runs it through the interpreter.
### 1.2.3 — 2026-09-11 UTC

- `/lazy-diagram.fix` no longer fails in Claude Code's `auto` permission mode: its style-scheme and anchor lookups used `Glob`/`Grep`, which aren't available there, so step 4 died outright — now it uses a plain file check and a single `grep`, matching how `/lazy-diagram.draw` already does it.

### 1.2.2 — 2026-09-11 UTC

- Fixed `/lazy-diagram.draw` and `/lazy-diagram.install` failing to find templates, schemes, and rules in sessions without `Glob`/`Grep` tools available (e.g. Claude Code's `auto` permission mode) — lookups now use `ls`/`test -f`/`grep` instead.

### 1.2.1 — 2026-09-11 UTC

- The ASCII drawer now covers all six diagram kinds the plugin ships templates for (it previously handled only three) — a `tree`, `decision-tree`, or `controls-scheme` request now reaches a drawer built for it instead of one whose contract excluded it.
- Fixing an existing ASCII diagram no longer mistakes its kind — six ordered shape rules replace the old three-shape guess, and a fence matching none or two of them now fails and asks for an explicit `kind=` instead of being silently redrawn wrong.
- Drawing or fixing a diagram no longer dies on a permission denial mid-run — template and scheme lookups now go through the file-search tool instead of a shell check against an already-expanded plugin path.

### 1.2.0 — 2026-09-07 UTC

- New context block printed before every question `lazy-diagram.audit`, `lazy-diagram.draw`, and `lazy-diagram.install` ask — states what's being decided, why, and what each answer does.
- Fixed `lazy-diagram.draw`'s kind/format confirmation question, which could fail to fire because `AskUserQuestion` wasn't declared as an allowed tool.


### 1.1.9 — 2026-09-02 UTC

- _no user-visible changes_

### 1.1.8 — 2026-08-24 UTC

- _no user-visible changes_
### 1.1.7 — 2026-08-21 UTC

- Fixed five diagram kinds — `block-beta` layouts, ERD, and journey diagrams — that rendered unreadable after Obsidian's Mermaid 11.13 upgrade; dark-mode colouring is restored via `themeCSS` instead of the classDef path that mermaid now drops.
- Layout diagrams (`kind=layout`) built with `block-beta` no longer render with stray edges or unstyled containers — the contract now forbids edges and composite blocks and requires every declared node to carry a class.
- `/lazy-diagram.install` no longer offers to hand-merge a diverged install-managed rule or template: files are byte-compared and a genuine difference is overwritten outright, replacing the old merge-and-`AskUserQuestion` path that could silently drop content.

### 1.1.6 — 2026-08-07 UTC

- `lazy-diagram.draw-mermaid` now quotes node labels, so a label starting with a character Mermaid reads as a shape modifier — a leading `/`, the natural shape for a node named after a slash-command — no longer produces an unterminated shape that fails to render. A pre-write check rejects unquoted labels before they ship.
- `/lazy-diagram.help` now surfaces when you ask which verb draws a new picture versus repairing an existing fence, rather than only on an exact match against its own output.

### 1.1.5 — 2026-08-06 UTC

- Skill and agent descriptions rewritten to lead with the trigger that should invoke them; the drawer agents now say explicitly that they never infer kind or format, so they are only reached once those are settled.
- Troubleshooting help page no longer ships a broken "Diagnostic flowchart" heading with no diagram under it.

### 1.1.4 — 2026-07-23 UTC

- Install now seeds the diagram drawer agents' model tiers automatically from the shared canonical catalog.

### 1.1.3 — 2026-07-08 UTC

- The install skill now derives its target scope from where the plugin is actually enabled (via `lazycortex-core detect-scope`) instead of the install record's `scope` field, so its config lands at the correct project-vs-user scope even when the two have drifted.

### 1.1.2 — 2026-06-14 UTC

- Added the `lazy-diagram.authoring` and `lazy-diagram.writer-guide` reference material the per-format drawer agents read while composing a diagram. No change to how diagrams are requested or generated — the guidance sharpens the agents' output.

### 1.1.0 — 2026-06-10 UTC

- `lazy-diagram.install` adopts the 3-case file-sync policy — install scope is derived from `installed_plugins.json`, rule drift is merged silently with a prompt only on a genuine conflict, and no-longer-shipped rules are kept in place. The per-rule install / overwrite / delete prompts are gone.

### 1.0.12 — 2026-06-01 UTC

- _no user-visible changes_

### 1.0.11 — 2026-05-08 UTC

- _no user-visible changes_

### 1.0.10 — 2026-05-06 UTC

- New `lazy-diagram.help` command provides built-in documentation covering drawing workflows, installation, troubleshooting, and FAQ.

### 0.1.0 — 2026-04-27

- Initial scaffold. Format-agnostic diagram engine: planner skill + per-format writer agents (mermaid, ascii, more later). Picks kind and format from request context, ships exemplar templates plus an authoring contract, and bundles a fixture-based regression suite.

## lazycortex-review

### 7.0.0 — 2026-12-30 UTC

- **Breaking:** The update renames the section holding the round lines from `# History` to `# Review log`, with its tag, in every catalog document whose review is still open. The lines stay as they are, approved documents are left alone, and `/lazy-core.setup` applies the change.
- **Breaking:** The update widens the filter of the `lazy-review.coordinator-watch` routine in `.claude/lazy.settings.json`, so that answers and edits in the parts of a split document wake the review. `/lazy-core.setup` applies the change.
- An approved document no longer keeps a line for every review round. `# Review log` lasts only while the review runs, and `# History` records only what was rejected or removed, in `history.md` for a split document. Older journals are sorted when the next review opens, and setup drops the retired `history` experts from your review classes.
- With the spec catalog, a document over its size limit is split into parts before its next edit. `/lazy-review.start` and `/lazy-review.submit` answer `split first` and the review then opens by itself, so you don't need to repeat the command.
- A split document has one review. You answer questions and edit in the part where the text stands, one approval on the main note closes the whole document, and file colours show which files await you.
- A writer that returns a file above its size limit is asked once to shorten it. If it cannot be shortened, the writer's reason appears above the approval boxes and you accept the size along with the document.
- A document that gains its first attachment can move into a folder of its own, and its review carries on there with its state, history and running jobs.
- The writer of a plan now receives the notes of split designs, and links to headings that contain code follow their section when it moves into a part.
- Writers get their guidelines as short pieces with a list saying when to open each one, including guidelines declared in the settings of a nested folder.
- The plugin now declares the commands its routines run, which the updated core requires before it runs them from shared settings.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 6.18.2 — 2026-12-25 UTC

- Review incidents now close on their own once their cause is gone: the daily sanitizer rechecks every open one, and also retires a replaced failed writer job whose document was deleted or taken out of review.
- Install now stamps a new or empty `review` settings section with the current version, so a later setup no longer replays old migrations on it and adds experts and classes you never asked for.

### 6.18.1 — 2026-12-25 UTC

- Approving many documents at once no longer leaves uncommitted changes that halt the daemon when the review watch runs out of time. Unhandled documents are picked up on the next run.
- A collect sweep that runs out of time no longer leaves a half-written document behind. Work already taken in is committed, and the rest waits for the next sweep.
- A document no longer waits silently for a writer whose job ended in an error. The coordinator is now woken with the reason, so it can retry, ask you, or drop the turn.
- A document is no longer closed on the silence of a validator whose job ended in an error.

### 6.18.0 — 2026-12-22 UTC

- Agent callouts in a reviewed document now end with their author's signature. The audits warn about unsigned ones, and the document parser lists each agent callout with its signer.
- A `[!todo]` callout with a non-empty body is treated as the operator's command, with no extra tag needed. Mechanical operator moves, such as an edit or a review entry, are now settled by the watch worker and journaled. Anything non-mechanical still goes to the coordinator.
- A finished operator command now closes the round it ran in. The review moves to the awaiting-operator phase, or stays in the main round under a running autorun. Report classes, approved documents and reviews with a writer job in flight are left as they were.
- A review that stalls, with nothing in flight and no operator turn pending, is woken once automatically. It is woken again only after the operator commits.
- Errors the review plugin catches now reach the error ledger, and each failed job is recorded as a single incident, so failures no longer pass silently.

### 6.17.10 — 2026-12-20 UTC

- Finalizing a document is now refused while a terminal section still holds a ticked question that its writer has not yet folded in, so answered questions are no longer lost at close-out.
- A second writer job is no longer dispatched for a document while the same expert's earlier job is still pending or finished but uncollected. The refusal names the held job and its status, which prevents double-dispatched writer turns.

### 6.17.9 — 2026-12-18 UTC

- A validator of a class that allows it can now say the document under review is right and its own document is wrong. The review then closes as `sent-to-source`, and only the sections of the validators that said so stay. A class turns this on with `source_verdicts: true`. A malformed verdict retires the job with a reason naming the field.
- Attachments a writer returns in a review round of a spec catalog document now land where the spec catalog places them. Pictures and mockups go into the document's own attachment folder, and a test report goes into the folder of its build. The document's links point there. Documents outside a spec catalog keep their attachments beside them. The same happens, with one line saying why, when the spec plugin cannot answer.
- Fixed: an operator commit buried under a bot repaint now wakes the review, even when the document has no watch cursor.
- Fixed: a manual raise-wake without a hint now queues a fresh coordinator job instead of returning the last finished one.

### 6.17.8 — 2026-12-10 UTC

- Review coordinator wakes now start from the document's structural report (frontmatter, callouts, ticks, send-back items) and read the full text only when a decision depends on it, which cuts the per-wake cost of a review.

### 6.17.7 — 2026-12-09 UTC

- A validator slot can now carry a `when` condition. The coordinator judges it before waking the validator, and the audit checks the condition's shape.
- The collect routine now lands a finished job and takes the next move itself when the class and the document's frontmatter alone decide it. It hands every other case to the coordinator together with what landed. A coordinator wake can carry that landing, a retried wake keeps it, and the landing playbook comes with it.
- The context verbs of a review class now answer for its validators and terminal writers too, and never for a repair.
- Fixed: a main writer's answer written before an operator commit is now discarded at landing instead of overwriting that commit.
- Fixed: a failed job's reason and dispatch warnings now go to the decision trace and never to History.
- Fixed: sanitize now wakes the coordinator once more when its job on an operator action ended without a result.
- Faster, lighter review runs: writers and validators get the document and the review protocol embedded as text, and the coordinator gets its playbook, slice and document the same way. The coordinator issues its independent reads in the first message of a wake, and it lists the subagent types it dispatches. The review protocol (version 16) asks for a context file only when the decision at hand touches it.

### 6.17.6 — 2026-12-06 UTC

- The review coordinator no longer reads its whole playbook on every wake. The playbook is split into a common part plus slices, and each job carries only the slice its trigger needs: a document's entry into review, or an operator command. A writer receives only the protocol part for its marker style.
- The coordinator's questions to the operator, and their options, are written in the document's language. A later wake recognises a ticked option by its meaning, not by fixed English wording.
- The review postman no longer raises a wake while a coordinator job for the document is still live. Finished work is delivered by the first sweep after that job ends.
- The report banner's both-boxes line now reads as a hint ("Ticking both boxes fires neither.") and no longer looks like a report of something that happened.

### 6.17.5 — 2026-12-05 UTC

- When the sandbox blocks a review job, the coordinator now reports it to the operator instead of re-dispatching it on its own.

### 6.17.4 — 2026-12-03 UTC

- Review writers and the coordinator now read repository inputs in place instead of from copies, so guidelines that share a basename no longer cause a refusal.

### 6.17.3 — 2026-12-02 UTC

- _no user-visible changes_

### 6.17.2 — 2026-12-02 UTC

- A writer job now receives only its own protocols, and the doc-review protocol documents the target-file and section-writer fields, so writers get a leaner, accurate brief.

### 6.17.1 — 2026-11-29 UTC

- The review collector no longer fails every pass over a finished job it cannot place: it recognises its own jobs by a mark only review dispatch sets, skips other plugins' jobs quietly, and reports a genuine orphan review job once, then leaves it in place.
- Looking up another lazycortex plugin no longer picks up plugin sources lying in the current repository: the installed copy is used unless the in-repo sources are exported explicitly or the calling code itself runs from them.

### 6.17.0 — 2026-11-27 UTC

- Reports under review get a new flow. The writer discusses the report without touching the work. The report shows two decision boxes (accept, or send back), and the writer's verdict appears in the banner. Fix-by-remarks closes the review as sent back or sent to the plan, following that verdict.
- Each open problem in a report can be sent back for fixing with its own checkbox.
- A decision box counts only when nothing but the boxes changed since the writer's turn. A report shows no decision box until its writer has recorded a verdict. Submitting a report clears any earlier verdict, and a closed cycle never carries its verdict into the next one. Resuming a stopped report keeps the writer's verdict, and reconfiguring a report class keeps its report flag.
- A report's writer job and every other job on a report run without the right to commit. The writer is told in its request that the document is a report, and a report's discussion block is removed when its review closes.
- Ticking both decision boxes at once fires neither. A decision candidate ticked both ways, or a question ticked more than once, applies nothing: the ticks are cleared and a line asks you to tick one.
- A banner's gesture kinds follow the document's class, not its text. The banner is left as it is when the class is unknown, and a banner edit never reads as approve.
- Experts keep what the operator wrote or ordered, and the review coordinator sends any finding against it to the operator. A finished operator command is removed on its own, leaving every other line intact. A command inside a fence or a protected callout is not treated as a command.
- Language plugins can declare the canon each role reads. Every expert job receives it, and guidelines accept plugin keys. Python overlays move to `docs/guidelines/python/`.
- Every command finds its repo root and settings through one checkout lookup, from any subdirectory, worktree or branch, and never picks up another project's install. A job never repairs its environment, and install refreshes a stale venv and names the cause.
- Collect-job reports an unreachable core instead of crashing. A report verdict is no longer dropped when the review settings cannot be read. A broken frontmatter now counts as an edit when deciding whether a decision box is valid.

### 6.16.1 — 2026-11-21 UTC

- Install now works on the repository a background setup agent is pointed at. The project root comes from the agent's `repo=` target before the working folder, so scope detection, model-tier seeding and settings writes no longer land in the repository the agent was started from.

### 6.16.0 — 2026-11-21 UTC

- A review class can now hand its main writer computed context: the new `context_from_verbs` field names plugin CLI verbs whose answers land in the writer job's `context/` as files. A verb that fails refuses the dispatch with its reason, and its warnings reach the operator.
- A malformed `context_from_frontmatter` is now refused instead of silently ignored, and frontmatter context links resolve from the spec content root.
- The decisions and guidelines contexts now warn when the configured vault root is refused.
- One broken document or job no longer stops a review pass: the watch and collect routines handle each item separately, report every per-item failure to the error ledger and exit non-zero so the daemon records it. A writer result that cannot be applied is retired as failed instead of being retried forever, and git output or file names that are not valid UTF-8 no longer crash a pass.

### 6.15.1 — 2026-11-18 UTC

- Fixed: a `Lazy-Watch: skip` commit is no longer counted as an operator edit, so it no longer buries the operator's real edit in the review's scan window. The `Lazy-Watch` trailer is now read the way git reads it.

### 6.15.0 — 2026-11-15 UTC

- `/lazy-review.stop` now cancels the coordinator and expert jobs still running on the document before it parks the review, so no stray job writes to a document you have stopped. If a job can't be confirmed cancelled, the review is left as it was. New options let a caller skip the commit, take down the review banner and its approval checkboxes, or get a JSON report of which jobs were cancelled and which had already finished.
- New `lazy_review` commands for callers that abandon or restore a review. `strip-status` removes the `#status/<state>` callouts from a document body without a commit. `raise-wake` re-raises a document's `job-done` wake and dispatches the review coordinator, which restores a review whose job was cancelled.

### 6.14.3 — 2026-11-13 UTC

- A validator with nothing to report no longer sends the document back for another review round. Validator sections now carry findings only, with no "document is sound" statements, confirmations or retellings. A clean validation leaves the section empty, which clears findings from earlier rounds and sends no concerns to the writer.

### 6.14.2 — 2026-11-12 UTC

- Writers no longer see the document's frontmatter, only its body, so review metadata can't leak into or get altered by their edits.
- Folding edit markers on approval no longer leaves empty list items or headings behind: when a deletion empties a whole list item or heading, the line goes with it.

### 6.14.1 — 2026-11-12 UTC

- Shorter skill and agent descriptions across the plugin. Each one keeps the occasion it answers to and the sibling it should be picked over (`/lazy-review.start` vs `/lazy-review.submit`, `/lazy-review.stop` vs `/lazy-review.finalize`), and drops the mechanism detail. The `lazy-review.coordinator` and `lazy-review.doc_doctor` agents now read as "dispatched by the review runtime, not for direct use". This lowers per-session context cost.
- `collect-job` now only lands finished expert payloads in the working tree. It never commits and raises no wake, so a hand run leaves the result uncommitted. The `--no-commit` flag is gone because that is now the only behaviour.

### 6.14.0 — 2026-11-10 UTC

- New `repair-structure` step fixes mechanical document damage on its own (a lone edit marker, an unclosed code fence, a stray mark in the review history section) without guessing. The coordinator runs it before calling the doc doctor, which is now dispatched only when the document still fails to parse afterwards.
- New `configure-apply` step writes a configured review class through core settings. It takes its payload from a file, so a quoted heading survives, and it reports a core command-line failure as a clear refusal instead of a traceback.
- Install now writes settings through core and refuses to touch an unparseable settings file.
- Review audit and the review commands read the repo's merged settings (`.claude/lazy.settings.json` with its local overlay), not only the tracked file.
- Submitting a document that has a pending command now opens the writer round, and the banner no longer shows ready while a writer is still owed.
- An unclosed code fence now closes before the next review section instead of at a comment line inside the code.
- A missing or empty review language from core is now reported as an error instead of being used as a language.
- Removed the unused launchd and systemd unit templates that shipped with the configure skill.

### 6.13.1 — 2026-10-24 UTC

- An autorun that reaches a clean validator barrier before completing any automatic approve no longer stops on you: the document moves on to its terminals or to finalize, exactly as without autorun. This also holds for classes with no validators.
- After a clean autorun stop, the ready banner now shows a single approve box instead of three, since every gesture would do the same thing there. The cap stop keeps its three boxes.

### 6.13.0 — 2026-10-21 UTC

- **Breaking:** The "concerns pause" is replaced by autorun. Documents now use `autorun` and `skip-validation` frontmatter keys, and the review coordinator runs its ladder on its own. It stops only at the iteration cap or when it needs to ask you a question. Documents that still carry the old pause keys or a legacy pause banner are cleaned up on re-open.
- The ready banner now offers three approve gestures. The separate concerns-decision banner is gone, and gestures are read only from the banner callout.
- Approving a document as the operator now folds its edit markers in place, through the new fold-markup step.
- Finalize now sets "approved with concerns" when validation was skipped and sections with concerns remain. It keeps only the validation sections that still hold concerns.
- Review fixes: re-opening a document clears a stale clean verdict, the fold-failure question now offers options, and commit steps pass `--history` lines through to the commit.

### 6.12.2 — 2026-10-09 UTC

- Document reviews ask fewer questions. Main writers no longer turn every validator concern into an operator question. The review protocol and coordination playbook drop the re-asking and residual-call rules and keep only how questions are signalled, so when a writer may ask is left to the experts' own discipline.

### 6.12.1 — 2026-10-08 UTC

- The concerns-pause banner gains a third checkbox that continues without pausing. Once ticked, every later concerns round goes straight back to the main writer, and you still approve after each main round. The choice survives your own edits and reverts, and finalize clears it.

### 6.12.0 — 2026-10-07 UTC

- Reviews now pause on open concerns later: the default concerns-pause threshold is raised to 3.

### 6.11.2 — 2026-10-06 UTC

- Review now finds the sibling plugins and its own scripts through the installed-plugins registry instead of picking the highest version left in the plugin cache. This stops it from running an old or non-enabled copy after updates, in the coordinator, the install step and the git and collection helpers.

### 6.11.1 — 2026-10-05 UTC

- When an operator's ticked answer is ambiguous, the main writer now settles the leftover call itself instead of raising a new `[!decision-candidate]`. A genuinely new product fork becomes a fresh `[!question]`, and a call about the document's own wording or layout is settled silently, so fewer stray callouts reach `/lazy-review.finalize`.

### 6.11.0 — 2026-10-01 UTC

- Documents written inside the review loop now see the product's guidelines. A new `guidelines-context` verb resolves the guideline paths for the expert's role, the asset type and the wildcard set. The coordinator names them in every main and barrier writer dispatch, so authors and validators can follow schemas such as a content design's record format.

### 6.10.2 — 2026-10-01 UTC

- `/lazy-review.install` re-runs no longer touch files that are already correct. It checks whether the Bash allow-pattern is already in `settings.local.json` before writing, and it no longer copies the review-callouts CSS snippet over a byte-identical one.

### 6.10.1 — 2026-09-30 UTC

- Fixed review on Windows: all markdown, settings and JSON reads and writes, and the git subprocess output, now use explicit UTF-8 instead of the system code page, so non-ASCII text in documents is no longer garbled or rejected.

### 6.10.0 — 2026-09-29 UTC

- Fixed the review coordinator silently missing commits under `specs/` in some setups — `review.watch_root` now automatically widens to cover every review class glob instead of narrowing to a single literal folder name.
- `/lazy-review.install` now re-derives `review.watch_root` on every run and only ever widens it, so a root recorded by an earlier install is repaired by re-running install.
- `/lazy-review.audit` reports `watch_root_coverage FAIL` when a review class can match documents outside `review.watch_root`, instead of letting review stall silently.

### 6.9.2 — 2026-09-28 UTC

- The review coordinator falls back to the newest cached plugin version when the runtime's plugin-directory list does not name the plugin it needs.
- Frontmatter and body edits are now fence-aware: code fences — including ones nested inside HTML or Obsidian comments — are no longer mistaken for real document structure, so headings, sections, and frontmatter survive edits intact, and every write lands atomically.
- CRLF documents are now preserved end-to-end across every edit verb (collect, start, stop, submit, finalize, set-key, paint-banner) instead of gaining a blank line each round, and comment markers are recognized only at the start of a line so they no longer misfire mid-text.
- An unclosed or stray code fence in a payload, or left open before appending History, is now closed automatically instead of corrupting the resulting markdown.
- Fixed a bug where clearing a key to an empty value could delete the following line; a BOM or extra-spaced opening fence no longer produces a duplicate frontmatter block.

### 6.9.1 — 2026-09-24 UTC

- Skills, agents, and commands in this plugin no longer write per-run logs under `.logs/claude/lazy-review.*/` — run logging is off by default repo-wide now.

### 6.9.0 — 2026-09-24 UTC

- Review coordinator watch now handles a whole grouped git-watch tick in one pass, judging each changed document by its own last commit (bounded to the triggering tick) and retrying only the documents whose dispatch failed.

### 6.8.0 — 2026-09-23 UTC

- The audit writes a run log again, carries its repair route in the line that reports each finding, and matches the severity vocabulary every other audit uses.
- The document-review wire protocol now documents the `history` dispatch the code has always accepted, including its outcomes and the summary field it requires, and its error categories are back to the three the runtime contract defines.

### 6.7.0 — 2026-09-21 UTC

- Fixed: a coordinator wake now checks for itself whether the document is actually under review, instead of trusting the watch's own filter. A document with no active review and no expert result waiting to land ends the wake on one cheap read — previously, a `lazy-review.coordinator-watch` registration missing its `review_active` filter clause turned every operator commit into a full coordinator turn for every markdown file in the watched tree.
- `/lazy-review.install` now reconciles its three routine registrations (`lazy-review.collect`, `lazy-review.coordinator-watch`, `lazy-review.sanitize`) on every run instead of leaving an existing registration untouched forever. The dispatch shape, worker command, and the watch's path filter (re-derived from `review.watch_root`) are corrected to the shipped value; operator-tuned fields — interval, timeout, priority, cron, branch, attached protocols, and the watch's frontmatter filter — are always left exactly as recorded.
- `/lazy-review.configure`'s watch-root widening step now notes that the watch's path filter is install-owned and re-derived automatically on the next install, so a hand-written widening only needs to survive until then.

### 6.6.1 — 2026-09-20 UTC

- Fixed review status banners (`Waiting: writer` / `Action needed` / `Ready to approve` / `Outstanding concerns`) always rendering in English again — a regression had them following the vault's storage language; the hint text and checkbox labels underneath still correctly follow storage language.

### 6.6.0 — 2026-09-20 UTC

- Product-scoped review classes (`<type>@<product>`) now route correctly for nested products: glob overrides with `**` match an asset at any depth below the product, the innermost product's class wins when several classes scope the same document, and the decisions-context reader resolves the owning product's decision registry by longest matching path instead of assuming a fixed two-segment layout.
- The review audit now walks class files with the same glob matcher the router uses (it no longer misses assets nested below or sitting at a product's root), warns when a product-scoped class glob carries no `**` (a fixed-depth glob silently misses group-folder assets) while exempting the level-scoped `system-*` classes, and no longer prints a malformed repair command for that warning when the flagged class label carries no product suffix.
- Review documents' `# History` section now groups entries under day headings instead of a flat list — the coordinator hands its line to a shared verb instead of writing the section by hand.
- Review banners now name the way back into the loop: "ready" points to both editing-and-recommitting and the command callout, "action needed" points to the open question or candidate, and "waiting" names the command callout as how to intervene or wake a stuck document. The remark callout is removed (nobody was using it since validators moved to plain prose), and an operator question can now offer an "other — my answer is in the prose below" option.

### 6.5.1 — 2026-09-18 UTC

- Fixed a bug where an operator-approved decision-candidate callout could survive finalization and ship inside the approved document; `finalize` now refuses (exit `3`, naming each offending line) until the candidate is folded, rather than letting it slip through.

### 6.5.0 — 2026-09-17 UTC

- A review writer can now return attachments alongside its document: further entries in the response `result` array land beside the target document under their own names, links to them are rewritten to the new neighbor paths, and the document, its attachments, and the icon repaint commit together (the plugin CLI's `commit-doc` gained a repeatable `--also` flag for this). Every entry is validated first — paths must stay inside the job bundle, symlinked sources/destinations are refused, and an attachment may replace an earlier attachment but never the document itself. Only the main-writer mode may return attachments.
- **Breaking:** Review no longer has its own `review.language` setting — banners, the history explainer, and other operator-facing strings now follow the repo-wide `language` key instead of the removed plugin-scoped one, and render bilingually (English + Russian) where a table is shown. Reviewers themselves still write in the language of the document under review.

### 6.4.4 — 2026-09-12 UTC

- Fixed review install, coordinator, and command steps that could fail with exit code 126 once the executable bit stopped being set — CLI calls now always route explicitly through the Python interpreter.
### 6.4.3 — 2026-09-11 UTC

- Cross-plugin CLI resolution grew a dev-checkout stage ahead of the plugin cache, and subprocess calls to sibling-plugin binaries now launch via the Python interpreter instead of relying on the script's exec bit — job dispatch and commit-time icon repaint no longer silently run against a stale installed version, or break outright when a sync tool strips executable permissions.
- The coordination playbook now matches the postman's real behaviour — a job reporting an `empty` result is treated as an ordinary finished wake, not as an inherited stuck marker that needs re-dispatching or escalating to the operator.
- `finalize` truly unsets every review key instead of writing `review_active: false`, and resuming a stopped document preserves its round rather than resetting to 1; troubleshooting and the playbook now describe both correctly instead of pointing at a manual frontmatter fix that was never needed.
- Several coordinator-facing contract references — the job payload field name, the marker-style settings key, the frontmatter schema size, and the history-explainer format — now match what the code actually reads and writes.

### 6.4.2 — 2026-09-09 UTC

- Fixed the review coordinator waking on a routine's own commits (e.g. icon repaint after a commit) — bot-identity detection now checks registered routines as well as experts.

### 6.4.1 — 2026-09-09 UTC

- Fixed: re-running install now completes missing settings at any nesting depth, not just the top two levels — a partially-written entry from an earlier install gets its missing sub-fields backfilled.
- Unattended installs no longer stall forever on a CSS-snippet conflict question — the update applies with local edits kept for the conflicting region, and the file is flagged for a later manual resolve.

### 6.4.0 — 2026-09-07 UTC

- Review-state icon matchers (awaiting operator, in process, approved, approved with concerns) no longer replace a note's own type icon — only the colour changes as a document moves through review.
- `lazy-review.configure` and `lazy-review.install` now print a context block (what's being asked, why, and what each answer does) before every question, instead of a bare prompt.
- Fixed inline icon repaint after a review commit silently failing to find the `lazycortex-obsidian` plugin when no daemon export was present — it now also falls back to the local plugin cache.


### 6.3.1 — 2026-09-05 UTC

- History entries now name operator-removed content explicitly instead of folding it into a change count, so a deleted goal or section stays removed instead of quietly creeping back in.
- A finished coordinator command now collapses into one plain History line instead of the whole step-by-step plan, keeping review logs readable.
- Fixed a bug where a writer round that finished with no changes could leave a document stuck in "Waiting: writer" for up to a day; it now closes on the next minutely sweep.
- The History section's explainer line is now an invisible HTML comment instead of italic text (older documents migrate automatically on the next review start), and every landed round — including the opening one — now gets its own History line.

### 6.3.0 — 2026-09-03 UTC

- A review cycle now pins its edit-marker style at entry (`review_marker_style` frontmatter), so changing the marker style in settings mid-cycle no longer corrupts documents already under review.
- Fixed the doc-review protocol so the main writer treats an open `#review/command` callout as this round's assignment, carrying it out instead of leaving it stuck unaddressed; the callout itself stays untouched for the dispatcher to clear.

### 6.2.4 — 2026-09-03 UTC

- The review-callout Obsidian snippet mutes the base colors for `question`, `todo`, and `attention` callouts so their brighter candidate variants stand out clearly.

### 6.2.3 — 2026-09-02 UTC

- Review skills (`lazy-review.start`, `.stop`, `.submit`, `.status`, `.audit`, `.install`, `.finalize`) now invoke their Python workers through the plugin's own install path instead of a hardcoded dev-repo path, fixing them at a consumer install.

### 6.2.2 — 2026-08-30 UTC

- Fixed an infinite review-round loop where an already-answered question kept getting re-read as fresh input and reopened the round on every wake (observed 7 rounds on a use-cases document). Landing a round now strips each answered question in the same pass; unanswered questions and other callout kinds are left untouched.

### 6.2.1 — 2026-08-27 UTC

- Review's commit verbs (start, stop, submit, and coordinator commits) now scope every commit to an explicit pathspec, so they can no longer sweep in and publish someone else's staged, unrelated changes.
- Fixed missed review wakes: an entry into review, or an operator edit, could get silently buried when a later bot commit landed on the same document within one watch cycle — both are now recovered.

### 6.2.0 — 2026-08-24 UTC

- Review commit verbs (coordinator wake, round/finalize landings, start/stop/submit) now commit under an explicit pathspec, so content another party staged into the shared git index is never swept into a review commit.
- Fixed a bug where a coordinator wake could be lost when shadowed by a later bot commit — a review now also enters from the document's own state, and a buried operator commit is recovered via a `last_seen_sha` cursor.
- `lazy-review.install` now registers the coordinator routine trio (`lazy-review.collect`, `lazy-review.coordinator-watch`, `lazy-review.sanitize`) unconditionally — a project with no runtime daemon no longer loses them, since `/lazy-runtime.tick` can fire them by hand.
- Finalize now requires a `# History` line for the closing cycle — a document reaching an approved state without one is flagged as a coordinator violation instead of finalizing silently.
### 6.1.0 — 2026-08-21 UTC

- **Breaking:** The review loop was rebuilt from the ground up — the old Python state-machine dispatcher and historian are gone, replaced by an LLM coordinator agent driving a documented playbook over a closed set of verbs. Existing repos need `/lazy-review.install` re-run to migrate.
- **Breaking:** Job-tracking markers moved out of document frontmatter into a gitignored runtime sidecar, so hand-editing a document under review can no longer corrupt or stall the loop.
- **Breaking:** An answered question or `[!decision-candidate]` callout is now a settled decision — re-asking it in a later round is flagged as a defect instead of repeating, and `[!decision-candidate]` now requires an explicit accept/reject verdict instead of defaulting to accepted.
- **Breaking:** Which review class governs a document is now resolved from its `spec_doc_type` instead of path globs, and every class config requires an explicit `class` token.
- Coordinators now detect their own no-progress loops (repeated dispatch, validation/gate ping-pong, self-echo) and escalate with a question instead of retrying forever.
- Writer protocols — the shared markdown-style rules plus any per-class extras — are now configured via `review.protocols` / `review.classes[].protocols` instead of hardcoded in the coordinator.
- Main and barrier writer dispatches now carry the product's/asset's recorded decisions as context, so writers stop re-litigating questions the operator already settled.
- New review-specific Obsidian callout styling — question, todo, and attention callouts get distinct colors/icons in reading mode and Live Preview (previously grey and selector-broken); an approved-with-concerns banner now renders green like a plain approve.
- New iconize callbacks (`review-awaits-operator`, `review-in-process`) paint folder/file icons by review state, so documents needing operator attention are visible at a glance in the file tree.
- New per-class config key `context_from_frontmatter` resolves a document's frontmatter-referenced files straight into a writer's job context.
- Review documents' language now follows the repo's configured spec/root language chain, with the choice explained in `# History`.
- A review round now produces fewer, cleaner commits — one per coordinator wake, with inline Obsidian icon repaint folded in, instead of a chain of five.
- Fixed: an unanswered `[!decision-candidate]` no longer leaves the banner stuck on "Ready" — it blocks like an open question until answered.
- Fixed: an operator's tick landing in the same commit as an unrelated bot commit is no longer missed by the coordinator.
- Fixed: a `#review/command` callout is now always executed on the commit that carries it, instead of sometimes being swallowed as an ordinary operator edit.
- Fixed: a dead or stuck coordinator job could permanently brick a document; the coordinator now clears stale jobs and resumes on the next wake.
- Fixed: symlinked repo paths (e.g. Dropbox path aliasing) no longer crash the coordinator's job-done dispatch.
- Fixed: `lazy-review.collect` no longer errors out on another plugin's completed job sitting in the shared queue — it's silently skipped.
- Fixed: the coordinator now fails loudly instead of silently misbehaving when `lazy.settings.json` can't be parsed.

### 5.2.10 — 2026-08-07 UTC

- `/lazy-review.help` now surfaces on the occasion it is for — asking how a document enters or leaves the review loop, or where its logs land — instead of listing what it outputs.

### 5.2.9 — 2026-08-06 UTC

- The review verbs now describe themselves by the state of the document that makes each one right — `start` for a document not yet in the loop, `submit` when the content is already written, `stop` to park an unapproved one, `finalize` to close out an approved one — so Claude picks the right verb from your words instead of the nearest-sounding name.

### 5.2.8 — 2026-08-05 UTC

- _no user-visible changes_

### 5.2.7 — 2026-07-30 UTC

- `lazy-review.configure` setup skill is now fully in English — phases 3–4 were previously left half in Russian.

### 5.2.6 — 2026-07-26 UTC

- Fixed protected-section duplication during document reassembly — repeated rewrites could double up sections tagged `#protected/...` (1→2→4 instances across specs/core docs); affected documents now self-heal to a single instance on the next write.

### 5.2.5 — 2026-07-23 UTC

- Install now seeds the review agents' model tiers automatically (previously left unset until you ran the model-tier wizard).

### 5.2.4 — 2026-07-18 UTC

- Faster class resolution — lookups no longer walk the whole repo tree.
- Run logs now write per-day files with automatic retention, so old logs don't pile up.

### 5.2.3 — 2026-07-15 UTC

- The discovery scan now dispatches only files explicitly opted into review (`review_active: true`). Files without the flag were previously scanned but always skipped as no-ops, so review behavior is unchanged — the daemon just stops spawning those no-op checks. Scan masks switched to coarse per-scope globs and the cadence moved from 5 seconds to one minute, cutting subprocess launches on large vaults with routing precision untouched (review classes still match exactly).
- Fixed generated scan masks missing the content-root prefix, which could silently hide documents under the default `specs/` layout from the scan daemon.

### 5.2.2 — 2026-07-12 UTC

- _no user-visible changes_ (internal install-skill documentation alignment)

### 5.2.1 — 2026-06-15 UTC

- The plugin's shipped experts are now keyed `review.historian` / `review.doc_doctor` (the `<domain>.<role>` convention). `/lazy-review.install` registers them under those names and pins the `review.doc_doctor` repair resolver so it still resolves.

### 5.2.0 — 2026-06-14 UTC

- `lazy-review.install` now discovers optional routine protocols during setup and asks which ones to add — references that declare themselves protocol candidates are presented as an opt-in choice, and the picks are merged into the routine's protocols list automatically.
- Fixed `lazy-review.install` never registering the `lazy-review.historian` and `doc_doctor` experts shipped with the plugin, which caused any review class referencing them to fail.

### 5.1.0 — 2026-06-10 UTC

- `lazy-review.install` gates the `lazy-review.scan` routine on the project `daemon.enabled` flag and applies the file-sync policy; `lazy-review.configure` keeps its genuine project questions (class globs, writers, sections, marker style) but reads each from record first, re-prompting only to change a value.
- Diff edit-markup rendering corrected: `+`/`−` markers that span a fence boundary now cancel properly, so a region added and removed within the same change no longer leaves a stray marker behind. Expert dispatch also fixes a class-match nesting bug that could route a document to the wrong review class.

### 5.0.0 — 2026-06-03 UTC

- Complete rewrite of the document-review engine. Ownership isolation is now enforced in code, not in agent prompts: if a section writer strays outside the H1 it owns, the operator's body is restored byte-for-byte, and any agent attempt to write the reserved review-state keys is dropped before it can reach the document.
- The status banner is authoritative and always current. Every change to the top banner is its own mechanical commit and takes priority over all other work, so the operator sees "whose turn it is now" within seconds of any state change. The waiting banner now names the phase it is in (`Waiting: validators` / `Waiting: terminals` / `Waiting: writer`).
- Frontmatter edits are surgical line edits — block-style YAML, inline arrays, comments, and quoting style all survive byte-for-byte; the review machinery never reformats your frontmatter.
- New section model. A review class declares its writers as a map keyed by writer group (`main`, `history`, `final`, and one per review section); each section carries its own H1 title, a stable section id, and a `top` / `bottom` position relative to the operator's free body. Exactly one writer owns each section, identified by a two-part ownership tag, so the same expert can safely own two different sections in one document.
- Post-approve validation and terminal review now run as a barrier instead of a cascade: all validators are dispatched at once and collected in a single pass, so a concern raised by the first validator no longer prevents the others from running in the same round. The historian is invoked exactly once, against the approved state, and finalize waits for any pending historian job.
- Cross-plugin protected sections are preserved through finalize. A region owned by another plugin (for example the wiki's `# See also` block, inner HTML markers and all) survives a finalize pass verbatim instead of being stripped.
- Slash commands (`/lazy-review.start` / `stop` / `finalize` / `status` / `iterate`) are now thin, atomic dispatchers over a single `lazycortex-review` CLI — each leaves a clean working tree on return and writes a per-action JSONL run log. The runtime driver is an `md-scan` routine that scans each review class's configured paths and processes one document at a time.
- A new `/lazy-review.submit` verb opens a review on a document whose changes are already written, skipping the opening writer round.
- The standalone webhook server and the in-plugin polling mode were removed. Remote git work (pull / push / rebase / reset) is now the `lazycortex-core` runtime daemon's responsibility; lazy-review's own git surface is intentionally narrow.
- The two always-on `rules/` files were removed — verb discovery, the dispatch contract, and the consumer cheatsheet are now available on demand (via the session skill list, the doc-review protocol reference, and `/lazy-review.help`) instead of taxing every markdown session's context.
- The `/lazy-review.configure` wizard was rewritten for the new section model, and `/lazy-review.install` now seeds the review scan routine with sensible runtime defaults out of the box.
- Reliability fixes: every queued job's configuration is written before the job is marked ready (no spawn race); every dispatched expert reliably runs under the doc-review protocol; completed jobs are marked consumed so a daemon restart never re-applies a stale answer; and the operator's whole-document approve is recorded durably before the banner repaints, so the finalize chain always fires.

### 0.1.0 — 2026-04-30

- Initial scaffold. Unattended doc-review dispatcher — routes documents to specialist agents (shell or MCP) round-by-round; consumer plugins use the public API (rule + 4 verb skills).

## lazycortex-observe

### 2.10.0 — 2026-12-30 UTC

- The Runtime dashboard has a new `Providers` table that shows, for each project and provider, how much of the weekly and five-hour limits is spent and whether jobs are waiting.
- The `Open incidents by group` table now shows plain labels such as "Job dead" and "Needs operator" instead of internal names, including for the new provider, routine command and local rights file causes.
- The `LIMIT` state description on the Runtime dashboard now explains that it also appears when every waiting job's provider is stopped, including a provider that reached the project's own spending boundary, refused requests or was down.
- The install skill's troubleshooting advice for a stopped core daemon now gives a restart command that works whether the daemon starts at login or at boot.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 2.9.0 — 2026-12-25 UTC

- The `LazyCortexNoMetricsScraped` alert now waits ten minutes instead of five before firing, so a short overload of the machine no longer looks like a stopped daemon.

### 2.8.0 — 2026-12-25 UTC

- Alerting is down to two rules: one alert for each open critical incident, saying what happened, where, since when and what to do, and one for daemon metrics that cannot be read. The incident alert closes with its incident and relies on a `lazycortex-core` that publishes incident opening times; a daemon stopped by a subscription limit raises no alert.
- The eight earlier alerts are retired. Run `/lazy-observe.install` again and restart Grafana to drop them; if you load the Prometheus rules file yourself, replace your copy, which also no longer defines the `lazycortex:routine_error_rate:5m` recording rule.
- The audit now reports alert rules you removed on purpose as removed rather than outdated, and uninstall also retires the rules that earlier versions installed.
- The `Open incidents by group` dashboard table now colours only the `Severity` cell, in softer shades, instead of filling the whole row.

### 2.7.0 — 2026-12-22 UTC

- The Runtime dashboard now has a Dashboards dropdown in its header that lists every other dashboard.
- `lazy-observe.install` now provisions the Grafana dashboards and alert rules in integrate mode, and on a host its own shipper already covers. A plugin update now reaches Grafana in both cases.

### 2.6.0 — 2026-12-20 UTC

- The runtime dashboard now shows a severity column (info, warn, error, crit) in the open-incidents table, and the open-incident gauges carry a severity label.
- The runtime dashboard now lists every running daemon, paused ones included. Before, a paused daemon exposed no routine metrics and dropped out of every panel.

### 2.5.1 — 2026-12-10 UTC

- The stale-routine alert (`LazyCortexRoutineStaleNoTick`) now ignores the daemon's own service records, meaning any routine name starting with `_`, in both the Prometheus rules and the Grafana provisioning file. Pausing or resuming the daemon no longer raises a false "has not ticked in over 1h" alert an hour later.

### 2.5.0 — 2026-12-09 UTC

- The runtime dashboard shows the open jobs graph second, right under the daemons table.
- The runtime dashboard no longer shows the open-incidents total. The table of open incidents and every panel below it move up into its place.

### 2.4.0 — 2026-12-06 UTC

- `lazy-observe.install` now delivers the runtime alert rules to Grafana, `lazy-observe.audit` checks that they are in place, and `lazy-observe.uninstall` retires them.
- The daemons table on the runtime dashboard shows `LIMIT` for a daemon that is deferring its queue because a rate-limit window is closed.

### 2.3.2 — 2026-12-02 UTC

- The plugin's bundled locator can now report the nearest directory upward that holds a given path, via a new `nearest` verb. It exits with an error that names the path and the start directory when nothing matches.

### 2.3.1 — 2026-12-02 UTC

- `lazy-observe.audit` no longer requests write or directory-creation tools, so the read-only metrics-shipping check runs strictly read-only.

### 2.3.0 — 2026-11-29 UTC

- The runtime dashboard has a new table of open error-ledger incidents. It groups them by repo, kind, cause, source and state, and shows the total above the table.

### 2.2.9 — 2026-11-29 UTC

- Install now finds `lazycortex-core` in the installed copy by default. It no longer picks up plugin sources lying in the current repository, unless you export them explicitly or the plugin itself runs from them.

### 2.2.8 — 2026-11-27 UTC

- The installer now finds the core plugin and the repository root the same way from a subdirectory, a daemon job's worktree or any branch. It takes the install made for this repository or for the whole user, never another project's. When it finds nothing, it stops with an error that names every place it searched.

### 2.2.7 — 2026-11-12 UTC

- The `lazy-observe.audit`, `lazy-observe.install` and `lazy-observe.uninstall` skill descriptions are shorter, so the plugin costs less session context. Each still names when to invoke it: audit when metrics stop arriving, install when you start shipping metrics (or integrate with an existing collector), uninstall when you stop shipping or switch observers.

### 2.2.6 — 2026-11-10 UTC

- The runtime dashboard now prices provider models and lists models it cannot price as unpriced instead of leaving them out of the cost figures.
- The dashboard's cost rows show "unpriced" only when unpriced tokens actually grew in the selected period.
- The install step's `set-answer` now refuses any key that looks like a secret, not only two exact names. The runtime alert rules gained a new entry.

### 2.2.5 — 2026-10-06 UTC

- Install now finds the `lazycortex-core` CLI through Claude Code's installed-plugins registry instead of walking the plugin cache, so it no longer picks up a stale older version left behind in the cache.

### 2.2.4 — 2026-10-01 UTC

- `/lazy-observe.install` no longer rewrites the host-wide answer file `~/.config/lazycortex/observe.toml` when its content is unchanged, so re-running it across many repos leaves the file untouched.

### 2.2.3 — 2026-09-30 UTC

- Installer and setup text now read and write as UTF-8 explicitly, so markdown, settings and JSON no longer get mangled by the Windows code page.
- When no metrics-enabled daemon is registered, `lazy-observe.install` now points you to `/lazy-core.daemon-setup` (instead of `/lazy-core.install`) to enable metrics.

### 2.2.2 — 2026-09-28 UTC

- Install now writes answer and token files atomically in a lossless TOML format, fixing cases where a saved answer could come back as a raw Python repr, lose a dashed key, or get corrupted by a newline in the value.
- Install correctly reads answer files saved by an older version of the plugin whose quoted values contain control characters, so upgrading no longer breaks the install wizard.
- Dashboard deploy no longer treats a file as changed based on line-ending differences alone, avoiding spurious redeploys.

### 2.2.1 — 2026-09-24 UTC

- Run logging switched from on-by-default to opt-in: `lazy-observe.audit`, `.install`, and `.uninstall` no longer write a log file on every run.

### 2.2.0 — 2026-09-24 UTC

- Metrics token file is now created owner-only (0600) from the first byte written, closing a brief window where a local user could read the credential before permissions were tightened.
- Installer's core-CLI resolver no longer searches `$PATH` for the `lazycortex-core` binary, avoiding accidental pickup of an unrelated binary of that name.
- Daemons dashboard and alerts now distinguish a daemon waiting out a rate-limit window (LIMIT) or unable to reach its git remote (OFFLINE) from a real halt, replacing false-critical `LazyCortexDaemonHalted` noise with warning-level `LazyCortexDaemonRateLimited` / `LazyCortexDaemonOffline` alerts for those self-clearing cases.

### 2.1.0 — 2026-09-23 UTC

- The audit gained an `INFO` severity level and a run-log step, and every finding now carries its own repair route instead of one route stated for the whole skill.

### 2.0.1 — 2026-09-12 UTC

- Fixed the shipped Prometheus alert annotations and FAQ, which pointed at the bare `lazycortex-core error-list` command — that form exits 126 (no exec bit, not on `PATH`); triage commands now run through the interpreter and actually work when copied.
### 2.0.0 — 2026-09-11 UTC

- **Breaking.** `/lazy-observe.doctor` is now `/lazy-observe.audit`, with no compatibility stub — re-run `/plugin update` and use the new name; the check itself is unchanged.
- Quick-start docs now name the settings block metrics actually live in — three places pointed at a section that does not exist, two lines from the correct one.
- The prerequisite list no longer demands an agent binary or a `remote_write` URL on the integrate-mode path — a host with a foreign collector already scraping it switches into integrate mode automatically and needs neither.

### 1.2.0 — 2026-09-09 UTC

- Fixed the Open jobs dashboard legend showing a stale "last known" value for series that stopped reporting mid-window (e.g. a cancelled queue still reading as active) — it now reflects that the series has gone quiet.
- Daemons table gained a Queue column: a live snapshot of queued + active jobs per repo across all experts, not a period total.
- Open jobs chart is now one full-width timeseries with a readable legend; the separate Problem jobs chart was removed.
- Token breakdown table now groups by expert × repo instead of routine × expert; the matching donut is renamed "Tokens share by expert".

### 1.1.0 — 2026-09-07 UTC

- Fixed `lazy-observe.install` failing to locate the `lazycortex-core` CLI on a plain marketplace install (outside a dev checkout) — it now also checks the plugin cache for the sibling's newest installed version.
- Fixed `lazy-observe.install` and `lazy-observe.uninstall` missing `AskUserQuestion` from their permitted tools, which could block their interactive prompts; those prompts now also explain what was found and why they're asking before each question.


### 1.0.0 — 2026-09-02 UTC

- Daemons dashboard: Work/Halted/Paused columns folded into a single Status column; a new PAUSED state reflects daemons stopped via the local pause semaphore; Halted/Work columns narrowed to make room for a wider Busy time column.
- Busy time and Cost columns dropped their bar charts for a muted background gradient from green to red, scaled to the selected time period — Busy time shown in hours with an `h` suffix, Cost fully red at $250/day; also fixed a cost label bleeding into the `lazy-expert.pump` entry.
- Runs and Ticks panels: Ticks no longer colored, Runs gets a red gradient ceiling of 2500 runs/day scaled to the selected period.
- Runtime tables: routines now show their own Cost column, a narrower Repo column, headers without a redundant health label, a more muted color palette, and Deferred rows highlighted yellow.
- Experts panel: Done column shows percent complete without a bar; routine busy time now shown in minutes.
- Breaking: removed the `lazy-observe.audit` self-audit skill — its checks now live in the maintainer's own tooling.

### 0.9.0 — 2026-08-27 UTC

- Install now provisions this plugin's Grafana dashboards automatically — a new step copies the shipped dashboard JSON into the host Grafana's provisioning directory (detected from the answer file, a running Grafana server, or the packaged config), with no manual import or restart needed; the bundled runtime dashboard also gained new panels.

### 0.8.5 — 2026-08-24 UTC

- _no user-visible changes_
### 0.8.4 — 2026-08-21 UTC

- When a foreign collector already scrapes this host, `install` now auto-switches into integrate mode instead of aborting — scrape targets regenerated, no questions asked. `doctor` reports this case distinctly as `WARN covered-unconfigured` instead of misreporting `FAIL not-installed`.

### 0.8.3 — 2026-08-21 UTC

- Fixed: the `LazyCortexDaemonHalted` alert description now explains every halt cause — dirty tree, diverged or failed push, unreachable remote, suspected loop, invalid routine config — instead of only naming a dirty tree, and states plainly that the daemon never clears a halt itself.
- `lazy-observe.audit`, `.doctor`, `.install`, and `.uninstall` skills can now dispatch subagents as part of their work.

### 0.8.2 — 2026-08-07 UTC

- `/lazy-observe.help` is now found when you ask how lazycortex runtime metrics reach your dashboards, not just by an exact match on its own output.

### 0.8.1 — 2026-08-06 UTC

- Skill descriptions rewritten around the symptoms that should send you to them: a flat dashboard or a silent shipper reaches `/lazy-observe.doctor`, while the plugin's own surface audit stays with `/lazy-observe.audit`.

### 0.8.0 — 2026-08-05 UTC

- Failed and stuck jobs now surface without opening a dashboard: three new alerts (a job finishing without completing, bundles parked in the dead-letter queue, and new incidents opening) plus an incidents counter and a Deferred column on the runtime dashboard.

### 0.7.5 — 2026-07-30 UTC

- Runtime dashboard: removed the Halt events and Queue tables (the whole middle row) to keep the view focused on the metrics that matter.

### 0.7.4 — 2026-07-26 UTC

- Daemons table resized to comfortably fit five rows without clipping.
- Dashboard tables unified around per-period flow, with error counts highlighted in red and narrower count columns.
- Halts and Queue tables removed from the runtime dashboard — the whole middle row is gone.

### 0.7.2 — 2026-07-25 UTC

- Tokens-by-routine table no longer breaks out a separate Model column — rows are now grouped by routine × expert only.
- Expert health and Routine health panels now render at matching heights.

### 0.7.1 — 2026-07-25 UTC

- Runtime dashboard now includes an Expert health table — one row per expert × repo with job counts by outcome (done / failed / dead), attempt errors, and busy time over the selected period. Re-import `dashboards/lazycortex-runtime.json` to pick it up (requires lazycortex-core ≥ 5.17.1 with a restarted daemon).

### 0.7.0 — 2026-07-15 UTC

- Routine health table now shows a Runs column (non-idle runs), with health bars moved to the Errors and Busy time columns.

### 0.6.0 — 2026-07-15 UTC

- Daemons table gains a Work column (OK / PAUSED — dirty tree); the Last activity column is retired.
- Routine health table drops the Last tick column and excludes exported repos everywhere.
- Token dashboards add an expert dimension (lights up once core >= 5.15.0) and strip the `claude-` prefix from model names.
- Dashboard layout tightened: middle table row condensed, donuts arranged two-by-two, legends unified (bottom on line charts, right on donuts).

### 0.5.0 — 2026-07-14 UTC

- Runtime dashboard reworked: a new Daemons table (one row per repo, showing liveness, halt state, failed/dead job counts, and errors with gradient bars) replaces the old top stat strip; a Tokens-by-repo donut chart replaces the per-daemon token tiles/column; Open/Problem jobs charts moved above the queue table; model labels no longer show the `claude-` prefix.

### 0.4.0 — 2026-07-12 UTC

- `lazy-observe.install` now pre-flights the host for existing metrics collection and skips all prompts when nothing needs to change; new `--integrate-only` flag publishes scrape targets without installing a shipper, and `--force-standalone` overrides auto-detection.
- `lazy-observe.doctor` now probes every configured daemon endpoint, and in integrate mode checks the shared scrape-targets file instead of a local shipper.

### 0.3.0 — 2026-07-10 UTC

- Runtime dashboard reworked into a list-centric layout: compact status strip (daemon alive, halt, failed/dead jobs, errors, tokens), a routine-health table (last tick, ticks, errors, busy time), error and halt tables, a per-kind token table with expert/model/repo/kind donuts, and split open-vs-problem queue charts — percentile/rate panels and the time-picker/datasource controls are gone, and the routine-health table's Last tick column no longer color-codes by threshold.

### 0.2.0 — 2026-06-10 UTC

- `lazy-observe.install` reuses persisted operator config (agent kind, remote-write URL, auth) instead of re-asking and renders its configs under the file-sync policy. `lazy-observe.uninstall` keeps its destructive confirmations but is now a silent no-op when the targets are already gone.

### 0.1.7 — 2026-06-01 UTC

- Fixed a template-engine bug where `{{ var }}` expressions inside `{% for %}` loop bodies were evaluated before the loop variable was bound, emitting empty strings on every iteration. On macOS the generated launchd plist had empty `<string></string>` arg entries, so the agent started with no CLI arguments; on Linux the systemd unit's `ExecStart` args slot collapsed to whitespace.
- Corrected stale configuration-key paths in the README, overview, troubleshooting page, and ship-metrics walkthrough — references to the removed `lazy-core.runtime.metrics` / `lazy-core.runtime.routines` nesting now point to the correct flat keys (`daemon.metrics`, `routines`).

### 0.1.6 — 2026-05-08 UTC

- New `/lazy-observe.help` command ships a full help layer: three reference chapters (install & audit lifecycle, troubleshooting with a diagnostic flowchart, operator FAQ) and an end-to-end walkthrough for shipping metrics from scratch.

### 0.1.5 — 2026-05-06 UTC

- New `/lazy-observe.help` command surfaces three help chapters (install & audit lifecycle, troubleshooting with a mermaid decision tree, operator FAQ) plus a `ship-metrics-end-to-end` walkthrough covering the full install-to-doctor path.

### 0.1.0 — 2026-05-05

- Initial scaffold. Ship lazycortex-core runtime metrics to a Prometheus-compatible observer (Grafana Alloy or OpenTelemetry Collector) — vendor-neutral, observer-server-blind, headless-portable.

## lazycortex-experts

### 6.1.4 — 2026-12-30 UTC

- The tester now starts a live Claude session only with the command your project's rules name, or `lazy-core.live-session` if you have no rule of your own. It reads that rule before planning or running such a check.
- The architect now opens only the parts of your project structure map that cover the area a change touches.
- The UI designer now places mockups for a spec catalog document in that document's own folder, under `ui-design/`.
- `/lazy-experts.install` and `/lazy-experts.audit` now find the core plugin more reliably and never pick up another project's install. If core cannot be found, they stop and name every place they searched.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 6.1.3 — 2026-12-25 UTC

- Before reporting work finished, the developer now runs every checker of the project over the whole codebase, including those for languages it did not change, and records each outcome in its journal.
- The expert agents and `lazy-experts.install` now refer to the spec system's asset coordinator by its new name, `spec.asset-coordinator`.

### 6.1.2 — 2026-12-22 UTC

- Every callout an expert writes (question, decision candidate, asset proposal, note) now ends with the expert's signature, so you can tell which expert wrote it.
- The tester ends a run with every file in the product's scenarios folder under a valid header, older files included, instead of heading only the scenarios it wrote.
- The developer no longer leaves a checker finding open because the file belongs to another expert (a mockup or spec attachment, for example). It fixes or waives the finding, and it keeps checker findings out of the review's open findings. The ui-designer now runs the repository's HTML checker on every mockup and fixes findings before shipping it.

### 6.1.1 — 2026-12-17 UTC

- The developer now treats any checker finding as open work, including a `note`, a finding in a file it never opened, and one that predates the job. It fixes the finding or waives it with a real reason, and a run counts as clean only when the output shows no findings. The exception is a data file that code writes, where the language's style rule allows findings to stay.
- The developer no longer weakens a test without a ground: a behaviour change the plan names, or a contract or consumer the test checks. It passes the approved plan, or the approved designs when there is no plan, to the guideline reviewer, which checks each weakened test against them.
- The planner settles a product decision the spec cannot supply as an in-document `[!question]` and no longer ends the job as `blocked`. Once the operator answers, the plan's validators carry the answer up to the document it belongs in.
- The ui-designer's mockups are delivered as the document's attachments. In a spec catalog they land in the document's `ui-design/` attachment folder. New mockups are linked through `result/` and the link is rewritten to their final place. The agent's `description:` now names mockups as attachments.

### 6.1.0 — 2026-12-11 UTC

- `/lazy-experts.install` now seeds a 3600-second session limit for the tester role, so long test runs are no longer cut off by the shorter default.

### 6.0.1 — 2026-12-11 UTC

- The tester expert now starts a run over `trials/<product key>/` from the folder's summary of scenario headers, so it sees what the folder already covers. A scenario's header changes with the scenario in the same commit.
- When a red run exposes a bug, the tester expert now searches the existing bug assets of every product in the catalog, not just one, before choosing `create`, `link` or `reopen`.

### 6.0.0 — 2026-12-10 UTC

- **Breaking:** an older install left the tester expert without a `commit_after_run` entry, so scenarios a stopped or cancelled tester run left under `trials/` could halt the runtime as an unclean tree. Updating adds `commit_after_run: ["trials/"]` to every tester expert in `.claude/lazy.settings.json` and in the local overlay `.claude/lazy.settings.local.json`, if the overlay exists. A tester you barred from committing, or one that already has a value set, stays as it is. Run `/lazy-core.setup` to apply it.
- `/lazy-experts.install` now gives a new tester expert `commit_after_run: ["trials/"]` and fills it in on an existing tester that lacks it. The runtime then commits the tester's leftover scenarios after every session, whatever the session's outcome, so they no longer halt it.

### 5.0.0 — 2026-12-10 UTC

- **Breaking:** The update sets `can_commit_in_repo: true` on every release-tester expert entry that has no such key, in `.claude/lazy.settings.json` and in the local overlay `.claude/lazy.settings.local.json`, so the tester can commit its scenarios. A value you set yourself, `false` included, stays as it is. `/lazy-core.setup` applies this.
- The release tester now commits each working run scenario under `trials/<product key>/` right away. A run cut off by the session limit loses nothing, and the next run reuses the saved scenarios instead of writing them again.

### 4.0.0 — 2026-12-09 UTC

- **Breaking:** Aspects are now assigned by role, and the interpreter becomes one expert per project, `common.interpreter`. After you update, your `lazy.settings.json` and `lazy.settings.local.json` still hold the old entries. Those entries name the retired `lazy-experts.terms-aspect` and `lazy-experts.structure-aspect`, carry aspects their role no longer needs, and keep one `<domain>.interpreter` per class. Run `/lazy-core.setup` to apply migration step `003-aspects-by-role`. It removes the retired and surplus aspects, merges the per-class interpreters into `common.interpreter`, and repoints `request` review classes at it. Interpreter entries you keep in the local overlay are reported and left for you to move by hand.
- Aspects are assigned by role from a table the plugin ships, so each expert carries only the aspects that govern its own work.
- Six agents (debugger, developer, editor, interpreter, reviewer, tester) carry the instructions they took from aspects their role no longer needs.
- Job playbooks now state what a work journal or a report holds, how it is worded and how it travels back.
- Experts take the project's runners and the product chain from their job or a CLI verb, never from the settings file.
- The `claude-plugin` aspect names the scaffold registry file and the lookup command. The `research` aspect says what an expert does when the specs plugin is not found.

### 3.1.2 — 2026-12-06 UTC

- Experts' questions with options are now short, with a framing of one to three lines, and each carries a recommended option. A question with no recommendation is treated as malformed.
- Designer, architect and the discipline rules record a decision with the reason it holds. They no longer list the alternatives that lost.
- The developer no longer carries its own limit on guideline-review rounds. The job's protocol and the operator's rules set how many rounds run and what happens to findings left at the end.
- Experts now define a new concept in one sentence at its first use. The agents and aspects also point to the specific markdown protocol parts they read, not the whole style protocol.

### 3.1.1 — 2026-12-02 UTC

- The plugin's locator gains a `nearest` verb that prints the nearest directory, searching upward from the current directory or a given start, that holds a given relative path. It exits with an error naming the path and the start when none is found.

### 3.1.0 — 2026-12-02 UTC

- Install now seeds a spend limit (57 USD) and a time limit (2 hours) on every developer expert, and backfills existing ones; limits you have already set are kept.
- The expert-composition audit no longer requests a write tool, so it runs strictly read-only.
- The install skill reads back each settings section through the settings reader during verification, so the check reflects what the runtime sees.

### 3.0.2 — 2026-11-29 UTC

- The install's system-expert check now expects experts only from plugins the repository enables, so a plugin that merely has an install record for the repo no longer shows up as a missing expert.
- Plugins now run from their installed copies by default; a checkout's own plugin sources are used only when explicitly requested (dev mode) or when the calling plugin itself runs from that source tree.

### 3.0.1 — 2026-11-28 UTC

- The developer expert's guideline review now stops after at most seven rounds by default, and sooner once a round reports no `FAIL`. A `FAIL` still open after round seven no longer fails the job. The work continues, and the journal lists each such finding as an open problem. Rules that the job's protocol or the operator hands the job replace this default.

### 3.0.0 — 2026-11-27 UTC

- **Breaking:** The tester no longer needs a job branch or commit rights, so updating strips `workspace` and `can_commit_in_repo` from every expert that uses the tester agent. This applies to the tracked `.claude/lazy.settings.json` and to the local overlay `.claude/lazy.settings.local.json`, if the overlay exists. Other keys, key order and experts pointed at another agent are left alone. `/lazy-core.setup` applies this.
- The tester checks the deployed product and commits nothing. It returns only its report through `result/`, so it no longer fails the runtime's branch rule.
- A test plan whose tests depend on order now states each test's starting state, and the tester runs it as written.
- Commands find the repo root and settings through one shared checkout lookup. They behave the same from a subdirectory or a linked worktree.
- Jobs work only in the environment they were given and never try to repair it. This applies to the developer, planner, tester, data-implementer and docs-writer agents.
- The researcher's report opens with its conclusion and no longer carries a record of the research steps.
- The designer and use-case-writer keep individual cases out of rules, ask when documents contradict each other, and mark product calls. Term files follow the case of their language.
- Experts keep what the operator wrote or ordered. A review finding against that content goes to the operator.
- The `lazy-experts.install` skill checks paths with `ls` instead of an unreported test exit code, and it describes the new verify and seed outcomes.

### 2.0.3 — 2026-11-23 UTC

- The software-product aspect still asks that a behavior change be verifiable in its released form (smoke check, version output, telemetry). It now places that check in the project's test plan, and an implementation plan no longer carries it as a manual step.

### 2.0.2 — 2026-11-22 UTC

- The developer expert reports only real departures from the plan as deviations in its build journal. It now fixes, or waives where the language canon allows, the guideline reviewer's WARN findings on code it wrote in the same task, instead of leaving them for you at acceptance.
- `lazy-experts.install` now runs unattended in headless setup runs and resolves the plugin CLIs against the target repository.

### 2.0.1 — 2026-11-21 UTC

- `lazy-experts.install` and `lazy-experts.audit` now work when run in the background by `lazy-core.autosetup`. They target the repo passed as `repo=` instead of the coordinator's working directory. All their settings and core-verb calls name that repo, and writes into `.claude/` go through core verbs, so Claude Code no longer auto-denies them.
- `lazy-experts.install` reports agent refs that a pending migration will rename as `pending-migration` instead of failing verification. It also finds the core CLI more reliably, checking `$LAZYCORTEX_PLUGIN_DIRS` and the dev-vault sibling before falling back to the installed copy.

### 2.0.0 — 2026-11-21 UTC

- **Breaking:** The agent `lazy-experts.implementer` is renamed `lazy-experts.developer`, so the agent name matches the `developer` role it registers under. Your update rewrites every expert in `lazy.settings.json` (and in the local overlay `lazy.settings.local.json`) whose `agent` still names the old agent. It also moves any `agent_models` tier keyed by the old name to the new one, in those two files and in your user-scope `~/.claude/lazy.settings.json`. `/lazy-core.setup` applies it. An expert you already pointed at another agent is left alone, and the `release.implementer` and `release.implementer_chain` settings of a product keep their names.
- The `lazy-experts.developer` agent replaces `lazy-experts.implementer` as the one that carries an ordered implementation plan into code, test-first. Its descriptions, and those of the neighbouring experts that refer to it, now use the new name.

### 1.10.5 — 2026-11-18 UTC

- The tester's test plan now covers the deployed product only. Cases come from the designs and their test cases. Unit tests, tests that run entirely on stubs, and checks that only read the sources are left out.
- Experts no longer validate plans. The tester stopped judging code plans, the implementer stopped judging test plans, and the architect stopped judging code plans. The implementer still validates bug reports.
- The architect, designer, tech-writing aspect and terms aspect dropped their rules about the `## Terms` section. `architecture.md` now has six sections instead of seven, and the dictionary curator renames bare-word headings itself.

### 1.10.4 — 2026-11-15 UTC

- The designer no longer builds on architecture mechanisms it finds in an approved parent document. It takes only the behaviour the mechanism serves, derives no principle, scenario or risk from the mechanism itself, and reports it to the operator as a defect of the parent document. The architect's remit now also covers when the system does its work, what it checks before it starts, and whether it reuses a result it already built.
- The research aspect now lets a release plan cite the level documents it is derived from. A release `code-plan.md` cites the owner's root `architecture.md`, and a release `test-plan.md` cites the owner's root `test-plan.md`.

### 1.10.3 — 2026-11-14 UTC

- Technical experts now keep a widely known English term such as URL, e-mail or API as it is in a document of any language. They no longer translate it, swap it for a descriptive phrase or coin a native word for it.
- The planner no longer writes function bodies into the plan. Each task states the files, signatures, contracts, behaviour, test cases and the verifying command, and the implementer writes the code test-first. Code stays in a plan only where the exact text is the decision, such as a signature, a config key or a command.
- The designer now leaves storage, traversal, synchronisation and write-order mechanics to the architect. It decides the outcome the user sees. An edge case that only a mechanism can close becomes a one-line requirement on the architecture.

### 1.10.2 — 2026-11-13 UTC

- Experts now offer the operator an option only when it beats the others on at least one point, and they name that point. A lone surviving option is written as settled text and not asked about. The same rule applies to option rows in question callouts.

### 1.10.1 — 2026-11-12 UTC

- The architect now says where each module's unit tests sit and the seam they reach it through, and never picks a test framework or runner. The planner takes the framework and the unit-test command from the product's `tech.md`, and flags a `tech.md` that lacks them. The implementer writes and runs the unit tests itself, using the `tech.md` tooling. Testing the deployed product stays with the tester.
- Shorter descriptions on every shipped agent, skill and command (all 15 agents, `lazy-experts.audit`, `lazy-experts.install`, `lazy-experts.help`). Each now states when to pick it and what sets it apart from its siblings, so the plugin costs less context in every session.

### 1.10.0 — 2026-11-10 UTC

- Every role now carries a validator stance: when it validates a document, it checks whether that document can serve as the input of its own stage.
- The architect now writes or revises the product's `architecture.md` against each release's delta, and proposes missing assets from that architecture. Its routing description changed to match. The planner lists assets that are already implemented.
- The research aspect now reads the product root's `architecture.md`.
- `lazy-experts.install` reports the tier-seed step as seeded or unchanged again.
- `lazy-experts.install` and `lazy-experts.audit` now find the plugin root in the correct lookup order.

### 1.9.9 — 2026-10-24 UTC

- The `lazy-experts.reviewer` and `lazy-experts.tester` agents can now edit files in place (`Edit` added beside `Write`), so they patch a report they own instead of rewriting it whole.

### 1.9.8 — 2026-10-21 UTC

- Research experts now treat a wiki node marked as a draft or deferred document as a neighbour's current intent, not an approved fact. A conflict between the document being written and such a draft is resolved in favour of the approved documents and is no longer raised to the operator as a question.

### 1.9.7 — 2026-10-09 UTC

- Document-writing experts (designer, ui-designer, use-case-writer, architect) now settle design forks themselves from the approved documents and their own principles. They raise a question only for contradicting inputs, an unclear purpose, or a product fork no approved document answers. The designer also builds a short structure-and-principles base first and derives failure behaviour and edge cases from it.

### 1.9.6 — 2026-10-06 UTC

- `lazy-experts.install`, `lazy-experts.audit` and the research aspect now locate sibling plugins through the install registry (`installed_plugins.json`) and no longer walk the plugin cache. Previously they could pick up a stale older version, so installs, audits and research-skill discovery now use the plugin version actually enabled on the machine.

### 1.9.5 — 2026-10-05 UTC

- Designer, architect and planner experts now ask product questions inside the document as a `[!question]` with options, instead of raising decision candidates. Calls about the document itself (wording, section order, Terms list) are settled silently.
- Help corrected on how aspects combine. Aspects are listed in the job prompt and the expert reads them before starting. Composition is additive: declaration order sets no precedence, and a contradiction between two aspects is a composition defect.

### 1.9.4 — 2026-10-01 UTC

- The data implementer now reads an approved content design as one decision per bullet, each naming the schema fields it settles. It raises a decision-candidate for any field the design leaves undecided, rather than for a whole group of fields.

### 1.9.3 — 2026-09-30 UTC

- The data-implementer expert now reads the data schema named in the product guidelines instead of inferring the format from existing files. It chooses concrete values itself from an approved content design. Where the design leaves a group of fields undecided, it reports a decision candidate and leaves those fields out. When it validates a content design, it checks that every decision fits the schema and that no data values are copied in.

### 1.9.2 — 2026-09-24 UTC

- Expert agents and the `lazy-experts.help` command no longer write a run log on every invocation — logging is opt-in and off by default for this plugin's artifacts.

### 1.9.1 — 2026-09-24 UTC

- _no user-visible changes_

### 1.9.0 — 2026-09-23 UTC

- Two editing roles join the class map: an editor for technical documents and a fiction editor for literary text. Each corrects prose in place under the edit markers, against its own canon, and neither changes what a document says or what happens in a scene.
- A technical class now seeds fifteen roles including the editor; a fiction class seeds a fiction writer and a fiction editor. Neither editor crosses to the other row.
- The install reads its own agents and aspects from the authoring checkout when the repo ships the plugin, so a role added there is seeded before it is published.
- The audit follows the shared audit shape: the full severity vocabulary, and a repair route in every finding line.
- Two documentation slips closed: the discipline aspect no longer counts its own laws in the preamble, and the architect names the real six-section shape of the architecture template.

### 1.8.0 — 2026-09-20 UTC

- Template sections marked `Optional.` in their template comment can now be dropped whole (heading included) when there is nothing to say under them — enforced explicitly for the tech-writing aspect, the architect agent (its last two sections), and the designer's document-skeleton rule; the `## Terms` glossary follows suit, no longer requiring padding when a document defines no term worth explaining.
- The research aspect's mandatory opening read now walks the full nested-product chain instead of just the immediate product — the content root's own system documents first, then every enclosing product's, outermost first, then the owning product's own.

### 1.7.0 — 2026-09-17 UTC

- Expert personas now deliver catalog-bound documents, reports, and mockups back through the job's `result/` channel instead of writing them into the working tree — fixes a bug where UI-designer review mockups could halt the daemon. Code, data, and product-doc changes still commit on the job's own branch, and `lazy-experts.install` seeds the right workspace/commit settings per role automatically.
- Generated documents with a `## Terms` section (designs, architectures, tech specs, interfaces, use cases, research reports) must now come back with a filled glossary — one alphabetical line per term, verbatim for dictionary terms, defined inline for new ones.
- A term is now a name rather than an ordinary word. When the bare word also has an everyday meaning, the specialist writes it with a qualifying noun that says which project entity it names, and every document inheriting the term inherits the qualifier with it.
- A generated document no longer carries notes about reconciliation. A dictionary that disagrees with the upstream document simply wins, an upstream bare word is replaced by the qualified form without comment, and a stale structure-map entry goes unmentioned.

### 1.6.3 — 2026-09-14 UTC

- Fixed the research aspect's mandatory opening read: experts no longer expect a `ui-design.md` at the content root — only a product root carries one, so the read now matches where documents actually live.

### 1.6.2 — 2026-09-13 UTC

- The researcher now handles research designs with multiple questions: `## Conclusion` gives each its own paragraph in the design's order and rules on its own hypothesis, and review checks that every question is answerable as posed instead of requiring exactly one.

### 1.6.1 — 2026-09-12 UTC

- Fixed `lazy-experts.install` and `lazy-experts.audit` failing outright when checking scope against the core CLI — a bare-command call exited `126` without an exec bit; both now invoke it through the Python interpreter.
### 1.6.0 — 2026-09-11 UTC

- **New `researcher` role.** The `lazy-experts.researcher` agent joins the technical class map as a persona-only, opus-tier role with `WebSearch`/`WebFetch` access — the fourteenth technical role, listed in `/lazy-experts.help`.
- The researcher writes its findings as a tool job on the job branch and validates the research design (the `research.md` question, goals, and scope) before producing its report.

### 1.5.0 — 2026-09-11 UTC

- New `lazy-experts.audit` skill — the plugin's first health check. Verifies every role the class map assigns resolves to a shipped agent, every aspect reference exists, and the mandatory cross-cutting aspects are present or absent as the expert's class requires; reports PASS/WARN/FAIL/INFO without writing. Delegated from `/lazy-core.doctor`.
- Fixed the seeded-role count in `/lazy-experts.install`'s class-selection prompt and docs — it said "twelve" engineering roles for technical classes when the class map actually seeds thirteen, including in the context shown to the operator at the moment they pick classes.
- Fixed operator-copyable `lazy.settings.json[experts]` examples (README, overview, help command, aspects doc) that used the non-canonical hyphenated key form — a consumer copying one verbatim got an entry `/lazy-core.doctor` flags as off-canon. Examples now use the required dot form (`claude-plugin.designer`, `sci-fi.fiction-writer`).

### 1.4.1 — 2026-09-09 UTC

- `/lazy-experts.install` now seeds a `docs-writer` role for every technical expert class, and backfills the isolated-workspace setting on existing `developer`/`data-writer`/`docs-writer`/`tester` experts that were missing it — previously only set on first creation.
- System-expert completeness checks now read each installed plugin's own manifest instead of a hardcoded table, so newly registered system experts are detected without an update to this skill.

### 1.4.0 — 2026-09-07 UTC

- Research aspect: mandatory opening read expanded from product `design.md`/`tech.md` to all existing system documents (`vision.md`, `use-cases.md`, `design.md`, `ui-design.md`, `tech.md`) at both the product level and the content-root level, so specialist experts arrive with fuller upstream context before writing.
- `lazy-experts.install`'s expert-class prompt now prints a context block (what's already on record, why it's asking, what each choice does) before asking which domains to register.


### 1.3.0 — 2026-09-05 UTC

- Tech-writing aspect now enforces a full specification-prose canon drawn from ISO/IEC/IEEE 29148, IEEE 830, INCOSE and ASD-STE100 — one interpretation and one thought per claim, mandatory units, no vague quantifiers or escape clauses (`where possible`, `etc.`), active voice naming the actor, no `TBD`-style placeholders — on every technical document these experts write, alongside its existing ban on circular or vacuous rationale.
- Every enumeration of three or more items must now be written as a markdown list rather than strung through a sentence with semicolons or commas; lists must also show a recognizable order and group items by concern, and content with real relationships (phases, cause/consequence, alternatives) is written as named structure instead of a flat bullet heap.
- Docs-writer can now put a badly-written operator sentence in order — fixing grammar, vague quantifiers, or duplicate names — by rewriting it in place under the existing edit markers instead of leaving it standing and appending a cleaner version beside it; the operator's actual claim never changes.
- Content an operator deleted or rejected is now a one-way door for every expert — never reintroduced in any wording without an explicit operator instruction or an answered `[!question]`.
- Restored: the research aspect again requires reading the product's `design.md` and `tech.md` before writing anything.
- Designer agent's content rules were stripped back — the old mandatory overview-before-goals ordering, explicit boundaries section, ban on balance values, and declarative-voice-only rule are gone, leaving only "never silently contradict a recorded decision"; section-order and voice canon now live in the spec templates themselves. Explicit subheadings are also now allowed inside a template section without breaking its fixed skeleton.
- Fantasy and sci-fi genre aspects now enforce native-grade grammar and calque-free prose in the document's own language, matching the tech-writing aspect.
- Tech-writing aspect bans any sentence about a derived sibling document (e.g. "the design defines X") and drops its old requirement that link display text be the target's literal, untranslated name.

### 1.2.2 — 2026-09-03 UTC

- The tech-writing aspect now bans nominalized clause chains: every claim names one concrete subject and one concrete verb, and any sentence needing more than two clauses to parse must split.

### 1.2.1 — 2026-09-02 UTC

- Experts now flag invented terminology in technical writing — a name-shaped phrase with no entry in the terms dictionary is treated as a defect, not just informal register or jargon.
- The tech-writing aspect gains structure discipline — one claim per bullet, subsections for screen-long sections, one thought per paragraph — plus bans on connective padding and prose-text link labels.

### 1.2.0 — 2026-08-24 UTC

- New `lazy-experts.use-case-writer` and `lazy-experts.ui-designer` agents join the expert roster — formal use cases ahead of design work, and UI/screen decisions with attached HTML mockups after it.
- Every technical expert class now seeds a `data-writer` role by default alongside the two new roles (previously `data-writer` was seeded only for the `game-dev` class).
### 1.1.0 — 2026-08-21 UTC

- New `software-product` generic expert class for software projects with no narrower domain — a matching aspect, class-map entry, and updated install/help enumeration make it selectable alongside the existing generic classes.

### 1.0.0 — 2026-08-21 UTC

- **Breaking:** Role vocabulary renamed — `implementer` → `developer`, `data-implementer` → `data-writer` — plus a new `system-designer` role (served by the designer agent) for product- and project-level design docs; seeded expert keys, workspace routing, and commit rights all follow the new names.
- New `architect` expert joins every technical class: owns module boundaries, dependency direction, public contract vs. internals, and migration cost for stored data. It now writes an asset's `architecture.md` from the approved design and the project's structure map, decomposes only by proposing child assets (create/link/reopen), and flags code capability the spec tree doesn't cover.
- Two new writing agents: `docs-writer` turns an approved design straight into user-facing documentation, and `data-implementer` (`data-writer`) writes entity data files from an approved design — seeded automatically for `game-dev` projects.
- New mandatory `research-aspect` requires every expert to actively gather context (spec tree, pull-skills, wiki, greps) before writing instead of writing from assumption; two more mandatory aspects, `terms-aspect` and `structure-aspect`, keep technical experts aligned with the project's term dictionary and structure map.
- Every expert's discipline now includes two more iron laws: re-check its own output in a bounded loop until a pass comes back clean, and read accepted decisions before starting work, declaring any real fork instead of silently revisiting one.
- Every writing expert now signals the spec coordinator only through explicit callouts — proposing assets, raising decision candidates and questions — instead of acting past its own document; the planner returns an `already-covered` verdict instead of writing a plan when a spec's goals are already implemented.
- Interpreter, designer, architect, and planner now treat the goal as a first-class obligation — stated up front, never invented, and carried through end to end — while the designer additionally keeps concrete balance values (limits, thresholds, durations) out of design prose and stops inventing decoration around a template's skeleton.
- Tester now owns its own vocabulary of test types (smoke/functional/regression/integration/performance) instead of drawing it from a template, and every test must name both its type and the risk it covers.
- Architect and designer can now draw diagrams (architecture/class, flow/state/journey) where a section genuinely earns one, instead of that being a skill's separate obligation.
- Tech-writing bans jargon, informal register, and homemade abbreviations from every document an expert writes.
- Regression-first discipline: implementer writes the failing test before the fix, planner opens a bug plan with that task, and debugger's Fix phase requires the failure to reproduce for the established reason.
- Fixed: writing roles (designer, architect, planner, implementer, debugger, tester, etc.) now seed `can_commit_in_repo: true` by default, so launch-job documents land in the tracked tree instead of stranding in the job's own result folder.

### 0.7.4 — 2026-08-07 UTC

- `/lazy-experts.help` is now found when you ask what the plugin ships or which generic expert fits a piece of work, not just by an exact match on its own output.

### 0.7.3 — 2026-08-06 UTC

- Every expert agent (debugger, designer, fiction-writer, implementer, interpreter, planner, reviewer, tester) now has a trigger-first description that states what it's for and what sets it apart from its closest neighbours — sharper auto-dispatch when Claude picks which expert to run.

### 0.7.2 — 2026-08-03 UTC

- The `implementer` agent now verifies every task against the repo's own checkers, its full test suite, and (when the language plugin ships one) a guideline-review agent before calling the task done — and it never relaxes a check just to force a green run.

### 0.7.1 — 2026-07-23 UTC

- Install now seeds the expert agents' model tiers from the shared canonical catalog instead of a bundled copy.

### 0.7.0 — 2026-07-22 UTC

- New `obsidian-plugin` and `data-pipeline` domain-aspect classes for expert composition, plus a completeness check the install skill now runs so a system-expert install can't silently skip a required aspect.

### 0.6.0 — 2026-07-13 UTC

- New `lazy-experts.tester` agent — a persona-only tester role that writes test plans, executes them, files bug reports, and minimizes steps-to-reproduce, after first discovering how the repo actually tests things.

### 0.5.1 — 2026-07-08 UTC

- The install skill now derives its target scope from where the plugin is actually enabled (via `lazycortex-core detect-scope`) instead of the install record's `scope` field, so its config lands at the correct project-vs-user scope even when the two have drifted.

### 0.5.0 — 2026-07-06 UTC

- New `fiction-writer` expert agent for prose and story craft, with a matching default tier in lazycortex-core.
- New sci-fi and fantasy genre aspects, layering genre-specific voice onto the fiction-writer expert.
- New tech-writing discipline aspect for dry, terminology-consistent technical prose.
- `lazy-experts.install` now auto-derives aspects by class — genre classes seed fiction-writer only, technical classes gain the tech-writing aspect — with a fix excluding cross-cutting aspects from that derivation and verifying agent references during install.

### 0.4.1 — 2026-06-28 UTC

- The designer and interpreter agents no longer trim specs down to match the current state of the code. Existing gaps, partial paths, and TODOs are treated as evidence of work in progress — not as constraints to encode. Only an explicit operator decision can narrow scope.

### 0.4.0 — 2026-06-23 UTC

- Three new execution-stage experts — `implementer` (test-first discipline, Sonnet), `debugger` (root-cause-first four-phase investigation, Opus), and `reviewer` (ranked findings with evidence, Opus) — each ships with a default model tier pre-registered so no manual configuration is needed after install.
- A new cross-cutting discipline aspect is now composed onto every expert, enforcing verify-before-completion, refusing to guess past a knowledge gap, suppressing performative agreement, and converting human-gate moments into open document points rather than silent assumptions.
- The `interpreter`, `designer`, and `planner` experts now enforce tighter behavioral invariants: interpreter surfaces 2–3 candidate directions rather than settling silently, designer treats scope boundary and declarative voice as hard constraints, and planner flags any placeholder as an incomplete task.
- The plugin's help command now lists all six expert agents and the discipline aspect, reflecting the full current surface.
- Fixed stale install copy — the skill description and role-selection prompt now correctly enumerate all six expert roles.

### 0.3.1 — 2026-06-15 UTC

- Composed expert keys now use the `<domain>.<role>` convention (`claude-plugin.designer`, `game.interpreter`, …), consistent with the other plugins' expert keys. Re-run `/lazy-experts.install` to register the dotted names; existing entries are left untouched.

### 0.3.0 — 2026-06-10 UTC

- `lazy-experts.install` seeds agent-model tiers for the three generic agents (interpreter, designer, planner) and composed expert entries (agent × domain-aspect, each carrying a persona aspect and a deterministic bot author). Registration is no longer gated on the daemon — experts and tiers are dispatch-routing config used by interactive flows too. Expert-class selection is asked only when the experts list is still empty; re-runs are idempotent and never overwrite existing entries.

### 0.2.1 — 2026-06-01 UTC

- The install skill now resolves sibling-plugin artifacts via `$LAZYCORTEX_PLUGIN_DIRS` before falling back to cache-directory discovery, so installation works correctly when the environment variable is set.

### 0.2.0 — 2026-05-16 UTC

- `lazy-experts.install` now seeds nine ready-to-use composed expert configurations (each pairing an agent role with an aspect and persona) into the target project automatically at install time, so no manual expert-entry setup is required after installation.

### 0.1.0 — 2026-05-15 UTC

- Three built-in expert agents ship with the plugin: `lazy-experts.designer` (heavy-reasoning UI/UX and visual work), `lazy-experts.interpreter` (code explanation and analysis), and `lazy-experts.planner` (multi-step planning and decomposition) — ready to invoke without any configuration.
- Three domain aspect files provide pre-built expert context for Claude-plugin development (`lazy-experts.claude-plugin-aspect`), game development (`lazy-experts.game-dev-aspect`), and dotfiles management (`lazy-experts.dotfiles-aspect`), giving the expert agents scoped background knowledge for each domain.
- `lazy-experts.install` skill and `lazy-experts.help` command are included: `install` registers the plugin's agents and aspects into the active project; `help` surfaces available experts and usage patterns.

## lazycortex-python

### 11.1.0 — 2026-12-30 UTC

- `/lazy-python.audit` now warns when an `overrides` marker in your project's Python guideline overlays does not name exactly one heading of the guideline it refines, for example after a section is renamed or removed.
- The Python guidelines are now divided into smaller sections that say when each is needed, so a job can find the one that applies to it. Your overlay sections can carry the same `when` marker.
- The docstring guideline's ban on listing private attributes now recognizes an exception that your project declares.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 11.0.0 — 2026-12-25 UTC

- **Breaking:** The update adds your project's spec catalog (`specs/` unless configured otherwise) to the exclude lists in `pyproject.toml` for mypy, ruff, pylint, `toi`, `pcf` and `pch`, so its documents, mockups and data samples are no longer checked. `/lazy-core.setup` applies this, keeps your other entries, and names any list you have to edit by hand; new projects get the exclusion by default.
- New `prf-py` wrapper profiles a Python script or module at low priority and prints a summary of the costliest functions, so measuring slow code does not bog down the rest of your machine. `/lazy-python.install` deploys it, `/lazy-python.audit` checks for it, and the Python style rule now directs profiling through it.
- Exclude entries for `pcf`, `toi` and `pch` that start with `/` now apply only from the project root, so a same-named directory elsewhere stays checked.

### 10.0.2 — 2026-12-22 UTC

- The domain knowledge-blocks scan is much faster. It now maps each block's owner once per file instead of re-walking the file for every block. On a 361-file, 3289-block project the scan dropped from about 29 s to 1.9 s.

### 10.0.1 — 2026-12-20 UTC

- Extension-less scripts with a Python shebang are now treated as Python files by the review scope and the changed-files detection, so they get checked and reviewed like any `.py` file.
- The settings helper, the venv import probe and the install refresh calls now run under a timeout. An overrun fails with a clear message instead of hanging.
- Helper scripts no longer write Python bytecode (`__pycache__`) beside the plugin's own sources.

### 10.0.0 — 2026-12-17 UTC

- **Breaking:** The update deletes every stray `__pycache__` directory in your project tree. These are directories left by Python runs without a bytecode prefix, and they would now fail `chk-py all`. Bytecode is rebuilt on demand, so no project content is lost. Directories under the venv, `.git`, `node_modules`, git-ignored directories and your exclude paths stay. `/lazy-core.setup` applies this.
- `chk-py all` now ends with a `pyc` phase that fails on stray bytecode next to your code. Venv bytecode is kept out of the project tree. `/lazy-python.install` and `/lazy-python.audit` cover the new setup.
- `init_export_style` now takes a list of allowed `__init__` export layouts instead of a single one.
- A checker finding in any file now keeps the work open, and a run counts as green only with a Success summary.
- Test edits now need a ground, not the operator's yes. Strengthening a unit test is free. Weakening one needs a named ground: an approved behaviour change, an approved plan, a contract or a consumer. Tests marked `DO NOT RELAX` or `INSTANT FAIL`, and exclusions from the run, still need the operator's yes. The code reviewer checks the ground instead of asking for per-test approval.

### 9.0.0 — 2026-12-11 UTC

- **Breaking:** Every Python check now skips the `trials/` directory, which holds release test scenarios rather than project code. New installs include it already. For an existing project, `/lazy-core.setup` appends `trials/` to the `exclude` lists of `[tool.mypy]`, `[tool.ruff]`, `[tool.toi]`, `[tool.pcf]` and `[tool.pch]`, and to the `ignore` list of `[tool.pylint]`, in `pyproject.toml`. It only adds to a list that lacks the entry and leaves your other entries, comments and layout alone. A list it cannot extend is reported for you to edit by hand. Before this, `trials/` made `chk-py all` fail and could stop a release build whose own code was clean.
- `pcf` now measures the import-gap from the end of a multi-line last import, so it no longer reports a wrong gap after one.

### 8.2.1 — 2026-12-10 UTC

- The Python canon now asks for one blank line between consecutive methods of a class, as PEP 8 does, in line with the checkers. It used to ask for two.
- The guideline-review rule no longer says the operator must close a review that has findings. The review now runs as many rounds as the rule of the session or the job calls for, and the final gate waits on that instead of "the last review left no open finding".

### 8.2.0 — 2026-12-09 UTC

- A package `__init__` may now export names through wildcard imports, or through explicit imports with `__all__`. The `init_export_style` setting pins one layout.
- New `config-get` command prints the project's `pcf` checker settings together with the checker's defaults. It refuses a file it cannot read.
- A `pyproject.toml` that the `pcf` and `toi` checkers cannot use is now reported in one line. The check then runs on the checkers' defaults instead of ending in a traceback.
- The install and the audit now find PyCharm's `inspect.sh` the same way the inspection run does. They no longer report a usable PyCharm as missing.
- The audit's scaffold check now reads the scaffold registry from its file through the core scaffold command.
- The audit now gives a core verb and the node version probe 30 seconds each, instead of waiting forever.

### 8.1.0 — 2026-12-06 UTC

- The `pcf` check now reports a comment or docstring that points at a spec file, once a project lists its spec directories.
- Install phases now refuse a relative, missing or nested project root, and need `--outside-git` to run outside a git repository.

### 8.0.1 — 2026-12-05 UTC

- `chk-py` and `tst-py` send every tool cache into the daemon job's cache directory when `LAZYCORTEX_JOB_CACHE_DIR` is set.
- `chk-py pch` no longer starts the IDE inside a daemon job; JetBrains inspections run only when started by hand.
- `lazy-python.audit` check 14 reads the worktree bootstrap command from the local overlay only, matching what the daemon reads.

### 8.0.0 — 2026-12-03 UTC

- **Breaking:** the plugin locator now lives at `cli/cortex/lazy_python_locator.py`, and the `cfg-py`, `chk-py` and `tst-py` wrappers and the mypy shim run it from there. Install never deletes files, so the old `cli/lazy_python_locator.py` stays behind unused; `/lazy-core.setup` removes it.
- `pcf` and `toi` now count source lines the way the Python tokenizer does, so line counts match what the checker reports.
- The style rule now names both lines the line-length check skips: a line with a URL and, outside docstrings, a line starting with a string literal's opening quote.
- The coding canon says that fewer classes or methods is never an advantage when weighing designs, and no longer limits custom exceptions to conditions callers catch separately.

### 7.2.0 — 2026-12-02 UTC

- Format and type-only-import checker findings now name their check in brackets, and the summary line gives the number of findings. The guidelines list every check by that name and state the rules the checker already enforced, including the ban on parent-package imports.
- A full check run reports which phase it stopped on and which phases did not run. The test runner now runs the suite of the nearest `tests/` folder upward.
- The review records the commit the reviewed work starts from, skips files that install deploys, and refuses a path outside the repository with one line instead of a traceback. A new `changed-files` command lists changed and new files for the check-style skill.
- Install no longer asks when a project value differs from the shipped one. It reports a failed write as a failure, names a new `pyproject.toml` after the project folder, and writes the `.venv` ignore line without a trailing slash so a linked folder is ignored too.
- Every install phase writes through a scratch file swapped into place, and the phases that edit the settings file answer an unreadable file with one line instead of a traceback.
- The edit hook finds the project without the environment variable, tells the session when the check could not run, and runs the checker under a time limit.
- The audit gained checks for the reviewer expert, the agent model tiers, the ignore line, the environment script, the seeded checker settings and the per-user command wrappers. The older checks report an unreadable file as a finding instead of crashing, and every finding that asks for an action ends with its repair route. The audit skill description now says so.
- The JetBrains inspection phase reads the nearest `pyproject.toml` and reports an unreadable file in one line. The knowledge-blocks command answers a bad command line with the contract's error object.
- The domain writer and check-style skill name the `max_line_length` setting instead of a fixed number.

### 7.1.0 — 2026-12-02 UTC

- The `lazy-python.knowledge-sweep` skill is removed from this plugin and now lives in lazycortex-wiki as `/lazy-wiki.knowledge-sweep`; plugin texts point there.
- The domain-groups dictionary check moves to `/lazy-wiki.audit`; audit check 12 and the checker's dictionary lookup are gone from this plugin.
- The plugin is now a Python language provider: a new `knowledge-blocks` verb lets the wiki read `Domain` and `Contract` blocks from Python code, counting lines as editors do and never reading outside the repository.
- `chk-py` and `tst-py` no longer enter paths that git ignores; a path named explicitly on the command line is still checked.
- The check-style hook honours `LAZYCORTEX_HOOKS_ALLOW_LIST` before running anything that calls git.
- The foreign-letter check now identifies a letter's script from its decomposition and full name, not the first word of the name, which fixes misclassified letters.
- Comment-only lines are now measured against the configured `max_line_length`, and the style canon names the setting instead of a fixed number.
- A pending review prints its manifest and render paths relative to the directory it was started in.
- Install phase 2 leaves current `cli/` copies unwritten and reports each file in a JSON receipt.

### 7.0.0 — 2026-11-29 UTC

- **Breaking:** the Python overlays now live under `docs/guidelines/python/`, and references in your project that still name the old `docs/guidelines/<topic>_guidelines.md` paths keep pointing at nothing. A new migration step lists every tracked file with such a stale reference, with line numbers and the old and new path. It changes no files, so you update the references by hand. `/lazy-core.setup` applies it.
- The `chk-py` / `tst-py` / `cfg` wrappers run the installed plugin by default; in-repo plugin sources are used only when you explicitly ask for them.
- The check and test runners accept an existing virtual environment that satisfies every requirement, not only one stamped for the identical requirement text, so they stop rebuilding environments that are already fine.
- The install skill's phase 3 and phase 5 print a JSON receipt of what they did.

### 6.0.0 — 2026-11-28 UTC

- **Breaking:** Updating moves each project overlay (`coding`, `documenting`, `testing`, `checking`) from `docs/guidelines/<topic>_guidelines.md` to `docs/guidelines/python/<topic>_guidelines.md`. A real overlay replaces the empty stub that install scaffolds at the new path, and a leftover old copy of a stub is removed. If both paths hold real content, both files stay in place and `/lazy-python.audit` keeps reporting the pair until you settle it. Run `/lazy-core.setup` to apply it.
- The docstring and test writer agents now read the canon instead of carrying their own copies of its rules. The canon holds the paranoid test categories and the docstring self-check, and the testing guidelines state determinism and ordering under Guarantees. The docstring writer lists public class constants per the canon.
- The venv check no longer writes a temp file, and the protected-mode diagnosis no longer fails on an empty argument list under bash 3.2.

### 5.0.0 — 2026-11-27 UTC

- **Breaking:** The Python guideline overlays move from `docs/guidelines/<topic>_guidelines.md` to `docs/guidelines/python/<topic>_guidelines.md` for `coding`, `documenting`, `testing` and `checking`. The rules, writer agents, `/lazy-python.audit` and the `chk-py review` overlay layer now read only the new folder, so an overlay left at the old path would go unseen. `/lazy-core.setup` moves each overlay for you. If both the old and new file exist, it leaves both in place and reports the pair for you to settle. `docs/guidelines/domain-groups.md` and other language-neutral guides stay where they are.
- The plugin now declares which guideline canon each role reads, and every expert job receives it.
- `chk`, `tst` and `cfg` and the mypy plugin shim now find this repo's installed plugin from any subdirectory, worktree or branch. They never pick up another project's install.
- Commands find the repo root and settings through one checkout lookup. A job no longer tries to repair its own environment. `/lazy-python.install` refreshes a stale venv and names the cause.
- `tst` runs tests at a lower priority and has a passthrough mode for a project's own test runner.
- A method's own checks are now judged by its contract and the contracts of the members it calls, not by their current implementation. The reviewer drops dead-guard findings built on implementation details.
- Test method names may now be up to 37 characters long.
- A local variable may hold an expression that, inlined, would overrun the line-length limit.

### 4.17.0 — 2026-11-23 UTC

- The project test rule and testing guidelines now require test isolation and bounded test cost. Tests must never write to resources they don't own, must be safe to run in parallel and in any order, and must stay cheap: in-process calls, expensive setup built once, no real waits, and 0.5 s per unit test.
- The project virtual environment now includes `pytest-xdist`, so test suites can run in parallel.

### 4.16.0 — 2026-11-22 UTC

- `lazy-python.install` now records an in-checkout project venv so isolated worktree jobs can link it, and `chk-py` / `tst-py` work inside those worktrees instead of breaking for lack of a `.venv`.
- `lazy-python.audit` has a new check that warns when a worktree job would run without the project venv linked.
- `chk-py` always runs pylint single-process, fixing a crash in sandboxed daemon jobs when a project set `jobs = 0`.

### 4.15.1 — 2026-11-21 UTC

- `lazy-python.install` now targets the repo passed as `repo=` instead of the current directory, so unattended setup (`lazy-core.autosetup`) installs into the right repo.

### 4.15.0 — 2026-11-21 UTC

- New `lazy-python.bug-hunter` agent runs a free bug hunt as a task of its own, separate from the guideline review.
- The code reviewer takes only the review scope from its dispatch prompt and reports real bugs in changed code.
- The code reviewer reads the operator's test-change approvals from its dispatch prompt.
- The whole test suite now runs only at the final gate; tasks, fixes and commits run local tests only.

### 4.14.1 — 2026-11-15 UTC

- Coding guidelines now define a `make_` method-name prefix for helper-object factories (property descriptors, query filters, test doubles), and rank it with `build_` in the prefix conflict-resolution order.

### 4.14.0 — 2026-11-13 UTC

- New `cfg-py` command creates or updates the project venv from `pyproject.toml`. It installs the interpreter that `requires-python` asks for, every project dependency, extra and dependency group, and the checker tools. It recreates a venv whose Python no longer fits. `chk-py` and `tst-py` run the same setup on their own when the venv is missing or stale. `/lazy-python.install` deploys the wrapper. `cfg-py` refuses to run in protected mode.

### 4.13.1 — 2026-11-12 UTC

- Reworded descriptions of the `lazy-python.code-reviewer`, `lazy-python.contract-writer`, `lazy-python.docstring-writer`, `lazy-python.domain-writer` and `lazy-python.test-writer` agents, the `lazy-python.check-style`, `lazy-python.install` and `lazy-python.knowledge-sweep` skills, and the `lazy-python.help` command. The descriptions are shorter and name the occasion each answers to. Two pick-over hints were added: contract-writer versus domain-writer, and knowledge-sweep versus domain-writer.

### 4.13.0 — 2026-11-10 UTC

- The pyproject template now disables the `RUF001` lint rule, since non-Latin UI strings are deliberate content.
- New knowledge-sweep tooling covers scope, inventory, dictionary, refile and commit steps. Refiling file headers is all or nothing, and a dictionary the sweep creates now starts with its `# Domain groups` heading.
- The `domain-writer` agent now looks up the domain-groups dictionary through the `wiki.domains.dictionary` settings key before the conventional path.
- The code-review cache key now includes the guideline content, so edited guidelines trigger a fresh review.
- Fixed a false positive in the parent-import check: package membership is anchored at the project root, so mirrored test trees are no longer flagged.
- Docstring guidelines forbid inventory sentences in Summary and Scope, and the Self-Check now counts nine points. Testing guidelines forbid tests of stubs left under a TODO comment. Guidelines also say that `object` used as a stand-in for `Any` falls under the `Any` rule, that an approved behaviour change carries the tests that pinned the old behaviour, and that only the operator closes a review that has findings.
- The audit now expects the shipped agents, and the check-style hook runs from the project directory.
- Install reports the tier-seed step as seeded or unchanged again.
- Private-project-specific rules and examples were removed from the shipped guidelines, agents and help.

### 4.12.0 — 2026-10-24 UTC

- The coding canon gets new rules. Compatibility aliases, shims and wrappers need the operator's explicit consent. A module must not export a public name equal to its own name. New public modules are wired into the package `__init__.py` export chain. A rename re-aligns every multi-line call it touches. Sibling members that answer the same question differ by one word. Short parameter names are allowed in math notation. Complex call arguments and effect-call flags are lifted into locals.
- Comment and docstring rules are tightened. Comments no longer ground a rule in an example from another module. Capitalization follows position. `Domain(…)` group names need at least two dot-separated segments. Package docstrings no longer list their submodules or classes, and the `__init__.py` template matches.
- Testing guidelines forbid asserting defaults or tuning values. Rule-breaking in tests is allowed only with a `# waiver:` comment and a line-level suppression.
- The style rule adds a final gate before any commit and at the end of any task. It is a full-project `chk-py all -q` plus a full-suite `tst-py -q`, with the output read unfiltered. The guidelines now name only the project's own `chk-py` / `tst-py` runners and their phases.
- The `lazy-python.test-writer` agent no longer marks a test that contradicts the implementation as `xfail`. It leaves the test red, names it in the report, and ends with a `Status: done | blocked` line. The `code-reviewer`, `docstring-writer` and `test-writer` agents also gain the tools they need to write their output (`Edit` or `Bash`).

### 4.11.2 — 2026-10-21 UTC

- A file you touch is now brought fully clean: checker findings that predate your change are fixed in the same pass, or waived with a real reason when the code is right. Findings in files the change never opens stay out of scope. The rule and the coding guidelines both state this.

### 4.11.1 — 2026-10-10 UTC

- Fixed: the `pcf` checker now honours a `# waiver:` comment on a parent-module import, so a waived import no longer gets flagged.

### 4.11.0 — 2026-10-10 UTC

- Test files are no longer recognised by a hardcoded `test_` prefix. A shipped `[tool.pcf.overrides]` entry for `**/tests/**/test_*.py` turns off `check_assert` and `check_magic_literal` there. Override keys now accept globs (`**` across directories, `*` and `?` within a segment) beside path prefixes. Your own entries merge after the shipped one, so redefining the key changes it.
- The protected-access mypy plugin reads a new `[tool.protected_access]` `exempt_paths` list from `pyproject.toml`, a list of globs that defaults to `**/tests/**/*.py`. Changing the list re-checks every file. The pyproject template shows both entries, and `lazy-python.install` deploys the new section.

### 4.10.3 — 2026-10-06 UTC

- `lazy-python.install` now locates the plugin and its core companion through the install record in `installed_plugins.json` (highest version) instead of the newest cached copy, so scaffold templates come from the version actually enabled on the machine.

### 4.10.2 — 2026-10-06 UTC

- `/lazy-python.help` now lists the `lazy-python.failing-tests` rule, shows four rules instead of three, and reports the correct audit check count (13) and test-writer category count (nine). The command also answers to questions about the failing-test rule.

### 4.10.1 — 2026-10-05 UTC

- The `lazy-python.test-writer` agent and the testing guidelines now allow testing private helpers directly, while still requiring tests for public contracts.
- The shipped `mypy-protected-access-shim.py` template now waives its own encoding literal, so it no longer triggers a style warning in consumer repos.

### 4.10.0 — 2026-10-04 UTC

- New mypy plugin reports access to protected members (`_name`) from outside the owning class hierarchy. It exempts namedtuple API, test files (by path and conventional names), and resolves class-object access to the declaring class.
- `lazy-python.install` deploys a `cli/mypy/` shim so bare `mypy` finds the plugin, and the pyproject defaults wire the plugin in and exempt tests. On an existing config it drops the tests override and appends the plugin to the existing mypy `plugins` list. Wrappers are copied bytewise, and the mypy cache is keyed on the plugin file hash.
- `lazy-python.audit` has a new check that verifies the protected-access plugin wiring. It reads string-form plugin entries and tolerates non-table config.

### 4.9.0 — 2026-10-02 UTC

- New always-loaded `lazy-python.failing-tests` rule: when a test fails, judge whether the code or the test is wrong before touching either, and never bend correct code to satisfy an outdated test.
- The same rule forbids changing what a test asserts, or removing it from the run (`--deselect`, `-k "not ..."`, `--ignore`, `collect_ignore`, narrowed `testpaths`, new `skip`/`xfail` markers), without the user's explicit yes. Jobs with no operator leave the test failing and finish as blocked. `lazy-python.install` and `lazy-python.audit` now install and verify this rule, and `lazy-python.check-style` follows it.

### 4.8.1 — 2026-09-30 UTC

- Contract blocks are now limited to significant promises, meaning ones that calling code builds on and that a plausible future change could silently break. The style rule and `lazy-python.code-reviewer` report a hollow contract as WARN instead of flagging every unmarked guarantee. `lazy-python.contract-writer` declines to write a hollow block and names the sign that makes it hollow.

### 4.8.0 — 2026-09-30 UTC

- Windows support: every shipped shell script now runs under bash, and `chk-py` / `tst-py` and the `cli/` wrapper templates use a bash shebang. The virtualenv lookup also finds `Scripts/*.exe`. The check-style hook no longer needs `jq`, and text I/O is explicitly UTF-8.
- Contract blocks now cover only the public and protected surface. A private helper no longer carries a Contract block or a Guarantees section, and its rule is promised on the public method that exposes it. A contract may not introduce a rule that no spec, operator decision or public interface fixes; an implementer's choice is recorded as a Decision marker instead. `contract-writer` declines private targets, `code-reviewer` flags them as WARN, and the docstring and test writers and `knowledge-sweep` follow the same scope.
- Private helpers can be tested directly: the restriction on testing them is gone from the testing guidelines and the `test-writer` agent.
- Methods that only report a characteristic of their object (`distance_to`, `area`) may take a noun name without a verb prefix. The name must be unambiguous, the method must have no side effects, and it must build no new structure. The coding guidelines and the guideline reviewer were updated to match.

### 4.7.5 — 2026-09-29 UTC

- The `test-writer` agent now flags spec-vs-code mismatches with a strict `xfail` marker instead of a plain comment, so the test suite reports the divergence as an expected failure until the code is fixed, and fails loudly if it silently starts passing.

### 4.7.4 — 2026-09-28 UTC

- Fixed the review cache incorrectly treating files that differ only by CRLF vs LF line endings as changed content, which caused unnecessary re-reviews.

### 4.7.3 — 2026-09-26 UTC

- `Contract:` blocks now state the principle of an interaction — what a caller may rely on — never how the code delivers it (no internal steps, data structures, algorithms, or call sequences), with a narrow exception for contracts whose substance is a specific mandated method or formula. Applies to both the comment guidelines and the `lazy-python.contract-writer` agent.

### 4.7.2 — 2026-09-24 UTC

- Skills and agents no longer write a run log on every invocation — logging is now opt-in per artifact, and none of this plugin's skills or agents (install, check-style, audit, knowledge-sweep, code-reviewer, contract-writer, docstring-writer, domain-writer, test-writer) enable it, saving a couple of tool calls per run.

### 4.7.1 — 2026-09-23 UTC

- Each audit finding now carries its own repair route. The route used to be stated once for the whole skill, which left an individual finding without it.
- The install resolves this plugin's own sources from the authoring checkout before the install cache.

### 4.7.0 — 2026-09-21 UTC

- The `python.code-reviewer` expert is now registered with no aspects. It is a mechanical worker — a file list in, findings out, nothing carried between dispatches — so the memory aspect it used to carry was paid for on every review and repaid on none. Aspects are install-managed, so re-running `/lazy-python.install` removes it from an existing setup with no manual settings edit.

### 4.6.0 — 2026-09-20 UTC

- `chk-py` now flags cached functions (`@cache`, `@lru_cache`, `@cached_property`) that lack an `opt:` comment naming the assumption the optimization relies on.
- The test-writer and code-reviewer agents gained a ninth test category and review checks for `opt:` / `limit:` / `Decision:` markers, including catching an `opt:` whose assumption a later change broke.

### 4.5.0 — 2026-09-11 UTC

- `contract-writer` and `code-reviewer` now place a `Contract:` block once, on the interface/abstract declaration, never mirrored onto the implementation (which instead carries a `Guarantees` docstring section tracing back to it); `code-reviewer` flags a mirrored contract as a `WARN` naming which copy to drop.

### 4.4.1 — 2026-09-11 UTC

- `tst all` now runs the whole suite instead of erroring on a module literally named `all`, and an unrecognized module name is refused up front (with a listing of what's actually under `tests/`) instead of failing opaquely inside pytest.
- `chk`'s mypy check no longer silently skips files under an explicitly named directory (e.g. `tests/`) that mypy's own config exclude would otherwise swallow; a bare `.` still recurses as before.
- `pcf` now checks an explicitly named file the same way it checks a directory, exempts `tests/**/test_*.py` from the assert and magic-literal rules, and only honors suppression directives written as actual comments — not inside string literals; the test-writer agent's docstring template was updated to match the new format rule.

### 4.4.0 — 2026-09-11 UTC

- `chk-py` and `tst-py` no longer depend on a file's execute bit — they launch via their shebang interpreter, so a mode-blind sync client stripping the bit no longer breaks the checks, and install now drops human-runnable copies under `~/.local/bin`.
- Fixed the checking canon to mandate running everything through `chk-py` and `tst-py` — it previously told readers to call the linters, the type checker, and pytest directly, which skips phases the wrappers run and can miss findings.
- Clarified that `chk-py review` is a separate command from `chk-py all` — a pending review only fails its own command (and any CI step built on it), never the six-step gate.
- Documented that the `CHK_REVIEW=skip` escape hatch no longer exists — only `CHK_REVIEW=headless` is read; a caller unable to dispatch the reviewer now has to ask rather than silently skip.
- Split the documenting canon into separate docstring and comment reference files, so the contract-writer and domain-writer agents no longer load one combined 60 KB file to reach two pages about comment markers.
- Corrected the plugin's shipped-surface listing to include all five agents and the knowledge-sweep skill — README, help chapters, and the audit's artifact count now match what actually ships.

### 4.3.1 — 2026-09-09 UTC

- Re-running `/lazy-python.install` now heals a partially-set `pyproject.toml` checker section (fills in missing sub-keys, not just whole missing sections) and refreshes a drifted `python.code-reviewer` expert registration instead of leaving it stale.

### 4.3.0 — 2026-09-07 UTC

- `lazy-python.check-style` and `lazy-python.install` now print a context block (what's being asked, what was found, why, and what each answer does) before every question they raise, and `check-style` no longer risks a missing-tool error when it asks about editing a test.


### 4.2.1 — 2026-09-06 UTC

- Fixed the `pcf` import-order checker to recognize `fcntl` as a standard-library module, so files importing it no longer get their whole stdlib block flagged as misordered.

### 4.2.0 — 2026-09-02 UTC

- Knowledge sweep no longer stops to ask about the group cut — it decides on its own, then closes with a consolidation pass over the whole corpus; both writers now judge a candidate against the code alone, never against neighbouring documentation.
- Knowledge sweep gains a contract-consolidation step that trims canon-excluded formalism, merges near-duplicate phrasings, and folds redundant contract blocks corpus-wide — while keeping a block that a different consumer or a subclass override still needs, even on a word-for-word text match. Presentation details (exact message text, log lines, output formatting) no longer count as contract-worthy.

### 4.1.0 — 2026-08-27 UTC

- The `lazy-python.knowledge-sweep` skill now runs non-interactively — it settles the group cut itself instead of asking — and closes with a corpus-wide consolidation pass that trims canon-excluded formalism, converges sibling phrasing, and merges duplicate `Contract:` blocks.
- Fixed contract redundancy folding during the sweep to be audience-aware — two blocks are merged only when they serve the same consumer, so a block still needed by a subclass override is kept even on a word-for-word match.
- The seeded checker policy now admits Greek letters in comments and docstrings by default (`allowed_languages = ["english", "greek"]` in the `pyproject.toml` template), so domain formulas can use Greek letters like π without a per-project override.
- `Domain(group):` block headers drop the optional `[tag]` bracket syntax — group name only now; the `lazy-python.domain-writer` agent and the documenting-guidelines canon no longer mention per-block tags.

### 4.0.1 — 2026-08-24 UTC

- Domain block headers (`# Domain(group):`) drop the optional `[tag]` suffixes — the group name is now the whole header, and `lazy-python.domain-writer` writes and refiles blocks accordingly.
- Fixed every plugin skill and agent's step-tracking discipline — it no longer depends on the removed Task-checklist tools, tracking steps via a self-written ledger in its own output instead.
### 4.0.0 — 2026-08-21 UTC

- New `lazy-python.domain-writer` and `lazy-python.contract-writer` agents write and refile domain-groups knowledge blocks; `lazy-python.knowledge-sweep` now grows the dictionary from parked `Domain(unfiled)` blocks, scoping itself from `wiki.domains.code` when configured, with the dictionary defaulting to `docs/guidelines/domain-groups.md`; the audit gained a check flagging a missing dictionary once sources carry `Domain(...)` blocks.
- Every Python source file must be written in English — comments, docstrings, `Domain(...)`/`Contract:` blocks, log and error strings, identifiers — regardless of a project's own language; `pcf` gained a `check_language` check that flags non-English letters in comments and docstrings.
- **Breaking:** `pcf`'s first-party import detection no longer hardcodes a package name — configure `[tool.pcf] project_package`, or let it autodetect a single top-level package; unconfigured multi-package layouts now disable the check instead of guessing.
- **Breaking:** the guideline `review` phase moved out of `chk-py all` — it now runs on its own cadence via `chk-py review`, with `--base <ref>` to scope from a work-start point instead of just the last commit.
- The module-docstring prohibition was lifted — module docstrings are now permitted in any module, not just those defining no classes.
- The LaTeX/math-markup ban in Python source now covers every comment kind (`Domain(...)`, `Contract:`, `Decision:`, plain `#`), not just docstrings and `Domain(...)` blocks.

### 3.0.0 — 2026-08-11 UTC

- **Breaking:** marker names changed — `DOC(...)` comments are now `Domain(...)`, `REF:` is now `ref:`, and `Contract!` is now `Contract:`. Update existing comments to the new names before the checker runs.
- Block markers (`Domain(...)`, `Contract:`, `Decision:`) must now stand alone — separated by a blank line from the code above and from any other comment — and the checker enforces it.

### 2.4.2 — 2026-08-07 UTC

- `/lazy-python.help` is now found when you ask what the plugin enforces or which verb runs the checkers, not just by an exact match on its own output.

### 2.4.1 — 2026-08-06 UTC

- The checkers reference now documents the marker-clause check that shipped in 2.4.0: `pcf` flags an `opt:` or `limit:` marker whose colon ends the line with no clause after it. It reads real comment tokens, so the same text inside a string literal is not a marker; whether the clause says anything real stays the review phase's call.
- Skill and agent descriptions rewritten to open with the request that should invoke them instead of a summary of their internals.

### 2.4.0 — 2026-08-06 UTC

- Added a `limit:` marker to the guideline canon alongside `opt:`, with a new check that flags empty `opt:`/`limit:` clauses and routes foreign (non-canon) markers correctly.
- `pcf` now checks that every block inside a function body opens with a purpose comment (on by default) — waiver/noqa/type/pylint/fmt/noinspection lines don't count, so previously-silent missing-comment blocks now surface as findings.

### 2.3.0 — 2026-08-05 UTC

- New `pcf` check `check_block_comments` (on by default): every block inside a function body must now open with a purpose comment — a waiver/noqa/type/pylint/fmt/noinspection line no longer counts as one.
- Fixed: `pcf`'s copyright-spacing check no longer misfires on classless modules that open with a module docstring.

### 2.2.0 — 2026-08-03 UTC

- `chk-py all` now fails when a guideline review is pending but hasn't been read — set `CHK_REVIEW=skip` to bypass a single run.
- Review manifests moved out of the log tree into `.runtime/`.

### 2.1.0 — 2026-08-03 UTC

- New `chk review` phase runs a guideline review beyond what deterministic checks can catch — purpose comments, logical-block boundaries, naming semantics, and project overlay rules — via a new code-reviewer agent. It never blocks the `chk all` pipeline (always exits 0); run `chk review --render` to see findings, which does fail on a genuine FAIL. Unchanged scopes reuse their prior verdict instead of re-reviewing.
- New canonical guideline rules: no useless intermediate variables, a purpose comment on every code block, append-only import blocks, a test-edit approval policy, and a standing prohibition on relaxing a checker without approval. Repos can now declare `python.check_cmd` / `python.test_cmd` once for every agent to reuse.

### 2.0.9 — 2026-07-28 UTC

- LaTeX is now banned everywhere in Python source, not just in docstrings: `DOC(...)` comments must carry formulas as plain prose too. Nothing that reads a `.py` file — your editor, or Python tooling — renders math, so producing Obsidian-compatible LaTeX belongs to markdown assembly at build time.

### 2.0.8 — 2026-07-23 UTC

- Install now seeds the docstring-writer and test-writer agents' model tiers automatically (previously left unset until you ran the model-tier wizard).

### 2.0.7 — 2026-07-22 UTC

- Fixed the name-argument checker (`pcf`) flagging false positives on legitimate stdlib patterns — `ContextVar`, `TypeAliasType`, `make_dataclass`, `new_class`, and `ReprEnum` no longer trigger spurious warnings.

### 2.0.6 — 2026-07-22 UTC

- `# guard:` detection now also recognizes `try`/`except` validations that exit scope (return/continue/break/raise/sys.exit), and treats always-raising calls like `pytest.skip`/`sys.exit` as exits — fixes false guard-clause flags an audit found in real code (70 of 995).

### 2.0.5 — 2026-07-22 UTC

- Tightened the `# guard:` comment rule to apply only to true guard clauses — an `if` whose body exits the current scope (`return`/`continue`/`break`/`raise`/`sys.exit`); accumulation and branch `if`s now use a plain comment instead.

### 2.0.4 — 2026-07-21 UTC

- `pcf` magic-literal check now supports per-project allowlists (`[tool.pcf] allowed_magic_numbers` / `allowed_magic_strings`), merged on top of the built-in trivial set; the built-in trivial numbers also widen to include `0.25` and `4`.

### 2.0.3 — 2026-07-18 UTC

- `toi` checker honors `# waiver: <reason>` comments to silence false type-only-import findings for names resolved at runtime (pydantic, FastMCP/FastAPI, etc.); `-v` now reports waived counts.

### 2.0.2 — 2026-07-16 UTC

- The "no test-driven production surface" coding-guideline principle now ships in the canonical guidelines (`lazy-python.coding-guidelines.md`) instead of living only in the project-local overlay, so every consumer gets it.

### 2.0.1 — 2026-07-15 UTC

- Fixed the `D9` docstring check incorrectly flagging consumer-registered definition-style sections (e.g. custom Args/Attributes-style sections) as narrative text — plain-style sections are still checked.

### 2.0.0 — 2026-07-14 UTC

- **Breaking:** `pcf` docstring-section checks (D2/D9) are now project-neutral — the built-in `Generation Rules` / `Value Ranges` sections and the `_field_filters` D2 escape hatch are gone. Declare `extra_docstring_sections`, `d2_exempt_marker_attrs`, and `private_name_allowlist` under `[tool.pcf]` in your own `pyproject.toml` (commented examples in the shipped template) to keep custom sections and private-name exemptions working.
- Fixed: consumer-registered `style = "definition"` docstring sections are now skipped by the D9 narrative scan, matching the built-in definition sections (Attributes, Args, Raises, Type Parameters) — plain-style sections still get scanned.

### 1.10.0 — 2026-07-10 UTC

- Module docstrings now belong only in each package's `__init__.py` — scaffolding gets a dedicated `__init__.py` template, and the audit check no longer expects (or requires) a docstring block at the top of every other `.py` file.

### 1.9.2 — 2026-07-06 UTC

- Fixed a bug in the re-export dedup logic where inherited test methods (e.g. `TestA(Base).test_x` and `TestB(Base).test_x`) collapsed to one entry and the rest were silently dropped, causing real tests and their coverage to be lost. Dedup now keys on the collected class rather than the function object, so each subclass is tracked separately while shim duplicates still collapse correctly. Parametrized variants remain distinct via the item name suffix.

### 1.9.1 — 2026-07-06 UTC

- `tst-py` now automatically deduplicates test items collected more than once through re-export shims (e.g. a `test_all.py` aggregator alongside per-package shims), so each test runs exactly once; double-collection order-dependent failures are eliminated with no configuration required.

### 1.9.0 — 2026-07-06 UTC

- `chk-py`/`tst-py` now source an optional project-declared env script (`python.env_source`) before running checks/tests, so secrets or provider credentials bootstrapped by a project's own shell wrapper are available instead of leaving tests half-configured. `lazy-python.install` will prompt to configure this automatically.
- The Verification Order style rule now defers to a project's own declared test runner instead of overriding it.

### 1.8.1 — 2026-06-27 UTC

- **`pcf` false-positive fixes:** the critical-fail style checker no longer flags dunder tokens (`__name__`-style) as unresolved identifiers, and now resolves the attribute-name literal of `getattr` / `setattr` / `hasattr` / `delattr` in its main analyzer pass — fewer spurious magic-literal findings on dynamic-attribute code. Drop-in via `/plugin update`.

### 1.8.0 — 2026-06-27 UTC

- **Action required (re-run install):** The `chk-py` and `tst-py` CLI wrappers now resolve the active plugin installation at runtime instead of baking an absolute, version-pinned path at install time. This fixes the wrappers going stale after every plugin update. Existing consumers must re-run `/lazy-python.install` to redeploy the new wrappers; a bare `/plugin update` alone does not propagate the fix.

### 1.7.1 — 2026-06-13 UTC

- Documentation fix: the `/lazy-python.install` walkthrough now matches the actual install — seven steps that ask nothing (PyCharm `pch` is auto-detected, `CLAUDE.md` is never touched). The previous text still described the removed prompts. No behaviour change — `/plugin update` is all that's needed.

### 1.7.0 — 2026-06-11 UTC

- `/lazy-python.install` no longer asks about PyCharm offline inspections (`pch`) or a CLAUDE.md pointer. It probes for PyCharm first and adds `[tool.pch]` to `pyproject.toml` automatically when PyCharm is present (omitting it otherwise) — no prompt — and it never touches your `CLAUDE.md` (the plugin rules load from `.claude/rules/` regardless). `/lazy-python.audit` follows suit: `[tool.pch]` and the CLAUDE.md pointer are no longer treated as required, so their absence is informational rather than a warning.

### 1.6.0 — 2026-06-10 UTC

- `lazy-python.install` resolves drift via the file-sync policy (pyproject and overlay guidelines merge silently, prompt only on a direct contradiction), derives install scope, and persists the `pch` and CLAUDE.md-pointer choices so a 'no' is never re-asked.

### 1.5.0 — 2026-06-01 UTC

- PyCharm inspections (`chk pch`) are now opt-in per project: `chk pch` skips cleanly in repos that have no `[tool.pch]` section in `pyproject.toml`; the installer prompts before adding that section; and `lazy-python.audit` no longer fails repos that omit it.
- `chk` and `tst` invoked from a subdirectory no longer create a stray `.venv` in that subdirectory — the venv is now anchored to the repo root via `git rev-parse --show-toplevel` when `CLAUDE_PROJECT_DIR` is unset.
- `pcf` D4 (missing `Returns:` docstring section) no longer false-positives on functions annotated `-> NoReturn` or `-> Never`; those annotations signal no return value, so the section would be incorrect and the check was previously unsuppressable.
- New `pcf` check detects silent broad-except: `except Exception`, `BaseException`, or bare `except` whose body is a plain `pass` (no log, no return, no re-raise) is flagged; narrow clauses and non-silent bodies are exempt; add `# waiver: <reason>` above the clause to suppress.

### 1.4.1 — 2026-05-27 UTC

- New plugin: `lazycortex-python` ships style, docstring, and test discipline rules (`lazy-python.style`, `lazy-python.docstrings`, `lazy-python.tests`), five reference guidelines, a canonical `python-template.py` skeleton, and a `pyproject-defaults.toml` template — everything needed to bootstrap a compliant Python project.
- New `lazy-python.check-style` skill, `chk` aggregator (runs `pcf → toi → pch → mypy → ruff → pylint` in one command), and `tst` runner; `ruff` and `cmp` (py_compile) are now included in `chk all`, and `pytest-clarity`/`pytest-sugar` are provisioned in the venv automatically.
- New `lazy-python.install` skill sets up a consumer project in one step: mirrors rules and wrapper scripts, bootstraps `pyproject.toml`, appends a discipline pointer to `CLAUDE.md`, and registers the PostToolUse check-style hook — no manual wiring needed.
- New `lazy-python.audit` skill runs 11 invariant checks against an installed consumer project and reports `PASS`/`WARN`/`FAIL` per check, covering rule presence, scaffold registry, `CLAUDE.md` pointer, hook registration, and venv state.
- New `lazy-python.docstring-writer` and `lazy-python.test-writer` agents automate docstring coverage and test generation for Python modules.
- The check-style hook is now auto-registered via `hooks.json` at install time without requiring `source_roots` configuration; the hook correctly probes both `CLAUDE.md` and `.claude/CLAUDE.md` when adding the discipline pointer.
- `chk` and `tst` now work from a bare terminal (no `CLAUDE_PLUGIN_*` environment variables required); the fallback venv is created inside the project's own `.venv/` (augment-not-wipe) and `.venv/` is gitignored automatically on install; the scaffold step now reliably delivers `python-template.py` into the consumer project via `lazy-core.scaffold-sync`.

## lazycortex-wiki

### 6.1.1 — 2026-12-30 UTC

- A spec document kept in a folder of its own name, beside its attachments, is no longer skipped as a folder note. The wiki scans it and links its terms like any other document.
- Excluding a document that is split into parts now excludes its parts too. A part that is not excluded and has files of its own is scanned as a document, not skipped as a folder note.
- The plugin now declares the commands its routines run, so the updated `lazycortex-core` can run them from the shared project settings.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 6.1.0 — 2026-12-25 UTC

- Domain documents that list discrepancies are now rewritten when any file those discrepancies name changes, so fixed discrepancies no longer linger. They are also rewritten once after the update, and the weekly full pass rewrites every document that still lists one.
- `lazy-wiki.domain-sync` can now force a rewrite of one document, one group or the whole tree with `--force`, either in your session or through the daemon with `--daemon`. It is also now selected when you ask for a document to be rewritten.
- Wiki incidents now close on their own once their cause is gone. A terms incident that only the curator can settle gets one more curator job, then goes to you if that does not help.
- The daily integrity pass now also runs in projects that have only a terms dictionary or a structure map. Re-run `/lazy-wiki.install` to enable it there.

### 6.0.0 — 2026-12-22 UTC

- **Breaking:** The project-structure map `docs/structure.md` is rewritten on update. Older releases left entries on the top level when their parent directory was written in backticks or without a trailing `/`. Those entries now move under their described parent directory, so a query for a directory's slice finds them. Descriptions and path spellings stay as they were, and a map with nothing to move keeps its bytes. `/lazy-core.setup` applies this.
- The structure map now nests entries under a directory written without its trailing slash, so new entries no longer land detached on the top level.
- Domain scans now drop a discrepancy from a domain document when the current comment no longer makes the quoted claim, as long as the document's `domain_hash` is still current.
- Domain collection lists the code before writing and lands only the jobs that fit its time budget, so a slow run no longer overruns.
- The terms curator keeps other forms of a word out of a relink's skip, so a legacy `## Terms` line now closes.
- Every failure the wiki plugin code catches now reaches the error ledger, and each failed job is recorded as one `job_error` incident instead of going unreported.

### 5.5.1 — 2026-12-20 UTC

- Removing a wiki scope now cancels its queued curator jobs. Jobs of a removed scope are also refused when claimed and when applied, so they no longer run against a scope that is gone.
- A terms skip fragment that stands only where no link would be placed no longer refuses the operation. Examples are a foreign protected section, a heading, a code span, or a link that stays.

### 5.5.0 — 2026-12-17 UTC

- The wiki can now be turned off by removing its last scope. With no scope left, the doctor only cleans up and no longer fails.
- Removing a scope now cleans up after it. The doctor clears the curation the scope left in documents and deletes its topics index, even while other scopes remain. The configure wizard can remove a scope, and the install skill registers or unregisters the wiki routines and the curator expert to match the configured scopes.
- With no scope configured, `lazy-wiki.query` says the wiki is off instead of advising setup, and the navigation rule leaves out its query and coverage sections.

### 5.4.1 — 2026-12-10 UTC

- Link curation skips nodes whose input has not changed since their last completed link job, so the daemon runs fewer redundant curator jobs.

### 5.4.0 — 2026-12-09 UTC

- Curator jobs now process a batch of nodes in one job and answer for all of them at once, which speeds up classification and See-also linking. Batching is always on, with limits set in code. Settings can only override them. Related fixes make the curator resolve See-also paths from the catalog's directory and accept pins in catalog form. `apply-node --from` now refuses a target outside the catalog or the node's pins. The curator waits up to 10 minutes for `apply-batch`, and `relink-all` reports a failed batch dispatch.
- See-also candidates are now predicted from the links already made, using shared neighbours and reach over the graph, so linking suggestions improve as the wiki grows.
- A language plugin that doesn't answer within 60 seconds is treated as a failed call, so the domain scan no longer hangs.
- Domain documents now list unfinished code separately from discrepancies. A `TODO` or `TMP` note in the described code marks the document stale.
- Domain documents no longer get a Terms section. Documents written earlier keep it until they are regenerated, and no migration step is needed.
- The `lazy-wiki.terms` and `lazy-wiki.structure` skills now return the rules a writer follows along with their answers. The navigation rule sends a writer to the terms skill before naming a concept.

### 5.3.1 — 2026-12-06 UTC

- Fixed: `/lazy-wiki.install` and the domain-spec writer now use the split markdown prose protocol (`lazy-core.markdown-prose`) instead of the retired `lazy-core.markdown-style`. The `lazy-wiki.scan`, `lazy-wiki.relink-weekly`, `lazy-wiki.domain-scan` and `lazy-wiki.domain-full` routines attach it, and the writer defines each new concept by one sentence at its first use.

### 5.3.0 — 2026-12-05 UTC

- Wiki expert jobs now load only the plugins they work with (wiki, obsidian, and diagram for the two writers) instead of every installed one, cutting per-turn overhead. Re-running the install adds the list to existing expert entries and never overwrites one you already set.

### 5.2.2 — 2026-12-03 UTC

- The wiki curator now reads the node in place instead of a copy placed in its job, so classification and linking always see the current file.

### 5.2.1 — 2026-12-02 UTC

- The plugin's locator tool gains a `nearest` command that prints the closest directory, at or above the starting point, that holds a given path. It exits with an error naming the path and the starting point when none is found.

### 5.2.0 — 2026-12-02 UTC

- The knowledge sweep (`/lazy-wiki.knowledge-sweep`) moved here from lazycortex-python and is language-neutral: one sweep serves every language plugin.
- The wiki audit now also checks the domain dictionary.
- The domain scan asks the enabled language plugins for knowledge blocks instead of parsing Python itself, so domain docs follow whichever languages are installed. A file a plugin leaves unanswered holds back only the groups it names.
- A file whose bytes are not line text is held back as unknown, with the reason stated in the incident, instead of being read as empty.
- A malformed language plugin answer (missing key, wrongly typed marker, nesting too deep to parse) or a malformed core listing is read as no answer instead of crashing the scan.
- A refused refile now restores every file it can and names the rest; a cleanup failure no longer stops the restore.
- A failed provider listing is reported instead of being read as "no blocks", and its warnings stay readable.
- The audit skill no longer declares a write tool, so it stays read-only.

### 5.1.0 — 2026-11-29 UTC

- Wiki experts now queue at priority 500, and reclassifying a node without changing it no longer sends its neighbours back to relink.
- Fixed: a back-link update that was owed no longer gets lost when an index rebuild or link dispatch fails. It is paid on the retry.
- Fixed: a domain document no longer keeps a discrepancy after the code comment stops claiming it. Each discrepancy now quotes the claim, and a discrepancy whose quote is gone is dropped when the document is rewritten.

### 5.0.1 — 2026-11-29 UTC

- Folder renames no longer fail when the project structure map has no entry for a file being removed; the structure curator now removes only entries that exist.
- `/lazy-wiki.install` now attaches the routine protocols and resolves core against the target repo instead of the agent's working directory.
- The plugin now runs from its installed copy; development sources are used only when explicitly requested.

### 5.0.0 — 2026-11-27 UTC

- **Breaking:** Term file names and title lines now follow the letter case of the term's language. English terms capitalise every word, Russian terms only the first word, and a proper name inside a term keeps its capital. Dictionaries written under the old release mix both styles, so the update renames term files whose names differ from their title only in letter case. It raises the case of each title line and moves links in your documents onto the new names without changing the text readers see. Files whose names git on your checkout cannot rename (case-only changes on case-insensitive systems) keep their names, and files with no title line are left alone. `/lazy-core.setup` applies this.
- Every command now finds its repo root and settings through one lookup that works from any subdirectory, linked worktree or branch. It uses only this repo's own install, never another project's. A job no longer repairs its environment. The install skills refresh a stale virtual environment and name the cause, and they report their verify and seed outcomes.
- The project structure map now finds an entry whose path is written in backticks.
- Legacy `Terms` lines now close on a plain dash or a renamed term, and a line left open is named.

### 4.1.0 — 2026-11-23 UTC

- Renaming or moving a file no longer also triggers added-file and deleted-file jobs for the project structure map. The rename job now runs alone, so a moved directory keeps its description instead of being re-entered from scratch. `/lazy-wiki.install` brings existing registrations current.
- `/lazy-wiki.configure structure` now resets the `protocols` on the structure-scan routines to the shipped value on every run. A protocol you attached by hand to those routines no longer survives a re-run.

### 4.0.3 — 2026-11-22 UTC

- `/lazy-wiki.install` now runs unattended on another repository. It registers its routines through the core `reconcile-routine` verb against the target repository, so settings no longer land in the wrong repo. It lists its rules with a plain shell command. It also locates the plugin sources against the repository being set up.

### 4.0.2 — 2026-11-21 UTC

- `lazy-wiki.install` now works when it runs inside a background setup agent. It no longer has its writes into `.claude/` auto-denied. Those writes go through core verbs, and settings calls name the target repo explicitly.

### 4.0.1 — 2026-11-21 UTC

- One broken node, tag or term file no longer stops a wiki pass: each file is handled on its own and every per-file failure is reported to the error ledger. A deterministic run either commits all the files it changed or restores them, and file names or git output that are not valid UTF-8 no longer crash a pass. `/lazy-wiki.audit` also reports a new `mirror-unreadable` finding for mirror files that cannot be read.
- `/lazy-wiki.configure` no longer mentions the retired spec tool layer when seeding the terms dictionary's `source_exclude`: the default seed is now `**/code-report.md` and `**/test-report.md`, and a reviewed document type declared `append_only: true` under a product's `doc_types` is offered in the same seed.

### 4.0.0 — 2026-11-18 UTC

- **Breaking:** The terms dictionary changes shape on disk. Each scope's one-file dictionary is cut into one file per term under the scope's dictionary directory, the `legacy_file` setting is dropped, and the old `## Terms` sections that copied definitions into documents are removed, with links to the old file's headings moved onto the term files. Documents the migration cannot safely edit (heading lines, checkbox lines, comments, code) are named in its report so you can move them by hand. `/lazy-core.setup` applies it. Repositories whose terms scopes name unsafe paths (wildcards, absolute paths, `..` or `.git` segments) are skipped, and the report then gives the two commands to run by hand.
- **Breaking:** After the dictionary migration, `/lazy-core.setup` queues one terms-curator job per document directory of every migrated scope, including documents under review. It writes a tracked marker `.state/lazy-wiki.terms-sweep.<scope>.json` for each scope it queues, so a scope is never swept twice. This links terms in existing documents, because only the curator places term links. If the daemon works in another checkout, nothing is queued; push the migration commits and run the sweep there.
- New terms dictionary of one file per term: documents link the term file at each use of a term instead of repeating its definition, and the terms protocol moves to version 2 with an updated curator and updated terms skills.
- New `terms-migrate`, `terms-sweep` and `terms-scope-config` commands. Migration resumes after an interruption, retargets links to old dictionary anchors, and joins terms whose names normalise to the same file.
- The terms dictionary directory is never treated as a wiki node. Adding or changing a term link no longer counts as a change to the document for the wiki scan.
- Term writes are now atomic. A batch applies its valid operations, lists each refused one, and hands the curator's errors back for one retry before they reach the error ledger. A document that changed since it was read is skipped, an interrupt (`SIGTERM` or `SIGINT`) rolls the batch back, and an uncommitted term file is never overwritten.
- A terms relink can now skip the places where a word means something else. Two relinks of one word on one document are refused, and a document that kept a relink off is named in the result.
- Term linking is more careful. It adds no link inside a hyphenated compound, a table cell boundary, a URL, a word broken across lines, or a code fence. It keeps blank lines and table cells intact, and a rewritten link keeps the words it showed.
- Link targets resolve more reliably. A target ending in `.md` names the exact file first, anchors on unwrapped links are kept, and case-only and chained renames leave no stale term file.
- The terms curator edits documents under review only when the sweep says so. A scope still on its old dictionary file owns no document that a migrated scope covers.
- Failed terms writes and open incidents now show up in the error ledger. This covers a retry that was abandoned, a refusal after a commit, and a ledger that cannot be read or written, which never fails the write. The core dispatch seam opens and closes remembered incidents for any caller.
- Terms commands now handle awkward paths. Paths containing `*`, `?` or `[` match literally, term files with non-ASCII names commit correctly, `./` source spellings are accepted, and a malformed file is refused as malformed. A repository with no commit yet, or no dictionary directory yet, no longer causes errors or git warnings.

### 3.7.4 — 2026-11-14 UTC

- When the wiki curator and the domain document writer work in a non-English language, they now keep widely known English terms such as URL, e-mail and API in English, or use a loanword the language has already adopted. They no longer translate these terms or replace them with a descriptive phrase. A question that names the term therefore still finds the node summary that mentions it.

### 3.7.3 — 2026-11-13 UTC

- The scan of changed files no longer times out on a commit of several hundred files and fails on every later tick. It walks only the directories a scope's globs name, surveys tags once per scope, and skips nodes whose classify job is already queued. It stays inside its share of the routine timeout and reports the paths it did not start so they are retried. A git watch whose worker fails to spawn now records the owed units and advances its cursor. `list-jobs` gains `--with-dedup-key`.

### 3.7.2 — 2026-11-12 UTC

- Generated domain documents now get the `domains/discrepancy` tag only when they carry a `## Discrepancies` section, and the domain index lists exactly those documents. The tag no longer depends on the writer's choice, and a tree written before this fix is repaired by the domain tick's `--restamp` run without regenerating any document.
- Skill and agent descriptions across the plugin are shorter, so the plugin costs less session context. Each now states when to reach for it and which sibling to use instead: `lazy-wiki.query`, `lazy-wiki.audit`, `lazy-wiki.configure`, `lazy-wiki.install`, `lazy-wiki.relink`, `lazy-wiki.domain-sync`, `lazy-wiki.domains`, `lazy-wiki.structure`, `lazy-wiki.terms`, and the curator, tag-curator, terms-curator, structure-curator and domain-spec-writer agents.

### 3.7.0 — 2026-11-10 UTC

- Domain docs are now one document per `Domain(…)` block, kept in a folder per group, each with a `Discrepancies` section and a `domains/discrepancy` tag. The doc hash also covers the code that owns each block, so a doc goes stale when that code changes.
- The navigation rule now sends domain questions through the domain tree before the code.
- Domain-doc collection no longer refuses a whole job over contract citations. It strips citations that no attributed contract accounts for, and the writer no longer carries them over. A doc that cites contracts not attributed to it is still refused.
- Domain-doc landing now stamps `domain_hash` and the explainer itself, rather than trusting the writer's output. The owner digest now matches across Python versions.
- `relink-all` skips nodes whose source is unchanged, so the weekly pass curates only edited or never-curated nodes.
- `lazy-wiki.configure` now moves the topics index file when its path changes, and keeps the relink anchor.
- The terms dictionary now has a deterministic writer. It refuses definitions that break the dictionary's form rules, and refuses a term split against itself or with a blank sibling.
- The structure map has a deterministic writer. The curator gets its paths with exclude and depth already applied, and an entry for a vanished directory follows a rename. The structure audit takes its depths from the same resolve step.
- The navigation rule's Coverage and Domain coverage sections are now generated by a dedicated step. Relink, configure and install use it, so these sections no longer drift from the config.
- Curators (node, tag, terms, structure) now hand their decisions to apply steps that write and commit. Normalize-tags jobs rebuild the scope index each time, as before.
- Curator job results are now reported reliably. Each job answers on any failure, with its result file where the runtime reads it. Finished curator jobs are retired, and an empty language answer from core is an error rather than a language.
- Empty glosses and index write errors are now reported instead of passing silently.
- `lazy-wiki.install` names the tier-seed outcome as `seeded-N`, `unchanged` or `no-entries` again.
- A new `neighbours` step lists a node's See-also targets and backlinks.
- Wiki agents and skills commit by explicit pathspec, with no plain `git add`.

### 3.6.1 — 2026-10-24 UTC

- Topics-index notes no longer get the purple library icon from the shipped icon registry; the index keeps whatever icon the vault gives it.
- The domain-groups dictionary template now states that a group name needs at least two dot-separated segments (subject area, then topic), and its sample group is now `simulation.mechanics`.
- The domain-spec writer agent can now use `Edit` as well as `Write`.

### 3.6.0 — 2026-10-21 UTC

- Topic-index entries now show each note by its shortest unique name, using the file name alone and adding enclosing folders (joined by a middle dot) only where several notes share a file name. A note keeps the same name under every topic it is listed under.

### 3.5.0 — 2026-10-21 UTC

- The topics index can now show frontmatter badges beside each entry, as `[<key>: <value>]` (for example `[spec_stage: draft]`). A scope lists the keys in its `index_badges` setting. A reader sees a node's state without opening it, and install and configure keep the setting intact on re-runs.
- `/lazy-wiki.query` keeps the badges. The seeker carries them from the index, and the gatherer repeats them on each cited source. A draft node now reads as informing the answer, not settling it.

### 3.4.2 — 2026-10-07 UTC

- Wiki curators (node classification and linking, structure map, terms dictionary) now read the vault's configured language from settings before writing and write all prose in it, instead of guessing from the surrounding text. Keys, tags, section headings, paths and link targets stay untranslated.

### 3.4.1 — 2026-10-06 UTC

- Fixed: the wiki plugin now locates sibling plugins and its own installed copy through the plugin registry (`installed_plugins.json`) instead of picking the highest version directory in the plugin cache, so it no longer runs against a stale or non-enabled version. The wiki plugin also gains a `lazycortex-wiki` command-line entry point that skills and agents use for this lookup.

### 3.4.0 — 2026-10-04 UTC

- Domain-spec docs are now landed by deterministic code instead of by the writer agent. The agent returns the composed doc, then the plugin places it at the doc path, refreshes the index and commits. This applies to both the daemon routines and `/lazy-wiki.domain-sync`, and the `lazy-wiki.domain-spec-writer` and `lazy-wiki.domain-sync` descriptions were reworded to match.
- Index writes through unnormalised doc paths are now refused, so a domain doc can no longer land under a non-canonical path.

### 3.3.6 — 2026-10-01 UTC

- `lazy-wiki.install` is now quiet on re-run. It checks the curator routine config and the Bash allow-pattern first, and writes settings only when something actually changed.

### 3.3.5 — 2026-09-30 UTC

- `/lazy-wiki.install` now writes the `lazy-wiki.navigation` rule in a single step with its Coverage already filled in from your configured scopes. Before, an install that was interrupted midway could leave the always-loaded rule with an empty Coverage list, so sessions were bound to no paths.

### 3.3.4 — 2026-09-30 UTC

- Fixed garbled or failing reads and writes of markdown, settings and JSON on Windows: the wiki CLI now uses UTF-8 explicitly instead of the system code page.
- The install skill's "curator never runs after install" guidance now points to `/lazy-core.daemon-setup` for enabling the daemon and installing a supervisor, replacing the old advice to re-run `/lazy-core.install`.

### 3.3.3 — 2026-09-28 UTC

- Scope resolution gains a globs-only mode (`--globs-only` on `resolve-scope`) that answers which scope covers a path without applying the scope's frontmatter filter, so a document under review or not yet approved still reports its covering scope.
- The wiki curators and the domain-spec writer fall back to the newest cached plugin version when the runtime's plugin-directory list does not name the plugin they need.
- Wiki writes no longer damage notes: the See-also block is found only on its real marker lines, operator tags in scalar or multi-line form survive, block and escaped summaries round-trip, values YAML would misread are quoted, a partial curation touches only its own fields, retag no longer hides operator edits, deleted nodes are always pruned, and every write is atomic and keeps the file's mode, symlink and line endings.
- A note ending in an unclosed code block no longer gains a new See also section on every run; tag comments are no longer turned into tag values; line-break characters and BOMs are handled; CSS wiki blocks escape `*/`; a writable note in a read-only folder is still updated, and the original bytes are restored if that write fails.
- See also markers handle CRLF and mixed line endings, so repeated linking stays idempotent with a single section.
- Block-scalar summaries honour YAML chomping: `|+` keeps trailing blank lines, `|-` drops them.

### 3.3.2 — 2026-09-24 UTC

- Skills, agents, and commands stopped writing a run log on every invocation — logging is now opt-in, so `.logs/claude/lazy-wiki.*/` no longer fills up by default.

### 3.3.1 — 2026-09-24 UTC

- `lazy-wiki.install` now repairs the structure watchers' `path_filter` key on repos registered before that setting existed, fixing a stale audit failure that previously had no automatic repair path; `lazy-wiki.audit` now points at the install route when it finds the drift.

### 3.3.0 — 2026-09-24 UTC

- **Breaking:** Structure-scan and terms-scan git-watch routines now batch every changed path from one git tick into a single curator job, instead of one job per directory, and the routine registration no longer takes a `group_globs` key — a repo with an old-shape registration halts on daemon startup until migrated (`routine-migrate --apply`, then `/lazy-runtime.recover`).
- Domain-spec digests now hash a contract's symbol and text instead of its file path, so moving a source file no longer marks its generated doc stale; run `domain-tick --restamp` once to apply the new rule to existing docs.

### 3.2.1 — 2026-09-23 UTC

- The audit follows the shared audit shape: the full severity vocabulary, and a repair route in every finding line.
- Three wire-protocol slips closed. The curator protocol no longer restates the response envelope the runtime contract owns, an empty topic index is legal dispatcher input again, and the structure and terms protocols name the batched request keys in their error rows.
- The install resolves this plugin's own sources from the authoring checkout before the install cache.

### 3.2.0 — 2026-09-21 UTC

- Fixed the structure-map's grouping-filter command emitting an empty glob set when no depth classes are configured — that used to make routine registration fail outright in a repo without depth classes, with the auditor then reporting the same drift forever.
- The protocol list a routine carries is no longer treated as wiki's own to overwrite on reconciliation — protocols the operator attached by hand now survive every install run instead of being silently wiped.
- `/lazy-wiki.install`'s routine registration now reconciles all five installer routines and the four `/lazy-wiki.configure structure` wizard routines against their current shape on every run, so a routine that changed shape after an earlier install no longer stays stuck on the old one forever.
- Change grouping by directory is now on by default for the routines that wake wiki's curators — edits under one directory collapse into a single curator job instead of one per file. `group: false` restores the old per-file behavior, and `group_globs` still widens a job beyond a single directory.
- The terms curator now processes a whole batch of changed documents together instead of one file at a time — since a shared directory usually names one subject, terms are checked against each other within the batch and the dictionary commits once per batch rather than once per document.
- Fixed a bug where a curator's own commit could re-wake the same routine — routines that dispatch an expert now skip changes authored by that expert's own registered mail, and the structure-map's runtime-managed folders are excluded from every git watch unconditionally.
- The structure-map's own exclusion filters (memory directories, the map file itself, runtime folders) are now emitted by a dedicated command instead of parsed out of skill text, and the structure curator applies a whole batch of changed paths in one pass and one commit instead of one commit per path.
- `/lazy-wiki.audit` now hard-fails when a routine's actual path filtering has drifted from what it's declared to cover, instead of silently reporting nothing — this catches a scope that ends up excluding everything it was meant to include.
- The wiki's curator agents (`wiki.curator`, `wiki.terms-curator`, `wiki.structure-curator`, `wiki.tag-curator`) no longer carry a memory aspect — they're mechanical executors with nothing to accumulate between runs, so their persona notes are gone too.

### 3.1.1 — 2026-09-20 UTC

- The integrity audit now catches a folder renamed inside a scope — a topics-index entry pointing at a file that's gone, or a tagged node the index never linked — as a fixable `index-stale` finding; `doctor --apply` (and the daily `lazy-wiki.doctor-apply` routine) repairs it by rebuilding the index, and correctly commits only the rebuilt index rather than the untouched node files.

### 3.1.0 — 2026-09-17 UTC

- The wiki now writes in the vault's own language — query answers, the structure map, and relink's curators resolve it via a new CLI verb, and `/lazy-wiki.configure vault` lets the wiki diverge from the repo-wide language when it needs to.
- The terms curator reads a changed document's `Terms` section first, treating each line as a term candidate and flagging any definition that disagrees with the dictionary before it scans the rest of the document.
- Fixed wording the wiki emits into generated files now lives in one place and is fetched, not copied. A new `text` command prints a passage by key — a file's explainer line, the tag dictionary's preamble, the no-results message — in the language the repo resolves to, or in one given with `--lang`; an unknown language falls back to English. The tag curator, the domain-spec writer and the query skill ask for those passages instead of carrying their own copies, so adding a language is a single entry in the plugin's text table and changes nothing an agent reads.
- The terms curator gained a rename operation and now treats a term as a name. A bare dictionary heading whose word has an everyday meaning is renamed to its qualified form, and a document still using the bare word is recorded as a divergence.
- A writer no longer notes a bare dictionary heading or a dictionary disagreement inside its own document. The qualified form and the dictionary's definition go into that document's glossary section, and the curator matches and renames from there.

### 3.0.3 — 2026-09-13 UTC

- Fixed the install skill's core-CLI call, which could fail on a checkout without the executable bit set (bare placeholder command), and made it resolve the core CLI path from the correct, highest-version plugin registry record instead of a possibly stale one.

### 3.0.2 — 2026-09-12 UTC

- Fixed install, relink, and domain-sync steps that could fail outright because the plugin's commands called its own and other plugins' CLIs directly instead of through the Python interpreter.
### 3.0.1 — 2026-09-11 UTC

- The setup chapter's diagram is current again — a single diagram trying to cover install, configure, and audit had been rejected as too large on two consecutive publishes; it's now three diagrams, one per skill, drawn from current behavior.
- The plugin's help index no longer points at the retired `wiki.doctor` skill — its audit and setup chapters now name `wiki.audit`.
- A spec document the wiki curator has processed keeps its own type icon instead of the generic curated-copy icon; only an untyped wiki node still shows the generic icon.
- The `/lazy-wiki.configure` exclusion-seed wizard no longer offers a stage-bearing tool report (e.g. a `research` tool's report) for journal exclusion — only append-only reports are offered, since a staged report is content, not a build journal.

### 3.0.0 — 2026-09-11 UTC

- **Breaking.** `/lazy-wiki.doctor` is now `/lazy-wiki.audit`, with no compatibility stub, and it no longer applies repairs. The marketplace holds one doctor — core's — and every plugin contributes read-only findings to it. The index and See-also repairs were always the CLI's work and are unaffected: run `lazycortex-wiki doctor <scope> --apply` yourself, or let the daily routine that already does it. The terms repair that had no other owner became `lazycortex-wiki terms-apply`, which performs a replacement you have decided on and refuses to touch a document under review or inside a mirror.
- Background link curation stopped working blind — the unattended daemon path now gets the same ranked shortlist of likely link targets that a manual `/lazy-wiki.relink` run always had, instead of judging the whole topic catalog unaided.
- Fixed the curator agent's own input contract, which described files it was never actually given — it was pointed at a `context/` directory the dispatcher never sends.
- `/lazy-wiki.audit`'s domain checks are complete again, and the one finding it could report but say nothing about now has a repair route.
- Fixed a stale install-flow description, and two dead see-also links in the install and audit help.

### 2.3.2 — 2026-09-09 UTC

- Setting up a wiki scope or terms dictionary no longer asks where its generated file should live — the topics index is derived from the scope's own first glob, and the terms dictionary defaults into the project's docs tree. Both stay changeable later in edit mode.
- Fixed a bug where moving a terms dictionary through the terms wizard could leave the `lazy-wiki.navigation` rule's Coverage section listing a stale exclusion path.

### 2.3.1 — 2026-09-09 UTC

- Fixed a bug in `/lazy-wiki.install` where the navigation rule's Coverage section could be left as a stale empty placeholder forever on a fresh install — the skip check wrongly keyed off the mirror's `unchanged` state instead of comparing against the actual rendered scopes.
- The plugin manifest now declares the experts lazycortex-wiki provides (`wiki.curator`, `wiki.terms-curator`, `wiki.structure-curator`, `wiki.tag-curator`, `wiki.domain-writer`), so lazycortex-core's grant-pruning no longer risks treating them as orphaned.

### 2.3.0 — 2026-09-07 UTC

- `lazy-wiki.configure` now asks fewer questions — a scope covering the spec catalog skips the exclude question, the review-skip filter is always seeded, and a new `wiki.domains` entry takes the shipped dictionary path and output directory without asking.
- Questions raised by the wiki wizards (`configure`, `doctor`, `domains`, `install`, `relink`, `structure`) now print an explanatory context block — what's being asked, what was found, why the skill can't decide alone — before the question itself.
- Fixed cross-plugin resolution for installs from the marketplace cache — `lazy-wiki`'s dispatch, mirror, and axes tooling previously only found sibling plugins in a dev checkout and silently gave up otherwise.


### 2.2.1 — 2026-09-02 UTC

- Fixed the structure-scan routine spamming a duplicate curator job on every content edit to a tracked file — it now only fires for new files, existing installs migrate the watch setting automatically, and `docs/structure.md` bootstraps itself on first run if it's missing.
- Fixed terms-curator dispatch so it actually reads the changed document from disk instead of a stale bundle copy — every terms scan had been failing outright.

### 2.2.0 — 2026-08-27 UTC

- New `lazy-wiki.tag-curator` expert normalizes tag values into one canonical, axis-based dictionary across wiki scopes and generated domain-spec docs — wired into install with a scheduled `tag-tick` dispatch, and guards against a scope literally named `domains` colliding with the built-in domain-doc surface.
- `lazy-wiki.doctor` now flags domain docs using a tag axis missing from the dictionary.
- Domain-spec docs gained a `tags:` frontmatter block driven by the tag dictionary; the `domain-groups` template dropped the old inline bracket syntax on `Domain(group):` headers — tag a group in frontmatter instead.
- **Breaking:** the default tag dictionary path moved from `docs/tag-values.md` to `docs/tags.md` — set `wiki.tags.dictionary` explicitly if you rely on the old location.
- Fixed `structure-scan` spawning a curator job on every content-only edit instead of only real structural changes.
- Fixed `terms-scan` reading a bundle copy instead of the actual changed file — every run was failing.

### 2.1.0 — 2026-08-24 UTC

- New `wiki.tag-curator` expert judges canonical axis values per surface and normalizes tags via a `lazy-wiki.tag-normalize` routine, wired into both `/lazy-wiki.install` and `/lazy-wiki.relink`; the advisory tag dictionary now defaults to `docs/tags.md` (was `docs/tag-values.md`), and reading it no longer crashes on a malformed or unreadable dictionary or settings file.
- `collect-tags`/`retag` now also cover the generated `docs/domains/**/*.md` tree through a new `domains` tag surface (with the `domains` scope id reserved against collision), and `/lazy-wiki.doctor` now flags domain docs that use a tag axis outside the vault's declared vocabulary.
- Generated domain-spec docs now carry a `tags:` frontmatter block chosen from the axis vocabulary and dictionary, replacing the old bracket-tag syntax in the domain-groups template.
- `/lazy-wiki.install` and `/lazy-wiki.configure` no longer skip routine registration when the background daemon is disabled — routines register unconditionally, since `/lazy-runtime.tick` can fire the same scans by hand.
### 2.0.0 — 2026-08-21 UTC

- **Breaking:** Mirror scopes replace the old cross-repo `@<repo-key>` link resolver — a scope's `mirror` block clones a foreign repo and syncs its markdown into the vault, preserving local wiki/pin frontmatter and the protected See-also section. Existing `@<repo-key>` links need migrating, and mirror-fetch failures now report as a clear message instead of a raw traceback.
- `Domain(...)` and `Contract:` markers in code now materialize into a `docs/domains` tree via a git-watch routine and a writer agent — one doc per rule group with Terms/Principles/Mechanics, `Contract:` blocks attributed to their nearest `Domain(...)` header and rendered in a Contracts section, and docs generated in the vault's configured language regardless of the (English-only) source markers. The doctor gained checks for missing glosses, out-of-scope output, and orphaned groups — a doc whose group leaves the dictionary is removed instead of left stranded.
- New `/lazy-wiki.domains` skill answers questions by walking the domain-group tree, and `/lazy-wiki.query` gains an agentless mode for one-shot contexts that have no `Agent` tool to fan out with.
- New terms dictionary: `/lazy-wiki.terms` looks up an agreed term or checks a name against ones already taken, backed by a terms curator, a `/lazy-wiki.configure terms` branch, and a doctor section.
- New project-structure map: `/lazy-wiki.structure` answers "where does X live" without scanning the tree by hand, backed by a structure curator (curate/rename/report), a `/lazy-wiki.configure structure` branch (profiles, exclude globs, scan routines), and a doctor section. `docs/structure.md` is now auto-excluded from a scope's own coverage when the scope's globs would otherwise catch it.
- Wiki doctor gains a `--commit` mode (the `lazy-wiki.doctor-apply` routine) that repairs and commits fixable findings automatically on a weekly schedule.
- **Breaking:** `wiki.tag_axes` is now one repository-wide list instead of a per-scope one (a scope only narrows it), and `wiki.exclude` now applies across every scope. Settings migrate automatically from v1 to v2; `ensure-axes` writes globally only, and a new `ensure-scope-config` verb seeds a scope's filters and excludes.
- **Breaking:** Every wiki command and routine now lives under `/lazy-wiki.*` — ten routines (scans, relink, domain, mirror, per-scope terms) were renamed; re-register any routine still pointing at an old name.
- Wiki-generated files (the topics catalog, the domain index, domain docs) now carry a localized one-line explainer under the title, making it clear the file is auto-rebuilt and hand edits won't survive.
- The `wiki.scan` and `wiki.relink-weekly` routines now get the markdown-style protocol seeded automatically on install — re-run `/lazy-wiki.install` to pick it up.

### 1.8.1 — 2026-08-07 UTC

- `/wiki.help` now fires on what you are actually asking — how the wiki gets built, curated, or queried — instead of only matching its own output list.

### 1.8.0 — 2026-08-06 UTC

- Wiki navigation now mandates running `/wiki.query` before reading a covered scope's sources directly — no more grepping or opening nodes blind when the wiki already covers the question. `/wiki.configure` keeps the rule's `## Coverage` list in sync with your scopes automatically.
- The topics index is now excluded from a scope automatically (by its configured path or a `wiki_role: topics-index` marker) — no more listing it manually in `exclude_paths`, and a renamed or sibling-scope index can no longer leak into curation.

### 1.7.1 — 2026-08-05 UTC

- Fixed the topics index leaking into curation: the scope resolver now recognizes it automatically (by its configured `topics_index` path or a `wiki_role: topics-index` marker), so you no longer need to hand-list it in `exclude_paths` — covers renamed indexes and indexes from a sibling scope caught by the same globs.
- **Breaking:** dropped the `~/.claude/plugins/cache/` fallback for locating the `lazycortex-core` binary. `$LAZYCORTEX_PLUGIN_DIRS` is now the only lookup path — if it's unset, commands fail with an error naming what was searched.

### 1.7.0 — 2026-08-01 UTC

- See-also links are now stored relative to the linking node's own directory instead of the repo root, so links keep resolving correctly as nodes move within a scope.
- New `doctor` check `see-also-path-base` (WARN, fixable) detects links resolving under a coarser base than necessary and repairs them by rewriting the target under `--apply`.
- `wiki.scan` and the configure wizard now default new nodes' `filter.folder_note` to `false`, so a note named after its own folder is treated as regular content instead of being curated as the folder container.

### 1.6.4 — 2026-07-29 UTC

- The weekly full-rescan routine that install seeds now runs. Naming a scope became optional for `relink-all`, so the seeded command covers every configured scope instead of failing on a missing argument every week — it had never once succeeded in any repo that ran the installer.

### 1.6.3 — 2026-07-28 UTC

- Fixed `/wiki.relink` being refused mid-run under lazycortex-core 5.19.0: it staged its rewritten nodes before committing them, which the git guard's new pathspec discipline rejects. It now names the nodes in the commit pathspec instead, leaving your index alone.

### 1.6.2 — 2026-07-25 UTC

- Fixed git-watch curation jobs failing every run with an `unpinned_model` error — the curator expert lookup used the wrong key and never resolved a model tier.

### 1.6.1 — 2026-07-23 UTC

- Install now seeds the wiki agents' model tiers from the shared canonical catalog instead of a bundled copy.

### 1.6.0 — 2026-07-16 UTC

- New automatic pruning of dangling See-also links: deleting a wiki node now drops every See-also line pointing at it across the scope and rebuilds the topic index, instead of leaving stale links behind. `/wiki.relink` applies the same pruning for removed nodes as part of its existing pass.
- **Fix:** `wiki.doctor --apply` no longer corrupts See-also sections — dropping a broken link or refreshing a stale gloss was stripping the `- ` list-item prefix from lines that should have been left untouched.
- **Fix:** Help and overview docs now point at the real `/wiki.relink` skill instead of two skills that don't exist (`wiki.relink-doc`, `wiki.relink-all`).

### 1.5.2 — 2026-07-08 UTC

- The install skill now derives its target scope from where the plugin is actually enabled (via `lazycortex-core detect-scope`) instead of the install record's `scope` field, so its config lands at the correct project-vs-user scope even when the two have drifted.

### 1.5.1 — 2026-06-15 UTC

- The curator expert is now keyed `wiki.curator` (was `wiki-curator`) to match the `<domain>.<role>` expert-key convention. Re-run `/lazy-wiki.install` to register the dotted name.

### 1.5.0 — 2026-06-11 UTC

- `/lazy-wiki.install` no longer prompts to create your first wiki scope at the end. When no scopes are configured it just points you at `/wiki.configure` — configuring a scope is operator-driven work, not an install question.

### 1.4.0 — 2026-06-10 UTC

- `lazy-wiki.install` now registers the `wiki-curator` expert unconditionally — it is dispatch-routing config, not daemon-only — and gates only the two curator routines (`wiki.scan`, `wiki.relink-weekly`) on `daemon.enabled`. Rules sync via the file-sync policy; `lazy-wiki.configure` reads persisted scope config first and re-asks only to change it.

### 1.3.0 — 2026-06-03 UTC

- Documents currently under review are automatically excluded from wiki curation, indexing, and linking; they rejoin the wiki when the review is finalized. Configure with a per-scope `filter` predicate via `/wiki.configure` or `/wiki.install`.
- The wiki now emits its See-also block as a `#protected/wiki/see-also` section, establishing a stable cross-plugin contract so that review and other plugins can preserve the region byte-for-byte during their own finalization passes.
- Tag values stay consistent across incremental runs: new `collect-tags` and `retag` subcommands survey and rename axis values scope-wide; a new `normalize-tags` curator kind judges a canonical value set and self-applies it; `/wiki.relink` and the daemon `process-file` path both feed existing tag values as a classify anchor so the curator reuses in-use values instead of coining synonyms.
- Existing nodes that attract a newly classified node now receive incremental link updates immediately via reverse-candidate fan-out, rather than waiting for the next weekly `relink-all` pass.
- Redundant back-link dispatch is skipped when an attractor node already forward-links to the target, saving roughly 60–90 seconds of LLM time per redundant job.
- `relink-all` subcommand is now implemented; previously it was declared but always returned not-implemented, breaking the `wiki.relink-weekly` scheduled routine.
- **Fix:** YAML special characters (colons, apostrophes, boolean literals, etc.) in frontmatter scalar fields such as `wiki_summary` are now correctly single-quoted, preventing parse errors in strict YAML consumers like Obsidian.
- **Fix:** Dispatcher dedup key now includes the job kind and a normalized absolute path, so classify and link jobs for the same node are no longer collapsed into one key — link jobs were silently eaten by a completed classify entry, leaving most relink-all link passes unexecuted.
- **Fix:** `/wiki.install` previously seeded `wiki.scan.watch` as a list, crashing the git-routine validator on every HEAD change; it now seeds the correct string value.

### 1.2.0 — 2026-06-01 UTC

- New `/wiki.query` uses a two-phase subagent retrieval model: a `lazy-wiki.seeker` agent picks entry points from `topics.md`, then `lazy-wiki.gatherer` traverses See-also links and synthesises the answer — keeping large index and node bodies out of the main session context.
- Fixed query path resolution: entry-point paths from the seeker are now rebased to repo-relative before the gatherer resolves them, fixing broken lookups when `topics.md` lives outside the repo root.
- Tag consistency across incremental runs: new `collect-tags` and `retag` subcommands survey axis values in use and apply an alias map to normalise synonyms; `/wiki.relink` and the daemon's per-file path both pass existing tag values as an anchor to classify, so the curator reuses established values instead of coining synonyms.
- New `relink-all` subcommand is now fully implemented — enumerates every scope node and dispatches a classify job for each, enabling a forced full pass when, for example, a new node requires existing nodes to reconsider their links.
- Incremental backlinks on classify: when a node is classified, link jobs are now also dispatched for every scope node that is a reverse candidate for it, so existing nodes gain links to the new node without waiting for the next weekly relink.
- Fixed a dispatcher deduplication bug where classify and link jobs for the same node collapsed to the same key (causing link jobs to be silently dropped), and where relative vs. absolute paths produced different keys for the same node.
- Fixed broken wiki installation: `/wiki.install` was seeding `wiki.scan.watch` as a list instead of a string, crashing the git-routine validator and preventing scan dispatch on every file change.
- Fixed wiki curator commits using the wrong author identity: the agent's commit step now explicitly instructs the curator not to pass `--author`, relying on the `GIT_AUTHOR_NAME`/`GIT_AUTHOR_EMAIL` env vars the pump already sets.

## lazycortex-js

### 2.1.0 — 2026-12-30 UTC

- `/lazy-js.audit` now warns when an `overrides:` marker in your project's JavaScript guideline overlays names a canon heading that is missing or repeated.
- The JavaScript guidelines are now divided into finer sections that say when each applies, so a job can find the parts it needs.
- Your guideline overlays can now mark a section with `when:` to say when it is needed, and with `overrides:` to name the canon heading it changes.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 2.0.0 — 2026-12-25 UTC

- **Breaking:** Updating adds your project's spec catalog (`specs`, or the directory your spec settings name) to the `lazy-js.jscf` and `lazy-js.pch` exclude lists in `package.json` and to `exclude` in `tsconfig.json`, so its mockups and data samples are no longer checked as project code. Your other entries, keys, comments and layout stay as they were, and any list that cannot be extended in place is named for you to edit by hand. `/lazy-core.setup` applies this change.
- New projects leave the spec catalog out of JavaScript checks from the start, while a `specs` directory deeper in the tree is still checked.
- A `jscf` or `pch` exclude entry that starts with `/` now matches that path from the project root only, not a same-named directory elsewhere.
- New `prf-js` runner profiles a JavaScript script at low priority and prints its costliest functions; install adds it beside `chk-js` and `tst-js`, and audit checks that it is there.

### 1.2.2 — 2026-12-22 UTC

- The JavaScript checker now flags a spec path written in a comment (`spec-link`), as the Python checker does.

### 1.2.1 — 2026-12-20 UTC

- Install and settings helpers no longer hang. The settings reader, the venv import probe and the install refresh calls now run under a timeout, and an overrun fails with a clear message.
- Helper scripts and the checker no longer write Python bytecode (`__pycache__`) beside the plugin's own sources.

### 1.2.0 — 2026-12-17 UTC

- Editing a unit test no longer waits for your yes on each test. Strengthening a test is free, and weakening one needs a named ground: an approved behaviour change, an approved plan, or a contract or consumer the test checks. Tests marked `DO NOT RELAX` or `INSTANT FAIL`, and taking a test out of the run, still need your yes. The code reviewer now checks the ground, and `/lazy-js.check-style` asks only when a weakening has none. Re-run `/lazy-js.install` to refresh the mirrored rules.
- A `chk-js` finding in any file of the project now keeps the work open, whether or not the change touched that file, and no finding may be left as pre-existing unless you order it. The final check counts as green only when both runs exit 0 and `jscf` ends with its `Success` line and printed no `note:` line. Re-run `/lazy-js.install` to refresh the mirrored rule.

### 1.1.1 — 2026-12-10 UTC

- The JavaScript style rule and checking guide no longer say when a guideline review ends or who closes it. They now say the review runs as many rounds as the rule of your session or job calls for, so your own rule decides how many rounds run and what happens to leftover findings.

### 1.1.0 — 2026-12-09 UTC

- New `config-get` verb prints the JavaScript checker settings together with the checker's defaults.
- `chk-js` no longer runs the eslint and cmp phases on paths listed in `jscf.exclude`.
- The knowledge-blocks parser gets 45 seconds per request. A parser that hangs is stopped and the request is refused instead of waiting forever.
- `lazy-js.audit` is more robust. Its scaffold check now reads the scaffold registry through the core scaffold command. The audit's core verb and the node version probe each get 30 seconds instead of waiting forever.

### 1.0.2 — 2026-12-06 UTC

- `/lazy-js.install` now refuses a relative, missing or nested project root, and requires `--outside-git` when run outside a git repository.

### 1.0.1 — 2026-12-05 UTC

- `chk-js pch` no longer starts the IDE inside a daemon job; JetBrains inspections run only when you start them by hand.
- Inside a daemon job, the Node compile cache and helper bytecode now go to the job's own cache directory instead of the shared one.
- `lazy-js.audit` check 14 reads the worktree bootstrap command from the local overlay only, matching what the daemon reads.

### 1.0.0 — 2026-12-03 UTC

- **Breaking:** install now deploys the plugin locator to `cli/cortex/lazy_js_locator.py` instead of `cli/lazy_js_locator.py`, and the `cfg-js`, `chk-js` and `tst-js` wrappers run it from there. The old copy in `cli/` is never updated again, so `/lazy-core.setup` removes it once the new copy is in place.
- `lazy-js.install` places the locator in `cli/cortex/` and refreshes the wrappers to match.
- The JavaScript coding guidelines now say that having fewer classes or methods is never an advantage, and custom errors are no longer limited to conditions callers catch separately, so reviews judge against the updated rules.
- `lazy-js.audit` names the repair route for check 3 exactly as the check prints it.

### 0.3.0 — 2026-12-02 UTC

- Every format-checker finding now names its check in brackets (`<path>:<line>: note: [<check>] <message>`), and the summary line gives the number of findings. The guidelines list each check beside the rule it enforces.
- The test runner now runs the suite of the nearest `tests/` folder going upward, not always the repository root's. It never runs a test file that git ignores.
- New `changed-files` command lists changed and new JavaScript files (`.js`, `.mjs`, `.cjs`). The check-style skill uses it to find what to review. The review shares its code and now fails loudly when git cannot list files. Both skip the files install deploys.
- The audit's checks are renumbered to match the Python audit, so the same check carries the same number in both. They now run as 1–11, 14 and 16–22. Findings that need no action no longer carry a repair route.
- The JavaScript tests rule and its description now also cover `tests/**/*.test.cjs`, so `.cjs` test files get the placement and naming discipline.
- The style rule, coding and documenting guidelines, domain writer and check-style skill now name the checker's `max_line_length` setting in `package.json` instead of a fixed number. A project that changes the limit is told the right one.

### 0.2.0 — 2026-12-02 UTC

- JavaScript now gets the same coding discipline as Python: path-scoped style, documentation-block, comment, and test rules, backed by reference guidelines, constrain how Claude writes `.js`, `.mjs`, and `.cjs` files, with a per-repo overlay under `docs/guidelines/js/` for project-specific additions.
- New `chk-js` and `tst-js` runners gate every change: `chk-js all` runs the `jscf` code-format checker, a syntax pass, `tsc` type checking over plain JavaScript through its documentation blocks, and ESLint; `tst-js` runs `node:test` suites with a quiet summary. `chk-js review` builds a guideline-review manifest for the reviewer agent.
- New `lazy-js.install` skill sets up a repo in one step: it mirrors the rules, plants the `cfg-js` / `chk-js` / `tst-js` wrappers and shared ESLint and TypeScript base configs, completes `package.json`, `eslint.config.mjs`, and `tsconfig.json` without overwriting your values, installs `node_modules`, and adds file templates for new JavaScript files. New `lazy-js.audit` skill checks that setup read-only and names a repair route per finding.
- New `lazy-js.check-style` skill reviews JavaScript you just changed against the guidelines and re-runs the full check and test gate, and a PostToolUse hook reports format violations inline after every JavaScript edit.
- New agents: `lazy-js.code-reviewer` and `lazy-js.bug-hunter`, plus writers for documentation blocks, tests, `Domain(…)` blocks, and `Contract:` blocks. JavaScript sources are also readable by other lazycortex plugins that collect knowledge blocks, such as the wiki domain documents.

### 0.1.0 — 2026-11-30

- Initial scaffold. JavaScript coding discipline as a plugin: rules, reference guidelines, check and test runners, and the JavaScript language provider for other lazycortex plugins.

## lazycortex-html

### 3.1.0 — 2026-12-30 UTC

- The HTML, CSS, comment and checking guidelines now note when each section is needed, so a job can find the right one in a table of contents.
- Your project's overlay sections can carry `<!-- when: … -->` to say when they apply, and `<!-- overrides: … -->` to name the guideline heading they change when their own heading differs.
- `/lazy-html.audit` now warns when an `overrides` marker names a guideline heading that is missing or repeated. This check needs a `lazycortex-core` version that supports it, and warns if yours does not.

### 3.0.0 — 2026-12-25 UTC

- **Breaking:** Updating adds your project's spec catalog (`specs/**` unless configured otherwise) to the `exclude` list of `[html.hcf]` in `project.toml`, keeping your other entries and comments; `/lazy-core.setup` applies this change.
- New installs keep the spec catalog, including mockups and other attachments, out of `chk-html` checks by default, while `specs` directories deeper in the project are still checked.

### 2.2.0 — 2026-12-22 UTC

- The HTML checker now flags a spec path written in a comment (`spec-link`) and double backticks in a comment (`comment-markup`), as the Python checker does.

### 2.1.2 — 2026-12-17 UTC

- A `chk-html` finding in any file now keeps the work open, whether or not the change touched that file. A finding is left only on the operator's direct order, and a green result needs a Success summary. Re-run `/lazy-html.install` to refresh the mirrored rule.

### 2.1.1 — 2026-12-10 UTC

- The HTML review rule and `lazy-html.check-style` no longer fix when a guideline review ends or who closes it. The review now runs as many rounds as your session's or job's own rule calls for. Findings that rule says to fix are fixed, and the rest are counted per file in the report. Before this, rounds repeated only while a `FAIL` was open, and only the operator could close a review that had findings.

### 2.1.0 — 2026-12-09 UTC

- New `config-get` verb prints the `hcf` checker settings together with the checker's defaults, so you can see what is in effect without opening a config file.
- The audit's scaffold check now reads the scaffold registry from its file through the core scaffold command.
- The audit no longer hangs when a core verb does not answer: each core call gets 30 seconds, then the check reports a failure.

### 2.0.2 — 2026-12-06 UTC

- `lazy-html.install` now refuses a relative, missing or nested project root, and needs `--outside-git` to run outside a git repository.

### 2.0.1 — 2026-12-05 UTC

- `chk-html` now runs inside a daemon job's sandbox: djLint lints in a single process and its caches go to the job's cache directory.

### 2.0.0 — 2026-12-03 UTC

- **Breaking:** `chk-html` now reads its checker settings from the `[html.hcf]` table of `project.toml`, so the update removes the unused `exclude`, `allowed_languages` and `max_line_length` keys from the `html` section of every `.claude/lazy.settings.json` in the checkout. `html.check_cmd` and any other key you added stay; `/lazy-core.setup` applies it.
- **Breaking:** Install now places the plugin locator at `cli/cortex/lazy_html_locator.py`, and the `chk-html` wrapper runs it from there, so the update deletes the old `cli/lazy_html_locator.py` copy once the new one is in place; `/lazy-core.setup` applies it.
- Every `lazy-html.audit` finding that asks you to act now ends with the route that repairs it.
- A real waiver in a file that fails to parse is no longer lost; waivers are read from every comment layer.
- Install and migration writes to settings and project files are now atomic, so an interrupted run no longer leaves a half-written file.

### 1.0.0 — 2026-12-02 UTC

- **Breaking:** The update removes the `html` section from every `.claude/lazy.settings.json` in the checkout, because the checker no longer reads it. Every other byte of those files stays as it was. `/lazy-core.setup` applies this.
- **Breaking:** The update rewrites each overlay under `docs/guidelines/html/` that still holds the stub an earlier install wrote, replacing it with the new stub, which has a lower-case header and three comment lines pointing at the canon. Overlays you have edited are left untouched. `/lazy-core.setup` applies this.
- Checker settings now live in the `[html.hcf]` table of `project.toml`, which `/lazy-html.install` creates and completes. The checker runner, review, check-style hook, install and audit now behave the way the Python plugin does.

### 0.2.0 — 2026-12-02 UTC

- First public release of `lazycortex-html`: a checked-in canon for HTML, Jinja templates and CSS, with the checks, review agents and install flow to enforce it.
- New `chk-html` checker runs markup checks, djLint for Jinja templates, and a guideline review pass, and reports findings per file.
- New `lazy-html.check-style` skill and a check-style hook catch style drift in changed HTML, Jinja and CSS files as you edit.
- New `lazy-html.install` skill sets up the checker wrappers, djLint config and scaffold templates for markup, Jinja, fragment and stylesheet files in a repo.
- `lazy-html.audit` now checks the install end to end (rules, wrappers, config, templates) instead of only the scaffold.
- New `lazy-html.code-reviewer`, `lazy-html.contract-writer` and `lazy-html.domain-writer` agents review HTML against the guidelines and write contract and domain comments.
- Ships HTML markup, CSS, comment and checking guidelines, plus `lazy-html.style` and `lazy-html.comments` rules that load automatically.
- Provides knowledge blocks (contracts and domain notes in HTML comments) to the wiki, and a `lazy-html.help` command.

### 0.1.0 — 2026-11-30

- Initial scaffold. HTML and template markup discipline as a plugin: rules, reference guidelines, a markup checker, and the HTML language provider for other lazycortex plugins.

## lazycortex-data

### 2.1.0 — 2026-12-30 UTC

- Files that programs write are no longer checked. This covers everything inside `node_modules`, `vendor` and folders whose name starts with a dot (except `.claude-plugin` and `.github`), plus `package-lock.json` and `.obsidian.manifest.json`. Full runs, changed-file runs, reviews and the edit hook all follow this rule.
- The new `include` list under `[data.dcf]` in `project.toml` brings skipped files back into checks. `exclude` still wins over it, and files that git ignores or that sit inside `.git/` stay out.
- The audit now warns when a project guideline overlay overrides a canon heading that no longer exists or that matches more than one section.
- Sections of the data guidelines now say when each one is needed, so an expert can pick the right one for its job.
- `lazy-data.audit` now answers to an edit hook that is not declared, along with the other signs that YAML, JSON or TOML checking is wired up wrong.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 2.0.0 — 2026-12-25 UTC

- **Breaking:** Updating adds your spec catalog (`specs/**`, or the directory set in `spec.vault_root`) to an existing `[data.dcf]` `exclude` list in `project.toml`, leaving everything else in the file as it was; `/lazy-core.setup` applies this and names any entry you have to add by hand.
- New installs leave the root `specs/` catalog out of whole-project `chk-data` runs, so its mockups and data samples no longer fail a project whose own code is clean.

### 1.1.0 — 2026-12-22 UTC

- The data checker now reports a spec path written in a comment (`spec-link`) and double backticks in a comment (`comment-markup`), matching the Python checker.

### 1.0.0 — 2026-12-17 UTC

- **Breaking:** The plugin now leaves the project's `tests/` directory out of the `dcf` and `yml` phases of `chk-data`, because fixtures there are often malformed on purpose. Projects installed earlier keep their old `exclude` list in `project.toml` without the new entry. The migration step appends `tests/**` to the `[data.dcf]` `exclude` list and leaves every other entry, comment and the layout as they were. `/lazy-core.setup` applies it.
- `dcf` no longer walks the runtime's service folders, and it accepts a JSON line that holds a single string value.
- A `chk-data` finding in any file of the project now keeps the work open, not only in files the change touched, and no finding is left as "pre-existing" without the operator's order. The exception is a data file that code writes: its findings may stay, since the code would overwrite a hand fix, but the work must name the file and the code that writes it. A green run needs exit 0 and a `Success` summary line from every phase. Re-run `/lazy-data.install` to refresh the mirrored rule.

### 0.2.1 — 2026-12-10 UTC

- The data-file guideline review no longer ends on a fixed condition, such as the last review leaving no open `FAIL`, and the canon no longer says that only the operator closes it. The style rule, the checking guide and `lazy-data.check-style` now say the review runs as many rounds as the session's or job's own rule calls for. That rule also decides which findings get fixed and which are only counted in the report.

### 0.2.0 — 2026-12-09 UTC

- A `.webmanifest` file is now checked as JSON. A file you name that cannot be checked stops the run instead of being skipped. The new `--format` option names the format of a file whose ending names none.
- New `config-get` command prints the project's data-check settings, and the guidelines, rule and agent texts now point to it instead of telling you to open a settings file.
- The audit's scaffold check now reads the scaffold registry from its file through the core scaffold command.
- The audit gives each core command it starts 30 seconds to answer, then reports a failure. It no longer waits forever.
- The plugin's agents now list the subagent types they may dispatch, so a session started for one of them no longer carries the listing of every other agent. The code reviewer also declares `aspects: false`.

### 0.1.2 — 2026-12-06 UTC

- `/lazy-data.install` now refuses, and writes nothing, when the project root is a relative path, does not exist, or is a subdirectory of a checkout instead of its root. Outside a git repository it requires an explicit `--outside-git` flag.

### 0.1.1 — 2026-12-05 UTC

- Data checks run inside a daemon job now write Python bytecode and `uvx` caches to the job's own cache directory, not to shared locations.

### 0.1.0 — 2026-12-03 UTC

- First release: one canon for YAML, JSON, JSONC, JSON5, JSON Lines and TOML files, so data files are held to the same standard as code.
- New `chk-data` checker catches unparseable JSON-family and TOML files, duplicate keys, layout drift and misplaced comments, and runs yamllint at a pinned version with the canon's rule set. Both phases share one finding format and one `waiver:` mechanism.
- A hook checks every file Claude edits or writes and feeds the findings into the next turn. It never blocks the edit and stays silent on a clean file.
- New `/lazy-data.install` sets the plugin up in a project without questions and is safe to re-run. It deploys the checker wrapper, rules, overlay stubs, file templates and yamllint.
- New `/lazy-data.audit` reports whether the setup is sound, read-only, with a repair route for each finding.
- New `/lazy-data.check-style` runs the checker and the guideline review, and reads changed data files against the canon.
- New `lazy-data.code-reviewer` agent judges what no checker can prove, reports findings only and never edits. `chk-data review` hands it the scope and every guideline layer that applies.
- New `lazy-data.domain-writer` and `lazy-data.contract-writer` agents record product rules (`Domain(...)`) and promises other code builds on (`Contract:`) as comments in YAML, TOML, JSONC and JSON5.
- Plugin acts as the YAML, JSON and TOML language provider, so knowledge blocks in data-file comments reach the wiki like those in code.
- Per-format file templates make a new data file start from the canon's structure. Per-project overlay guidelines under `docs/guidelines/data/` extend the canon.


## lazycortex-pilot

### 0.1.1 — 2026-12-30 UTC

- **Breaking:** The update removes the `lazy-pilot.request-open` routine from `.claude/lazy.settings.json` and `.claude/lazy.settings.local.json`, including the local file of another checkout on the same machine that `daemon.run_here` names; other routines and reviews already open stay as they are, and `/lazy-core.setup` applies the change.
- A new request now waits until you start its review: commit the note, then run the `open-request` command on it or ask Claude to. This also applies to requests created from upstream units.
- `lazy-pilot.create-request` now names the command that opens the new request's review, and its description says so.
- `lazy-pilot.install` now answers to requests that are never routed or applied, no longer to requests that are never opened.
- `lazy-pilot.audit` now answers to an approved request that is never applied, no longer to a request that is never opened.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.

### 0.1.0 — 2026-12-30 UTC

- **Breaking:** If your project already keeps requests and an upstream mirror from `lazycortex-specs`, `/lazy-core.setup` moves them into `pilot/requests/` and `pilot/upstream/`, including archived requests and attachments. It rewrites links to them and moves their routines, review settings and upstream sources to the new plugin's names, keeping your routine schedules.
- First public release: `lazycortex-pilot` takes requests and external design sources into your spec catalog. Requests and the upstream mirror came here from `lazycortex-specs`.
- Write an idea or complaint as a note in `pilot/requests/`, or let `/lazy-pilot.create-request` ask a few questions and write it for you. Its review opens once the file is committed.
- Each request is reviewed, routed and, once you approve it, applied to the spec catalog. Where the route is a real choice, such as revising a feature or opening a separate change, you pick it with a checkbox.
- Design sources kept in other git repositories are mirrored into `pilot/upstream/`. You see what is new or changed, and a unit you tick becomes a request.
- `/lazy-pilot.upstream-run` checks your configured sources on demand, without waiting for the schedule.
- `/lazy-pilot.install` creates the whole `pilot/` folder with its notes and wires up request processing. The deploy plan, product instructions, goals and rules you write there are kept but not yet acted on.
- `/lazy-pilot.audit` checks the `pilot/` folder, requests, mirrors and setup without changing anything, and names how to repair each finding.
- After updating, run `/lazy-core.setup` in every project that uses this plugin.
