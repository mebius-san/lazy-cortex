---
chapter_type: block
summary: "Set lazycortex-pilot up in a repo and check that its pilot/ folder, requests and upstream mirror are in order."
diagram_spec:
  anchor: "How setup and checking fit together"
  request: "Flow: enable the plugin, run /lazy-pilot.install, commit the new files, run /lazy-pilot.audit; a clean report ends the flow, while a finding sends the reader to its named repair (run install again, run upstream-run, or fix by hand) and then back to the audit."
source_skills:
  - lazy-pilot.install
  - lazy-pilot.audit
  - lazy-pilot.help
last_regen: 2026-12-30
source_sha: 609b202da14ee0f1cb5e7624d24385d1a1834a0d
surface_sha: eb1d1aeb833ae57bf11986e35cba733b8830517d35f14a14f11b9048d48f7181
code_sha: 92559e65fb00e4b599591deb616d7d9955928a68218bd76ae5b85fbe8d8e0c23
---
# Install and audit

Before you can file a request, the repository needs a `pilot/` folder and the wiring that routes and applies your requests. One command sets that up. Opening a request for review stays in your hands. A second one tells you whether it is still in order, and a third reminds you what the plugin can do.

## What's in this block

### `/lazy-pilot.install`: set the repository up

Run it after you enable or update the plugin, when a note of the `pilot/` folder is missing, or when requests are never routed or applied. It asks no questions, and you can safely run it again. It needs a git repository, and `lazycortex-core` and `lazycortex-specs` must be installed. The plugin also needs `lazycortex-review` for the review every request goes through.

A run sets up the following:

1. The `pilot/` folder with eight notes, written in your project's language.
2. The routine `lazy-pilot.request-apply`, which applies an approved request.
3. The router, which chooses what an approved request becomes, and the `request` review class.
4. The setting that lets links in requests follow an asset when it moves.
5. The model tier of the router.
6. A schedule for upstream sources, only when at least one source is configured.
7. When the wiki plugin is installed and a terms scope covers the requests, an exclusion so that term links are never added to your request texts.
8. A Bash allow-pattern, `Bash("${LAZYCORTEX_PYTHON:-python3}" *)`, so that the router can run without permission prompts.

The last item goes into `.claude/settings.local.json`, or into `~/.claude/settings.local.json` when the plugin is enabled only globally.

No routine opens a review. A new request waits, however long, until you run the `open-request` command on it. Commit the note first, then ask Claude to run the command on it, or run it yourself with the path to the plugin's command-line file filled in:

```
"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request <note>
```

The command puts the request under review and commits the change.

An earlier version of the plugin registered a routine, `lazy-pilot.request-open`, that opened every new request. The install leaves that routine alone. The plugin's migration step, `migrate-request-open`, removes it when you run `/lazy-core.setup`. Reviews that are already open go on.

The notes are these:

| Note | Who writes it |
|---|---|
| `pilot/pilot.md` | the plugin |
| `pilot/requests/requests.md` | the plugin |
| `pilot/deploys/deploys.md` | the plugin |
| `pilot/deploys/plan.md` | you |
| `pilot/products/products.md` | the plugin |
| `pilot/rules/rules.md` | the plugin |
| `pilot/rules/goals.md` | you |
| `pilot/rules/general.md` | you |

A note that already exists is never touched. A plugin note that you delete comes back on the next run. One of your own three notes stays deleted once the first install has finished, and the report lists it as not restored.

This version acts only on requests. It keeps the deploy plan, product instructions, goals and rules that you write, but does not act on them yet.

The report has one line per step with its outcome, plus the folder contents as created, already there, not restored or failed. Your own changes to settings are kept. An outcome of `kept-local` or `shape-kept-local` means your value differs from the shipped one and was left alone.

The install commits nothing. Commit the new and changed files yourself, including `.state/lazy-pilot.install.json`, which records that the first install finished.

### `/lazy-pilot.audit`: check that it is all in order

Run it when you want to know whether the folder, the requests or the upstream mirror are healthy, when an approved request is never applied, or when a mirrored unit is stuck. It changes nothing and asks nothing, and each finding names its repair.

It covers these areas:

1. The plugin's own rules, skills and agent.
2. The operator folder. An unfinished first install or a missing plugin note is a `WARN`. Notes you deleted yourself are not findings.
3. The requests, open and archived. It reports a request folder without a note of the same name (`WARN`), a file and a folder sharing one name, and wrong frontmatter, tags or status callouts (`FAIL`).
4. The upstream mirror. With no source configured, it is skipped without any finding.

A request you have written but not opened has no frontmatter. That is normal and not a finding. It stays that way until you run `open-request` on it.

Each finding reads as a severity, the file, what is wrong and how to repair it. The report ends with `audit: PASS`, `WARN` or `FAIL` and the number of findings.

### `/lazy-pilot.help`: see what the plugin offers

It prints a short, fixed overview of the skills, the router and the routines, and how external design sources reach your specs. It runs nothing.

## How they work together

Enable the plugin, run `/lazy-pilot.install`, commit the result and then run `/lazy-pilot.audit` to confirm it. Later, when something seems stuck, start with the audit, because it points at the repair. After the repair, run the audit again.

To add an external design source, put it under `pilot.upstream` in `.claude/lazy.settings.json`, then run `/lazy-pilot.install` again. That run registers the schedule, which fires every 30 minutes by default. A cadence you have changed is kept. `/lazy-pilot.upstream-run` fetches on demand.

### Repairing upstream findings

| Finding | Repair |
|---|---|
| A unit has material but no note | Run `/lazy-pilot.upstream-run`. |
| A note's tag does not match its status | Correct the tag by hand. |
| A unit reads `processed` but has no snapshot | Restore `processed/` from git. |
| A unit in review points at a request that is gone | Run the doctor's repair command, shown below. |
| An unknown checkbox under `# Actions` | Remove the row by hand. |
| A working clone points at a different remote | Correct the `url`, or remove the clone. |
| A folder under `pilot/upstream/` has no settings entry | Add the entry, or remove the folder. |

The repair command for a lost request is this one, with the path to the plugin's command-line file filled in:

```
"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> upstream-doctor --apply
```

It returns each such unit to `drifted` if it has a saved snapshot, and to `new` if it has none. It commits each unit separately. A unit with an empty snapshot folder is left alone and reported with the reason. The audit never runs this command for you.

### When the install does not complete

1. **It stops with `not a git repository`.** Run it inside a repository, or run `git init` first.
2. **It says core or specs is not installed.** Enable the plugin in `enabledPlugins`, run `/plugin install lazycortex/<plugin>`, then run the install again.
3. **A note is listed as failed.** Clear what the error names and run again. Only what is missing is created.
4. **A step ends in `settings-unparseable`.** Fix the JSON in the file the report names, then run again.
5. **The review classes failed to write.** Run the install again. If it repeats, run `/lazy-core.doctor`.
6. **A request opens but nobody rewrites its text.** No interpreter is registered. Run `/lazy-experts.install`, then `/lazy-pilot.install`.
7. **A routine stays `shape-kept-local`.** To take the shipped shape, run `/lazy-routine.unregister <name>` and then the install. Otherwise leave it.

## Where this fits

`/lazy-core.setup` runs the install of every enabled plugin in one pass. If an earlier `lazycortex-specs` left requests or settings in the old layout, this install leaves them untouched and reports `left-to-migration`. `/lazy-core.setup` then moves them.

The plugin's routines, the apply routine and the upstream schedule, run on the daemon from `lazycortex-core`. Without a daemon, `/lazy-runtime.tick` runs them by hand. The install registers them either way. Neither of them opens a review.

## How setup and checking fit together

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  enablePlugin["Enable the plugin"]
  runInstall["Run /lazy-pilot.install"]
  commitNewFiles["Commit the new files"]
  runAudit["Run /lazy-pilot.audit"]
  reportClean{"Report clean?"}
  flowEnds["Clean report, flow done"]
  namedRepair{"Which repair does the finding name?"}
  installAgain["Run install again"]
  runUpstream["Run upstream-run"]
  fixByHand["Fix by hand"]

  enablePlugin -->|install| runInstall
  runInstall -->|commit| commitNewFiles
  commitNewFiles -->|audit| runAudit
  runAudit -->|report| reportClean
  reportClean -->|clean| flowEnds
  reportClean -->|finding| namedRepair
  namedRepair -->|install again| installAgain
  namedRepair -->|upstream-run| runUpstream
  namedRepair -->|by hand| fixByHand
  installAgain -->|audit again| runAudit
  runUpstream -->|audit again| runAudit
  fixByHand -->|audit again| runAudit

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class enablePlugin entry
  class reportClean,namedRepair guard
  class runInstall,commitNewFiles,runAudit,installAgain,runUpstream,fixByHand action
  class flowEnds success
```

