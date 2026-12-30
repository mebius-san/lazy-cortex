---
chapter_type: block
summary: "Set up the JavaScript checker stack in a repo with one quiet install, and verify it with a read-only audit that names a repair route for every finding."
diagram_spec:
  anchor: "Install and audit at a glance"
  request: "The install-and-audit loop: /lazy-js.install writes rule mirrors, cli wrappers, project config, overlay stubs, scaffold templates, expert registration and node_modules; /lazy-js.audit then runs its checks over the result and each finding routes back to a re-run of the install, a manual fix of a file, or an update of the plugin."
source_skills:
  - lazy-js.install
  - lazy-js.audit
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: c7b0b5b28f6790179677e6f32f6ce8ba1228396ec645ac5d96ca85e0a70e3d0a
code_sha: ea102ce77cfc782391378b6114e830e6b088685449bfe176549e8dfb6dfe5b43
---
# Install and audit the JavaScript tooling

Plain JavaScript with no build step gets its discipline from the tools around it: a format checker, a type check, a linter, a test runner and the rules Claude follows while writing. This block puts all of that into your repo and tells you whether it is still in place. You run `/lazy-js.install` once per repo, and again after every plugin update. You run `/lazy-js.audit` whenever the tooling seems to have stopped working, or whenever you want to know that it has not.

The two skills are a pair. The install writes; the audit only reads. Almost every audit finding ends with the same repair route: run the install again.

## What's in this block

**`/lazy-js.install`** is a quiet, repeatable install. It asks you almost nothing: install scope and JetBrains inspections are worked out for you, and it never touches your `CLAUDE.md`. In one pass it:

- copies the four plugin rules into `.claude/rules/`, so the JavaScript style, documentation-block, test and failing-test rules load in every session;
- plants the `cfg-js`, `chk-js`, `tst-js` and `prf-js` wrappers under `cli/`, together with the locator they use to find the plugin and the shared ESLint and TypeScript base configs, and makes sure `node_modules` is gitignored;
- installs per-user copies of the four wrappers in `~/.local/bin`, so you can type `chk-js` from anywhere inside a repo that has run the install. If `~/.local/bin` is not on your `PATH` the install tells you so; it never edits your shell configuration;
- checks whether a JetBrains `inspect.sh` is present and, only when it is, turns on the `chk-js pch` offline-inspection settings;
- creates `package.json` when you have none, or adds only what is missing to the one you have: the checker tools as `devDependencies`, the Node requirement, and the `lazy-js` settings. It also creates `eslint.config.mjs` and `tsconfig.json` when the project has neither. The exclude lists it writes leave the root `specs/` directory, your spec catalog, out of the checks, while a `specs` directory deeper in the tree is still checked;
- scaffolds four overlay stubs under `docs/guidelines/js/` (coding, documenting, testing and checking guidelines) for your project-specific additions;
- syncs the file templates into `.claude/templates/js/` and registers them, so a new JavaScript file starts from a skeleton instead of from memory;
- records `js.env_source` when your repo ships a recognised environment-bootstrap script, so the runners source it before every check;
- seeds the model tiers of the plugin's agents and registers the `js.code-reviewer` expert, so the review phase can be dispatched by the expert runtime;
- lists `node_modules` among the paths that isolated job worktrees carry over, and brings `node_modules` up to date, both in this checkout and in the checkout your host's daemon runs in.

Nothing you set is overwritten. Files that are copies of plugin sources (rules, wrappers, base configs, templates) are refreshed to match the plugin, because the plugin owns them. Files that are yours (`package.json`, `eslint.config.mjs`, `tsconfig.json`, the overlays, `.gitignore`) only gain what is missing. A checker tool you pinned at another version stays at your version and is reported as kept; a `package.json` that cannot be completed safely is left alone and the install lists the edit for you to make. An exclude list your project already has is not changed by the install. A project set up before the spec catalog was excluded gets the entry when you run `/lazy-core.setup`, which applies the plugin's migration step; that step follows the catalog directory your spec settings name, `specs` by default. If several candidate environment scripts exist, the install asks you which one to record, and that is its only question.

The check-style hook is not part of the install. It registers itself from the plugin's own hook manifest as soon as the plugin is enabled.

**`/lazy-js.audit`** is the read-only counterpart. It runs twenty numbered checks (1 to 11, 14, 16 to 22 and 24) over what the plugin ships and what the install put in place. The numbers 12, 13, 15 and 23 are not used: the audit refuses them as an unknown check rather than running anything. Each check reports `PASS`, `INFO`, `WARN` or `FAIL`, and every finding carries its own repair route. The checks fall into a few groups:

- **The plugin itself.** The shipped artifacts are all present, the references your mirrored rules cite resolve, and the hook manifest is valid.
- **What the install put in your repo.** The rule mirrors match the plugin byte for byte. The `cli/` wrappers and base-config mirrors exist and are current. `package.json` carries the `lazy-js` settings, the checker tools, a stated Node requirement and every seeded checker setting. `eslint.config.mjs` and `tsconfig.json` point at the mirrored bases. The four overlay files exist and open with the expected header. The scaffold templates are registered. `node_modules` is gitignored by a line of its own, spelled `node_modules` or `/node_modules`; a directory-only spelling (`node_modules/` or `/node_modules/`) does not pass, because it leaves the symbolic link a job worktree receives untracked, and the install rewrites it to the slash-less form.
- **Your overlay links.** Check 24 verifies that every `<!-- overrides: <heading> -->` marker in the overlays under `docs/guidelines/js/` names exactly one heading of the canon file that overlay refines. A marker naming a heading the canon lacks or repeats is a `WARN` that names the overlay, its section, the named text and the canon. The check asks `lazycortex-core` to do this, so it also warns when core cannot answer or a file cannot be read.
- **Whether the runners can run.** Node 24 or newer is on `PATH`, and `node_modules` is usable. An absent `node_modules` is fine while `package.json` and npm exist, because the first run creates it. A stale install stamp is only `INFO`, since the runners use any `node_modules` that meets the declared requirements. If `js.env_source` names a script that is not a file, that is a `FAIL`: the runners abort before any check when that happens.
- **Optional extras.** The JetBrains `inspect.sh` is `WARN` when missing, because only `chk-js pch` depends on it. A `lazy-js` mention in your `CLAUDE.md` is a `PASS`, and `INFO` appears only when there is no mention; neither asks you to do anything. The per-user wrappers in `~/.local/bin` never report above `INFO`.
- **Dispatch readiness.** The `js.code-reviewer` expert is registered with current managed fields, every dispatchable agent of the plugin has a model tier, and job worktrees can reach `node_modules`. The job-worktree check merges your tracked settings with the local overlay (`.claude/lazy.settings.local.json`) the way the runtime does, with one exception: the worktree bootstrap command is read from the local overlay alone, because the runtime ignores a value in the tracked file. A bootstrap command that builds `node_modules` but sits only in tracked settings therefore does not count, and the check warns as if there were none.

The audit never writes, never asks and never fixes. A check that crashes or prints nothing is reported as not run, with its stderr, rather than given an invented severity.

## How they work together

On a fresh repo you run `/lazy-js.install`. It prints a ledger of its twelve steps and finishes with one outcome line per step (installed, unchanged, refreshed, merged, and so on), so you can see exactly what changed. Review the written files and commit them. From then on `chk-js all -q` and `tst-js -q` work from the repo root. When you need to know where a program spends its time, `prf-js <script> [arg ...]` runs it under the Node CPU profiler at low priority and prints a summary.

After a plugin update, run `/lazy-js.install` again. Rule mirrors, wrappers, base configs and templates refresh from the new plugin version; your own config stays as it is. It is safe to run at any time and quiet when nothing changed.

When something seems off, run `/lazy-js.audit`. Its report has one line per check in a fixed order, each shaped as the severity, the check's title, what is wrong and the repair route, and it ends with a summary of the form `audit: <verdict> (<n> findings)`, the verdict being the highest severity found. Read the repair route at the end of each line:

- Most routes say to run `/lazy-js.install`. A missing rule, a stale mirror, an absent wrapper, a missing or directory-only `node_modules` `.gitignore` line, an unregistered expert, a missing agent tier and an incomplete `package.json` all go this way.
- Where the job-worktree check warns although your tracked settings carry a bootstrap command that builds `node_modules`, the runtime never reads that tracked value. Re-run `/lazy-js.install`: it lists `node_modules` among the paths job worktrees carry over, which satisfies the check without any bootstrap command. If you want the bootstrap command itself, it has to live in the local overlay, not in the tracked file.
- Where a file of yours cannot be read as expected, for example a `package.json` that is not a JSON object, the route is to fix that file by hand and then re-run the install.
- Where the plugin tree itself is incomplete, the route is `/plugin update lazycortex-js@lazycortex`, then the install.
- Where Node or npm is missing, install them, then run `cfg-js` from an interactive session. In protected mode (`LAZYCORTEX_PROTECTED=1`) nothing installs, so the runners fail on a missing or unusable `node_modules` until you do.
- Where the JetBrains `inspect.sh` is missing, make a WebStorm or PyCharm installation available on the host; no skill in this plugin installs one.
- Where an overlay you edited lost its header, keep your body and restore only the `# Project additions to ...` first line by hand.
- Where an `overrides` marker does not name exactly one canon heading, correct the marker in the overlay by hand. When the canon repeats the heading, include its enclosing headings, written as `A > B`.
- Where the overlay-link check cannot get an answer from `lazycortex-core`, install or enable that plugin, then run `/lazy-js.install`.

The install's own failure modes mirror the audit: an incomplete plugin tree stops Step 1, a read-only rule file blocks the rule mirror until you unlock it, an unusable `package.json` blocks the config steps and the job-worktree link, and a failed `cfg-js` run stops the `node_modules` refresh with its output quoted. If `daemon.run_here` names a checkout that is not on disk, the install reports the daemon's `node_modules` as missing; clone that checkout, or run the daemon-run-here verb from the right one to point the gate at it.

## Where this fits

This block is the entry point for the rest of the plugin. The discipline rules, the runners (`chk-js`, `tst-js`, `cfg-js`, `prf-js`), the writer and reviewer agents, the check-style hook and the file templates all assume the install has run. The plugin builds on `lazycortex-core`: the install relies on core's interpreter resolution from `/lazy-core.install` and on core's scaffold and agent-model machinery, and `/lazy-core.setup` runs this install along with every other enabled plugin's.

## Install and audit at a glance

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  lazyJsInstall["/lazy-js.install"]
  writeArtifacts["Write rule mirrors, cli wrappers, project config, overlay stubs, scaffold templates, expert registration and node_modules"]
  lazyJsAudit["/lazy-js.audit runs its checks over the result"]
  hasFindings{"Findings?"}
  routeFinding{"Which route fixes the finding?"}
  auditClean["Audit clean"]
  rerunInstall["Re-run the install"]
  manualFileFix["Fix the file by hand"]
  updatePlugin["Update the plugin"]

  lazyJsInstall -->|start| writeArtifacts
  writeArtifacts -->|hand over result| lazyJsAudit
  lazyJsAudit -->|report| hasFindings
  hasFindings -->|none| auditClean
  hasFindings -->|some| routeFinding
  routeFinding -->|missing or stale install output| rerunInstall
  routeFinding -->|file edited by hand| manualFileFix
  routeFinding -->|plugin out of date| updatePlugin
  rerunInstall -->|run again| lazyJsInstall
  manualFileFix -->|audit again| lazyJsAudit
  updatePlugin -->|then install again| lazyJsInstall

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class lazyJsInstall entry
  class hasFindings guard
  class routeFinding guard
  class writeArtifacts action
  class lazyJsAudit action
  class rerunInstall action
  class manualFileFix action
  class updatePlugin action
  class auditClean success
```

