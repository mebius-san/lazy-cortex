---
chapter_type: block
summary: "Bootstrap and maintain lazycortex-wiki: install, configure scopes, axes, domains, mirror, terms and structure, and audit for integrity."
last_regen: 2026-12-30
diagram_spec:
  - anchor: "Settings and unconditional experts"
    request: "Flow diagram of the first part of lazy-wiki.install, in this order: it first creates the wiki template directory and syncs the shipped lazy-wiki rules into the rules directory, overwriting a diverged rule mirror from the shipped source without prompting; only then it writes the wiki, structure and terms settings sections (wiki carries a repository-wide tag_axes vocabulary seeded empty and an exclude list seeded with docs/structure.md; structure carries its own exclude list seeded with docs/structure.md and .memory/**), unions the doc-kind axis into the repository-wide vocabulary, seeds agent-model tiers, and composes the wiki.terms-curator, wiki.structure-curator and wiki.tag-curator experts unconditionally; then it continues to the scope-dependent part."
  - anchor: "Scope-dependent experts and routines"
    request: "Flow diagram of the scope-dependent part of lazy-wiki.install: it reads a wiki plan (routine-plan) and, only while the wiki has at least one scope, composes the wiki.curator expert and registers lazy-wiki.scan, lazy-wiki.scan-deletes, lazy-wiki.relink-weekly, lazy-wiki.doctor-apply and lazy-wiki.tag-normalize — with no scope it removes them instead, keeping lazy-wiki.doctor-apply while a removed scope's leftovers or an open wiki incident wait, or for the domain tree, a terms scope or the structure map, and keeping lazy-wiki.tag-normalize only for the domain tree; no daemon gate withholds any of it."
  - anchor: "Optional extras and hand-over"
    request: "Flow diagram of the last part of lazy-wiki.install, which comes after the experts and the scope-dependent routines: it adds the wiki.domain-writer expert and its three domain routines (scan, weekly full pass, collect) only when wiki.domains is configured, and one lazy-wiki.mirror-sync.<scope-id> routine per scope carrying a mirror block; when no wiki scope is configured it prints a one-line pointer naming /lazy-wiki.configure and launches nothing; then it registers the plugin-CLI Bash allow-pattern and reports. No rule sync happens in this part and there is no hand-over to lazy-wiki.configure."
  - anchor: "Branches"
    request: "Flow diagram of lazy-wiki.configure's six branches: default scope (create, edit or remove), domains, mirror, terms, structure, vault. Creating or editing collects config one question at a time and writes it into lazy.settings.json. The scope branch only narrows the vault's tag_axes vocabulary and adds exclusions on top of the vault's own exclude list; both vault-wide lists are edited through the vault branch. Removing a scope is a separate path: it collects no scope fields and applies no limits, it deletes the scope entry and cancels the curator jobs the scope still has queued."
  - anchor: "Hand-over after writing"
    request: "Flow diagram of what lazy-wiki.configure does after a branch writes lazy.settings.json. Scope and mirror branches refresh the navigation rule's Coverage section and commit the rule if it is tracked. Then the scope branch runs lazy-wiki.install only when it created the first scope or removed the last one. The terms branch (with a terms scope on record) and the structure branch run lazy-wiki.install only when lazy-wiki.doctor-apply is not registered. After that the run ends with its report; lazy-wiki.configure never hands over to lazy-wiki.audit."
  - anchor: "Audit"
    request: "Flow diagram of lazy-wiki.audit, which is read-only. It audits the wiki scopes via the CLI, then reports on the terms scopes and the structure map by reading plus a curator dispatch in report mode; it labels fixable wiki findings and names `\"${LAZYCORTEX_PYTHON:-python3}\" <wiki-cli> doctor <scope-id> --apply` — run by hand, or applied daily by the scheduled lazy-wiki.doctor-apply routine — as their repair route. The skill itself writes nothing. /lazy-wiki.help is optional orientation at any point."
source_skills:
  - lazy-wiki.install
  - lazy-wiki.configure
  - lazy-wiki.audit
  - lazy-wiki.help
source_sha: d7b529cf9b284a7412ca71f48dfa948f4fe136b4
surface_sha: 748e323c53f838034bbcba94619204230862c4cbf9a5822ccdda3ec062e9cd20
code_sha: 4766cc9bbd070cc0764fcb857f7bd1e4410ddeebb772bd680bcfb164e6adbde1
---
# Bootstrap and maintain lazycortex-wiki

Getting `lazycortex-wiki` running in a project takes three ordered moves: install the plugin infrastructure, configure at least one scope — and, as you need them, the plugin's other facilities (the vault-wide axis vocabulary and exclusion list, domain-spec generation, a mirrored foreign repo, a terms dictionary, the project-structure map) — then audit everything to confirm it stays coherent. After setup these same three skills remain your go-to tools whenever you add a scope, wire up a new facility, onboard a new contributor, or want a health check after a large restructure.

## When you'd use this

- Starting fresh: you've enabled the plugin and want the `wiki.terms-curator`, `wiki.structure-curator`, and `wiki.tag-curator` experts composed and the navigation and structure rules synced. The git-watch and weekly-scan routines and the `wiki.curator` expert run only while the wiki has a scope: install registers them once a scope exists and removes them again when none is left. The weekly `lazy-wiki.tag-normalize` sweep also stays for a domain-spec tree, and the daily `lazy-wiki.doctor-apply` pass stays for as long as it has work (a domain tree, a terms dictionary, the structure map, a removed scope's leftovers or an open wiki incident). A fresh project with no scope is told the wiki is off (`/lazy-wiki.configure` adds one).
- Taking a scope out: run `/lazy-wiki.configure` with the scope's id and choose `remove`. Any curator jobs the scope still has queued are cancelled as part of the write, and the report names how many; a job already running when the scope goes is refused by the wiki on its own and writes nothing. Its documents and topics index are left as they are; the daily `lazy-wiki.doctor-apply` routine clears the summaries, connectors, See-also sections and index it left behind. Removing the last scope turns the wiki off.
- Adding a new scope to an existing install: run `/lazy-wiki.configure` to define the path globs, which axes of the vault's vocabulary this scope uses, and exclude globs beyond the repository-wide list, without touching the existing scopes — the topics-index path is derived from the scope's own first glob (`specs/**/*.md` puts the index at `specs/topics.md`) and the review-skip and folder-note filters are seeded automatically, so none of the three is asked. The mandatory `doc-kind` classification axis is already in the vault's vocabulary for you — it is never something you type in.
- Growing or trimming the vault's tag axis vocabulary, or the exclusions every scope inherits: run `/lazy-wiki.configure vault` to edit `tag_axes` and `exclude` directly, rather than through any one scope.
- Turning on domain-spec generation: run `/lazy-wiki.configure domains` to point the wiki at your code's `Domain(…)` markers and a dictionary of domain groups, so a docs tree gets generated and kept current.
- Mirroring a foreign repo's markdown into the vault: run `/lazy-wiki.configure mirror` against an existing scope so the mirrored files become ordinary wiki nodes, curated like anything local.
- Setting up a terms dictionary: run `/lazy-wiki.configure terms` so the documents in a scope share one agreed word per concept instead of drifting onto synonyms. The dictionary is a directory with one file per term, and the documents link their uses of a term to its file.
- Wiring the project-structure map: run `/lazy-wiki.configure structure` to define depth profiles and exclusions so three routines keep `docs/structure.md` current as files move.
- Verifying integrity after a large refactor or import: run `/lazy-wiki.audit` to surface orphan topics, broken See-also links, stale glosses, and index desync in the wiki scopes — plus terminology drift in any terms dictionary, divergence in the structure map, and a domain doc carrying a tag axis the vault vocabulary doesn't declare — before they accumulate.

## How it fits together

`/lazy-wiki.install` is the foundation. It detects whether the plugin is enabled at project or user scope, resolves the path for `lazy.settings.json`, creates the `~/.claude/templates/wiki/` (or `.claude/templates/wiki/`) directory, and syncs both rules the plugin ships — `lazy-wiki.navigation` and `lazy-wiki.structure` — into the consumer's rules directory. It seeds the `wiki`, `structure`, and `terms` settings sections (each idempotent — never overwritten once present; the `terms` section is seeded in its current shape, where each scope names its dictionary directory, and an older section is brought to it by the core settings ladder); the `wiki` section carries a repository-wide axis vocabulary (`tag_axes`, seeded empty) that every scope only ever narrows from, and a repository-wide exclusion list (`exclude`, seeded with `docs/structure.md`) that every scope's own exclusions sit on top of — neither is a per-scope list. The `structure` section carries its own, separate exclusion list — mandatory, not vault-wide — seeded with two entries: `docs/structure.md` (so the map never describes itself) and `.memory/**` (so a note an expert lands as its own commit doesn't wake the structure-scan routines and dispatch the curator that wrote it right back into a loop); a `structure` section written before this second entry was mandatory gains it automatically the next time you re-run install, with every other value left untouched. Install unconditionally unions the `doc-kind` classification axis, the mandatory dimension that says what a node is by form (`design`, `skill`, `rule`, …), into that repository-wide vocabulary — this runs again on every re-install, so the axis is already there before any scope exists, and a scope reaches it by narrowing the vault's vocabulary rather than declaring its own. It seeds agent-model tier entries for the curators and the domain-spec writer from `lazycortex-core`'s defaults, and composes three curator experts unconditionally — `wiki.terms-curator`, `wiki.structure-curator`, and `wiki.tag-curator` — plus a fourth, `wiki.curator`, only while the wiki has a scope (all four carry `can_commit_in_repo: true`, since each writes directly into the working tree — node content, the dictionary, the structure map, and the tag dictionary respectively). Which of the wiki's own experts and routines exist is decided by a **wiki plan** that install computes from the scopes on record, the domain tree, the terms scopes, the structure map, what removed scopes left behind, and the wiki's open incidents: with a scope, everything is registered; with none, `lazy-wiki.scan`, `lazy-wiki.scan-deletes`, `lazy-wiki.relink-weekly` and the `wiki.curator` expert are removed (its model-tier entry stays for a later scope), while `lazy-wiki.doctor-apply` stays while leftovers of the removed scopes or an open incident wait, or for the domain tree, a terms scope or the structure map, and `lazy-wiki.tag-normalize` stays for the domain tree. Nothing is gated on a daemon — a registered routine fires via `/lazy-runtime.tick` even on a checkout running no daemon, so `daemon.enabled` withholds nothing this skill writes (that flag only reaches the supervisor unit and metrics endpoint that `/lazy-core.daemon-setup` installs; to have a daemon fire the routines on its own, run that skill, otherwise tick them by hand with `/lazy-runtime.tick`). While the wiki has a scope, install registers a git-watch routine (`lazy-wiki.scan`) that processes changed files on every commit, a companion (`lazy-wiki.scan-deletes`) that prunes See-also links pointing at deleted nodes and rebuilds the topic index, a weekly full-scan (`lazy-wiki.relink-weekly`), a daily sanitizer (`lazy-wiki.doctor-apply`) that applies only the wiki CLI's pure index/link repairs across every scope, clears what removed scopes left behind (the summary, connectors, source hash and See-also section of a document no scope covers, and a topics index no scope owns), and commits what it fixed (it ends by rechecking the incidents the wiki left open in the error ledger, closes each one whose cause is gone, and queues one more `wiki.terms-curator` job for a terms incident only the curator can settle), and a weekly tag-normalization sweep (`lazy-wiki.tag-normalize`) that dispatches `wiki.tag-curator` once per tag surface to consolidate the axis values actually in use into one canon and rewrite `docs/tags.md` — the advisory tag-values dictionary — to match. When `wiki.domains` is configured, install additionally composes the `wiki.domain-writer` expert and registers the three domain routines, unconditionally like the rest (`lazy-wiki.domain-scan` on every commit, `lazy-wiki.domain-full` weekly as insurance against a missed wake, and `lazy-wiki.domain-collect` every minute — the writer works on one domain group per job and only returns files — the group's folder note plus one document for every changed `Domain(…)` comment — and this routine writes every returned file, refreshes `domains.md`, and commits them — a pass takes only as many finished jobs as fit within the routine's timeout, and the rest wait, finished, for the next pass — so a writer can never leave an uncommitted file behind; a job whose return is missing a required file, is empty, or carries a file nobody asked for fails the tick as a routine error rather than landing partially). For every scope carrying a `mirror` block, install registers that scope's own `lazy-wiki.mirror-sync.<scope-id>` schedule routine. As part of the install, it adds `Bash("${LAZYCORTEX_PYTHON:-python3}" *)` to the `settings.local.json` allow-list of the install's scope (`.claude/settings.local.json` for a project install, `~/.claude/settings.local.json` for a user-scope one) so curator subprocesses dispatched by the daemon's `dontAsk` permission mode can reach the plugin CLI without being silently denied. The skill is idempotent: re-running it never overwrites values you've already customised, and if no scopes exist yet it points you at `/lazy-wiki.configure` rather than launching it for you.

In a repository with nested projects, install and the configure wizard edit the nearest `.claude/lazy.settings.json` found from where you run them, walking upward within the checkout and falling back to the checkout root when none is nearer. The sections the runtime daemon reads (`experts`, `agent_models`, `routines`), the rules directory, and `settings.local.json` always stay at the checkout root on a project install. On a user-scope install they live under `~/.claude/`.

`/lazy-wiki.configure` is the wizard, and it has grown six mutually exclusive branches — the plain invocation edits a **scope**; `domains`, `mirror`, `terms`, `structure`, and `vault` configure the plugin's other facilities. Every branch collects one question at a time and orients you first with a short summary of what it governs, so you're never answering in vocabulary you haven't seen defined.

- **Scope branch** (`/lazy-wiki.configure`) — the one you run first. It walks you through the scope id, path globs (markdown, code, or both), exclude paths beyond the repository-wide `wiki.exclude` list (skipped entirely for a scope covering the spec catalog — `/lazy-spec.install` already seeds those exclusions), and which of the vault's tag axes this scope narrows to (leave it blank and the scope speaks the whole vocabulary — a scope can only narrow the vault's axes, never widen them or invent one of its own). The `topics.md` index path is not asked: it is derived from the scope's own first glob and announced, so a scope covering `specs/**/*.md` indexes at `specs/topics.md`, beside the material it catalogues. Two sub-filters are seeded automatically and never asked either: `folder_note: false` (a note named after its own folder is a navigation node, not a document, and stays out of the wiki on every path, unless its frontmatter carries `spec_doc_type` or `spec_owner_doc`, which makes it a document that is curated and linked like any other) and a review-skip filter (documents currently under review, `review_active: true`, are left out of curation until review closes). Re-running with the same id asks whether to edit or remove the scope: edit shows the current values, remove deletes the entry, cancels the curator jobs the scope still has in the queue (the report names the count; a job already running is refused by the wiki on its own and writes nothing), and leaves its documents and index alone for `lazy-wiki.doctor-apply` to clean up. After writing the scope, it refreshes the `## Coverage` section of the installed `lazy-wiki.navigation` rule — one bullet per scope built from that scope's `paths`/`exclude_paths` — and commits the rule when it's tracked (with no scope left, the rule's `When to query` and `Coverage` sections are dropped, and the first scope created later brings them back). Finally it aligns the runtime with the scopes: when this run created the first scope or removed the last one, it runs `/lazy-wiki.install` for you so the wiki routines and the `wiki.curator` expert are registered or removed to match; any other change leaves them as they are. Exclusions also follow split documents: a file that names an existing owner document in `spec_owner_doc` is left out whenever a glob matches that owner, or the owner's own owner. This holds for a scope's `exclude_paths`, the repository-wide `wiki.exclude`, and a terms scope's `source_exclude` and `link_exclude`. A part whose owner is missing is judged by its own path alone.
- **Domains branch** (`/lazy-wiki.configure domains`) — sets `wiki.domains`: the code globs to scan for `Domain(…)` markers (asked every run), the domain-groups dictionary path and the output directory for the generated docs tree (a first run takes the shipped defaults — `docs/guidelines/domain-groups.md` and `docs/domains` — without asking; only edit mode lets you move either), and the language to write the generated docs in, as an ISO 639-1 code — detected from your existing specs and offered as the default (asked every run). Typing a free-form language name (`Russian`, `English`) instead of a code is converted to the code automatically before the write, and a value already on record that is still a free-form name is normalised the same way on the next edit run. A missing dictionary file is created holding only a `# Domain groups` heading, and you are told it was created empty; an existing file is never touched. It warns when a configured wiki scope's globs already reach the output directory, since the tree is excluded from every scope structurally and such a glob claims nothing there. When it finishes it prints two pointers and asks nothing: run `/lazy-wiki.install` to register the domain-writer expert and the domain routines, and run `/lazy-wiki.knowledge-sweep` to backfill `Domain(…)` markers across existing code or re-file them after a dictionary change — the sweep covers the code of every language an enabled language plugin reads.
- **Mirror branch** (`/lazy-wiki.configure mirror`) — nests a `mirror` block inside an **existing** scope: the source repo's git URL and branch, which markdown globs to pull (plus excludes for the source's own service files), and the vault directory the mirror lands in. It adds `<mirror_path>/**` to that scope's `paths` automatically, so the mirrored files become curated nodes without a second configuration step, and refreshes the navigation rule's Coverage the same way the scope branch does.
- **Terms branch** (`/lazy-wiki.configure terms`) — create, edit, or remove one scope of the `terms` section: which documents the dictionary serves and `source_exclude` — documents the dictionary still serves but never learns terms from (the standard tool-report globs, and optionally plan documents; the parts of a split report follow the report). The dictionary directory is not asked about: a first run takes the shipped default `docs/terms`, one markdown file per term, created (with an empty `.gitkeep` so git tracks it) if absent and never touched if it exists. Edit mode keeps the directory on record and refuses to move it, because every document of the scope links to the term files at their current path — a move would leave each of those links pointing at nothing. The wiki keeps every dictionary directory out of the wiki scan, the structure watch, the term sources and the curator's link edits on its own, so the wizard no longer adds anything to a wiki scope's `exclude_paths`. It refuses a `paths` overlap with another terms scope up front, since one document can only belong to one dictionary. It registers the scope's own `lazy-wiki.terms-scan-<id>` git-watch routine — unconditionally, same as every other wiki routine. Creating a scope also queues one curator sweep over the documents the scope already covers (the scan routine only sees documents that change from now on), and records a marker so a later `/lazy-core.setup` does not queue the same sweep again. If the daemon runs in another checkout, nothing is queued here; the wizard names that checkout and the order to follow — commit and push `.claude/lazy.settings.json`, pull in the daemon checkout, then run the sweep there. Removing a scope asks whether to keep or delete the dictionary directory with its term files (and refuses to delete a directory that holds a git repository), and deletes the scope's sweep marker. A scope still carrying `legacy_file` has not had its dictionary migrated from one file to a directory: the wizard says so and points at `/lazy-core.setup`, which runs the migration — the wizard never migrates. After registering or removing the scan routine, the branch checks for the daily `lazy-wiki.doctor-apply` routine, which closes this section's incidents; when it is missing and a terms scope is on record, the wizard runs `/lazy-wiki.install` to register it.
- **Structure branch** (`/lazy-wiki.configure structure`) — sets `depth_profiles` (named classes of globs, each with a depth of `file`, `dir`, or `brief`) and the `exclude` list for the fixed-path project-structure map, `docs/structure.md` (the wizard always keeps the map itself in `exclude`, so the map never describes itself; it does not force `.memory/**`, the experts' memory notes, which the next `/lazy-wiki.install` run adds back if your list dropped it). It registers three git-watch routines — for new, deleted, and renamed files — since `renamed_files` exposes different placeholders than the other two and needs its own request template; the map describes the tree's shape, not file contents, so the scan deliberately does not watch plain content edits — only a file appearing, disappearing, or moving triggers a dispatch. Every changed path the tick observes reaches the curator as one job — the routines carry no grouping key of their own, since the curator's batch request already expects every changed path in one list, and a routine still carrying a per-file or per-directory grouping key from before this shape is drift `/lazy-wiki.audit` flags and this branch's re-registration clears. Once the routines are registered, the branch also builds the initial `docs/structure.md` itself when it's missing (via `/lazy-wiki.structure rebuild`), rather than leaving that as a step for you to remember — the routines only ever keep an existing map current, they never create one. The branch also makes sure the daily `lazy-wiki.doctor-apply` routine, which closes this section's incidents, is registered, and runs `/lazy-wiki.install` when it is missing.
- **Vault branch** (`/lazy-wiki.configure vault`) — edits the three repository-wide keys directly rather than through any one scope: `tag_axes`, the closed axis vocabulary the whole vault classifies against; `exclude`, the glob list unioned into every scope's `exclude_paths`; and `language`, the optional ISO 639-1 code the wiki's own writers (the curator's summaries and glosses) write in. The wizard keeps `doc-kind` and `docs/structure.md` no matter what you type, and every `/lazy-wiki.install` run also adds `doc-kind` back to the vocabulary. Removing any other axis is flagged before it's written, since every node already tagged on that axis goes unknown and every scope narrowed to it silently loses it. The language question is read-first: pick `inherit` and nothing is written, so the wiki follows the repository-wide top-level `language` (`en` if that's unset too) and the next vault run asks again. Pick `set-own` to record a code just for wiki writers; a code on record is never re-asked. It's a separate setting from the Domains branch's own `wiki.domains.language`, which only governs the generated domain-spec docs.

`<wiki-cli>` stands for the wiki plugin's `bin/lazycortex-wiki` file — `${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-wiki` inside a skill (Claude Code substitutes the root the skill was loaded from, so no lookup is needed); anywhere else, the plugin root that `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-wiki --cwd <repo-root>` prints, which `/lazy-wiki.install` uses itself to find the plugin's rules and templates; `<core-cli>` stands for the core plugin's `bin/lazycortex-core` file. That lookup tries, in order, the `$LAZYCORTEX_PLUGIN_DIRS` entry for the plugin, the sibling source tree beside the core plugin's own, and last the install that `~/.claude/plugins/installed_plugins.json` records for this repository or for you. Reading that registry file by hand is not a substitute: when an exported directory or the sibling tree names the sources, the file hands back the previous publish instead. The plugin cache is never searched for it — it keeps every version ever installed, so a search can land on a stale one. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

`/lazy-wiki.help` prints the plugin's one-screen cheatsheet — every skill and expert it ships, in one block, verbatim — and writes nothing. Reach for it whenever you need a reminder of which verb does what; it is optional orientation, not a step of the setup order.

Every wiki expert queues behind the rest. The runtime serves ready jobs by the expert's `priority`, lower first, and an entry with no `priority` counts as 100. The wiki experts keep generated files in step with documents someone else just changed, so their jobs should wait until no other expert has a job ready. Install therefore seeds `priority: 500` on all five wiki experts — `wiki.curator`, `wiki.terms-curator`, `wiki.structure-curator`, `wiki.tag-curator`, and `wiki.domain-writer` when `wiki.domains` is configured. An expert entry already on record that lacks the key gets it on the next install run, with no question; a `priority` already on record is yours and is never rewritten. The install report carries one `experts.<expert-key>/priority: seeded|kept` line per existing wiki expert entry, so you can see which entries were backfilled and which kept their own value.

Every wiki expert also runs with only the plugins its work names. A job loads the skills, agents, rules and start-up hooks of every plugin it keeps, and pays for them on each turn, so install seeds a `plugins` list on each of the same five entries: the wiki plugin (for its CLI and navigation rules) and the obsidian plugin (for vault-safe markdown) on every one, plus the diagram plugin on `wiki.curator` and `wiki.domain-writer`, the two writers that follow the markdown prose protocol (`lazycortex-core:lazy-core.markdown-prose`). Install also attaches that same protocol to the routines that dispatch those writers: `lazy-wiki.scan` and `lazy-wiki.relink-weekly` for `wiki.curator`, and, when `wiki.domains` is configured, `lazy-wiki.domain-scan` and `lazy-wiki.domain-full` for `wiki.domain-writer`. The attachment is a union, so a protocol you added to a routine yourself stays. As with `priority`, an entry already on record that lacks the key gets it on the next install run with no question, and a `plugins` list already on record is yours and is never rewritten. The install report carries one `experts.<expert-key>/plugins: seeded|kept` line per existing wiki expert entry.

On every run, install also brings the three structure-scan routines' `path_filter` current without a question: it is derived from the `structure` section and from the dictionary directories of your terms scopes (which the map never describes), so a routine registered before a terms scope named its directory is healed on the next install.

The same pass heals one more setting on two of those routines. `lazy-wiki.structure-scan` (new files) and `lazy-wiki.structure-scan-deletes` (deleted files) carry `pair_renames: true`, because a renamed path travels through its own `lazy-wiki.structure-scan-renames` job and the other two routines must not see the same rename a second time as an addition plus a deletion. Without it, a curate job enters the new path afresh and the rename job no longer carries a moved directory's description over to its new name. A routine registered before this setting existed gets it on the next install run, with no question. Everything else on those routines stays as the configure wizard or you left it, including any extra protocol you attached; install only corrects what the plugin itself knows (the watch, the filter, the dispatch shape), and a missing shipped protocol is added without removing yours.

`/lazy-wiki.audit` audits a single scope or every configured wiki scope, and — in the same run — the terms dictionaries and the structure map, if either is configured. It is read-only from start to finish: it never applies a repair itself, and it writes nothing. For wiki scopes it surfaces findings at four severities (`PASS`, `INFO`, `WARN`, `FAIL` — a check that ran with nothing wrong is a `PASS`) and labels which are fixable: orphan topics, index desync, and a stale index after a node moves or a tag lands on an untracked node (`topics.md` links that point at nothing, or a tagged node the index doesn't yet mention) — all repaired by rebuilding the topic index, non-canonical See-also link paths (rewritten to the canonical target), broken See-also lines (dropped), and stale glosses (refreshed) — plus, in a whole run, the repo-level `retired` findings `retired-node` and `retired-index` (what a removed scope left in documents no scope covers, and a topics index no scope owns; their route is `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor --apply` without a scope id) — each fixable finding names `Bash("${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor <scope-id> --apply)` as its repair route, the same command the scheduled `lazy-wiki.doctor-apply` routine runs daily (with `--commit`) on your behalf, so you can either run it by hand or let the routine catch it. A third wiki-scope check stands apart from the fixable/report-only split: a scope whose `exclude_paths` swallow everything its `paths` admit is flagged `WARN scope-self-nullified` — the scope indexes nothing, its declared `topics_index` never gets built, and every session the navigation rule sends to that index finds it empty; the finding says that removing the offending glob would wake a curator job for every file the scope then covers, so lifting the exclusion is a deliberate choice, not a typo fix — it gives no file count, a finding states what is, not what a repair nobody has run would cost. Everything else — including the domain-generation checks (a stale hash, an unknown group, a missing gloss, a scope glob reaching the structurally-excluded output tree, a generated domain doc carrying a `wiki/<axis>/…` tag whose axis isn't in `wiki.tag_axes`) and the mirror checks (an orphaned clone, local edits a sync would overwrite, `paths` not covering `mirror_path`) — is report-only, with its own hand-repair route named alongside the finding. Three domain findings carry `/lazy-wiki.knowledge-sweep` as a second route: `domain-group-unknown` (add the group to the dictionary by hand, or let the sweep grow the dictionary with you and re-file the blocks under the groups you accept — the better route when several groups are reported at once or blocks are parked under `Domain(unfiled):`), `domain-dictionary-missing` (seed an empty skeleton with `/lazy-wiki.configure domains`, or let the sweep build a populated dictionary from the code's own domain vocabulary — the better route for a repo whose code already carries domain knowledge), and `domain-blocks-unvalidated` (code carries `Domain(…)` blocks, in any language an enabled language plugin reads, and no dictionary exists to validate their groups; with `wiki.domains` configured, run the sweep, and without it run `/lazy-wiki.configure domains` first, then the sweep). For terms scopes and the structure map, the audit pairs two kinds of check: configuration and format problems the skill judges directly by reading (a terms scope naming no dictionary directory, or still carrying `legacy_file` — its route is `/lazy-core.setup`, or the `terms-migrate` verb run through the interpreter as `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-migrate --repo <repo-root>`, after which you commit what it changed; a term file whose name is not the stem its title gives, two term files whose names differ only in letter case, a definition longer than three lines or split into two paragraphs; a document still carrying a legacy `## Terms` section, for which the finding names a one-document curator job queued with `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> terms-sweep --dispatch --repo <daemon checkout> <document path>`; a missing dictionary directory is only an `INFO` — it appears with the first term; overlapping scope globs, a routine whose filter no longer matches, one of the structure map's three scan routines registered while `docs/structure.md` doesn't exist yet, `docs/structure.md` missing from the repository-wide `wiki.exclude` while some scope's `paths` still cover it) — plus the one hard `FAIL` in this section, `structure-watch-filter`: it runs the CLI's `structure-watch-config --check` rather than judging by reading, comparing what the three structure-scan routines actually watch against what the map's `depth_profiles` and `exclude` say they should — and flagging any routine still carrying a retired per-file or per-directory grouping key — and reports a mismatch per routine. This one is a `FAIL`, not a `WARN`, because the cost is unbounded: a routine with no filtering dispatches jobs for trees the map doesn't describe at all, and a routine still grouped per file or per directory splits one tick's changes into many jobs instead of the single job carrying every changed path the curator's batch request expects — either way a single large refactor commit can burn a day's job budget on jobs that all answer `noop`; the repair is re-running `/lazy-wiki.configure structure`, which re-registers the drifted routines. The audit's second kind of structure/terms check hands meaning problems to the owning curator in report mode — `wiki.terms-curator` returns divergence / missing / duplicate / dead terms, `wiki.structure-curator` returns entries the map and the tree disagree on. Neither curator writes anything in this mode. Every finding the audit prints carries its own repair route; terms and structure findings are never batch-applied — each is decided with you one at a time, since which word is "right" is a judgment call, not a default, and a document under active review or inside an upstream mirror is never touched either way.

## Common adjustments

**Changing a scope's path globs, exclude paths, or which vault axes it narrows to** — run `/lazy-wiki.configure` again with the same scope id. Edit mode shows the current values so you can update only what you need; the navigation rule's Coverage section refreshes to match automatically. The review-skip and folder-note filters are seeded automatically rather than asked — edit `lazy.settings.json[wiki.scopes][<id>].filter` by hand for a different predicate.

**Growing, trimming, or renaming the vault's tag axis vocabulary, or its repository-wide exclusions** — run `/lazy-wiki.configure vault`; it shows the current `tag_axes` and `exclude`, keeps `doc-kind` and `docs/structure.md` in place regardless of what you type, and warns you before writing a set that drops an axis some node already carries. This is also the fix when `/lazy-wiki.audit` reports a generated domain doc using a tag axis the vault vocabulary doesn't declare — either the axis belongs in `wiki.tag_axes`, or the dictionary group's tag needs correcting.

**Setting or changing the language the wiki's own writers write in** — run `/lazy-wiki.configure vault`; while no code is recorded, every run asks whether the wiki should inherit the repository-wide `language` (the default, which writes nothing) or record its own ISO 639-1 code, and it never re-asks once a code is on record. This is separate from the generated domain docs' language, which lives under `/lazy-wiki.configure domains` instead.

**Removing a scope, or turning the wiki off** — run `/lazy-wiki.configure` with the scope's id and pick `remove`. The scope's queued curator jobs are cancelled so nothing keeps curating a scope that no longer exists, the navigation rule's Coverage drops the scope, and the documents and topics index it curated stay untouched until the daily `lazy-wiki.doctor-apply` routine strips the curation and the index (or you run `"${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor --apply` yourself). Removing the last scope runs install, which removes the scan, prune and relink routines and the `wiki.curator` expert; adding a scope later brings them back.

**Adjusting domain-spec generation** — run `/lazy-wiki.configure domains` again; it shows the current code globs, dictionary path, output directory, and language and lets you change any of them.

**Growing the domain-groups dictionary or backfilling `Domain(…)` markers** — run `/lazy-wiki.knowledge-sweep`; it works on code in any language an enabled language plugin reads, needs `wiki.domains` configured first, and is also the route for `domain-group-unknown`, `domain-dictionary-missing` and `domain-blocks-unvalidated` findings from `/lazy-wiki.audit`.

**Changing a mirror's source or destination** — run `/lazy-wiki.configure mirror` again against the same scope; re-running install afterwards registers the schedule routine if it isn't already.

**Editing a terms dictionary's scope, or removing one** — run `/lazy-wiki.configure terms`; edit mode changes the served documents and `source_exclude` but never moves the dictionary directory, and the remove path offers to keep or delete the directory with its term files, unregisters the scan routine and deletes the scope's sweep marker.

**Migrating a dictionary that still lives in one file, or clearing legacy `## Terms` sections** — run `/lazy-core.setup`; its migration step converts a scope that still carries `legacy_file` into a dictionary directory. For a document the audit flags as still carrying a `## Terms` heading, queue the curator job its finding names (the daemon runs it, or `/lazy-runtime.tick --drain` when no daemon runs); a document under an open review round waits until the review ends.

**Applying a terminology decision the audit surfaced** — each divergence finding names the substitution to run for one document, but the direction is yours to choose and the audit never runs it itself.

**Reshaping the structure map's classes or depths, or fixing a routine watching the wrong paths (`/lazy-wiki.audit`'s `structure-watch-filter` FAIL)** — run `/lazy-wiki.configure structure`; existing classes are offered for keep/change/remove before you're asked about new ones, and every run re-registers the three scan routines against the current `depth_profiles` and `exclude`, healing any drift the audit flagged.

**Waking up a scope the audit flagged `scope-self-nullified`** — run `/lazy-wiki.configure` against that scope id and narrow or drop the `exclude_paths` glob the finding named; removing it wakes a curator job for every file the scope then covers, so treat it as a deliberate choice rather than a typo fix, not something to do by reflex.

**Checking one scope rather than all** — pass the scope id: `/lazy-wiki.audit <scope-id>`. Omit it to audit every configured wiki scope, plus every terms scope and the structure map, in one pass.

**Updating the rules after a plugin upgrade** — re-run `/lazy-wiki.install`. The rules are install-managed mirrors, so a copy that differs from the shipped source is overwritten from it on the spot: byte comparison decides, and there is no diff preview, no merge, and no question. If you want different content, author your own rule file beside the mirror rather than editing it — an edited mirror is a stale copy by construction and will be replaced on the next run. A project that uses only a terms dictionary or only the structure map, with no wiki scope, needs this re-run after an upgrade too: it registers the daily `lazy-wiki.doctor-apply` routine that closes their incidents.

**Changing the agent-model tier for a curator or the domain writer** — run `/lazy-core.agent-models` to adjust the tier; `lazy-wiki.install` seeds the defaults but never overwrites a value you've already set.

## How the setup flow connects

The three skills run in order; each part below is one of them.

### Install

#### Settings and unconditional experts

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runInstall["lazy-wiki.install"]
  createTemplateDir["Create wiki template directory"]
  syncRules["Sync shipped lazy-wiki rules into rules directory"]
  ruleDiverged{"Rule mirror diverged?"}
  overwriteMirror["Overwrite rule mirror from shipped source, no prompt"]
  writeSettings["Write wiki, structure and terms settings sections<br/>wiki: repository-wide tag_axes seeded empty, exclude seeded with docs/structure.md<br/>structure: exclude seeded with docs/structure.md and .memory/**"]
  unionDocKind["Union doc-kind axis into repository-wide vocabulary"]
  seedTiers["Seed agent-model tiers"]
  composeExperts["Compose wiki.terms-curator, wiki.structure-curator and wiki.tag-curator experts unconditionally"]
  scopeDependent["Scope-dependent part"]

  runInstall -->|create| createTemplateDir
  createTemplateDir -->|sync| syncRules
  syncRules -->|compare| ruleDiverged
  ruleDiverged -->|yes| overwriteMirror
  ruleDiverged -->|no| writeSettings
  overwriteMirror -->|then write| writeSettings
  writeSettings -->|union| unionDocKind
  unionDocKind -->|seed| seedTiers
  seedTiers -->|compose| composeExperts
  composeExperts -->|continue| scopeDependent

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class runInstall entry
  class ruleDiverged guard
  class createTemplateDir,syncRules,overwriteMirror,writeSettings,unionDocKind,seedTiers,composeExperts action
  class scopeDependent success
```

#### Scope-dependent experts and routines

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  readWikiPlan["lazy-wiki.install reads the wiki plan (routine-plan)"]
  checkWikiScope{"Wiki has at least one scope?"}
  composeCuratorExpert["Compose the wiki.curator expert"]
  registerScopeRoutines["Register lazy-wiki.scan, lazy-wiki.scan-deletes, lazy-wiki.relink-weekly, lazy-wiki.doctor-apply, lazy-wiki.tag-normalize"]
  removeScanRoutines["Remove lazy-wiki.scan, lazy-wiki.scan-deletes, lazy-wiki.relink-weekly"]
  checkDoctorApplyNeed{"Removed scope's leftovers, open wiki incident, domain tree, terms scope or structure map?"}
  keepDoctorApply["Keep lazy-wiki.doctor-apply"]
  removeDoctorApply["Remove lazy-wiki.doctor-apply"]
  checkDomainTree{"Domain tree?"}
  keepTagNormalize["Keep lazy-wiki.tag-normalize"]
  removeTagNormalize["Remove lazy-wiki.tag-normalize"]

  readWikiPlan -->|check scopes| checkWikiScope
  checkWikiScope -->|yes| composeCuratorExpert
  composeCuratorExpert -->|then register| registerScopeRoutines
  checkWikiScope -->|no| removeScanRoutines
  removeScanRoutines -->|then check| checkDoctorApplyNeed
  checkDoctorApplyNeed -->|yes| keepDoctorApply
  checkDoctorApplyNeed -->|no| removeDoctorApply
  keepDoctorApply -->|then check| checkDomainTree
  removeDoctorApply -->|then check| checkDomainTree
  checkDomainTree -->|yes| keepTagNormalize
  checkDomainTree -->|no| removeTagNormalize

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px

  class readWikiPlan entry
  class checkWikiScope guard
  class checkDoctorApplyNeed guard
  class checkDomainTree guard
  class composeCuratorExpert action
  class removeScanRoutines action
  class keepDoctorApply action
  class removeDoctorApply action
  class registerScopeRoutines success
  class keepTagNormalize success
  class removeTagNormalize success
```

#### Optional extras and hand-over

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  expertsAndRoutinesDone["Experts and scope-dependent routines added"]
  domainsConfigured{"wiki.domains configured?"}
  addDomainParts["Add wiki.domain-writer expert and three domain routines: scan, weekly full pass, collect"]
  mirrorBlockPresent{"Any scope carries a mirror block?"}
  addMirrorSync["Add one lazy-wiki.mirror-sync.#lt;scope-id#gt; routine per scope with a mirror block"]
  wikiScopeConfigured{"Any wiki scope configured?"}
  printPointer["Print one-line pointer naming /lazy-wiki.configure, launch nothing"]
  registerAllowPattern["Register plugin-CLI Bash allow-pattern"]
  reportResult["Report"]

  expertsAndRoutinesDone -->|check domains| domainsConfigured
  domainsConfigured -->|yes| addDomainParts
  domainsConfigured -->|no| mirrorBlockPresent
  addDomainParts -->|continue| mirrorBlockPresent
  mirrorBlockPresent -->|yes| addMirrorSync
  mirrorBlockPresent -->|no| wikiScopeConfigured
  addMirrorSync -->|continue| wikiScopeConfigured
  wikiScopeConfigured -->|no| printPointer
  wikiScopeConfigured -->|yes| registerAllowPattern
  printPointer -->|continue| registerAllowPattern
  registerAllowPattern -->|finish| reportResult

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class expertsAndRoutinesDone entry
  class domainsConfigured,mirrorBlockPresent,wikiScopeConfigured guard
  class addDomainParts,addMirrorSync,printPointer,registerAllowPattern action
  class reportResult success
```

### Configure

#### Branches

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runConfigure["Run lazy-wiki.configure"]
  pickBranch{"Which branch?"}
  scopeAction{"Create, edit or remove scope?"}
  collectScope["Collect scope config one question at a time:<br>narrow vault tag_axes, add exclusions<br>on top of vault exclude list"]
  collectDomains["Collect domains config<br>one question at a time"]
  collectMirror["Collect mirror config<br>one question at a time"]
  collectTerms["Collect terms config<br>one question at a time"]
  collectStructure["Collect structure config<br>one question at a time"]
  collectVault["Collect vault config one question at a time:<br>vault-wide tag_axes and exclude list"]
  writeSettings["Write into lazy.settings.json"]
  deleteScope["Delete scope entry<br>(no scope fields, no limits)"]
  cancelJobs["Cancel scope's queued curator jobs"]

  runConfigure -->|choose branch| pickBranch
  pickBranch -->|default scope| scopeAction
  pickBranch -->|domains| collectDomains
  pickBranch -->|mirror| collectMirror
  pickBranch -->|terms| collectTerms
  pickBranch -->|structure| collectStructure
  pickBranch -->|vault| collectVault
  scopeAction -->|create or edit| collectScope
  scopeAction -->|remove| deleteScope
  collectScope -->|write| writeSettings
  collectDomains -->|write| writeSettings
  collectMirror -->|write| writeSettings
  collectTerms -->|write| writeSettings
  collectStructure -->|write| writeSettings
  collectVault -->|write| writeSettings
  deleteScope -->|then cancel| cancelJobs

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class runConfigure entry
  class pickBranch,scopeAction guard
  class collectScope,collectDomains,collectMirror,collectTerms,collectStructure,collectVault,deleteScope action
  class writeSettings,cancelJobs success
```

#### Hand-over after writing

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  branchWritesSettings["Branch writes lazy.settings.json"]
  whichBranch{"Which branch?"}
  refreshCoverage["Refresh the navigation rule's Coverage section"]
  commitRule["Commit the rule if it is tracked"]
  scopeOrMirror{"Scope or mirror branch?"}
  firstOrLastScope{"First scope created or last one removed?"}
  doctorApplyRegistered{"lazy-wiki.doctor-apply registered?"}
  runInstall["Run lazy-wiki.install"]
  endWithReport["Run ends with its report, no hand-over to lazy-wiki.audit"]

  branchWritesSettings -->|route| whichBranch
  whichBranch -->|scope or mirror| refreshCoverage
  whichBranch -->|terms with a terms scope on record| doctorApplyRegistered
  whichBranch -->|structure| doctorApplyRegistered
  refreshCoverage -->|then| commitRule
  commitRule -->|continue| scopeOrMirror
  scopeOrMirror -->|scope| firstOrLastScope
  scopeOrMirror -->|mirror| endWithReport
  firstOrLastScope -->|yes| runInstall
  firstOrLastScope -->|no| endWithReport
  doctorApplyRegistered -->|no| runInstall
  doctorApplyRegistered -->|yes| endWithReport
  runInstall -->|then| endWithReport

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class branchWritesSettings entry
  class whichBranch guard
  class scopeOrMirror guard
  class firstOrLastScope guard
  class doctorApplyRegistered guard
  class refreshCoverage action
  class commitRule action
  class runInstall action
  class endWithReport success
```

### Audit

<!-- /lazy-diagram.draw lands the fence here; do not author a code block manually. -->

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  invokeAudit["/lazy-wiki.audit invoked"]
  runCliAudit["Run "${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor via CLI"]
  scopeValid{"Scope known?"}
  stopUnknownScope["Exit non-zero, stop"]
  auditTermsAndStructure["Read terms scopes and structure map config, dispatch curators in report mode"]
  presentFindings["Present findings by severity, label fixable ones"]
  nameRepairRoute["Name "${LAZYCORTEX_PYTHON:-python3}" <wiki-cli> doctor scope-id --apply as repair route"]
  reportOnly["Report delivered, skill writes nothing"]
  handApply["Run by hand"]
  dailyRoutine["Applied daily by lazy-wiki.doctor-apply routine"]
  lazyWikiHelp["/lazy-wiki.help - optional orientation anytime"]

  invokeAudit -->|runs| runCliAudit
  runCliAudit -->|validates| scopeValid
  scopeValid -->|unknown scope| stopUnknownScope
  scopeValid -->|valid| auditTermsAndStructure
  auditTermsAndStructure -->|reports| presentFindings
  presentFindings -->|labels fixable findings| nameRepairRoute
  nameRepairRoute -->|writes nothing| reportOnly
  nameRepairRoute -->|run by hand| handApply
  nameRepairRoute -->|scheduled daily| dailyRoutine
  invokeAudit -->|optional anytime| lazyWikiHelp

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class invokeAudit entry
  class runCliAudit action
  class scopeValid guard
  class stopUnknownScope error
  class auditTermsAndStructure action
  class presentFindings action
  class nameRepairRoute action
  class reportOnly success
  class handApply success
  class dailyRoutine success
  class lazyWikiHelp action
```

## See also

- **audit** block — once scopes are running, the `wiki.audit` skill also appears in the `audit` block alongside the broader integrity tooling.
- **curation** block — after setup, the `wiki.relink` skill drives the actual per-node curation; the `wiki.curator` expert registered here is what it dispatches.
- **domains** block — once `/lazy-wiki.configure domains` is set up, this is where you query the generated domain-spec tree it produces.
- **terms** block — once `/lazy-wiki.configure terms` is set up, this is where writers consult the dictionary this block builds.
- **structure** block — once `/lazy-wiki.configure structure` is set up, this is where you query the project-structure map the registered routines keep current.
