---
chapter_type: troubleshooting
summary: "Common failure modes across lazycortex-wiki skills — symptoms, likely causes, and fixes."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-wiki.install
  - lazy-wiki.configure
  - lazy-wiki.audit
  - lazy-wiki.query
  - lazy-wiki.relink
  - lazy-wiki.structure
  - lazy-wiki.terms
  - lazy-wiki.domains
  - lazy-wiki.domain-sync
  - lazy-wiki.knowledge-sweep
source_sha: d7b529cf9b284a7412ca71f48dfa948f4fe136b4
surface_sha: 8bf1ede25129745d5f37d52abfa955ddb8cec05be15bbd49201c67cf1d372c8e
code_sha: 4766cc9bbd070cc0764fcb857f7bd1e4410ddeebb772bd680bcfb164e6adbde1
---
# Troubleshooting

`<wiki-cli>` stands for the wiki plugin's own `bin/lazycortex-wiki` file — the path Claude Code substitutes for `${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki` inside a skill, or the install path that `~/.claude/plugins/installed_plugins.json` records for the plugin when you run it outside a skill. It is never found by searching the plugin cache, which keeps every version ever installed. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## `/lazy-wiki.install` aborts: "lazycortex-wiki not enabled"

**Symptom**: Running `/lazy-wiki.install` immediately stops with the message "lazycortex-wiki not enabled — add `"lazycortex-wiki@lazycortex": true` to `enabledPlugins` in your `settings.json` and run `/plugin install lazycortex/lazycortex-wiki`."

**Likely cause**: The plugin is not listed in `enabledPlugins` in your `~/.claude/settings.json`, so the installer cannot locate an entry for `lazycortex-wiki@lazycortex` in the installed-plugins registry.

**Fix**: Add `"lazycortex-wiki@lazycortex": true` under `enabledPlugins` in your global `~/.claude/settings.json`, restart Claude Code, and re-run `/lazy-wiki.install`.

---

## `/lazy-wiki.install` aborts: "lazycortex-core not installed"

**Symptom**: `/lazy-wiki.install` stops with "lazycortex-core not installed; install it before /lazy-wiki.install."

**Likely cause**: The installer could not find `default-tiers.json` from `lazycortex-core` — either the `lazycortex-core` plugin is not enabled, or its cache is absent.

**Fix**: Enable `lazycortex-core` in `enabledPlugins` (same `settings.json`) and restart Claude Code so the cache is populated, then re-run `/lazy-wiki.install`.

---

## `/lazy-wiki.install` aborts: "plugin cache is empty"

**Symptom**: `/lazy-wiki.install` stops with "Plugin cache is empty — run `/plugin update lazycortex-wiki@lazycortex` to refresh."

**Likely cause**: The plugin was enabled in settings but the local cache directory has not been populated, so the rule-file glob found nothing.

**Fix**: Run `/plugin update lazycortex-wiki@lazycortex` in Claude Code to fetch the plugin files, then re-run `/lazy-wiki.install`.

---

## `/lazy-wiki.install` reports `unknown subcommand: ensure-dirs`

**Symptom**: `/lazy-wiki.install` fails at the step that creates the wiki templates directory with the message `unknown subcommand: ensure-dirs`.

**Likely cause**: The installed `lazycortex-core` is older than this plugin. Install asks core to create the directory through its `ensure-dirs` verb, and the older core does not have that verb yet.

**Fix**: Run `/plugin update lazycortex-core@lazycortex`, restart Claude Code so the new version is picked up, then re-run `/lazy-wiki.install`.

---

## `/lazy-wiki.install` stops while seeding settings

**Symptom**: `/lazy-wiki.install` stops at the step that seeds the `wiki`, `structure` and `terms` sections with an error from the settings write.

**Likely cause**: The target `lazy.settings.json` is not valid JSON. The write refuses to overwrite a file it cannot parse rather than risk losing its contents.

**Fix**: Repair the file so it parses (restoring it from git is the quickest route), then re-run `/lazy-wiki.install`.

---

## `/lazy-wiki.configure` stops on a settings write error

**Symptom**: `/lazy-wiki.configure` stops at a step that writes the scope back, with an error from the settings write.

**Likely cause**: `lazy.settings.json` could not be read as JSON, and the write refuses to overwrite a file it cannot parse.

**Fix**: Repair the file so it parses (restoring it from git is the quickest route), then re-run `/lazy-wiki.configure`.

---

## The wiki curator never runs automatically after install

**Symptom**: `/lazy-wiki.install` completes, but nodes never get curated on their own after a commit — the wiki only updates when you run `/lazy-wiki.relink` by hand.

**Likely cause**: One of two things. First, the wiki has no scope yet. With at least one scope, install registers the `wiki.curator` expert and the five wiki routines — one that reacts to changed files, one that prunes links to deleted files, one that does a weekly full rescan, one that runs a daily integrity pass, and one that consolidates tag values weekly. With no scope the wiki is off: install prints a line saying so, and the scan, prune and relink routines and the curator are not registered. The daily pass stays only while leftovers of a removed scope or an open wiki incident wait, or when a domain tree, a terms scope or a structure map is configured. The weekly tag consolidation stays only for the domain tree. Second, once a scope exists, the missing piece is a daemon to fire the routines: a registered routine only ticks on its own once the project's background daemon is running and supervising this checkout.

**Fix**: With no scope, run `/lazy-wiki.configure` to add one — creating the first scope runs install for you and registers the routines and the curator; removing the last scope through the same wizard takes them away again. With a scope in place, tick the routines by hand right away with `/lazy-runtime.tick`, or make it durable by setting `daemon.enabled` and `daemon.run_here` by running `/lazy-core.daemon-setup`, which records them in the tracked `lazy.settings.json` and installs a supervisor. Until then, `/lazy-wiki.relink <scope-id>` still brings one scope fully up to date on demand.

---

## A wiki incident stays open in a terms-only or structure-only project

**Symptom**: A project with a terms scope or a structure map, but no wiki scope, keeps a wiki incident open in the error ledger after its cause is gone.

**Likely cause**: The daily `lazy-wiki.doctor-apply` routine closes such incidents, and it is not registered in this project. An install run by an earlier version of the plugin did not keep it for a terms scope or a structure map.

**Fix**: Re-run `/lazy-wiki.install`, which registers the routine. The routine fires on its own only while the project's daemon is running; without one, tick it with `/lazy-runtime.tick`.

---

## `/lazy-wiki.configure` aborts: "Run `/lazy-wiki.install` first"

**Symptom**: Starting `/lazy-wiki.configure` produces the message "Run `/lazy-wiki.install` first" or "Run `/lazy-wiki.install` first — the `wiki` section is missing."

**Likely cause**: Either `lazy.settings.json` does not exist in the project yet, or it exists but is missing the top-level `wiki` key that `/lazy-wiki.install` seeds.

**Fix**: Run `/lazy-wiki.install` to create the settings file and seed the `wiki` section, then re-run `/lazy-wiki.configure`.

---

## `/lazy-wiki.configure` keeps re-asking for a scope id

**Symptom**: The scope id prompt repeats without accepting the value you entered.

**Likely cause**: The id you provided doesn't match the required format — it must start with a lowercase letter and contain only lowercase letters, digits, hyphens, or underscores (`^[a-z][a-z0-9_-]*$`). Uppercase letters, spaces, or leading digits cause the wizard to re-ask.

**Fix**: Enter a valid slug, for example `docs`, `codebase`, or `my-notes`.

---

## `/lazy-wiki.configure` keeps re-asking for path globs

**Symptom**: The path globs prompt repeats or rejects your input without saving the scope.

**Likely cause**: At least one path glob is required — a blank entry is not accepted. The wizard loops until a non-empty glob is provided.

**Fix**: Enter at least one path glob, for example `docs/**/*.md` or `src/**/*.py`. Multiple globs can be comma-separated. If you want to cover the whole repo, use `**/*.md` as a starting point and refine later by re-running `/lazy-wiki.configure` in edit mode.

---

## `/lazy-wiki.configure` offers no tag axes to pick from

**Symptom**: While creating a scope, the tag-axes step offers nothing to choose from, and the scope is saved without any axis narrowed from the vault vocabulary.

**Likely cause**: `lazy.settings.json[wiki.tag_axes]` — the vault-wide vocabulary every scope narrows from — is empty, so the wizard has no axis to present.

**Fix**: Run `/lazy-wiki.install` (it unions the mandatory `doc-kind` axis into `wiki.tag_axes`), or run `/lazy-wiki.configure vault` to declare the vocabulary yourself. Then re-run `/lazy-wiki.configure` for the scope so it can pick axes from the populated list.

---

## `/lazy-wiki.configure` keeps re-asking for the topics index path

**Symptom**: Re-running `/lazy-wiki.configure` for an existing scope and blanking the topics-index prompt repeats without saving.

**Likely cause**: Creating a brand-new scope no longer asks this question at all — the index path is derived automatically from the scope's own first `paths` glob plus `topics.md` (a scope covering `specs/**/*.md` derives `specs/topics.md`; a glob with no literal directory prefix derives `topics.md` at the repo root). The prompt only appears in edit mode, when you are changing an existing scope's index location, and a blank entry there is not accepted.

**Fix**: Enter a relative path for the scope's topic index, for example `wiki/docs-topics.md`, or press Enter to keep the current value unchanged. `/lazy-wiki.relink` rebuilds the file at whatever path is on record if it doesn't already exist.

---

## `/lazy-wiki.configure` reports `absent` for the navigation-rule Coverage refresh

**Symptom**: `/lazy-wiki.configure` finishes creating or editing a scope, but its Phase 9 outcome reads `absent` instead of `refreshed` or `unchanged` — the Coverage section was not touched.

**Likely cause**: Phase 9 refreshes the `## Coverage` section of the installed `lazy-wiki.navigation` rule, which is what every session reads to decide whether a question must route through `/lazy-wiki.query`. `absent` means neither `<repo-root>/.claude/rules/lazy-wiki.navigation.md` nor `~/.claude/rules/lazy-wiki.navigation.md` exists — the rule itself was never installed, so sessions get no coverage trigger at all, regardless of how many scopes you've configured. The same refresh — and the same `absent` outcome when the rule is missing — also fires from `/lazy-wiki.configure mirror`, because a mirror's `mirror_path` glob joins the scope's `paths`.

**Fix**: Run `/lazy-wiki.install`, which writes the `lazy-wiki.navigation` rule in one pass — the shipped text plus a Coverage section rendered from any scopes already configured (or the placeholder when there are none). Then re-run `/lazy-wiki.configure` so Phase 9 can fill in or refresh Coverage for new or edited scopes.

---

## `/lazy-wiki.configure mirror` aborts: "no scopes configured"

**Symptom**: Running `/lazy-wiki.configure mirror` stops immediately, reporting that no scopes are configured.

**Likely cause**: The mirror block configures an existing scope's mirror settings — it nests inside a scope rather than standing on its own, so there must be at least one scope already created before a mirror can be attached to it.

**Fix**: Create the scope first with `/lazy-wiki.configure`, then re-run `/lazy-wiki.configure mirror` to attach the mirror settings (source url/branch, source globs, excludes, mirror directory) to it.

---

## `/lazy-wiki.configure terms` aborts: "the `terms` section is missing"

**Symptom**: Running `/lazy-wiki.configure terms` stops with a message that the `terms` section is missing from `lazy.settings.json`.

**Likely cause**: The project's `lazy.settings.json` predates the terms dictionary mechanism, or `/lazy-wiki.install` has not been re-run since it was added — the top-level `terms` key was never seeded.

**Fix**: Run `/lazy-wiki.install` to seed the `terms` section, then re-run `/lazy-wiki.configure terms` to create your first terms scope.

---

## `/lazy-wiki.configure terms` re-asks for path globs on an overlapping scope

**Symptom**: Entering path globs for a new terms scope re-prompts instead of saving, even though the globs themselves look well-formed.

**Likely cause**: Another terms scope already serves a document matched by the new globs. One document belongs to exactly one dictionary, so an overlap is rejected rather than silently letting a document feed two dictionaries.

**Fix**: Narrow the new scope's globs so they don't overlap an existing terms scope, or edit the colliding scope instead of creating a new one.

---

## A terms scope's dictionary doesn't stay current on its own

**Symptom**: `/lazy-wiki.configure terms` finishes creating or updating a scope and reports the scan routine as `registered`, but new terms never make it into the dictionary without you running something by hand.

**Likely cause**: Terms 6 registers the scan routine unconditionally, the same as any other wiki routine — `registered`/`re-registered`/`unregistered` describes only whether the registration step itself changed anything. What's actually missing is a daemon: like every wiki routine, the scan routine only fires on its own once the project's background daemon is supervising this checkout.

**Fix**: `/lazy-wiki.terms` still answers lookups against whatever the dictionary already holds — reading is unaffected. To keep the dictionary itself current without a daemon, tick the routine by hand with `/lazy-runtime.tick` after documents change, or run `/lazy-core.daemon-setup` so the already-registered routine ticks on its own. `/lazy-wiki.audit` only reports on the dictionary; it never adds a term.

---

## `/lazy-wiki.configure terms` refuses to move the dictionary directory

**Symptom**: Editing a terms scope and trying to point it at a different dictionary directory is refused.

**Likely cause**: Documents link to the term files at their current path, so moving the directory would break every one of those links.

**Fix**: Keep the directory where it is. A move has to carry the term files, the scope's directory setting and the links in the documents together, which the wizard does not do for you.

---

## `/lazy-wiki.configure terms` stops removing a scope: a git repository lives inside the dictionary directory

**Symptom**: While removing a terms scope you answer `delete` to the question about the dictionary directory, and the wizard stops without deleting it and names a `.git` path.

**Likely cause**: A git repository lives inside the dictionary directory, so deleting the directory would destroy more than term files. The check runs only after you choose `delete`.

**Fix**: The directory is left as it is, and the scope's settings entry is already removed, so nothing serves it any more. Check what that nested repository is, then delete the directory yourself if you do not need it. Answering `keep` never runs this check.

---

## `/lazy-wiki.configure terms` reports the first curator sweep as `failed`

**Symptom**: After creating a terms scope, the summary line shows `sweep=failed` instead of `queued`, `deferred` or `no-documents`.

**Likely cause**: The sweep that has the terms curator read the scope's existing documents could not be queued — core was unreachable, the daemon gate could not be read, or a job was refused. No sweep marker was written, so nothing records the sweep as done.

**Fix**: Fix the cause named in the error, then run `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-sweep --dispatch --mark --scope <id>` by hand and commit the marker it writes.

---

## `/lazy-wiki.terms` says no scope matches the document

**Symptom**: Invoking `/lazy-wiki.terms` while writing a document says no dictionary serves the document, so it gets no term links, instead of returning a definition or a "not found" answer.

**Likely cause**: One of three things. The document's path doesn't match any terms scope's `paths` globs; the project's `lazy.settings.json` has no `terms` section at all; or the matching scope still carries a `legacy_file`, meaning its dictionary was never migrated from one file to a directory of term files and the wiki serves nothing from it. A document that matches one of the scope's link-exclusion globs is a fourth case: the lookup still answers with words and definitions, but returns no link target, and the writer places no term link.

**Fix**: Run `/lazy-wiki.configure terms` to create a scope whose `paths` globs cover the document, or check that the document's path matches an already-configured scope's globs. If `lazy.settings.json` predates the terms mechanism entirely, run `/lazy-wiki.install` first to seed the `terms` section. For a scope with a `legacy_file`, run `/lazy-core.setup`, whose migration step converts the dictionary to a directory.

---

## `/lazy-wiki.terms` finds nothing, or the scope's dictionary directory is missing

**Symptom**: A scope matches the document, but every lookup answers that the term is absent, and the scope's dictionary directory does not exist on disk. `/lazy-wiki.audit` reports it as `INFO`.

**Likely cause**: This is an empty dictionary, not a fault. The dictionary is a directory with one markdown file per term, and git keeps no empty directory, so a scope with no terms yet has none. The directory appears with the first term.

**Fix**: Nothing to repair. Every name you check against it is new, and the terms curator enters it after reading the finished document. If you expected terms to be there, confirm the scope's `dir` in `/lazy-wiki.configure terms` edit mode points at the directory your term files live in.

---

## `/lazy-wiki.query` says the wiki is turned off

**Symptom**: `/lazy-wiki.query "<question>"` answers "The wiki is turned off in this project: no wiki scopes are configured.", recommends nothing, and shows the remaining steps as `skipped-wiki-off`.

**Likely cause**: `lazy.settings.json` is absent or `wiki.scopes` is empty — no scope is defined for this repository, so the wiki counts as off. This is a state report, not a failure; a project may keep the wiki off on purpose, and when you still need an answer it is given from the sources directly.

**Fix**: If you want the wiki, run `/lazy-wiki.install` (if not done), then `/lazy-wiki.configure` to define at least one scope, and re-run the query. Otherwise nothing needs fixing.

---

## `/lazy-wiki.query` returns "No wiki material matched this question"

**Symptom**: The query completes without error but reports that no wiki material matched the question — no answer, no sources. The message itself comes from the wiki CLI rather than from a fixed English string, so it renders in whichever language the repo is configured to write in; a repo configured for a different language sees the equivalent message in that language, and a repo with no language of its own configured falls back to English.

**Likely cause**: Either the `topics.md` file for the configured scope does not yet exist on disk (the scope was configured but never linked), or none of the topics in the index are relevant to the question.

**Fix**: Run `/lazy-wiki.relink` for the scope to build the initial `topics.md` and classify and link all nodes in the scope. After the relink completes, re-run the query. If the index already exists but the question genuinely has no coverage, the answer reflects real absence — consider whether the relevant documentation is in scope.

---

## `/lazy-wiki.audit` shows no wiki-scope findings because no scope is configured

**Symptom**: Running `/lazy-wiki.audit` (without a scope id) prints no per-wiki-scope findings.

**Likely cause**: No scopes exist — the wiki is off, or you removed the last scope. An empty scope list is not an error: the audit still runs. The repo-level `retired` and `domains` sections can carry findings, and so can the checks of your terms scopes and of the structure map.

**Fix**: Nothing is broken. If you expected per-wiki-scope checks, run `/lazy-wiki.configure` to create a scope, then re-run `/lazy-wiki.audit`.

---

## `/lazy-wiki.audit` reports `retired-node` or `retired-index`

**Symptom**: A whole-repo `/lazy-wiki.audit` run lists `retired-node` findings for documents, or a `retired-index` finding for a topics index, in a repo-level `retired` section, each marked `(fixable)`.

**Likely cause**: You removed a wiki scope. Its documents kept their summaries, tags, connectors and See-also blocks, and its topics index stayed on disk, but no scope covers them any more.

**Fix**: Run `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor --apply` without a scope id — naming a scope does not reach these findings. It strips the leftover curation from the documents and deletes the orphaned index, leaving the changes uncommitted in the worktree. The daily `lazy-wiki.doctor-apply` routine does the same with a commit, so you can also wait for it.

---

## `/lazy-wiki.audit` reports "unknown scope '<id>'"

**Symptom**: Running `/lazy-wiki.audit <id>` outputs "unknown scope '<id>'" and stops.

**Likely cause**: The scope id passed to `/lazy-wiki.audit` does not match any key in `lazy.settings.json[wiki.scopes]` — it was misspelled, or the scope has not been created yet.

**Fix**: Run `/lazy-wiki.configure` to create a scope with the intended id, or re-invoke `/lazy-wiki.audit` with a scope id that already exists. The configured scope ids are visible by re-running `/lazy-wiki.configure`, which lists them in edit mode.

---

## `/lazy-wiki.audit` reports `domain-output-in-scope`

**Symptom**: `/lazy-wiki.audit` flags a finding named `domain-output-in-scope` for a scope.

**Likely cause**: The scope's `paths` glob reaches into the generated domain-spec tree (`docs/domains/` by default). That tree is excluded from every wiki scope structurally — it's `/lazy-wiki.domain-sync`'s output, not a wiki-curated node — so no file there has two writers and no curator touches the tree. The finding only says that the glob claims more than the scope covers.

**Fix**: Narrow the scope's `paths` glob via `/lazy-wiki.configure` so it no longer reaches the domain-spec output directory, and matches only the material the scope is meant to curate.

---

## `/lazy-wiki.audit` reports `scope-self-nullified`

**Symptom**: `/lazy-wiki.audit` warns that every path a scope's `paths` admits is also excluded by one of its exclusion globs.

**Likely cause**: The scope is switched off. It indexes nothing, its topics index is never built, and sessions the navigation rule sends there find nothing.

**Fix**: Fix the scope through `/lazy-wiki.configure`. Removing the offending exclusion wakes a curator job for every file the scope then covers, so make that change deliberately.

---

## `/lazy-wiki.audit` reports `structure-watch-filter`

**Symptom**: `/lazy-wiki.audit` fails with `structure-watch-filter` naming one of the three structure-scan routines, with an expected and a found value.

**Likely cause**: That routine watches something the structure map does not describe, or it splits one tick's changes into several jobs instead of one job carrying every changed path (a retired grouping key is still on it). A single large commit would then dispatch hundreds of jobs.

**Fix**: For a drifted `path_filter`, re-run `/lazy-wiki.install` or `/lazy-wiki.configure structure`; either brings the filter current on the registered structure-scan routines. Neither removes a lingering `group_globs` or `group` key, because re-registering keeps the keys the wiki does not manage. For that key, run `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-migrate --apply` from the repository root, where `<core-cli>` is the core plugin's `bin/lazycortex-core` file. It rewrites the tracked settings file, so commit the change.

---

## `/lazy-wiki.audit` reports a terms scope that was never migrated, or a leftover `## Terms` section

**Symptom**: The terms section of `/lazy-wiki.audit` reports a `config` finding for a scope that names no dictionary directory and still carries a `legacy_file`, or a `legacy` finding for a document that still has a `## Terms` heading.

**Likely cause**: The dictionary predates the one-file-per-term directory shape, or a document still carries the old in-document terms list that the curator removes once it has passed the document.

**Fix**: For the scope, run `/lazy-core.setup`, whose migration step runs the conversion, then commit what it changed. For a leftover `## Terms` section, the finding names the one-curator-job route (`terms-sweep --dispatch` on that document, run in the checkout where the daemon runs; without a daemon, follow it with `/lazy-runtime.tick --drain`). A document under an open review waits for the review to end. A document excluded as a term source is reported as `INFO`; the migration step removes its section.

---

## `/lazy-wiki.audit` reports `mirror-unreadable`

**Symptom**: `/lazy-wiki.audit` fails with `mirror-unreadable` in a scope that has a mirror. The finding either names one mirror file ("mirror file or its source could not be read") or says the mirror source could not be listed and drift was not checked.

**Likely cause**: The audit compares each mirrored file with its copy in the source clone. A file on either side that cannot be read or decoded (a broken text encoding, a permissions problem) is reported under its own path, and the files after it are still compared. When the source clone cannot be listed at all, the finding has no file and says drift was not checked for the whole mirror, because an unreadable source is not the same as no drift. The audit does not stop; every other check still runs.

**Fix**: For a named file, fix its encoding or its permissions (on the mirror side or in the source clone, whichever the message points at). For a source listing failure, re-fetch the clone. Until the file is readable again, the mirror sync skips it and deletes nothing, so no mirrored content is lost in the meantime. Once the cause is fixed, re-run `/lazy-wiki.audit` to confirm the finding is gone.

---

## `/lazy-wiki.relink` reports "unknown scope '<id>'"

**Symptom**: `/lazy-wiki.relink <id>` stops with "unknown scope '<id>'".

**Likely cause**: The scope id is not present in `lazy.settings.json[wiki.scopes]` — it was not created with `/lazy-wiki.configure`, or was removed.

**Fix**: Run `/lazy-wiki.configure` to define the scope, then re-run `/lazy-wiki.relink <id>`.

---

## `/lazy-wiki.relink` produces `anchor-lost` mode unexpectedly

**Symptom**: The relink report shows `planned:anchor-lost` rather than `planned:incremental`, and processes many more nodes than expected.

**Likely cause**: The `wiki_synced_sha` anchor commit became unreachable — typically because of a rebase, `git reset --hard`, a squash, a `git gc`, or a shallow clone that pruned the commit the anchor pointed to. The planner falls back to a content-hash backstop (`wiki_src_hash`) to determine what needs relinking.

**Fix**: This is expected recovery behaviour, not an error. Let the relink complete normally — it will process the nodes identified by the content-hash backstop and write a fresh anchor at the current HEAD when it commits. Future incremental relinking will work from this new anchor.

---

## A curator subagent errors during `/lazy-wiki.relink` and a node is skipped

**Symptom**: During `/lazy-wiki.relink`, the skill reports one or more nodes as skipped with a curator error, then continues. The skipped nodes are not classified or linked.

**Likely cause**: The curator subagent encountered a problem applying curation to a specific node — for example, a malformed `apply-node` input, a schema violation in the node's existing wiki frontmatter, or a file the curator could not read.

**Fix**: The remaining nodes in the run are unaffected. Do not count on the next `/lazy-wiki.relink` to retry the skipped node: the run still moves the sync anchor to the current commit, and an incremental plan takes only the paths changed since that anchor. To retry it through relink, make a real edit to the document's text, commit it, and run `/lazy-wiki.relink <scope-id>` again. A node that failed at classification is also queued again by the weekly rescan while the daemon is running. If the same node is skipped repeatedly, inspect its wiki frontmatter for unexpected values and run `/lazy-wiki.audit` to surface any `broken-wiki-block` findings.

---

## `/lazy-wiki.relink` lists `unledgered` paths and leaves them uncommitted

**Symptom**: The relink report ends with a list of `unledgered` paths, and those files are not part of the commit the run made.

**Likely cause**: These are wiki files that changed in the working tree without any writer of this run recording them — an edit of your own, or another session working in the same checkout. The run leaves them out of its commit on purpose, so it never commits work it did not do.

**Fix**: Review those files and commit or discard them yourself. The next relink run is unaffected.

---

## `/lazy-wiki.relink` Step 6 reports "unchanged" and creates no commit

**Symptom**: The relink run completes all steps but reports `unchanged` at Step 6 — no commit is created.

**Likely cause**: An idempotent re-run produced no byte changes to any node or `topics.md`. This happens when the scope is already fully in sync, or when the run's classify and link work yielded no mutations (e.g. nodes were already curated at the same content hash).

**Fix**: No action needed. The scope is in sync. If you expected changes, verify that the target nodes fall within the scope's path globs by re-running `/lazy-wiki.configure` in edit mode to review the configured glob patterns.

---

## A deleted node's See-also links linger in other nodes

**Symptom**: You deleted a node file, but other nodes in the scope still carry a "See also" link pointing at the now-missing path.

**Likely cause**: Nothing has pruned the dangling link yet. When the background daemon is running, deletions are picked up automatically — a dedicated routine watches for deleted files and, on its next poll, drops the dangling See-also lines and rebuilds `topics.md`. Without the daemon, or before its next poll, no automatic pass has happened.

**Fix**: With a running daemon, wait for the next poll (roughly a minute) — the deletion is pruned and committed on its own. Without a daemon, run `/lazy-wiki.relink <scope-id>`, whose pruning step drops links to any deleted nodes as part of the normal relink pass. You can also run `/lazy-wiki.audit <scope-id>` to confirm the "broken See-also" finding and then `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor <scope-id> --apply`, which drops the dangling lines directly.

---

## `/lazy-wiki.structure` (or `/lazy-wiki.configure structure`) aborts: "No `structure` section"

**Symptom**: Running `/lazy-wiki.structure rebuild` or `/lazy-wiki.structure query` stops immediately with a message that the `structure` section is missing.

**Likely cause**: `lazy.settings.json` has no top-level `structure` key — the project-structure map was never set up in this repository.

**Fix**: Run `/lazy-wiki.install`, which seeds the `structure` section, then re-run the skill. To set the depth profiles and exclusions yourself, use `/lazy-wiki.configure structure`. Then run `/lazy-wiki.structure rebuild` to build the initial map if it does not exist yet.

---

## `/lazy-wiki.structure query` reports "No structure map yet"

**Symptom**: `/lazy-wiki.structure query [<path>]` reports that no map exists yet, instead of returning a slice of `docs/structure.md`.

**Likely cause**: The `structure` section is configured, but `docs/structure.md` has never actually been generated — the git-watch routines only keep an existing map current, they never create it.

**Fix**: Run `/lazy-wiki.structure rebuild` once to walk the tracked tree and write the initial map. After that, the query mode and the routines both work against a real file.

---

## `/lazy-wiki.structure query <path>` reports "`<path>` is not in the map"

**Symptom**: Querying a specific path returns "not in the map" even though the file clearly exists in the repository.

**Likely cause**: The path is new since the map was last built, it matches an `exclude` glob in `lazy.settings.json[structure]`, or the map is otherwise stale relative to the tree.

**Fix**: Run `/lazy-wiki.structure rebuild` to resync the map with the current tree, or check the `exclude` list via `/lazy-wiki.configure structure` if the path is being deliberately left out.

---

## `/lazy-wiki.domains` reports "Domain service not configured"

**Symptom**: `/lazy-wiki.domains` stops with a message that the domain service is not configured, instead of returning a matched slice of the domain-spec tree.

**Likely cause**: `wiki.domains` is absent from `lazy.settings.json`, or it's configured but the domain-spec tree has never actually been generated.

**Fix**: Run `/lazy-wiki.configure domains` to set the code globs, dictionary path, output tree, and language, then run `/lazy-wiki.domain-sync` (or wait for the daemon routine) to generate the tree, and re-run the query.

---

## `/lazy-wiki.domains` group query reports "not in the domain tree"

**Symptom**: Looking up a group key returns that it's not in the domain tree.

**Likely cause**: The group key is new, the tree hasn't been regenerated since it was introduced in code, or the key is misspelled.

**Fix**: Check `<output>/domains.md` (`docs/domains/domains.md` by default) for the current list of generated groups, correct the key, or run `/lazy-wiki.domain-sync` to pick up a newly introduced group.

---

## `/lazy-wiki.domains` group query reports "not a document of"

**Symptom**: Asking for a specific document of a group (`/lazy-wiki.domains group <group-key> <doc-slug>`) returns that the slug is not a document of that group.

**Likely cause**: A group is a folder holding a folder note plus one document per `Domain(…)` block, and the slug must be the file stem of one of those documents. The slug is misspelled, or the document has not been generated yet.

**Fix**: Query the group without a slug — the folder note's `Documents` list names every document — then re-query with a slug taken from that list. If the block is new in code, run `/lazy-wiki.domain-sync` first.

---

## `/lazy-wiki.domains` group query reports "not a section of this document"

**Symptom**: Asking for a specific section (e.g. `Contracts`) of a group's document returns that the section isn't present.

**Likely cause**: Only `Principles`, `Mechanics`, and `Related` always exist on a block document. `Contracts`, `Discrepancies`, and `Unfinished` appear only when that document has such content — for example, `Contracts` only when its `Domain(…)` block carries attributed `Contract:` annotations. A section is also meaningful only together with a document slug.

**Fix**: Re-query with a section that's actually present on that document — the failure names the sections it does have, so check that list first.

---

## `/lazy-wiki.domains` term query reports "not found"

**Symptom**: Looking up a specific term across the domain tree returns that it wasn't found anywhere.

**Likely cause**: The term genuinely isn't referenced in any generated doc yet, or the tree is stale relative to the code's `Domain(…)` blocks.

**Fix**: Run `/lazy-wiki.domain-sync` to refresh the tree from the current code, then re-run the term query.

---

## `/lazy-wiki.domain-sync` exits saying `wiki.domains` is not configured

**Symptom**: Running `/lazy-wiki.domain-sync` exits non-zero immediately, reporting that `wiki.domains` is not configured.

**Likely cause**: The `wiki.domains` section is missing from `lazy.settings.json` — domain-spec generation was never set up for this repository.

**Fix**: Run `/lazy-wiki.configure domains` to set code globs, dictionary path, output tree, and language, then re-run `/lazy-wiki.domain-sync`.

---

## `/lazy-wiki.domain-sync` reports groups under `unknown_groups`

**Symptom**: The `/lazy-wiki.domain-sync` report lists one or more groups under `unknown_groups` instead of generating or updating their docs.

**Likely cause**: Code carries `Domain(<group>)` markers whose group name isn't in the dictionary yet — a genuinely new group, a typo, or a dictionary rename that left the old group name behind in code. Blocks filed under `Domain(unfiled):` are never listed here, because `unfiled` is a reserved name.

**Fix**: For one or two groups, add the group to the dictionary by hand and re-run `/lazy-wiki.domain-sync`. When several groups are reported at once, run `/lazy-wiki.knowledge-sweep` instead — it grows the dictionary with you and refiles the code's blocks under the accepted group names before the next sync. `/lazy-wiki.audit` also flags this condition.

---

## `/lazy-wiki.domain-sync` reports code files under `unreadable`

**Symptom**: The `/lazy-wiki.domain-sync` report lists code files under `unreadable` with a cause beside each under `unreadable_reasons`, or the run prints stderr lines starting `domain scan:`. The docs of the groups those files name are not updated.

**Likely cause**: The wiki reads code only through the enabled language plugins. A file that no plugin answered for — no enabled plugin claims its extension, the plugin failed, or it could not read the file — is listed when a `Domain(…)` header appears anywhere in its text or when it cannot be opened at all. A file that names no group is not listed.

**Fix**: Nothing is deleted: the documents of the groups the file names are held back, not removed, and the report names those groups under `held_groups`. A forced run does not rewrite a held group either. Enable the language plugin that claims the file's extension in this repo (for example `lazycortex-python` for `.py`, `lazycortex-js` for `.js`), or repair the file, then re-run `/lazy-wiki.domain-sync`.

---

## `/lazy-wiki.domain-sync --force` is refused

**Symptom**: A forced run stops without rewriting anything. It says that `--force` needs a document path, a group key, or `--all`, or that the target names no document or group.

**Likely cause**: The target is missing, or it matches nothing. A document path must be relative to the directory that holds `.claude/lazy.settings.json`. A document whose block has left the code cannot be forced.

**Fix**: Name one target in one of the three forms: `/lazy-wiki.domain-sync --force <document path>`, `/lazy-wiki.domain-sync --force <group-key>` or `/lazy-wiki.domain-sync --force --all`. Take the path from `domains.md` in the output tree, or use the group key.

---

## `/lazy-wiki.domain-sync --daemon` reports `deferred` or `partly-queued`

**Symptom**: A forced run with `--daemon` queues nothing and ends with `deferred`, or queues only some groups and ends with `partly-queued`.

**Likely cause**: With `deferred`, the daemon runs from another checkout, so a queue written here would never be read. With `partly-queued`, some groups already have a writer job waiting, or their job could not be queued; the report names them.

**Fix**: For `deferred`, run the same command in the checkout on the host and path the report names. For a group with a job already waiting, repeat the command after that job has landed, because the waiting job may not include your forced documents. For a group whose job could not be queued, fix the cause in the error output and repeat the command. You can also drop `--daemon` to write the documents in your session.

---

## `/lazy-wiki.domain-sync` reports blocks under `untitled_blocks`

**Symptom**: The `/lazy-wiki.domain-sync` report lists one or more `Domain(…)` blocks under `untitled_blocks`, and no document is generated for them.

**Likely cause**: A block does not open with a title line, and every document is named from its block's title.

**Fix**: Add the title line to the block in the code, then re-run `/lazy-wiki.domain-sync`.

---

## `/lazy-wiki.domain-sync` drops a doc under `unlisted_docs`

**Symptom**: A previously generated group doc under the output tree disappears after a `/lazy-wiki.domain-sync` run, and the run's report lists it under `unlisted_docs`.

**Likely cause**: The group was renamed or removed from the dictionary since the doc was last generated, so the doc is no longer regenerable and the sync run removed it as orphaned.

**Fix**: If the removal was unintentional, restore the group key in the dictionary and re-run `/lazy-wiki.domain-sync` to bring the doc back. If the rename was intentional, let `/lazy-wiki.knowledge-sweep` refile the code's `Domain(…)` blocks under the new group name so the doc regenerates under its new identity.

---

## A `/lazy-wiki.domain-sync` writer subagent errors and a group is skipped

**Symptom**: During `/lazy-wiki.domain-sync`, one or more groups are reported as skipped with a writer error, and their docs are not updated this run.

**Likely cause**: The domain-spec writer hit an unreadable source file or malformed dispatch data for that group.

**Fix**: The remaining groups in the run are unaffected. The skipped group is re-detected and retried on the next `/lazy-wiki.domain-sync` run — no manual intervention is needed unless the same group keeps failing, in which case check that the source files its `Domain(…)` blocks live in are readable.

---

## `/lazy-wiki.domain-sync` refuses a returned doc and writes nothing for that group

**Symptom**: During `/lazy-wiki.domain-sync`, a group is reported as refused with a reason on stderr, and no doc is written for it this run.

**Likely cause**: The landing step rejected what the writer returned. It refuses a return that is empty, a return missing its `domain_hash` frontmatter key or its H1 heading, a doc path for which the group's payload names no digest, or a doc path that is not a group doc inside the configured output tree.

**Fix**: The remaining groups in the run are unaffected. Note the reason the run printed; files of that group already landed this run are restored, and nothing is left half-written. Re-run `/lazy-wiki.domain-sync` to regenerate the group. If the refusal repeats, check that the output tree set through `/lazy-wiki.configure domains` is the one you expect.

---

## `/lazy-wiki.domain-sync` Step 6 reports "unchanged" and creates no commit

**Symptom**: The domain-sync run completes all steps but reports `unchanged` at Step 6 — no commit is created.

**Likely cause**: An idempotent re-run produced no byte changes to any group doc or `domains.md`. This happens when the tree is already fully in sync with the code's `Domain(…)` blocks and the dictionary.

**Fix**: No action needed. If you expected changes, confirm the code actually carries the `Domain(…)` blocks you expect, and that `/lazy-wiki.configure domains`'s code globs still reach the files you edited. To rewrite a document that counts as current, run `/lazy-wiki.domain-sync --force` with a document path, a group key or `--all`.

---

## `/lazy-wiki.knowledge-sweep` refuses with `domains_unconfigured`

**Symptom**: The first step of `/lazy-wiki.knowledge-sweep` answers `refused` with `domains_unconfigured` and nothing is swept.

**Likely cause**: `lazy.settings.json` has no `wiki.domains` section, or the section lists no code glob, so there is no scope to sweep.

**Fix**: Run `/lazy-wiki.configure domains` to set the code globs, dictionary path, output tree and language, then start `/lazy-wiki.knowledge-sweep` again.

---

## `/lazy-wiki.knowledge-sweep` refuses with `provider_failed`, or reports files as `unanswered` or `not_refilable`

**Symptom**: A step answers `refused` with `provider_failed` and names a language plugin and its error. Or the inventory lists files under `unanswered` (with a reason) or `not_refilable`.

**Likely cause**: The sweep reads each file through the language plugin that owns it. A `provider_failed` means that plugin's call failed as a whole, or the enabled language plugins could not be listed. `unanswered` means no enabled language plugin claims the file (or its plugin gave no answer); `not_refilable` means the plugin read the file but could not parse it. A file in either list is never treated as holding no blocks.

**Fix**: For `provider_failed`, fix the named plugin (its own audit skill says what is wrong) and re-run; nothing was written. For an `unanswered` file whose reason is that no plugin claims it, enable a language plugin for that kind of file — the sweep neither marks nor refiles such a file. For `not_refilable`, make the file parse again; it is refiled only after that.

---

## `/lazy-wiki.knowledge-sweep` refuses with a reason of its own

**Symptom**: A step answers `refused` with a `reason` such as `reserved_group`, `single_segment`, `invalid_name`, `duplicate_group`, `unknown_group`, `invalid_gloss`, `unlisted_group`, `no_domain_header`, `conflicting_assign`, `file_changed` or `unaddressable_header`. A refused `refile-headers` run lists each refused header.

**Likely cause**: A proposed group name or gloss breaks the dictionary's naming rules, or a header's line no longer holds the header the sweep read (`file_changed`), or a line holds several `Domain(…):` forms or a stray carriage return so it cannot be told by its line (`unaddressable_header`). Nothing was written.

**Fix**: Correct the group names, the plan, or the file as the reason says, and re-run the step.

---

## `/lazy-wiki.knowledge-sweep` refuses with `no_snapshot`

**Symptom**: A step answers `refused` with `no_snapshot`.

**Likely cause**: The scope call at the start did not run in this checkout, or the commit step already consumed the snapshot.

**Fix**: Re-run the sweep from its first step.

---

## `/lazy-wiki.knowledge-sweep` refuses with `file_unwritable`, or leaves files under `missing` or `left_rewritten`

**Symptom**: Refiling headers answers `refused` with `file_unwritable`, naming a file in `detail`. When the failure came part-way through, the answer lists `restored`, `left_rewritten` and `missing` files.

**Likely cause**: The file system refused a write. New contents are staged before any file changes, so a full disk changes nothing. When it failed later, files already rewritten were put back where possible; those that could not be put back are listed.

**Fix**: With `missing` and `left_rewritten` both empty nothing changed — fix the cause and re-run. For a `missing` entry, the file at `path` is gone and its content is kept in the file `original` names: move `original` back to `path` yourself before anything else. For a `left_rewritten` entry, `path` holds the new header and `original` holds its prior content: move `original` over `path`, or delete `original` to keep the rewrite, before re-running. The sweep never does this for you and never goes on to commit while an entry is unresolved.

---

## `/lazy-wiki.knowledge-sweep` refuses with `dictionary_unreadable`, `dictionary_unwritable`, `snapshot_unwritable`, `git_unavailable` or `os_error`

**Symptom**: A step answers `refused` with one of these reasons and a `detail` text.

**Likely cause**: The file system or git refused the operation `detail` names. Nothing was written.

**Fix**: Fix the cause `detail` names and re-run the step.

---

## `/lazy-wiki.knowledge-sweep` commit refuses with `staged_content`

**Symptom**: The final commit step answers `refused` with `staged_content`.

**Likely cause**: The git index holds staged content that is yours, and the sweep never commits it along with its own changes.

**Fix**: Commit or unstage what you have staged, then let the commit step run again.

---

## `/lazy-wiki.knowledge-sweep` proposes no candidate groups

**Symptom**: The step that grows the dictionary reports no candidate groups.

**Likely cause**: Nothing is parked under `Domain(unfiled):` and the sources carry no recognisable subject-area vocabulary yet.

**Fix**: Name the groups you want added, or run the sweep against the dictionary as it stands.

---

## Blocks stay under `Domain(unfiled):` after a sweep

**Symptom**: Some knowledge blocks are still marked `Domain(unfiled):`, and the checker keeps reporting them.

**Likely cause**: This is expected, not an error. When no listed group fits a block, the writer parks it under `unfiled`. It surfaces on every check until it is filed.

**Fix**: Nothing to repair. The next `/lazy-wiki.knowledge-sweep` offers the parked blocks' cluster again; a cluster too thin or ambiguous to name honestly is reported with the reason it stayed parked.
