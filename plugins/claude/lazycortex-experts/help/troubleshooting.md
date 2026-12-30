---
chapter_type: troubleshooting
summary: "Common failure modes during lazycortex-experts setup — symptoms, likely causes, and fixes."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-experts.install
  - lazy-experts.audit
  - lazy-experts.interpreter
  - lazy-experts.designer
  - lazy-experts.architect
  - lazy-experts.planner
  - lazy-experts.use-case-writer
  - lazy-experts.ui-designer
  - lazy-experts.developer
  - lazy-experts.data-implementer
  - lazy-experts.docs-writer
  - lazy-experts.debugger
  - lazy-experts.researcher
  - lazy-experts.reviewer
  - lazy-experts.tester
  - lazy-experts.editor
  - lazy-experts.fiction-writer
  - lazy-experts.fiction-editor
source_sha: 70b8209b9b9a6fe13353093240feea37457b9cd8
surface_sha: ace363a458f5f8dede69de5696ac73d3bb12ec1f07b5c035c47385de2bbf0623
code_sha: 2362e6a007b8dcb3dc893be217a97b35f323d442351672e292165bdc59a661bd
---
# Troubleshooting

## `/lazy-experts.install` aborts with "plugin not enabled"

**Symptom**: Running `/lazy-experts.install` immediately stops with a message like `lazycortex-experts not enabled — add "lazycortex-experts@lazycortex": true to enabledPlugins in your settings.json and run /plugin install lazycortex/lazycortex-experts.`

**Likely cause**: The install registry, `~/.claude/plugins/installed_plugins.json`, holds no install of `lazycortex-experts@lazycortex` for this repository or for your whole user. An install made for another project does not count. Enablement alone does not satisfy the check: the plugin's files have to be installed.

**Fix**: Run `/plugin install lazycortex/lazycortex-experts`. Make sure `"lazycortex-experts@lazycortex": true` is in `enabledPlugins` in your `settings.json`, restart Claude Code so the plugin loads, then re-run `/lazy-experts.install`.

---

## `/lazy-experts.install` aborts with "plugin lazycortex-core not found"

**Symptom**: Running `/lazy-experts.install` stops in its first step with a line that starts `error: plugin lazycortex-core not found: searched …`.

**Likely cause**: `lazycortex-core` is a declared dependency, and the install needs its command-line tool before it can do anything. It looks in three places, in order: the directories listed in `$LAZYCORTEX_PLUGIN_DIRS`, a source tree beside this plugin, and the install recorded for this repository or for your whole user. An install recorded only for another project is not used. The error line names each place it searched.

**Fix**: Run `/plugin install lazycortex/lazycortex-core`, then re-run `/lazy-experts.install`.

---

## `/lazy-experts.install` aborts with "plugin-cache-incomplete"

**Symptom**: Running `/lazy-experts.install` stops with `plugin-cache-incomplete: <missing-dir>` while enumerating the available expert classes.

**Likely cause**: The skill lists the domain aspects (`<installPath>/references/lazy-experts.*-aspect.md`) and the agent roles (`<installPath>/agents/lazy-experts.*.md`) through the plugin's `list-classes` verb to build the class/role menu, and then reads the role table the seeding is driven from. If either set comes back empty, or the role table cannot be read (the message then carries the reader's own error text), the plugin cache is only partially synced — a `/plugin install` or `/plugin update` was interrupted, or the cache directory was manually cleared.

**Fix**: Run `/plugin update lazycortex-experts@lazycortex` to restore the cache, then re-run `/lazy-experts.install`.

---

## Only `fiction-writer` got seeded for my sci-fi or fantasy class

**Symptom**: You picked `sci-fi` (or `fantasy`) when `/lazy-experts.install` asked which classes to register, and only `sci-fi.fiction-writer` (or `fantasy.fiction-writer`) appeared — with no `fiction-editor`, and none of the engineering roles (designer, system-designer, architect, planner, use-case-writer, ui-designer, developer, data-writer, docs-writer, debugger, researcher, reviewer, tester, editor) for that class.

**Likely cause**: A fiction class seeds exactly two roles — `fiction-writer` and `fiction-editor`. An entry set holding only `fiction-writer` predates the release that added the second one, so it is an incomplete seed rather than the finished set. The absent engineering roles are a different matter and are intended: the role table seeds roles by class kind, and technical classes (`claude-plugin`, `game-dev`, `dotfiles`, `obsidian-plugin`, `data-pipeline`, `software-product`, and any future non-fiction class) get all fourteen technical roles, while a fiction class gets neither them nor the technical writing canon (`lazy-experts.tech-writing-aspect`) — its bans contradict literary craft, and an engineering lifecycle has nothing to do with a scene. The `interpreter` belongs to neither kind: it is registered once per project as `common.interpreter`, whatever the class set, because requests are shared by every product.

**Fix**: Re-run `/lazy-experts.install` to complete the missing `fiction-editor` entry; the class set is sticky, so the skill derives your existing fiction class and adds the role without asking again. The engineering roles need nothing fixed if you work purely in a fiction domain. If your project also spans a technical domain, register at least one expert of that class by hand in `lazy.settings.json[experts]`, or clear the domain entries and re-run the install so it asks again and seeds both class kinds together.

---

## A class registered before this release gains no `editor` or `fiction-editor` entry

**Symptom**: Your technical class carries all thirteen older roles but no `<domain>.editor`, or your fiction class carries `fiction-writer` alone. Documents come back from a review round without an editing pass, and `/lazy-experts.audit` reports nothing wrong.

**Likely cause**: The two editing roles joined the class map in this release. `/lazy-experts.install` seeds a class's full role set at registration time, and it does not revisit an already-registered class on its own — so a class seeded before the release keeps the role set that existed then. The audit does not flag it either, because an entry set missing a role is not malformed, only out of date.

**Fix**: Re-run `/lazy-experts.install`. It derives your existing class set from the entries already present and seeds every role that class currently lacks, reporting the new entry as `added`. Nothing you customized on the existing entries is touched.

---

## An editor was dispatched against the wrong kind of document

**Symptom**: The editor returns a pass that reads as over-correction — technical wording imposed on a scene, or literary rhythm advice on a plan — or it refuses the job outright.

**Likely cause**: The two editing roles do not cross rows. `editor` reads the technical writing canon and edits technical documents; `fiction-editor` reads the class's genre aspect and edits literary text. Each class seeds the editor of its own kind on purpose, because the technical canon's bans contradict literary craft, and a genre aspect has nothing to say about a plan.

**Fix**: Dispatch `<domain>.editor` for technical documents and `<domain>.fiction-editor` for scenes and other literary text. If your project needs both, register both class kinds so each row seeds its own editor; a single editor entry cannot serve both.

---

## An editor's pass comes back as findings instead of a corrected document

**Symptom**: The editing pass returns notes — a missing paragraph, an unanswered question, a section in the wrong order — rather than a document with those things fixed.

**Likely cause**: This is the role working correctly. An editor changes how a document reads and never what it says: it does not add a claim, drop one, reorder sections, or fill a gap. A missing paragraph or an unsettled number is named in the report precisely so that an editing pass cannot put a promise into a document that nobody made. Structural defects go the same way, as findings for the author rather than as a reorganization.

**Fix**: Route the finding to the expert who owns the content — the designer, planner, or fiction-writer whose document it is — and dispatch the editor again once the gap is closed. Neither editor carries `can_commit_in_repo`, so both deliver through the review payload channel and never land anything in the tree themselves.

---

## Report ends with "system-experts: N missing"

**Symptom**: The final report from `/lazy-experts.install` ends with a line like `system-experts: 2 missing`, followed by entries such as `system: review.doc_doctor (missing — run /lazy-review.install to register, or ignore if the feature is deliberately unconfigured)`.

**Likely cause**: Every sibling plugin that ships a system expert declares the keys its own install skill registers in a `provides_experts` array in its own `.claude-plugin/plugin.json` — `lazy-experts.install` builds the check's registry at run time from the plugins this repo enables, rather than from a hardcoded list, so a plugin that adds a new system expert later is picked up automatically without this skill needing an update. The enabled set comes from the same discovery the setup chain runs: every plugin enabled in the repo's `settings.json` or `settings.local.json` that this machine has sources for. A plugin that is enabled but has no sources on this machine is reported as `skipped: <plugin> not installed` and contributes no keys; a plugin the repo does not enable contributes none either. A gap is reported when an enabled sibling plugin has never run its own install.

**Fix**: `/lazy-experts.install` never seeds these entries itself — the owning plugin's install is the sole writer. Run the fix command the report names for the missing entry (e.g. `/lazy-review.install`, `/lazy-core.install`, `/lazy-spec.install`, `/lazy-wiki.install`, `/lazy-python.install`), or leave it alone if you deliberately haven't configured that plugin's feature yet.

---

## Report shows `verify-failed: agent-ref-unresolved <expert-key>`

**Symptom**: The final report from `/lazy-experts.install` includes a line like `verify-failed: agent-ref-unresolved claude-plugin.designer` instead of `verified`.

**Likely cause**: The verify step confirms that every seeded expert's `agent` ref resolves to an actual file under `<installPath>/agents/` (e.g. `lazy-experts.designer.md`). This check fails when the plugin cache is missing an agent file the class map expects for the seeded role, and no pending migration step is going to rewrite that ref (otherwise the report shows `pending-migration`, covered in the next entry) — typically a partially completed `/plugin update` that dropped an agent file without also dropping the reference/aspect files the earlier glob checks already passed.

**Fix**: Run `/plugin update lazycortex-experts@lazycortex` to restore the missing agent file, then re-run `/lazy-experts.install`. The verify step re-checks on every run, so the report should show `verified` once the cache is complete. If the report instead shows `pending-migration` lines, see the next entry — the cache is fine in that case.

---

## Report shows `verified-pending-migration` and `pending-migration: <expert-key> (agent <ref>; steps …)`

**Symptom**: The final report from `/lazy-experts.install` ends with `verified-pending-migration` rather than `verified`, and includes lines like `pending-migration: game.developer (agent lazycortex-experts:lazy-experts.implementer; steps <step-file>.md)`.

**Likely cause**: An expert entry's `agent` ref names an agent this plugin no longer ships, but a migration step of the plugin is still waiting to run and will rewrite that ref. When the verify step finds an unresolved agent ref, it checks whether any pending step of `lazycortex-experts` writes to `.claude/lazy.settings.json`. If one does, the ref is reported as `pending-migration` and is not a verify failure — `/lazy-core.setup` runs migrations after the install chain, so the entry has simply not been migrated yet. The line lists the step files that will do it.

**Fix**: Run `/lazy-core.setup`; it applies the pending migration steps and rewrites the stale agent refs. The same word appears as `pending-migration: common.interpreter` when your project still holds a per-class interpreter entry; that line is expected and resolved the same way (see the `common-role-per-class` entry below). Do not run `/plugin update` for this case — the plugin cache is complete. If no pending step writes to the settings file (or the migration check itself fails), the same ref is reported as `verify-failed: agent-ref-unresolved` instead; follow the previous entry.

---

## Report lists `experts.<key> (completed: can_commit_in_repo)` for entries that already existed

**Symptom**: The report includes a line like `experts.claude-plugin.planner (completed: can_commit_in_repo)` for an expert entry that was already in `lazy.settings.json` before this run — nothing you asked to be added. For a `developer` entry the line can also carry `max_budget_usd: added` or `timeout_sec: added`; for a `tester` entry the completed list can also name `commit_after_run`, and the line can carry `timeout_sec: added`.

**Likely cause**: `/lazy-experts.install` never touches a field an operator owns on an existing entry — `agent`, `git_author`, `workspace`, and `aspects` stay exactly as they are, and an aspect the role's row in the role table composes but the entry lacks is never re-appended. One thing is treated as mandatory rather than as an operator choice: the `can_commit_in_repo` flag on every writing-role entry (`designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, `developer`, `data-writer`, `docs-writer`, `debugger`, `researcher`) and on the `tester`. An entry seeded before the flag shipped (or hand-authored without it) is incomplete, so every re-run seeds `can_commit_in_repo: true` on a writing-role entry that carries no such key at all, without touching anything else on the entry. On every run the `developer` entries also get the session limits `max_budget_usd` and `timeout_sec`, and the `tester` entries get a `timeout_sec` of 3600 seconds (a tester entry takes no `max_budget_usd`); a number you already set is kept (`kept-local`), and only an untouched seed is refreshed.

**Fix**: Nothing to fix — this is `/lazy-experts.install` keeping an older or hand-authored entry current, not an error. `can_commit_in_repo` is different from a seeded default: an explicit `false` you set yourself is an operator choice the skill leaves untouched, exactly like a customized `workspace` — only a *missing* key gets completed to `true`. The two editing roles, the interpreter, the reviewer, and the fiction-writer never carry the flag at all, so its absence on them is correct rather than incomplete. The `tester` does carry it: it is how the tester commits its run scenarios. Aspects work the other way round: the install never re-adds one you removed, so there is nothing to opt out of.

---

## Report lists `experts.<key> (refreshed: workspace)` for entries that already existed

**Symptom**: The report includes a line like `experts.game.developer (refreshed: workspace)` or `experts.claude-plugin.debugger (refreshed: workspace)` for an expert entry that already existed in `lazy.settings.json` before this run — you didn't touch that entry's `workspace` field. For a `researcher` or `tester` entry the direction can run the other way: a `refreshed: workspace` line appears and the `"workspace": "branch"` key that used to be on the entry is gone afterward.

**Likely cause**: `workspace: "branch"` is seeded on every entry for the `developer`, `data-writer`, `docs-writer`, and `debugger` roles — the roles whose job changes code or data in the repository and commits it itself, on a job-scoped branch, so their work never lands directly on `main`. A missing `workspace` key on one of these four roles is indistinguishable from a deliberate `"main"` choice, so `/lazy-experts.install` treats the absent key as an incomplete entry (predating this backfill, or hand-authored without it) rather than an operator preference, and writes `workspace: "branch"` in. `researcher` and `tester` are deliberately NOT among these four: the researcher's only product is a catalog document and the tester's only product is its report, and both travel back through the job's own `result/`, so an isolated branch they would never commit to fails the runtime's branch rule on every run — a `researcher` or `tester` entry still carrying `"workspace": "branch"` from an earlier install is a stale install-managed value, not an operator choice, and `/lazy-experts.install` removes the key on the next run. (`can_commit_in_repo` is a separate matter on the tester; see the tester entry below.)

**Fix**: Nothing to fix — this brings an older or hand-authored entry in line with the current role split: `developer`/`data-writer`/`docs-writer`/`debugger` run isolated by default, `researcher` and `tester` never do. If you deliberately want one of the four branch roles to keep working directly on `main`, set `"workspace": "main"` explicitly on that entry — an explicit value, in either direction, is an operator choice the skill leaves untouched on every future run. There's no equivalent opt-in for `researcher` or `tester` — the class map never seeds `workspace` on them, so hand-adding `"branch"` back gets removed again on the next `/lazy-experts.install`.

---

## Why does `<domain>.system-designer` (or `.data-writer`) point at a different agent name?

**Symptom**: A seeded entry's role suffix doesn't match its `agent` field — e.g. `claude-plugin.system-designer` carries `"agent": "lazycortex-experts:lazy-experts.designer"`, or `game.data-writer` carries `"agent": "lazycortex-experts:lazy-experts.data-implementer"`.

**Likely cause**: This is intended, not a mismatch to fix. Two roles in the class map name the job an expert does rather than reusing its agent's file name: `system-designer` is a second job the `designer` agent performs depending on which stage of the class map dispatches it, and `data-writer` is the job name for the `data-implementer` agent's role across every technical class. Every other role's `agent` field matches its own name verbatim (`interpreter` → `lazy-experts.interpreter`, `developer` → `lazy-experts.developer`, `architect` → `lazy-experts.architect`, `use-case-writer` → `lazy-experts.use-case-writer`, `ui-designer` → `lazy-experts.ui-designer`, `researcher` → `lazy-experts.researcher`, `editor` → `lazy-experts.editor`, `fiction-editor` → `lazy-experts.fiction-editor`, and so on).

**Fix**: Nothing to fix. Before assuming a seeded entry is broken, check whether its role is one of the two that intentionally map to a differently-named agent (`system-designer` → designer, `data-writer` → data-implementer).

---

## A `developer` expert's `agent` still names `lazy-experts.implementer`

**Symptom**: `/lazy-experts.audit` reports `FAIL agent-ref-unresolved` for an entry such as `game.developer`, pointing at `lazycortex-experts:lazy-experts.implementer`, or a dispatch to that expert finds no agent. A model tier you set for the old agent no longer applies either.

**Likely cause**: The agent `lazy-experts.implementer` was renamed to `lazy-experts.developer`, so the agent name matches the `developer` role it registers under. An entry or an `agent_models` tier written before the rename still carries the old name, which the plugin no longer ships. The word "implementer" keeps its other meaning, the release-build position of a product; that is not renamed.

**Fix**: Run `/lazy-core.setup`. It runs the plugin's migration step, which rewrites every expert whose `agent` is exactly the old agent to the new one and moves tiers keyed by the old name to the new key, in the project settings, the local overlay, and your user-scope settings. An expert you deliberately pointed at another agent is left alone. Then re-run `/lazy-experts.audit`.

---

## A launch-job expert's branch work never lands in the tracked tree

**Symptom**: An expert running the `developer`, `data-writer`, or `docs-writer` role finishes a launch-checkbox job, but the code, data, or documentation files it was meant to commit never show up on its job-scoped branch. The same happens to a `debugger` expert's fix — the job strands, and whatever coordinates the job can only flag it as undelivered.

**Likely cause**: What a role may land in the tree is decided by a destination rule, not by a single flag. A document or attachment bound for the spec catalog — a `design.md`, `architecture.md`, `plan.md`, `use-cases.md`, `ui-design.md`, or `research.md` written by `designer`, `system-designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, or `researcher` — always travels back through the job's own `result/` for the collector to place, regardless of `can_commit_in_repo`. The flag governs only what lands OUTSIDE the catalog: code, data, and product documentation that `developer`, `data-writer`, and `docs-writer` commit on their job-scoped branch, plus code the `debugger` fixes in the tree. When the expert's `lazy.settings.json[experts]` entry is missing `can_commit_in_repo: true`, the expert runtime extends the job's spawn prompt with a no-commit clause and that branch work never lands. This normally happens to an entry seeded or hand-authored before `can_commit_in_repo` existed — it isn't a deliberate no-commit configuration, it's an incomplete entry.

**Fix**: Re-run `/lazy-experts.install`. Its completion pass seeds `can_commit_in_repo: true` on any writing-role entry that carries no such key at all, reported as `experts.<key> (completed: can_commit_in_repo)`. If the entry already carries an explicit `false`, that was set on purpose and the skill leaves it alone — remove it by hand if you want that expert able to commit. If the missing deliverable is instead a catalog document from a `designer`, `architect`, `planner`, `use-case-writer`, `ui-designer`, or `researcher`-type role, `can_commit_in_repo` is not the cause — that document always routes through the job's `result/`, so look for a collector or review-side problem instead of an install-config one.

---

## A `tester` job fails the branch rule, or its scenarios never get committed

**Symptom**: Either a tester job on an entry such as `game.tester` fails the runtime's branch rule because the entry still carries `"workspace": "branch"` (the job is given a job-scoped branch and never commits to it), or the tester finishes a release run but its scenarios under `trials/<product key>/` are never committed, and every run writes them from scratch.

**Likely cause**: The tester returns its report through the job's `result/` and commits exactly one thing: its reusable run scenarios in the product's `trials/<product key>/` folder, in the tree it runs on, with no branch. That needs `can_commit_in_repo: true` on its entry and no `workspace`. An older install seeded `workspace: "branch"` on the tester, which the runtime's branch rule rejects. An earlier release then removed `can_commit_in_repo` from the tester, so an entry migrated by that release has no commit rights and the runtime keeps the tester from committing.

**Fix**: Run `/lazy-core.setup`. One migration step removes `workspace` from every expert whose `agent` is the tester agent, and the newest step grants `can_commit_in_repo: true` to every tester entry that carries no such key, in the tracked settings and in the local overlay. An explicit `false` you set yourself stays as it is, and an expert you pointed at a different agent is left alone. A re-run of `/lazy-experts.install` does the same completion (reported as `completed: can_commit_in_repo`) and removes a stale `workspace` (reported as `refreshed: workspace`).

A tester run can also stop before it commits a scenario it wrote — at its time limit or on a cancel — and leave uncommitted files under `trials/`, which would halt the runtime on an unclean tree. To prevent that, the install seeds `commit_after_run: ["trials/"]` on a tester entry that has no such key and no explicit `can_commit_in_repo: false`; the runtime then commits those files after every session. It is reported as `completed: commit_after_run`. A value already on the entry, an empty list included, stays untouched.

---

## `agent_models` report shows `sot-missing` or `no-entries`

**Symptom**: The `agent_models` portion of the report shows `sot-missing` or `no-entries` instead of the usual per-key `added` / `unchanged` / `kept-local` list.

**Likely cause**: Seeding `agent_models` is delegated to a shared tier-seeding primitive that locates `lazycortex-core`'s `default-tiers.json` and reads the `lazycortex-experts:*` rows out of it. `sot-missing` means the primitive couldn't find that file, and its message reads `lazycortex-core not installed; install it before seeding lazycortex-experts tiers`. A core plugin that cannot be located at all already stops the install in its first step (see above), so at this point suspect an incomplete core install. `no-entries` means the file was found but carries no `lazycortex-experts:*` rows yet — usually a version mismatch after `lazycortex-experts` was updated ahead of `lazycortex-core`.

**Fix**: Run `/plugin update lazycortex-core@lazycortex` to refresh the tiers file (add `/plugin update lazycortex-experts@lazycortex` too if `no-entries` persists), then re-run `/lazy-experts.install`.

---

## `/lazy-experts.audit` aborts with "core-cli-unresolved"

**Symptom**: Running `/lazy-experts.audit` stops immediately with `FAIL core-cli-unresolved`, followed by an `error:` line naming every place searched.

**Likely cause**: The audit could not locate `lazycortex-core`. It looks in the directories listed in `$LAZYCORTEX_PLUGIN_DIRS`, then for a source tree beside this plugin, then for the install recorded for this repository or for your whole user. No further check runs.

**Fix**: Run `/plugin install lazycortex/lazycortex-core`, then re-run `/lazy-experts.audit`.

---

## `/lazy-experts.audit` aborts with "plugin-root-unresolved"

**Symptom**: Running `/lazy-experts.audit` stops with `FAIL plugin-root-unresolved` before it checks your experts.

**Likely cause**: The audit could not locate the `lazycortex-experts` plugin itself. There are three places it looks, in order: a `$LAZYCORTEX_PLUGIN_DIRS` entry, a source tree beside `lazycortex-core`'s own, and the install recorded in `~/.claude/plugins/installed_plugins.json` for this repository or for your whole user. This failure appears only when all three come up empty. Plugin sources that merely sit in your current repository are not searched as a place of their own. With no shipped agent and reference files, there is nothing to check your composed experts against.

**Fix**: Run `/plugin install lazycortex/lazycortex-experts`, then re-run `/lazy-experts.audit`.

---

## `/lazy-experts.audit` reports "no-experts-configured"

**Symptom**: The audit report includes `INFO no-experts-configured`, and only the shipped-surface checks ran — no per-entry findings for your composed experts.

**Likely cause**: The project's `lazy.settings.json` has no `experts` section yet, or the section holds nothing besides `_version` — there is nothing composed yet to check.

**Fix**: Run `/lazy-experts.install` to seed a class set, then re-run `/lazy-experts.audit` to check the seeded entries.

---

## `/lazy-experts.audit` reports `FAIL table-unreadable`, `FAIL agent-missing` or `FAIL aspect-missing`

**Symptom**: The report stops with `FAIL table-unreadable: <message>`, or includes a line like `FAIL agent-missing: developer → lazycortex-experts:lazy-experts.developer` or `FAIL aspect-missing: lazy-experts.discipline-aspect.md`.

**Likely cause**: These checks run against the plugin's own shipped tree, not your settings. The role table the audit and the install both read cannot be read at all (`table-unreadable`, after which no further phase runs), a role the table assigns has no matching agent file, or an aspect the table assigns has no matching reference file. The shipped plugin cache itself is incomplete, usually from an interrupted `/plugin install` or `/plugin update`.

**Fix**: Run `/plugin update lazycortex-experts@lazycortex` to restore the missing file, then re-run `/lazy-experts.audit`. Unlike every other finding this skill raises, the fix here is NOT `/lazy-experts.install` — that skill has no way to repair a gap in the shipped plugin cache.

---

## `/lazy-experts.audit` reports `FAIL agent-ref-unresolved`

**Symptom**: The report includes a line like `FAIL agent-ref-unresolved: claude-plugin.designer → lazycortex-experts:lazy-experts.designer`, for an entry already composed in your `lazy.settings.json`.

**Likely cause**: This is the read-only counterpart to the `verify-failed: agent-ref-unresolved` abort `/lazy-experts.install` reports at its own verify step (above) — the entry's `agent` ref names a basename this plugin no longer ships under `agents/`, most often a hand-edited `agent` field in `lazy.settings.json`.

**Fix**: Correct the ref by hand in `lazy.settings.json`, or delete the entry and re-run `/lazy-experts.install` to reseed it from the class map. If the ref names `lazy-experts.implementer`, see the rename entry above — `/lazy-core.setup` migrates it for you.

---

## `/lazy-experts.audit` reports `FAIL aspect-ref-unresolved`

**Symptom**: The report includes a line like `FAIL aspect-ref-unresolved: claude-plugin.designer → lazycortex-experts:lazy-experts.terms-aspect`.

**Likely cause**: A composed entry lists a `lazycortex-experts:` aspect that has no matching file under the plugin's `references/`. The usual case is an entry seeded before the plugin stopped shipping an aspect — `lazy-experts.terms-aspect` and `lazy-experts.structure-aspect` are gone, their rules having moved into the `lazy-wiki.terms` and `lazy-wiki.structure` skills. Aspects that belong to another plugin are not checked here.

**Fix**: Run `/lazy-core.setup`, as the finding itself names. Its migration step drops the retired aspects from every entry and keeps the rest of the entry as it is. Then re-run the audit.

---

## `/lazy-experts.audit` reports `WARN aspect-not-for-role`

**Symptom**: The report includes `WARN aspect-not-for-role: <expert-key> (<refs>)`, for example a memory persona aspect on a `developer`, a technical writing aspect on a fiction entry, or a class's product aspect on a role that only checks.

**Likely cause**: Aspects are assigned by role: an expert carries the aspects that govern its own work and no other, and the role table says which those are. An entry seeded when one list covered a whole class still carries aspects its role no longer composes. Aspects of your own project or of another plugin are never reported. An aspect the role composes but the entry lacks is never reported either — that is your choice.

**Fix**: Run `/lazy-core.setup`; its migration step removes the aspects a role no longer composes, keeps the order of what stays, and adds nothing. Alternatively drop the named aspects from that entry yourself. `/lazy-experts.install` never adds an aspect to an existing entry.

---

## `/lazy-experts.audit` reports `WARN common-role-per-class`

**Symptom**: The report includes `WARN common-role-per-class: <expert-key>`, for example `game.interpreter`.

**Likely cause**: The `interpreter` is registered once per project, as `common.interpreter`, because requests are shared by every product. An older install seeded one `<domain>.interpreter` per class. `/lazy-experts.install` meanwhile does not seed `common.interpreter` while such an entry exists — it reports `pending-migration: common.interpreter` instead, so your edits to the old entry survive.

**Fix**: Run `/lazy-core.setup`. Its migration step merges the per-class entries into one `common.interpreter` and points the review class that named an old one at the new key. An interpreter you registered under a domain of your own stays as it is. An old interpreter entry kept only in your local overlay is not merged; the step reports it as a leftover to move onto `common.interpreter` or drop.

---

## `/lazy-experts.audit` reports `WARN key-absent`

**Symptom**: The report includes `WARN key-absent: <expert-key> (<key>)`, where the key is `can_commit_in_repo` or `workspace`.

**Likely cause**: The entry predates the install-managed key its role needs. Only a total absence is reported; an explicit `false` or `"main"` you set is your choice and never a finding.

**Fix**: Run `/lazy-experts.install`; it backfills the absent key.
