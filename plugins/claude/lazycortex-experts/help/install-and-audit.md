---
chapter_type: block
summary: Bootstrap lazycortex-experts via a synced rule, seeded tiers and composed experts, then verify with the plugin's own read-only audit skill.
last_regen: 2026-12-09
no_diagram: true
source_skills:
  - lazy-experts.install
  - lazy-experts.audit
source_sha: 1063fa671a7f685eb838aef30f3c32a755108965
surface_sha: f87814649b175ed82c32f7827340425be190b46695af21c80000e3cb0fdabacc
---
# Installing and auditing lazycortex-experts

`lazycortex-experts` ships generic agents spanning the development lifecycle plus fiction, documentation, and editing, together with a set of domain aspects (one per product class) and cross-cutting aspects that compose expertise onto those agents. Before the expert runtime in `lazycortex-core` can route jobs to them, three things must land in your project: the rule the plugin ships, the agent-model tier for each generic agent (so dispatch knows which Claude tier to use), and a composed expert entry for every class and role pair the plugin's role table prescribes (so each specialist is addressable by name with the right aspect stack). `/lazy-experts.install` handles all three in a single idempotent run, and `/lazy-experts.audit` is the plugin's own read-only counterpart: it verifies that the shipped roles and aspects still resolve and that your seeded entries still point at real files and carry only the aspects their role composes, without ever writing anything.

## When you'd use this

- You've just enabled `lazycortex-experts` from the marketplace and want your chosen domain classes fully composed and ready to use.
- You've updated the plugin and a new release shipped additional domain aspects, revised tier entries, a new role agent, or a newly-managed field. Re-running install picks up everything new without disturbing your existing config.
- You're setting up a fresh project-scoped environment and want agent-model tiers and expert entries isolated from your global config.
- Dispatching an expert fails in a way that smells like config (a job aborts saying the agent ref does not resolve, a role the table prescribes turns out to have no entry) and you want to know exactly what's wrong before re-running install.
- You want a periodic sanity check that your composed experts still match what the plugin actually ships, without risking any write to `lazy.settings.json`.

## How it fits together

Run `/lazy-experts.install`. The skill works through seven ordered steps and its closing report carries one outcome line per step: detect install scope, determine target paths and sync the rule, determine expert classes, seed agent models, seed expert entries, check system experts, verify and report. Experts and tiers are dispatch-routing config used by interactive flows (spec, review, direct expert dispatch) as well as the daemon, so nothing here is gated on the daemon being enabled.

**Scope.** The skill first checks that `lazycortex-experts@lazycortex` is installed on this machine. If it is not, it stops and tells you to add it to `enabledPlugins` in your `settings.json` and run `/plugin install lazycortex/lazycortex-experts`. Otherwise it detects whether the plugin is enabled at project scope or user (global) scope and targets the matching `lazy.settings.json`: `<repo-root>/.claude/lazy.settings.json` for project scope, `~/.claude/lazy.settings.json` for user scope. The scope follows where the plugin is actually enabled, not where `/plugin install` last ran. A plugin enabled per project wins even when its install record says user scope, and when both scopes enable it the skill targets project scope without asking. A run started on behalf of another repository (an automated rollout passing `repo=<path>`) targets that repository, not the one the session happens to sit in.

**Syncing the rule.** The plugin ships a rule, `lazy-experts.expert-writing`, that states what belongs in an aspect and why a role gets the aspects it does. Install copies it into the rules directory of the chosen scope (`~/.claude/rules/` or `<repo-root>/.claude/rules/`). These files are install-managed mirrors owned by the plugin: a missing one is installed, an identical one is left alone, and a differing one is overwritten from the shipped source with no question. A mirror whose source no longer ships is reported as `kept-orphan` and stays in place. If you want different rule content, write a rule of your own instead of editing the mirror. Files outside the `lazy-experts` namespace are never touched.

**Seeding agent-model tiers.** The skill seeds the `agent_models` entries for every `lazycortex-experts:` agent in the tier table that `lazycortex-core` ships, one entry per generic agent. For each one it compares what is already in your `lazy.settings.json`:

- If the entry is **absent**, it adds it (`added`).
- If the entry is **already there and identical**, it leaves it untouched (`unchanged`).
- If the entry is **different from the default** (meaning you've customised it), it leaves your value in place and reports `kept-local` so you can see the divergence.

The report folds in the tier table the seed read and one line per agent. If `lazycortex-core` isn't installed at all, the tier table can't be found, the seed answers `sot-missing`, and the skill stops rather than falling back to hardcoded values. Install `lazycortex-core` first (`/plugin install lazycortex/lazycortex-core`), then re-run.

**Choosing classes.** A class is a product domain the plugin ships an aspect for. On a fresh project, with no domain-class experts yet (including one that so far holds only system experts seeded by sibling plugins), the skill asks which classes to register. It offers one option per domain aspect the plugin ships and prints the context of the question first. The set is sticky: on every later run the skill never re-asks. It derives the class set from the domain entries already in your `experts` section and completes exactly those classes, never dragging in a class you didn't choose. Entries seeded by sibling plugins, and entries of the shared project-wide domain described below, never count toward the class decision.

**Seeding composed experts follows the role table.** The plugin ships a role table, and install seeds from it rather than from a list baked into the skill, so a role added in a new release is picked up on the next run. The table gives each role a kind, the agent it runs, whether it takes the class's product aspect, and its own aspects in order:

- A **technical class** seeds every role of kind `technical`; a **fiction class** seeds every role of kind `fiction`. Neither crosses to the other kind, so a technical document never gets a literary editor and a scene never gets the technical writing canon.
- A role of kind `common` is seeded **once for the whole project** under a shared domain, whatever the class set, because its input is shared by every product (for example `common.interpreter`). It carries no product aspect.
- Every other expert key is `<domain>.<role>`, where the domain is the one the table assigns to the class (the `game-dev` class registers under `game`, for instance). The entry's aspects are the class's product aspect when the role takes one, followed by the role's own aspects in the table's order. An aspect the table does not give a role is never added.
- The `agent` is the one the table names for the role. Two roles run an agent of another basename (`data-writer` runs the data implementer agent, and `system-designer` runs the designer agent), each still seeded as a separate, independently addressable expert.
- The expert's git identity is deterministic, never your own: the name is the expert key with `.` and `-` replaced by spaces and title-cased, and the email is `<expert-key>@bot.invalid`, so commits attributed to an expert are visibly distinct from yours.

An entry has this shape (the aspect list comes from the role table):

```jsonc
"<expert-key>": {
  "agent": "<the role's agent ref>",
  "aspects": [
    "lazycortex-experts:lazy-experts.<class>-aspect",   // only when the role takes the product aspect
    "<the role's own aspects, in the table's order>"
  ],
  "git_author": {
    "name": "<Title Case Name>",
    "email": "<expert-key>@bot.invalid"
  },
  "workspace": "branch",        // developer, data-writer, docs-writer, debugger only
  "can_commit_in_repo": true    // writing roles only
}
```

**`workspace: "branch"` marks the roles that change code or data and commit it themselves.** `developer`, `data-writer`, `docs-writer`, and `debugger` are seeded with `workspace: "branch"`, so their work runs on a job-scoped branch. Every other role stays on the implicit main workspace, which is expressed by leaving the field out; the literal `"main"` is never written. The `researcher` and the `tester` are deliberately excluded: the researcher's only product is a catalog document and the tester's only product is its report, and both travel back through the job's `result/`, so an isolated branch they never commit to would fail the runtime's own branch rule. The companion `merge` field is never seeded either, because it defaults to `ask`, which is the right pairing for an isolated workspace.

**`can_commit_in_repo` marks which roles may land their own work in the tracked tree.** Every writing role (`designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `researcher`, `debugger`) is seeded with `can_commit_in_repo: true`. `interpreter`, `tester`, `reviewer`, `editor`, `fiction-writer`, and `fiction-editor` never get the flag: they deliver through the document they were handed, through findings without editing at all (`reviewer`), or, for `tester`, through a report returned in the job's `result/`. A document or attachment bound for the spec catalog goes back through `result/` for the collector to place whatever the flag says; the flag matters for what lands outside the catalog, such as code, data, and product documentation committed on the job's branch. Without it the runtime adds a no-commit clause to the expert's spawn prompt, so that branch work never lands.

**What a re-run does to entries you already have.** Expert entries are only written when absent. An existing entry keeps every field you own, its `aspects` included: install never edits the aspects of an entry that exists, and an aspect an older install seeded that the role no longer composes is removed by the plugin's migration step, which `/lazy-core.setup` runs after the install chain. Three things are treated as completion of a gap rather than an override:

- **A missing `can_commit_in_repo` key on a writing-role entry is set to `true`.** An explicit `false` is your choice and is left alone.
- **A missing `workspace` key on a `developer`, `data-writer`, `docs-writer`, or `debugger` entry is backfilled to `"branch"`** and reported `refreshed`. An explicit `"main"` is a deliberate opt-out and is never touched. A `researcher` or `tester` entry left over from before this split, still carrying `workspace: "branch"`, is handled in reverse: the key is removed and the entry reported `refreshed`.
- **The session limits on every `developer` entry are seeded on every run** (described next).

**Session limits on every `developer` entry.** After the entry pass, every run seeds two limits on each `developer` expert, whether the entry was just created or already existed: `max_budget_usd: 57` and `timeout_sec: 7200` (two hours). Each limit is reported on the entry's outcome line as `added` (the key was absent), `refreshed` (it still held an earlier seeded value and was brought current), or `kept-local` (you set your own number, which stays); a limit that already matches produces no note. So a `developer` entry you never touched converges on the current seed after a re-run, while a number you chose is never overwritten. No other role gets these limits. To pick different limits, set them on the entry yourself; the next install run keeps them. If seeding one limit fails, the entry's line names the error and the run carries on with the rest.

**A common role waits for its migration.** Older installs seeded a role of kind `common` once per class. When your `experts` section still holds such an entry under a product domain, install does not seed the shared one beside it; it reports `pending-migration: <common-domain>.<role>`, because the plugin's migration step builds the shared entry from the per-class one so your edits to it survive.

**Checking system-expert completeness.** Separately from the classes you compose yourself, several sibling plugins register their own "system experts" through their own install skills. Each plugin declares the expert keys its install seeds in a `provides_experts` array in its `.claude-plugin/plugin.json`, and `/lazy-experts.install` builds its registry at run time from the plugins this repo enables, as the setup chain's own discovery step reports them from your project's `settings.json` and `settings.local.json`. A plugin update that adds a new system expert is therefore picked up without this skill needing an edit. Examples are `wiki.curator`, `review.doc_doctor`, `spec.coordinator`, and `runtime.doctor`. `/lazy-experts.install` never seeds any of these (the owning plugin's own install is the sole writer), but for every enabled plugin it checks whether each declared key is present and reports a missing one with the plugin's own install skill as the fix. A plugin that is enabled but has no sources on this machine is reported as `skipped` and contributes no keys; a plugin your repo doesn't enable is left out entirely, even if it was installed once for this repo. A system entry in your `experts` section that no enabled plugin's manifest declares is listed as `unknown`, which is informational only and a legitimate leftover when you removed or disabled the plugin that seeded it. A plugin that declares no system experts is a valid answer, not a finding.

**Verifying.** After seeding, the skill reads each written section back to confirm it parses and holds the `lazycortex-experts:*` tier entries and every expert key the role table prescribes for your class set. For each seeded expert it also verifies that every aspect ref the role gives it resolves to a real reference file (a `lazycortex-core` aspect under that plugin, everything else under this one) and that the `agent` ref resolves to an actual agent file in the plugin, catching a stale or mistyped reference before you ever dispatch a job against it.

**An unresolved agent ref can be deferred rather than failed.** `/lazy-core.setup` runs a plugin's migration steps after the install chain, and one of those steps may be exactly what rewrites a retired agent ref. So when a ref does not resolve, install checks whether this plugin still has an applicable migration step that writes `.claude/lazy.settings.json`. If one exists, the ref is not a verify failure: the report carries a `pending-migration: <expert-key> (agent <ref>; steps <step-name>)` line for each such entry, and the run's overall outcome is `verified-pending-migration` instead of `verified`. Nothing is seeded or changed for that entry; the migration step does the rewrite when it runs. If no such step is pending, the same ref stays a hard `verify-failed: agent-ref-unresolved <expert-key>`. After the migration has run, re-run `/lazy-experts.audit`: a ref that still does not resolve then is a real problem.

**Checking it afterwards.** `/lazy-experts.audit` is the read-only counterpart. It never seeds, edits, or removes anything in `lazy.settings.json`, never asks a question, and only reports. Run it any time you want to confirm your composition is still sound, whether or not you've made hand edits since the last install. It works through four phases (resolve the plugin root and settings, check the shipped surface, check your seeded entries, render the report) and runs two passes:

- **The shipped surface.** Every role the role table lists resolves to a real agent file under the plugin's `agents/` directory, and every aspect the table assigns (each class's product aspect and every aspect a role carries) resolves to a real reference file. A gap here means the plugin cache itself is incomplete, not your settings, so the fix is `/plugin update lazycortex-experts@lazycortex`, not a re-run of install.
- **Your seeded expert entries.** Every composed (domain) entry in `experts` is judged against the same role table install seeds from, so the audit cannot drift from the seeder it verifies. Five checks run per entry:
  - the `agent` ref resolves to an agent file this plugin ships;
  - every `lazycortex-experts:` aspect ref resolves to a reference file (refs naming another plugin are that plugin's to verify);
  - the entry carries no shipped aspect its role does not compose, counting the plugin's own aspects and the memory persona aspect. An aspect of your project or another plugin is yours and is never a finding, and an aspect the role composes but the entry lacks is your choice and is never a finding either;
  - the install-managed keys are present: a writing-role entry with no `can_commit_in_repo` at all, or one of the four isolated roles with no `workspace` at all. An explicit `false` or an explicit `"main"` is your choice and passes;
  - a role registered once per project has a single entry under the shared domain, not one per class.

  System entries seeded by sibling plugins are listed as `INFO system-entry` but never judged; that's the owning plugin's business.

If the plugin's own root can't be resolved, the audit reports `FAIL plugin-root-unresolved` (fix: `/plugin install lazycortex/lazycortex-experts`) and stops. If the role table can't be read it reports `FAIL table-unreadable` and stops. If your project has no `experts` entries yet, it reports `INFO no-experts-configured`, checks the shipped surface alone, and points you at `/lazy-experts.install` to seed the class set. `INFO persona-aspect-unresolved` appears instead of a failure when `lazycortex-core` isn't installed at this scope.

Each finding comes back as `PASS`, `WARN`, `FAIL`, or `INFO`, grouped by severity (`FAIL` first, then `WARN`, then `INFO`, with `PASS` carried as counts), and the fix is named in the same line as every finding that needs one. The report closes with `audit: <LEVEL> (<N> findings)`, the worst severity seen. The fixes differ by finding:

- `agent-ref-unresolved` (an entry points at an agent this plugin no longer ships): correct the ref, or delete the entry and re-run `/lazy-experts.install` to reseed it from the role table.
- `aspect-ref-unresolved`, `aspect-not-for-role` (an entry carries a shipped aspect its role does not compose, such as the memory persona aspect on a role the table leaves without it), and `common-role-per-class` (a role registered once per project still has a per-class entry): run `/lazy-core.setup`. The plugin's migration step drops an aspect the plugin no longer ships, removes the aspects a role no longer composes, and merges the per-class entries of a common role into the shared one. For `aspect-not-for-role` you can also drop the named aspects from the entry yourself.
- `key-absent` (a missing `can_commit_in_repo` or `workspace`): re-run `/lazy-experts.install`, which backfills the absent install-managed key.
- `agent-missing`, `aspect-missing`, and `table-unreadable`: the plugin's own shipped files are incomplete, so the fix is `/plugin update lazycortex-experts@lazycortex`. `/lazy-core.doctor` also runs this audit for you as part of its own cross-plugin sweep, so you don't have to remember to invoke it directly unless you want the plugin-scoped result on its own.

## Common adjustments

**Re-running after a plugin update.** `/plugin update` refreshes the plugin cache but does not re-sync settings. If a new release of `lazycortex-experts` ships additional domain aspects, revised `lazycortex-experts:*` tier entries, a new role agent, a changed rule, or a newly-managed `can_commit_in_repo` / `workspace` value, re-run `/lazy-experts.install` to pick it up. The role table is re-read and any new class and role pairs it prescribes for your existing classes are added; entries that predate a managed key get it backfilled; existing entries are otherwise left alone. If the release also changed which aspects a role composes, run `/lazy-core.setup` so the plugin's migration step trims the entries you already have. Run `/lazy-experts.audit` afterwards (or just check `/lazy-core.doctor`'s next sweep) to confirm nothing from the new release is still unresolved.

**An expert still points at the old `lazy-experts.implementer` agent.** The agent was renamed to `lazy-experts.developer` so its name matches the `developer` role it registers under. An entry or an `agent_models` tier written before the rename still names the old agent, so the audit reports `agent-ref-unresolved` for that entry and dispatch finds nothing to run. Run `/lazy-core.setup`: it runs the plugin's migration step after the install chain, which rewrites every expert whose `agent` is exactly the old agent and moves the matching model tier to the new key, in the project's settings, its local overlay, and your user-scope settings. An agent you deliberately pointed elsewhere is left alone. While that migration step is still waiting to run, the install's own read-back reports the stale ref as `pending-migration` rather than as a failure. Then run `/lazy-experts.audit` to confirm nothing is left unresolved.

**Adding a new class to an existing project.** Because the skill derives its class set from your current domain-class `experts` entries, it won't add a class you haven't registered yet. To introduce a new domain, add one expert of the new class by hand (any role of the class's kind will do), then re-run `/lazy-experts.install`. The skill derives the expanded class set and fills in the remaining entries the role table prescribes for the new class. Alternatively, remove every domain-class entry and re-run to be asked again; system experts seeded by sibling plugins don't block the question.

**Changing a tier after install.** If you want a different Claude tier for one of the agents than the default provides, run `/lazy-core.agent-models`, the skill that owns the `agent_models` section of `lazy.settings.json`. `/lazy-experts.install` will then report `kept-local` on subsequent runs so your customisation is visible.

**Customising a composed expert.** Install never overwrites a hand-authored or hand-modified entry on re-run, and never edits an existing entry's `aspects`. The only things it completes are a missing `can_commit_in_repo` key and a missing `workspace` value on one of the four isolated roles (see above); the two `developer` session limits (`max_budget_usd`, `timeout_sec`) follow their own rule: an untouched seeded value is refreshed on every run, while a number you set yourself is kept. Aspects of your own project or of another plugin that you add to an entry are never flagged by the audit.

**Removing the memory side-effect.** An expert whose role the table gives `lazycortex-core:lazy-memory.persona-aspect` accumulates private memory across runs under `.memory/<expert-key>/`. Dropping that aspect from a seeded expert is supported: the expert just stops growing memory, and install never re-adds it on re-run. The audit's `aspect-not-for-role` check only fires in the other direction, when an entry carries the persona aspect on a role the table leaves without it.

**Preventing a writing role from committing.** `can_commit_in_repo` defaults to `true` on every seeded writing role. If you want a particular expert to never commit in place, set `can_commit_in_repo: false` explicitly on its entry. An explicit `false` is respected as your choice and is never overwritten on re-run; only a genuinely missing key is treated as incomplete and seeded to `true`.

**Keeping a role on `workspace: main`.** `developer`, `data-writer`, `docs-writer`, and `debugger` default to `workspace: "branch"`: their launch-checkbox job and every continuation run isolated. If you want one of these roles to stay on the implicit main workspace instead, set `workspace: "main"` explicitly on its entry; an explicit value, in either direction, is your choice and stays untouched. Only an entry that carries no `workspace` key at all is backfilled to `"branch"` on the next run. `researcher` and `tester` stay on main by design, and a leftover `workspace: "branch"` on one of them from an older install is a stale value the next `/lazy-experts.install` run removes on its own, reported `refreshed`.

**A sibling plugin's system expert is reported missing.** This isn't something `/lazy-experts.install` fixes. It only detects the gap by reading each enabled plugin's `provides_experts` manifest entry. Run the owning plugin's own install skill instead, for example `/lazy-core.install` for `runtime.doctor`, `/lazy-review.install` for `review.doc_doctor`, `/lazy-spec.install` for `spec.coordinator`, or `/lazy-wiki.install` for `wiki.curator`.

**A job aborts saying an agent ref or aspect ref doesn't resolve.** Run `/lazy-experts.audit` first to pin down exactly which expert key and which ref are broken (it distinguishes a bad `agent` ref on your entry from a missing shipped file), then apply the fix it names: a re-run of `/lazy-experts.install`, `/lazy-core.setup` for a ref a migration step retires, a hand-correction of a stray `agent` ref, or `/plugin update lazycortex-experts@lazycortex` if the plugin's own files are incomplete.

**Verifying the install.** Run `/lazy-experts.audit` directly for a plugin-scoped, read-only report of your composed experts and the shipped surface they depend on, or run `/lazy-core.doctor` to check the health of your full LazyCortex setup. It delegates to this same audit as part of its cross-plugin sweep, alongside every other plugin's check.
