---
name: lazy-pilot.install
description: "Run when the operator asks to set up lazycortex-pilot in a repo, after enabling or updating the plugin, when a note of the `pilot/` folder is missing, or when requests in `pilot/requests/` are never opened, routed or applied because a routine, the `pilot.router` expert or the `request` review class is missing."
allowed-tools: Read, Write, Edit, Skill, Bash(mkdir -p *), Bash(ls *), Bash(rm *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Agent
dirty-tree-waiver: "writes lazy.settings.json, the eight notes of the pilot/ folder and .state/lazy-pilot.install.json — whoever drives the install commits them, as with /lazy-core.install"
---
# Install lazycortex-pilot

Bootstrap the plugin in the repository: the operator folder `pilot/` with its eight notes, the two request routines, the `pilot.router` expert, the `request` review class, the setting that keeps links in requests current, the router's model tier, the upstream schedule, and the terms exclusion for request texts. Idempotent and quiet on re-run. Upstream sources are configured by hand in the `pilot` settings section; this skill then wires their schedule.

## Install philosophy (read before any action)

- **Plugin enabled = full functionality.** There is no per-part opt-in.
- **No questions.** The run goes the same way in an operator's session and in a headless one.
- **No daemon gate.** Every routine is registered whatever `daemon.enabled` says: `/lazy-runtime.tick` runs the registered set on a checkout that never starts a daemon. Never read the flag here and never ask about it.
- **Scope is derived, never asked** (Step 1).
- **New names only.** This skill registers this plugin's own names and folders. Requests, upstream mirrors, routines, a `request` review class and settings that an earlier `lazycortex-specs` left belong to the plugin's migration step, which `/lazy-core.setup` runs after the installs: leave them exactly as they stand, report them as `left-to-migration`, and never treat them as a conflict.

## File-sync policy (applies to every setting and file this skill writes)

1. **Absent or unchanged** → write silently, or write nothing. States `installed` / `unchanged`.
2. **Locally changed, cleanly mergeable** → add the missing keys and entries, leave every local one untouched. State `merged`.
3. **Genuine conflict** — one region was changed both locally and in the shipped shape and nothing says which survives → the project's value stays. State `kept-local`; the report names the file, the key, the local value and the shipped one.

An entry this plugin no longer ships stays in place (`kept-orphan`).

## Routine registrations are reconciled, never skipped

Steps 4 and 9 call the core `reconcile-routine` verb with the shipped `cfg` as one JSON object and the list of keys this plugin owns:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> reconcile-routine <name> --cfg-json '<cfg-json>' --managed <key>,<key> --cwd <repo-root>)
```

It prints `{"status": "registered|refreshed|unchanged"}` and exits 0, or `{"status": "error", "reason": …}` and exits 1. The keys `--managed` names are corrected to the shipped value on every run. Every other key on record — `interval_sec`, `timeout_sec`, `priority`, `cron`, `hooks_enabled` and the rest — is the operator's and stays.

An `error` because the recorded `type` or worker shape differs from the shipped one is the genuine conflict of the File-sync policy: leave the entry as it stands. Outcome `shape-kept-local`.

## Execution discipline (MANDATORY — read before any action)

This skill has 12 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. Canonical list (titles verbatim):
   - `Step 1 — Detect install scope`
   - `Step 2 — Determine paths`
   - `Step 3 — Create the operator folder and its notes`
   - `Step 4 — Register the request routines`
   - `Step 5 — Register the router expert`
   - `Step 6 — Wire the request review class`
   - `Step 7 — Name the linked-documents command`
   - `Step 8 — Seed the agent-model tier`
   - `Step 9 — Register the upstream-tick routine`
   - `Step 10 — Keep requests free of term links`
   - `Step 11 — Register the plugin-CLI Bash allow-pattern`
   - `Step 12 — Verify and report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it".
3. **Do not reach Step 12 until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **Step 12 is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Detect install scope

Scope is where the plugin is enabled, not where `/plugin install` last ran.

**Resolve the project root (`<repo-root>`) first:**

1. Headless run — the invoking prompt carries `repo=<abs>`: `<repo-root>` **is** that path. A dispatched agent's Bash cwd is the coordinator's repo, so derive nothing from it.
2. Interactive run: `<repo-root>` = `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" toplevel)` — the root of the current checkout.
3. A headless run gets the same root with `toplevel --start <abs>`.

**Read the folder plan before anything is written:**

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" folder-plan --cwd <repo-root>)
```

It writes nothing and prints `{"finished": …, "create": […], "existing": […], "not_restored": […]}`; keep the answer as `<plan>`. A non-zero exit stops the install: report the printed reason word for word and run no further step.

**Resolve `<core-cli>` once.** It is the core plugin's `bin/lazycortex-core` file: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" root lazycortex-core --start <repo-root>)` prints the plugin's root. Exit 1 means core is not installed: abort and say so. Run every verb through the interpreter, never as a bare command.

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> detect-scope lazycortex-pilot@lazycortex --cwd <repo-root>)
```

- `project` — go on, targeting `<repo-root>/.claude/`.
- `user` — the plugin is enabled only globally. Steps 3–7, 9 and 10 still run for `<repo-root>`; only Steps 8 and 11 write to `~/.claude/`.
- `not-installed` — abort: tell the user to add `"lazycortex-pilot@lazycortex": true` to `enabledPlugins` and run `/plugin install lazycortex/lazycortex-pilot`.

Never compare an install record's `projectPath` with the current directory. The scope is never asked.

Outcome: `scope-detected:<project|user>`.

## Step 2 — Determine paths

- `<settings-local>` — `<repo-root>/.claude/settings.local.json` at `project` scope, `~/.claude/settings.local.json` at `user` scope.
- `<specs-cli>` — the `bin/lazycortex-specs` file under the root `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd <repo-root>)` prints. Exit 1 means the specs plugin is not installed: abort and say so, since a decision has nowhere to be applied.

A `settings-get` that exits non-zero means `lazy.settings.json` does not parse. In every step below that ends the step with outcome `settings-unparseable`: write nothing and name the file in the report.

Outcome: `resolved`.

## Step 3 — Create the operator folder and its notes

`<plan>` from Step 1 decides what is written. A note that exists is never touched.

1. `<plan>` says `finished: false` and `<repo-root>/pilot` exists → before creating any folder or note, run `Bash(ls -ARp <repo-root>/pilot)` and keep the path of every file it prints, files of nested folders included, as `<found-before>`. Otherwise `<found-before>` is empty.
2. For every entry of `create`, in order:
   - `Bash(mkdir -p <repo-root>/<parent folder of its path>)`;
   - read `${CLAUDE_PLUGIN_ROOT}/<template>`;
   - resolve the language with `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> resolve-language <repo-root>/<path> --cwd <repo-root>)`, since without `--cwd` the verb answers for the repository the session runs in;
   - `Write` `<repo-root>/<path>` with the headings and prose of the template in that language. The frontmatter, `#protected/` lines, HTML markers, paths, commands and wikilink targets stay as they are.
3. A note that cannot be created → record its path and the error text, then go on to the next entry.
4. After the last entry: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" folder-finish --cwd <repo-root>)`. It records the first install as finished once no note is missing. A non-zero exit is one more failure: its error names the record that could not be written.

No file outside `create` is written, and neither an `archive/` nor an `upstream/` folder is created.

Outcome: `created:<n>` / `unchanged` / `partial:<n>-failed`.

## Step 4 — Register the request routines

A request is the file `pilot/requests/<name>.md`, or the folder `pilot/requests/<name>/` holding the note `<name>.md` with attachments beside it (`${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.request-protocol.md` § Location). Two routines, both plain commands with no language model, process it. Register each through `reconcile-routine` with `--managed type,paths,filter,command`:

```yaml
lazy-pilot.request-open:
  type: md-scan
  interval_sec: 60
  timeout_sec: 30
  priority: 30
  paths: ["pilot/requests/*.md", "pilot/requests/*/*.md"]
  filter:
    frontmatter:
      review_active: {in: [null], not_in: []}
      review_result: {in: [null], not_in: []}
  command: ["lazycortex-pilot", "open-request"]
lazy-pilot.request-apply:
  type: md-scan
  interval_sec: 60
  timeout_sec: 60
  priority: 20
  paths: ["pilot/requests/*.md", "pilot/requests/*/*.md"]
  filter:
    frontmatter:
      request_status: {in: ["draft"], not_in: []}
      review_result: {in: ["approved", "approved-with-concerns"], not_in: []}
  command: ["lazycortex-pilot", "apply-request"]
```

- **Open** takes a file that has not entered the review: it writes the request frontmatter and opens the review. The `review_result` clause leaves out a file whose review is over, which belongs to apply.
- **Apply** takes a file whose review ended in an approval and whose status is still `draft`. A stopped or running review does not match.
- **The masks are wider than the set of requests**, and the worker decides: it answers `not-a-request` with exit 0 on the folder note, an attachment or an archived request, and writes nothing. No `folder_note` clause stands in the filter, because it would reject the note of a folder request.

Outcome: one word per routine, `registered` / `refreshed` / `unchanged` / `shape-kept-local`.

## Step 5 — Register the router expert

Read the entry by its own key: `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get experts --key pilot.router --cwd <repo-root>)`. On `null`, write the shipped one with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set experts --key pilot.router --value '<entry-json>' --cwd <repo-root>)`; it touches no other expert:

```yaml
pilot.router:
  agent: lazycortex-pilot:lazy-pilot.router
  git_author:
    name: pilot.router
    email: pilot.router@bot.invalid
```

The entry carries no `can_commit_in_repo`: the router returns its section through its job's result and commits nothing. An entry on record follows the File-sync policy.

Outcome: `registered` / `merged` / `unchanged` / `kept-local`.

## Step 6 — Wire the request review class

`review.classes` is a list, so a change to it is a read, a merge in memory and a write of the whole list. Read it with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get review --key classes --cwd <repo-root>)`; `null` counts as an empty list. The shipped entry:

```yaml
- class: request
  paths: ["pilot/requests/*.md", "pilot/requests/*/*.md"]
  protocols: ["lazycortex-specs:lazy-spec.expert-signals-protocol", "lazycortex-core:lazy-core.markdown-expert-signals"]
  context_from_verbs:
    - name: request-attachments.json
      command: ["lazycortex-pilot", "request-attachments", "{doc}"]
  experts:
    main:
      - name: common.interpreter
    terminal:
      routing:
        name: pilot.router
        section: Routing
        position: top
```

- **No entry carries `class: request`** → append the shipped one.
- **An entry carries it and its `paths` name `pilot/requests/`** → complete it: add a missing mask, protocol or context entry, and set `terminal.routing` to the shipped value. A routing slot that names an expert registered in this repo, neither the shipped one nor `spec.catalog-coordinator`, was wired by the operator: leave it, `kept-local`.
- **An entry carries it and its `paths` name another folder** → it serves the requests of an earlier layout. Leave it whole and end the step with `left-to-migration`.

**The interpreter.** `main` is the project's one interpreter, `common.interpreter`, which `/lazy-experts.install` registers; when `experts` holds none but holds a `<domain>.interpreter`, `main` names that one. With no interpreter on record, omit `main`. On every later run fill a missing or empty `main` once an interpreter is on record: the omission waits for a prerequisite and is no decision. A `main` naming an expert absent from `experts` stays as it is, `kept-local`.

**The write**, only when the merged list differs from the one read:

1. `Write` the list as JSON to `<repo-root>/.runtime/install-stage/review-classes.json`. When `Bash(ls <repo-root>/.runtime/install-stage)` lists a leftover of an earlier run, remove it first with `Bash(rm <repo-root>/.runtime/install-stage/review-classes.json)`.
2. `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set review --key classes --value-file <repo-root>/.runtime/install-stage/review-classes.json --cwd <repo-root>)`. Exit 1 → outcome `classes-write-failed`.
3. Remove the stage file, whether the write landed or not.
4. Read the list back and compare. A difference → outcome `classes-write-mismatch`, naming the classes that differ.

Outcome: `registered` / `refreshed` / `unchanged` / `kept-local` / `left-to-migration`, or a failure word above.

## Step 7 — Name the linked-documents command

Requests and upstream notes lie outside the spec catalog and link into it. The specs plugin rewrites those links when it moves an asset, once its `spec.linked_documents` setting names the command that lists them. Read it with `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec --key linked_documents --cwd <repo-root>)`:

- `null` → `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set spec --key linked_documents --value '["lazycortex-pilot", "linked-documents"]' --cwd <repo-root>)`. Outcome `registered`.
- That value → `unchanged`.
- Another value → another command owns the slot, and the key holds one: leave it. Outcome `kept-local`.

## Step 8 — Seed the agent-model tier

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> agent-models-seed --prefix lazycortex-pilot --scope <scope> --cwd <repo-root>)
```

`<scope>` is Step 1's word. The verb prints one JSON line: `seeded-<n>`, `unchanged` or `no-entries` with exit 0, or a refusal with a `message` and exit 1. Copy its `entries` into the report.

- `no-entries` → say plainly that core's tier table lists none of this plugin's agents; not an abort.
- `sot-missing` or any other refusal → relay the `message`, write nothing, go on with the next step.

Outcome: the verb's word.

## Step 9 — Register the upstream-tick routine

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get pilot --cwd <repo-root>)` and look at `upstream`. Absent, or carrying only the limit keys (`max_units_per_tick`, `max_text_file_bytes`, `fetch_failure_threshold`) → no source is configured: outcome `skipped-no-upstream-configured`, no question. The check runs again on every install, so a source added later gets its routine.

With at least one source, call `reconcile-routine` with `--managed type,command`; `cron` is the operator's cadence:

```yaml
lazy-pilot.upstream-tick:
  type: schedule
  cron: "*/30 * * * *"
  command: ["lazycortex-pilot", "upstream-tick"]
```

The verb is the one `/lazy-pilot.upstream-run` calls by hand. This skill never configures a source; the shape of the section is `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.upstream-config-schema.md`.

Outcome: `registered` / `refreshed` / `unchanged` / `skipped-no-upstream-configured`.

## Step 10 — Keep requests free of term links

A request is the operator's own text: the wiki's terms curator may take new terms from it and never edits it. The terms scope covering the folder records that as its `link_exclude`. The wiki plugin is no dependency, so its absence is silent.

`Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-wiki --cwd <repo-root>)` prints the wiki plugin's root, and `<wiki-cli>` is the `bin/lazycortex-wiki` file under it. Exit 1 → outcome `skipped-no-wiki`. Otherwise:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-scope-config --repo <repo-root> pilot/requests/request.md --link-exclude 'pilot/requests/**')
```

The verb matches the path against the scopes' globs alone, so the file need not exist. It prints one word: `seeded`, `kept` (the scope already has a `link_exclude`, left as it stands) or `no-scope`. Exit 1 is not fatal: outcome `cli-failed`, with the first line of its error.

Outcome: the printed word, `skipped-no-wiki` or `cli-failed`.

## Step 11 — Register the plugin-CLI Bash allow-pattern

The router runs headless under Claude Code's `dontAsk` mode, which denies every command outside the allow-list. Probe first, so a repo that carries the pattern sees no write:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> permission-allow <settings-local> 'Bash("${LAZYCORTEX_PYTHON:-python3}" *)' --check)
```

`present` → outcome `cli-allow-already-present`. `absent` → the same call without `--check`, outcome `cli-allow-added`.

## Step 12 — Verify and report

At either scope confirm, each through its own `settings-get <section> --key <key> --cwd <repo-root>` call:

- `routines` holds `lazy-pilot.request-open` and `lazy-pilot.request-apply` with both masks under `pilot/requests/`;
- `experts` holds `pilot.router`;
- `review` holds the `request` class with `pilot.router` in `terminal.routing`, unless Step 6 ended in `left-to-migration`;
- `spec` holds `linked_documents`;
- `routines` holds `lazy-pilot.upstream-tick` when Step 9 registered it.

An entry a step left as `kept-local` or `shape-kept-local` is not a failed check.

Confirm the folder with a second `folder-plan --cwd <repo-root>`: `create` is empty and `finished` is true. Anything else is reported with the paths still in `create`.

Report the folder, each list with its paths:

- **Created** — the notes Step 3 wrote.
- **Already there** — `existing` of `<plan>`, joined with `<found-before>`, each path named once.
- **Not restored** — `not_restored` of `<plan>`: notes the operator deleted.
- **Failed** — each path with its error text.

When `<plan>`'s `create` was empty, add the line "no changes to the `pilot/` folder". Then always add the line that this version processes requests only, and keeps the deploy plan, product instructions, goals and rules without acting on them. When this run wrote any file, add the line that the new files are not committed.

Icons need no step: the obsidian plugin reads `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.iconize-registry.json` from every enabled plugin by itself. Report `icons: <n> matchers shipped` from that file.

Report one line per task of the canonical list with its outcome word, then the detected scope and the plugin's version. When any step ended in `left-to-migration`, add one line: the rest of an earlier `lazycortex-specs` layout is moved by `/lazy-core.setup`, which runs the plugin's migration step.

## Failure modes

- **The install stops at once saying `not a git repository`** — the operator folder lives at the root of a repository → run the install inside one, or run `git init` first.
- **The report lists a note under Failed** — the file or its folder could not be written → clear what the error names and run the install again; it creates only what is missing.
- **A step ends in `kept-local` or `shape-kept-local`** — the project's value differs from the shipped one and stays → leave it, or edit the named key by hand (a routine: `/lazy-routine.unregister <name>`) and run the install again.
- **The install stops saying core or the specs plugin is not installed** — a dependency is missing for this repo and for the user → enable it in `enabledPlugins`, run `/plugin install lazycortex/<plugin>`, and run `/lazy-pilot.install` again.
- **A step ends in `settings-unparseable`** — `lazy.settings.json` is not valid JSON → fix the file the report names and run the install again.
- **`classes-write-failed` or `classes-write-mismatch`** — the review classes were not written as intended → run the install again; when it repeats, run `/lazy-core.doctor`.
- **A request opens for review and nobody rewrites its text** — the `request` class has no `main` writer, since no interpreter was registered → run `/lazy-experts.install`, then `/lazy-pilot.install`.
