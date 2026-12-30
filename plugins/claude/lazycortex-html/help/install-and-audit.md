---
chapter_type: block
summary: "Set up markup checking in a project with one re-runnable nine-step install, and verify the whole setup with a read-only fourteen-check audit."
diagram_spec:
  - anchor: "Install sequence"
    request: "The nine ordered steps of /lazy-html.install (rules, cli wrapper and locator, home launcher, overlay stubs, scaffold templates, djLint, agent-model tiers, reviewer expert, project.toml checker table)."
  - anchor: "Audit checks"
    request: "The read-only /lazy-html.audit with its fourteen checks; each failing check names its repair route: re-run install, update the plugin, install or enable lazycortex-core, or fix a file by hand."
source_skills:
  - lazy-html.install
  - lazy-html.audit
  - html_install_phases.py
  - html_audit_checks.py
last_regen: 2026-12-30
source_sha: d0aad815c4a48db1596691caaf9e2439b8f7535f
surface_sha: 4575e126ca587618d8bf1afd77b5bed8f767fccab83c217db9166d5ddfba7040
code_sha: 95914551651170f78da923f0920b14f32d421974af267fa1dda6f1fc5a77d8f1
---
# Install and audit the markup checking setup

This block gets markup checking running in a project and tells you when it stops working. `/lazy-html.install` puts every piece in place in one pass, asks you nothing, never touches `CLAUDE.md`, and is safe to run again after every plugin update. `/lazy-html.audit` is its read-only counterpart: it looks at the same pieces and reports what is missing, stale or broken, with the repair route for each finding. Most routes are "run `/lazy-html.install` again".

## What's in this block

**`/lazy-html.install`** does nine things, always in the same order, and reports one outcome line per step. A step that has nothing to do still reports an outcome word such as `unchanged`.

1. It mirrors the plugin's two rules, `lazy-html.style` and `lazy-html.comments`, into `.claude/rules/`, so Claude loads them whenever it touches a page, template or stylesheet.
2. It deploys the `chk-html` wrapper and the plugin locator it runs into `cli/`. The wrapper finds the active plugin install each time it runs, so it keeps working after a plugin update. It carries no exec bit; you run it as `bash ./cli/chk-html`.
3. It installs the `chk-html` launcher into `~/.local/bin`, so you can type `chk-html` anywhere inside the project. The launcher walks up from the current directory to the nearest `cli/chk-html`. It is the only file the plugin marks executable, because it lives outside every repository. If `~/.local/bin` is not on your `PATH`, the step reports a path warning. It never edits your shell startup files.
4. It scaffolds two overlay stubs, `markup_guidelines.md` and `css_guidelines.md`, under `docs/guidelines/html/`. These are where your project adds its own rules to the canon. A stub that already exists is never touched, whatever it holds.
5. It syncs the file templates into `.claude/templates/html/` and registers them, so a new page, Jinja template, fragment or stylesheet starts from the canon's skeleton.
6. It makes the djLint version the plugin pins a program on `PATH`. If none is there and `uv` is available, it installs it with `uv tool install`. In protected mode it installs nothing and only reports.
7. It seeds the model tiers for the plugin's agents, so each of them resolves a model.
8. It registers the reviewer as the expert `html.code-reviewer`, so the review phase can be dispatched from the expert runtime as well as from the checker.
9. It completes the `[html.hcf]` table of `project.toml`, which is where `chk-html` reads its settings. It creates the file when it is absent and adds every key of the shipped defaults that the table lacks. A newly added `exclude` key holds `["specs/**"]`, so `chk-html` leaves the spec catalog in the project root out when it walks a directory. A `specs` directory deeper in the tree is still checked, and so is any file you name on the command line. A value already there, every other table and every comment stay as they are.

Everything the plugin owns (rules, wrapper, locator, launcher, templates) is compared byte for byte: absent files are installed, identical files are left alone, different files are overwritten from the shipped copy. Each write is read back before it counts. Files that are yours stay yours: overlays are never overwritten; in `lazy.settings.json` the install adds the reviewer entry and keeps only its `agent` and `aspects` fields current, and every other field and section stays as you recorded it; in `project.toml` it only adds missing keys of `[html.hcf]`.

**`/lazy-html.audit`** runs fourteen read-only checks and prints one line per check with its severity (`PASS`, `INFO`, `WARN` or `FAIL`), its message and its repair route. The numbers have gaps (1, 2, 3, 4, 7, 8, 10, 12, 16, 17, 21, 22, 23, 24) because a check shared with the other language plugins keeps the number it has in all of them. The report ends with a summary line whose verdict is the highest severity present, counting `INFO` as `PASS`.

1. Check 1, rule mirror integrity: both rules are in `.claude/rules/` and identical to the shipped ones.
2. Check 2, references resolve: every `lazy-html.*` file the mirrored rules name is shipped by the plugin.
3. Check 3, artifacts present: the plugin tree carries every file the surface needs (manifest, rules, references, agents, hook, checker scripts, wrapper and file templates).
4. Check 4, wrappers deployed: `cli/chk-html` exists, opens with a shebang and has no unfilled placeholder, and `cli/cortex/lazy_html_locator.py` matches the shipped copy.
5. Check 7, overlay stub headers: each overlay opens with its `Project additions to` header.
6. Check 8, scaffold registry entries: the project's scaffold registry file, `.claude/scaffold.registry.json`, read through the core plugin's `scaffold list` verb, carries the `lazycortex-html` key and every template the plugin declares under it, and each template file is in place under `.claude/templates/html/`. An entry under another plugin's key does not count.
7. Check 10, edit hook manifest: the plugin's `hooks/hooks.json` parses and declares the `PostToolUse` hook that checks an edited file. The hook registers itself when the plugin is enabled, so there is nothing to verify in your project.
8. Check 12, djLint installed: a `djlint` at the pinned version is on `PATH`.
9. Check 16, reviewer expert registered: the settings register `html.code-reviewer`, and its `agent` and `aspects` fields hold what the plugin ships. Your other fields on that entry are not judged.
10. Check 17, agent model tiers: every agent of the plugin that your repository can dispatch has a model tier.
11. Check 21, seeded checker settings present: the `[html.hcf]` table of `project.toml` carries every key the install seeds. Only presence is checked; the values are yours.
12. Check 22, per-user command wrappers: the `~/.local/bin/chk-html` launcher is present, current and executable. It belongs to one user and the project's own `cli/` wrapper works without it, so this check never reports above `INFO`.
13. Check 23, checker settings valid: the `[html.hcf]` table reads the way the checker reads it. A missing file, table or key is valid and means the default.
14. Check 24, overlay links: every `<!-- overrides: <heading> -->` marker in your overlays under `docs/guidelines/html/` names exactly one heading of the canon file that the overlay refines. A job then receives your text together with the canon text it changes. The check asks the core plugin's `guidelines-overlay-check` verb. An overlay that does not exist is not a finding here.

## How they work together

On a fresh project you run `/lazy-html.install` once and then `/lazy-html.audit` to confirm. After a plugin update you run the install again, because an update can add rules, templates, settings keys or checks the project does not have yet; the audit will tell you which pieces went stale if you would rather look first.

A re-run of install does not change an `exclude` list you already have. If your project was set up before the spec catalog was excluded by default, run `/lazy-core.setup` after updating the plugin. Its migration step appends the catalog to the list and keeps your other entries, comments and layout. The catalog is the directory that `spec.vault_root` in `.claude/lazy.settings.json` names, or `specs` when it names none. If the list cannot be extended in place, the step names the entry for you to add by hand and stays owed until you do.

When the audit reports something, the repair route is on the same line. The common ones:

- A rule, wrapper, locator, overlay stub, scaffold entry, expert entry, model tier or seeded checker key is missing or stale: run `/lazy-html.install`. It restores exactly that piece and leaves the rest alone.
- The plugin tree itself is incomplete or its hook manifest is broken (checks 3 and 10): run `/plugin update lazycortex-html@lazycortex`. Re-running install cannot fix a damaged plugin tree. The same goes for a plugin defaults file the audit cannot read (check 21).
- Check 12 says only `INFO`: no pinned `djlint` is on `PATH`, but the checker's `djl` phase still runs it through `uvx`, which fetches it on demand. Run the install to get a local copy, and put the directory that `uv tool dir --bin` prints on `PATH`.
- Check 12 says `WARN`: neither a pinned `djlint` nor `uvx` is reachable, so the `djl` phase stops while the `hcf` phase keeps working. Install `uv`, then run the install again.
- Check 17 says it cannot reach the core tier lookup: install or enable `lazycortex-core`, then run `/lazy-html.install`.
- Check 22 says `INFO`: the home launcher is missing, different or not executable. No action is needed; `/lazy-html.install` deploys it if you want it.
- Check 23 says `FAIL`: the message names the key in `[html.hcf]` that the checker refuses (a list that is not a list of strings, an unknown language, a line length that is not a positive integer). The checker exits with an error on every run until that key is corrected in `project.toml`. A `project.toml` that cannot be read as TOML needs the same hand fix (check 21).
- An overlay cannot be read as text, or its header was changed (check 7): the overlay holds your own additions, so the audit never routes it through the install. Fix the file yourself; for a changed header, restore the `Project additions to` line and keep the body. An untouched stub left by an earlier install is brought up to date by `/lazy-core.migrate`.
- Check 8 says `WARN` that the registry file, the `lazycortex-html` key, a template entry or a template file is missing: run `/lazy-html.install`.
- Check 8 says `WARN` that the core plugin cannot answer the `scaffold list` verb: install or enable `lazycortex-core`, then run `/lazy-html.install`.
- Check 8 says `FAIL` that the scaffold registry file cannot be read as a registry: the file holds your own entries, so fix it by hand. If the plugin's own list of templates cannot be read, run `/plugin update lazycortex-html@lazycortex`.
- Check 24 says `WARN` that a marker does not name exactly one canon heading: the message names the overlay, its section, the named text and the canon. Fix the marker in the overlay by hand. When the canon repeats the heading, write it with its enclosing headings as `A > B`.
- Check 24 says `WARN` that not every link could be checked: a file or the plugin's manifest could not be used. Fix the file by hand when it is your project's, otherwise run `/plugin update lazycortex-html@lazycortex`.
- Check 24 says `WARN` that it cannot ask the core plugin: install or enable `lazycortex-core`, then run `/lazy-html.install`.

A `FAIL` in the audit is a finding, not a crash. A check that cannot read a file reports a finding naming that file and its route. If an audit command itself exits with an error, that means a wrong command line or the check crashing, so look at its error output and run that check again before judging the setup.

Install failures have their own routes:

- Any step exiting with code 2 and naming the path it was given means the install refused the project root: the path was relative, does not exist, is a subdirectory of a checkout rather than its root, or lies outside a git repository and the call did not carry `--outside-git`. Nothing was written. Resolve the root again (the checkout's top-level directory, or the working directory with a warning when the project is outside git) and run `/lazy-html.install` again.
- A missing file under `rules/` in step 1 means the plugin tree is incomplete: run `/plugin update lazycortex-html@lazycortex`, then install again.
- Step 2 reporting `failed` means `cli/` or a file in it is not writable: fix the permissions and run again.
- Step 3 reporting a path warning means `~/.local/bin` is not on `PATH`: add it in your shell profile. `bash ./cli/chk-html` works meanwhile.
- Step 5 ending with an error means a template under `.claude/templates/html/` is write-protected: unlock it and run again.
- Step 6 reporting that djLint runs through `uvx` after an install attempt means the directory `uv` installs tools into is not on `PATH`: add the directory that `uv tool dir --bin` prints and run again. Step 6 reporting it missing means neither a pinned `djlint` nor `uv` is available: install `uv` and run again; the `hcf` phase works without djLint.
- Step 7 answering that there are no entries means the core tier table lists no agent of this plugin yet: update `lazycortex-core` and run again.
- Step 8 reporting a failure means `.claude/lazy.settings.json` is not valid JSON, or its `experts` section is not an object. The install leaves such a file byte for byte as it was; repair it, then run again.
- Step 9 reporting a manual edit means `project.toml` does not parse, or defines `html` or `html.hcf` as an inline table or a plain value, where a key cannot be added safely. Nothing is written; make the edit the note names and run again.

## Where this fits

The install and audit are the entry point to every other block of the plugin. The rules it mirrors are the discipline block, the wrapper and launcher run the checkers block, the hook works without an install step, and the reviewer it registers is the one the agents block describes. The templates it syncs are the scaffold block, and the overlay stubs it scaffolds are where the overlay block's project additions live.

The plugin depends on `lazycortex-core`: scaffold registration, model-tier seeding and the expert runtime come from there. If `/lazy-core.setup` is how you set up your plugins, it runs this plugin's install in its ordered pass, and you do not need to invoke it by hand. For a cross-plugin health check, `/lazy-core.doctor` delegates to this audit.

## Install and audit flow

### Install sequence

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  rules["1. Rules"]
  cliWrapperAndLocator["2. Cli wrapper and locator"]
  homeLauncher["3. Home launcher"]
  overlayStubs["4. Overlay stubs"]
  scaffoldTemplates["5. Scaffold templates"]
  djLint["6. djLint"]
  agentModelTiers["7. Agent-model tiers"]
  reviewerExpert["8. Reviewer expert"]
  projectTomlCheckerTable["9. project.toml checker table"]

  rules -->|next| cliWrapperAndLocator
  cliWrapperAndLocator -->|next| homeLauncher
  homeLauncher -->|next| overlayStubs
  overlayStubs -->|next| scaffoldTemplates
  scaffoldTemplates -->|next| djLint
  djLint -->|next| agentModelTiers
  agentModelTiers -->|next| reviewerExpert
  reviewerExpert -->|next| projectTomlCheckerTable

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class rules entry
  class cliWrapperAndLocator action
  class homeLauncher action
  class overlayStubs action
  class scaffoldTemplates action
  class djLint action
  class agentModelTiers action
  class reviewerExpert action
  class projectTomlCheckerTable success
```

### Audit checks

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runAudit["Run read-only /lazy-html.audit"]
  runChecks["Run fourteen checks"]
  checkFails{"Check needs repair?"}
  reportClean["Report severity, no repair"]
  repairRoute{"Which repair route?"}
  rerunInstall["Re-run /lazy-html.install"]
  updatePlugin["Update or reinstall lazycortex-html plugin"]
  enableCore["Install or enable lazycortex-core"]
  fixByHand["Fix a file by hand"]

  runAudit -->|start| runChecks
  runChecks -->|judge each check| checkFails
  checkFails -->|no| reportClean
  checkFails -->|yes| repairRoute
  repairRoute -->|consumer setup missing or stale| rerunInstall
  repairRoute -->|plugin tree broken| updatePlugin
  repairRoute -->|core plugin cannot answer| enableCore
  repairRoute -->|operator file invalid| fixByHand
  enableCore -->|then| rerunInstall

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class runAudit entry
  class checkFails,repairRoute guard
  class runChecks,rerunInstall,updatePlugin,enableCore,fixByHand action
  class reportClean success
```
