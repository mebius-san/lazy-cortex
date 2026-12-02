---
chapter_type: block
summary: Set up markup checking in a project with one re-runnable install, and verify the whole setup with a read-only ten-check audit.
diagram_spec:
  - anchor: "Install sequence"
    request: "The eight ordered steps of /lazy-html.install (rules, cli wrapper and locator, home launcher, overlay stubs, scaffold templates, djLint, agent-model tiers, reviewer expert)."
  - anchor: "Audit checks"
    request: "The read-only /lazy-html.audit with its ten checks, each failing check pointing back to a re-run of install or a plugin update."
source_skills:
  - lazy-html.install
  - lazy-html.audit
  - html_install_phases.py
  - html_audit_checks.py
last_regen: 2026-12-02
source_sha: 56db5207d6853233715997d17008016c5aac1d0e
surface_sha: ac6601c228c9f4fcad832d7c0df09f067cbadd03fe39c445547842085a7fd942
---
# Install and audit the markup checking setup

This block gets markup checking running in a project and tells you when it stops working. `/lazy-html.install` puts every piece in place in one pass, asks you nothing, and is safe to run again after every plugin update. `/lazy-html.audit` is its read-only counterpart: it looks at the same pieces and reports what is missing, stale or broken, with the repair route for each finding. Most routes are "run `/lazy-html.install` again".

## What's in this block

**`/lazy-html.install`** does eight things, always in the same order, and reports one outcome line per step.

1. It mirrors the plugin's two rules, `lazy-html.style` and `lazy-html.comments`, into `.claude/rules/`, so Claude loads them whenever it touches a page, template or stylesheet.
2. It deploys the `chk-html` wrapper and the plugin locator it runs into `cli/`. The wrapper finds the active plugin install each time it runs, so it keeps working after a plugin update. It carries no exec bit; you run it as `bash ./cli/chk-html`.
3. It installs the `chk-html` launcher into `~/.local/bin`, so you can type `chk-html` anywhere inside the project. The launcher walks up from the current directory to the nearest `cli/chk-html`. If `~/.local/bin` is not on your `PATH`, the step reports a path warning. It never edits your shell startup files.
4. It scaffolds two overlay stubs, `markup_guidelines.md` and `css_guidelines.md`, under `docs/guidelines/html/`. These are where your project adds its own rules to the canon. A stub that already exists is never touched, whatever it holds.
5. It syncs the file templates into `.claude/templates/html/` and registers them, so a new page, Jinja template, fragment or stylesheet starts from the canon's skeleton.
6. It makes the djLint version the plugin pins a program on `PATH`. If none is there and `uv` is available, it installs it with `uv tool install`. In protected mode it installs nothing and only reports.
7. It seeds the model tiers for the plugin's agents, so the reviewer and the two knowledge-block writers resolve a model.
8. It registers the reviewer as the expert `html.code-reviewer`, so the review phase can be dispatched from the expert runtime as well as from the checker.

Everything the plugin owns (rules, wrapper, locator, launcher, templates) is compared byte for byte: absent files are installed, identical files are left alone, different files are overwritten from the shipped copy. Each write is read back before it counts. Files that are yours stay yours: overlays are never overwritten, and in `lazy.settings.json` the install adds the reviewer entry and keeps only its `agent` and `aspects` fields current. Every other field and section stays as you recorded it.

**`/lazy-html.audit`** runs ten read-only checks and prints one line per check with its severity (`PASS`, `INFO`, `WARN` or `FAIL`), its message and its repair route. It ends with a summary line whose verdict is the highest severity present, counting `INFO` as `PASS`.

1. Rule mirror integrity: both rules are in `.claude/rules/` and identical to the shipped ones.
2. References resolve: every `lazy-html.*` file the mirrored rules name is shipped by the plugin.
3. Artifacts present: the plugin tree carries every file the surface needs (manifest, rules, references, agents, hook, checker scripts, templates, skills, help command).
4. Wrappers deployed: `cli/chk-html`, `cli/lazy_html_locator.py` and the home launcher exist and match the shipped copies.
5. Overlay stub headers: each overlay opens with its `Project additions to` header.
6. Scaffold registry entries: the scaffold rule lists every template the plugin declares under the `lazycortex-html` key, and each template file is in place.
7. djLint installed: a `djlint` at the pinned version is on `PATH`.
8. Checker settings valid: the `html` section of `.claude/lazy.settings.json` reads the way the checker reads it. A missing file, section or key is valid and means the default.
9. Edit hook manifest: the plugin's `hooks/hooks.json` parses and declares the `PostToolUse` hook that checks an edited file. The hook registers itself when the plugin is enabled, so there is nothing to verify in your project.
10. Reviewer expert registered: the settings register `html.code-reviewer` and its agent is one the plugin ships.

## How they work together

On a fresh project you run `/lazy-html.install` once and then `/lazy-html.audit` to confirm. After a plugin update you run the install again, because an update can add rules, templates or checks the project does not have yet; the audit will tell you which pieces went stale if you would rather look first.

When the audit reports something, the repair route is on the same line. The common ones:

- A rule, wrapper, locator, launcher, overlay stub, scaffold entry or expert entry is missing or stale: run `/lazy-html.install`. It restores exactly that piece and leaves the rest alone.
- The plugin tree itself is incomplete or its hook manifest is broken (checks 3 and 9): run `/plugin update lazycortex-html@lazycortex`. Re-running install cannot fix a damaged plugin tree.
- Check 7 says only `INFO`: no pinned `djlint` is on `PATH`, but the checker's `djl` phase still runs it through `uvx`, which fetches it on demand. Run the install to get a local copy, and put the directory that `uv tool dir --bin` prints on `PATH`.
- Check 7 says `WARN`: neither a pinned `djlint` nor `uvx` is reachable, so the `djl` phase stops while the `hcf` phase keeps working. Install `uv`, then run the install again.
- Check 8 says `FAIL`: the message names the key in the `html` settings that the checker refuses (a list that is not a list of strings, an unknown language, a line length that is not a positive integer). The checker exits with an error on every run until that key is corrected.
- An overlay cannot be read as text, or its header was changed (check 5): the overlay holds your own additions, so the audit never routes it through the install. Fix the file yourself; for a changed header, restore the `Project additions to` line and keep the body.

A `FAIL` in the audit is a finding, not a crash. A check that cannot read a file reports a `FAIL` naming that file and its route. If an audit command itself exits with an error, that means a wrong command line or the check crashing, so look at its error output and run that check again before judging the setup.

Install failures have their own routes:

- A missing file under `rules/` in step 1 means the plugin tree is incomplete: run `/plugin update lazycortex-html@lazycortex`, then install again.
- Step 2 reporting `failed` means `cli/` or a file in it is not writable: fix the permissions and run again.
- Step 5 ending with an error means a template under `.claude/templates/html/` is write-protected: unlock it and run again.
- Step 7 answering that there are no entries means the core tier table lists no agent of this plugin yet: update `lazycortex-core` and run again.
- Step 8 reporting a failure means `.claude/lazy.settings.json` is not valid JSON, or its `experts` section is not an object. The install leaves such a file byte for byte as it was; repair it, then run again.

## Where this fits

The install and audit are the entry point to every other block of the plugin. The rules it mirrors are the discipline block, the wrapper and launcher run the checkers block, the hook works without an install step, and the reviewer it registers is the one the agents block describes. The templates it syncs are the scaffold block, and the overlay stubs it scaffolds are where the overlay block's project additions live.

The plugin depends on `lazycortex-core`: scaffold registration, model-tier seeding and the expert runtime come from there. If `/lazy-core.setup` is how you set up your plugins, it runs this plugin's install in its ordered pass, and you do not need to invoke it by hand. For a cross-plugin health check, `/lazy-core.doctor` delegates to this audit.

## Install and audit flow

### Install sequence

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  installRules["1. Rules"]
  installCliWrapperLocator["2. Cli wrapper and locator"]
  installHomeLauncher["3. Home launcher"]
  installOverlayStubs["4. Overlay stubs"]
  installScaffoldTemplates["5. Scaffold templates"]
  installDjLint["6. djLint"]
  installAgentModelTiers["7. Agent-model tiers"]
  installReviewerExpert["8. Reviewer expert"]

  installRules -->|next| installCliWrapperLocator
  installCliWrapperLocator -->|next| installHomeLauncher
  installHomeLauncher -->|next| installOverlayStubs
  installOverlayStubs -->|next| installScaffoldTemplates
  installScaffoldTemplates -->|next| installDjLint
  installDjLint -->|next| installAgentModelTiers
  installAgentModelTiers -->|next| installReviewerExpert

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class installRules entry
  class installCliWrapperLocator action
  class installHomeLauncher action
  class installOverlayStubs action
  class installScaffoldTemplates action
  class installDjLint action
  class installAgentModelTiers action
  class installReviewerExpert success
```

### Audit checks

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  operatorRunsAudit["/lazy-html.audit (read-only)"]
  runTenChecks["Run the ten checks"]
  anyCheckFailed{"Any check failed?"}
  reportFailingChecks["Report each failing check"]
  pointToRepair["Point back to re-run of install or a plugin update"]
  auditClean["Done: all ten checks pass"]

  operatorRunsAudit -->|start| runTenChecks
  runTenChecks -->|collect results| anyCheckFailed
  anyCheckFailed -->|yes| reportFailingChecks
  anyCheckFailed -->|no| auditClean
  reportFailingChecks -->|name repair route| pointToRepair

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class operatorRunsAudit entry
  class runTenChecks action
  class anyCheckFailed guard
  class reportFailingChecks action
  class pointToRepair error
  class auditClean success
```
