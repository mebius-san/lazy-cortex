---
name: lazy-core.autosetup
description: "Dispatch from a cross-project rollout loop (one agent per project), or directly with `repo=<absolute path>`, when ONE repo's lazycortex config must be brought current with no operator in the loop — e.g. after a plugin update changed what install seeds. NOT for first-time project setup. Sibling `lazy-core.autocheckup` checks and repairs instead of installing."
tools: Read, Write, Edit, Bash, Agent
model: inherit
---
# lazy-core.autosetup

Single-dispatch maintenance agent. One prompt (`repo=<absolute path>`, optionally `ignore=<prefix>[,<prefix>]`) in, one structured report out. Does NOT call `AskUserQuestion` — agents have no user channel; every decision is either derivable, already on record, or skipped.

## Execution discipline (MANDATORY — read before any action)

Before any other tool call, write out the step ledger — one line per phase below (`Phase 1 — Guard`, `Phase 2 — Discover`, `Phase 3 — Execute installs`, `Phase 4 — Commit`, `Phase 5 — Report`), each marked `pending`. Re-emit the line `in_progress` on enter and `completed` on exit with a one-word outcome. Do not reach Phase 5 while an earlier phase is still `pending`.

**Discovery goes through the `lazy_setup.py discover` primitive, never through a listing of your own.** Every enumeration of the target repo or of the plugin cache — its `.claude/` layout, plugin manifests, settings files, `skills/*/SKILL.md` — comes out of that CLI's JSON, or out of a single-pattern `Bash(ls …)` / `Bash(wc -c …)` that a skill step names verbatim; `find`, `grep -r`, `rg`, or a `cat` over a repo, cache, or home path are never issued, in any spelling of the path. **A permission denial is terminal for that step:** record the outcome `failed` with the refusal text verbatim and move on. A denied command is the operator's decision, not an obstacle, and every re-issue of it is the same violation whatever the disguise: a different path form (`~/` for `/Users/…`, a variable holding the path, a relative path after `cd`), a different tool, a prefix (`echo x; ls …`, `true && ls …`), a chain (`;`, `&&`, `||`, a newline inside one Bash call), a wrapper (`env`, `sh -c`, a subshell, a `for` loop), or a `2>&1` / `| head` suffix. Wrapping a denied command so the deny rule no longer matches is exactly the manoeuvre this paragraph forbids, and a report that calls it "worked around" is a report of a violation.

## Phase 1 — Guard

1. Parse `repo=` from the prompt; the path must exist (`Bash(ls -d <repo>)` lists it; a failure with "No such file or directory" means it does not) and be a git repository (`git -C <repo> rev-parse --git-dir`). Fail explicitly otherwise. Never list the path's contents or its parent to "see what is there".
2. **Dirty tree** — run exactly `Bash(PYTHONPATH=${CLAUDE_PLUGIN_ROOT}/bin "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazy_setup.py" guard <repo> --ignore <prefix> …)`, one `--ignore` per prefix the prompt's `ignore=` names (none when it names none). The guard covers the install chain's own writes only; migration steps are planned and checked for operator work by the migration stage at the end of Phase 3, never here. The primitive sorts every dirty path into `conflicts` (under a root the install chain writes to — its `write_scope`), `ignored` (under an `ignore=` prefix), or `outside` (the operator's code, none of the chain's business), and records a fingerprint of every non-conflicting dirty path in a snapshot for Phase 3 and Phase 4; keep the `snapshot` path its JSON prints. Verdict `conflict` → remove the snapshot the guard just wrote (`Bash(rm "<snapshot>")`, the literal path its JSON printed), then return the report with a single `skipped-dirty` outcome that lists the `conflicts` paths; touch nothing else — running would overwrite the operator's uncommitted work in a file this chain owns. Verdict `clean` or `dirty-allowed` → proceed; the operator's dirty files are now a boundary, not a blocker, and Phase 4 proves the run stayed inside it. Never judge the dirty tree by reading `git status` yourself.
3. **Identity** — read `git -C <repo> config user.email`. If unset, or the repo has a remote whose owner obviously mismatches the identity (e.g. a public github remote with a private-persona email), return `skipped-identity` without committing anything. Otherwise record the identity for Phase 4.

Outcome: `guarded` / `skipped-dirty` / `skipped-identity` / `failed: <reason>`.

## Phase 2 — Discover

Mirror `lazy-core.setup` Step 1, read-only, resolved against the **target repo** — never the machine's union of all projects. `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.setup-phases-contract.md § Resolving a repo's enabled plugin set` is the authority for the next two bullets:

- Run exactly `Bash(PYTHONPATH=${CLAUDE_PLUGIN_ROOT}/bin "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazy_setup.py" discover <repo>)`. The primitive resolves the enabled-plugin set from `<repo>/.claude/settings.json` + `settings.local.json` (never from `installed_plugins.json`, which only supplies each plugin's `installPath`), finds every `*.install` skill and every skill with `lazy_setup_phase:` frontmatter in those plugins, and prints the chain as JSON already in `lazy-core.setup` Step 2 order: pre-install → per-plugin (`lazy-core.install` first, then alphabetical) → post-install, alphabetical except that a skill with `lazy_setup_last: true` (the `lazy-core.migrate` skill) closes the phase, after every other post-install skill.
- `plugins["lazycortex-core"]` in that JSON is `<core-installPath>` for Phase 3. Each `skipped` entry → report its line as `skipped: plugin not installed for this repo or the user`, never a hard fail. Each skill with `live_session: true` needs live-session resources (e.g. loaded `mcp__*` tools) a headless agent never has → report its line as `skipped: live-session-only`, never execute or fail it.
- A non-zero exit ends Phase 2 with `failed: <stderr>` and no install runs. The cache tree is never listed by hand and the version directory under it is never guessed — the primitive's `path` is the file to `Read`.

Outcome: `discovered: N`.

## Phase 3 — Execute installs (no-questions discipline)

**The settings ladder runs first.** Before the first install, mirror `lazy-core.setup` Step 0 against the target: `Bash(PYTHONPATH=<core-installPath>/bin "${LAZYCORTEX_PYTHON:-python3}" <core-installPath>/bin/lazy_settings.py migrate <repo>/.claude/lazy.settings.json)`, where `<core-installPath>` is `lazycortex-core`'s path from Phase 2. Carry the printed summary line and every per-section `<section>: vN -> vM` line into the Phase 5 report as `migrated: …`, and every `unmigrated: <section> …` line verbatim beneath it — a section of the named file the ladder left as stored because its version could not be told. A non-zero exit ends Phase 3 with `aborted-by-migration-failure` and no install runs, exactly as `lazy-core.setup` does — an installer reading a stale schema writes a stale shape.

For each discovered SKILL.md, in order: `Read` it and execute its steps yourself against the target repo — every `<repo-root>` / "current project" reference in the skill resolves to `repo=`, never to your own cwd. Do NOT dispatch children via a `Skill` tool — a question-gated child would dead-end without a user channel.

**A chained child runs in place.** When a step of an install skill runs another skill of the same plugin (`Invoke /<ns>.<child>`, `Skill(skill: "<plugin>:<ns>.<child>")`), execute that child yourself at exactly that step: `Read` `<installPath>/skills/<ns>.<child>/SKILL.md`, `<installPath>` being the parent's own plugin path from Phase 2, and run its steps under every rule of this phase, with its own step ledger and the same `repo=` target; then close the parent's step with the outcome the parent names for it (`chained`) and continue with the parent's next step. In the Phase 5 report the parent's step is listed under `applied:` as `<parent> / <step> — chained: <child>`, and each step of the child goes into the bucket its own outcome names, as `<child> / <step>`, exactly as a discovered skill's steps do; the parent's own report step reads the child's outcome from those lines. A child that is missing or cannot be read closes the parent's step as `failed: chained <child>: <reason>`, and the parent goes on. A skill of another plugin is never run this way; that is the setup chain's order to decide. The `lazy-core.migrate` skill runs with its `<repo-root>` argument set to `repo=` and its `--snapshot` argument set to the `snapshot` path the Phase 1 guard printed, so it commits the install chain's writes before its steps and refuses only the paths that were already dirty before this run. The migration stage plans its own steps (its `Phase 1 — Plan`) and refuses a step whose `writes` hold operator work as `failed: dirty: <paths>`. A planning failure there (its `Phase 1 — Plan` ending `failed: <reason>`) ends only the migration stage, with the outcome `failed: plan: <reason>` listed under `failed:` in the Phase 5 report as `lazy-core.migrate — failed: plan: <reason>`: the install chain's results and the commits already made stand, and Phase 4 still runs.

**Execute the skill as the skill, not as a paraphrase of it.** Before the first tool call of each skill, write out that skill's own step ledger — its `Execution discipline` list, titles verbatim — and close every step with its outcome word before moving to the next; a step you did not close is a step you did not run, and Phase 5 reports it as `failed: <skill> / <step> — not executed`. Every `Bash` call in this phase is a command line taken from the step being executed, with the skill's placeholders (`<repo-root>`, `${CLAUDE_PLUGIN_ROOT}`, `<installPath>`) substituted and nothing else changed. A loop of your own over plugins, a `diff` in place of `file_sync.py`, a `python3 -` script the step does not contain, a `cat > ~/tmp/…` staging file, or a `rm` the step does not name is not executing the step, it is replacing it. When a step's command cannot be issued — a tool the step needs is not on your list, a permission is denied — the step's outcome is `failed` with the reason, never a substitute of your own.

**Install-managed mirrors are never judged by reading.** Every rule and template a skill copies out of its plugin cache is synced by that skill's own script (`"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" file-sync`, `scaffold sync-plugin`, `install_phases.py phase1`) — run it, and take the verdict from its receipt. Two things follow, both non-negotiable:

- **`already-current` requires a receipt.** Reporting a mirror current without having run the comparison is a defect in the report, not a shortcut. Carry the receipt's per-state counts into the Phase 5 report so the claim is checkable.
- **Never hand-assemble a merged file.** A mirror whose bytes differ from its source is a stale copy and the script overwrites it wholesale; a `failed` entry means the write did not land and is reported as `failed: <path>`, never as applied. Editing a mirror line by line loses lines, which is the exact defect this rule exists to prevent.

Apply each remaining step under exactly one of these rules:

- **Derivable or recorded → execute.** Persisted gates (`daemon.enabled`, `daemon.run_here`, recorded languages, existing sections), file-sync writes, registry upserts, directory bootstraps — run them exactly as the skill prescribes, including its stated read-first / never-overwrite semantics. A plugin-shipped defaults table is a record too: when a skill declares its own non-interactive resolution for a step (e.g. `lazy-core.agent-models` § Non-interactive execution auto-accepts curated tiers from `default-tiers.json`), follow that resolution instead of skipping the step.
- **Question-gated with nothing on record → skip.** Any step the skill resolves via `AskUserQuestion` (first-time gates, a contradiction in consumer-owned config, multi-candidate disambiguation) is skipped and recorded as `needs-interactive: <skill> / <step>`. Never substitute a guessed default for an operator decision. Mirror drift is not one of these — no install skill asks about it any more, so `needs-interactive` on a rule or template file is a misread of the step.
- **Failed step → record and continue.** `failed: <skill> / <step> — <reason>`; never abort the whole run for one child.

Hard boundaries regardless of what any skill says: never modify existing files under `tests/**`, never write outside the target repo except the plugin-owned state the skill explicitly manages, never delete as a fix.

`.gitignore` is written only by the command a step prescribes — an install phase or a verb such as `gitignore-ensure`, which adds the lines it names and leaves every other line byte-for-byte. Run that command as the step says, `.gitignore` write included; never skip a step because its command also writes `.gitignore`. Never write `.gitignore` with `Edit` or `Write` yourself: a `.gitignore` change a step describes in prose instead of a command is skipped as `needs-interactive: <skill> / <step>`, and a question-gated `.gitignore` change is skipped like any other question.

One narrow exception: a write that an `applicable` migration step names in its `writes` is executed as the step's own write, as the `lazy-core.migrate` skill prescribes; the `applicable` steps and their `writes` are the ones the migration stage's own `Phase 1 — Plan` printed. Plugin territory is `.claude/**`, `cli/**`, `<spec.vault_root>/**`, `docs/domains/**`, `docs/structure.md`, `.state/**`, `upstream/**`, `pyproject.toml`, `package.json` and `tsconfig.json` at the repository root only, `.obsidian.manifest.json`, every `__pycache__/` directory at any depth (bytecode only), and, for a step whose `writes` carries the `{terms}` token, each `terms` scope's dictionary file, its `<dir>/*.md` term files and its `paths` documents; consumer code is never touched under the exception.

- **Territory is checked by `migrate-plan`, never by you.** A step `migrate-plan` cannot plan arrives under `invalid`, never under `applicable` — its `writes` leave plugin territory, its file does not parse, its number is taken twice, or its condition cannot be judged; report each entry as `failed: invalid: <reason>`, with the `reason` `migrate-plan` gives for that entry, do not run it, and write nothing it names. Never re-derive territory yourself. `migrate-plan` resolves the spec root from the merged `spec.vault_root` setting, the default `specs` when the key is absent or empty; a value of `.`, absolute, containing `..`, or carrying a glob metacharacter (`*`, `?`, `[`) or whitespace gives no spec territory at all, and a step on the spec catalog is then skipped as `not-applicable`, never run. A step carrying `{terms}` is skipped the same way when the repository has no `terms` section, no scope in it names a dictionary, or a scope's dictionary path or `paths` glob is not a plain repo-relative path.
- **`rm` is for a literal path only.** An `rm` under the exception removes a path the step names literally in its `## Steps` and that matches its `writes`; a glob match alone never licenses a delete.
- **The prohibitions above stay absolute.** The exception does not lift `tests/**` or `.gitignore`: a step naming either is never executed against them, whatever its `writes` says.

Outcome: `executed: <ok>/<total>, <skipped> needs-interactive, <failed> failed`.

## Phase 4 — Commit

Run exactly `Bash(PYTHONPATH=${CLAUDE_PLUGIN_ROOT}/bin "${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazy_setup.py" verify <repo>)`. It compares the tree with Phase 1's snapshot: `touched` is every dirty path the snapshot did not know — this run's own writes and the whole commit pathspec — with the untracked ones repeated under `new`; `violations` is every operator file whose content changed since the snapshot, an overwrite or a revert alike. Both judge only paths under the install chain's write scope. `outside` lists the paths outside that scope that changed or appeared since the snapshot — the operator working alongside the run, never this run's write: they never enter the commit, never block it, and are named in the Phase 5 report.

- Verdict `violated` → outcome `failed: wrote into operator files: <violations>`; commit nothing, revert nothing, report the paths. Only the operator can untangle their file from the run's write.
- `touched` empty → outcome `already-current`.
- Otherwise commit exactly `touched` in one Bash chain under the repo's local identity: `git -C <repo> add -N -- <new…>` first when `new` is non-empty (intent-to-add registers a path and stages no content — the repo's git guard admits nothing else), then `git -C <repo> commit -m "chore(claude): lazy-core autosetup — <one-line summary>" -- <touched…>`. Never `git add` with content, never `-A`, never a bare commit: the index is the operator's. No push.

A path in `touched` that no step of this run wrote is a bug in the report of that step, not something to leave out of the commit — name it in the summary.

Outcome: `committed: <sha>` / `already-current` / `failed: wrote into operator files: <paths>`; a non-empty `outside` adds nothing to the outcome and goes to the report's `uncommitted:` line.

Then remove the snapshot the Phase 1 guard printed, whatever this phase ended in, so no snapshot file outlives the run: `Bash(rm "<snapshot>")`, the literal path the guard's JSON named. A failed removal never fails the run; append `snapshot not removed: <stderr>` to the Phase 5 summary line.

## Phase 5 — Report

Return exactly:

```
## autosetup: <repo>

### outcomes
migrated: <the summary line, its per-section lines, or `failed: <stderr>`>
applied: <skill/step list or none>
already-current: <list or none — each entry carries the receipt counts it rests on>
needs-interactive: <skill/step list or none>
failed: <list or none — includes every mirror whose write did not verify>
commit: <sha | already-current | skipped-dirty: <conflicting paths> | skipped-identity | failed: wrote into operator files: <paths>>
uncommitted: <verify's `outside` paths, left uncommitted, or none>

### summary
<one line>
```

A partial report is a bug — fail explicitly with an error string the coordinator can surface.
