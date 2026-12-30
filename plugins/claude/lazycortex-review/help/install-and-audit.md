---
chapter_type: block
summary: "Bootstrap lazycortex-review in a repo, define document review classes, and validate configuration with a read-only audit."
last_regen: 2026-12-30
diagram_spec:
  anchor: "How install, configure, and audit fit together"
  request: "Show the three-step setup flow: /lazy-review.install seeds settings, dirs, and the routine trio (registered unconditionally, independent of daemon.enabled); /lazy-review.configure adds review classes via wizard; /lazy-review.audit validates the result."
source_skills:
  - lazy-review.install
  - lazy-review.configure
  - lazy-review.audit
source_sha: 3e31261a56aa1f45712991344ac83b0a90734838
surface_sha: 228890f68fa8671da8dba093e817b9330d7d5696c89c7c9c325551b747f79aa6
code_sha: 653d9ba088c3c057ade180e5ac161fde6a654fd8d695d81059ea724f17c31d7f
---
# Install and configure lazycortex-review

Getting lazycortex-review running in a repo is a three-command sequence: install bootstraps the settings scaffold and working directories, configure wires the first document class through a guided wizard, and audit confirms the result is coherent before any review loop starts. All three skills own their corner of `.claude/lazy.settings.json` — you drive the workflow through slash commands and the skills write the file.

"The repo's settings" means the nearest `.claude/lazy.settings.json` found by walking up from the directory you run the skill in, without leaving the current checkout. When the checkout holds a nested project with its own settings file, all three skills work on that project's `review` section; when no nearer file exists, they use the checkout root's. The expert registry and the routines are the exception: one runtime daemon serves the whole checkout, so they always live in the checkout root's settings.

## What's in this block

**`/lazy-review.install`** seeds the repo for review. In an interactive run it installs into the nearest directory holding `.claude/lazy.settings.json` (so a nested project with its own settings is installed into its own), falling back to the checkout root when none is nearer; a headless run, such as one driven by `/lazy-core.autosetup`, installs into the repository path it was handed. It merges the `review` defaults into that project's settings and the `experts` and `routines` defaults into the checkout root's, creates the `.experts/.jobs/` job queue and `.logs/lazy-review/runs/` log tree at the checkout root, and adds the `Bash("${LAZYCORTEX_PYTHON:-python3}" *)` allow-pattern to `settings.local.json` so that cross-skill CLI calls succeed in `dontAsk` permission mode.

The seed registers a trio of routines:

- `lazy-review.coordinator-watch` is the git-watch that turns a commit into a coordinator wake. With its default scope, it fires once per tick and is handed every document that changed since the last one. Each changed document is judged against its own last commit, so a document whose dispatch fails that tick is retried on the next one without touching the documents that already went through. The filter it ships with lets through documents with `review_active` set, and the parts of a split spec document, which carry only `spec_owner_doc`.
- `lazy-review.collect` is the interval postman that lands finished expert payloads.
- `lazy-review.sanitize` is a daily cron sweep that repairs the review loop's stuck-state cases — a lost writer wake, an orphaned review, or markers left behind on a document that no longer exists.

The trio registers unconditionally, regardless of the project's `daemon.enabled` setting — a checkout with no daemon running can still fire the interval, git-watch, and cron routines by hand via `/lazy-runtime.tick`, so withholding the registration would only strip config that tick needs. Whether the daemon itself is up and running them on schedule is `lazycortex-core`'s concern, not this skill's.

Install runs no protocol step of its own and asks nothing about protocols. The seed it writes already supplies the set: the coordinator watch routine carries the coordination playbook the woken coordinator reasons from, and `review.protocols` is seeded with `lazy-core.markdown-dispatcher-callouts` and `lazy-core.markdown-prose` from `lazycortex-core`, which govern the markdown every writer job produces in the vault. The review loop attaches the remaining protocols itself when it dispatches each job, so there is nothing for you to pick. Install never offers optional protocols — reach for `/lazy-routine.offer-protocols` afterwards if you want to attach an extra one to a routine.

Install also seeds the canonical model tier for the plugin's shipped agents (`review.coordinator` and `lazy-review.doc_doctor`) into the project's agent-model configuration, so they run on the right model from the first invocation without a separate setup step. In a vault (a repo with an `.obsidian/` directory), install also drops the `review-callouts.css` snippet into `.obsidian/snippets/` and enables it through the `lazycortex-obsidian` plugin, which owns the vault's Obsidian config (when that plugin is not installed the snippet is copied but left disabled until you install it and re-run install), so the review loop's own callouts — the banner, the operator command channel, and escalation questions — render distinctly from ordinary Obsidian callouts instead of looking alike. The banner and escalation questions are told apart by the `#review/*` tag inside them; the operator command callout is recognised by its `[!todo]` type alone, so a command needs no tag to be styled.

Install is idempotent for values it only ever writes once: a setting, directory, or file that already matches what install would write is left untouched. The routine trio is different — install reconciles it on every run rather than merging only absent keys in. Each of the three routines owns a short list of keys derived from its own shape: the watch owns its dispatch type, its CLI verb, and its git-watch path filter (re-derived from the current `review.watch_root`); the postman owns its verb alone; the sanitizer owns its dispatch shape and verb. Those owned keys are corrected on every run, even if something else changed them since the last install. A shipped key a registration never carried is filled in, and everything else the registration carries is left exactly as recorded. The path filter has one refinement: a checkout with several settings roots shares one watch, so install replaces only the entry for the root it is run for and keeps the other roots' entries.

Values install never owns (`interval_sec`, `timeout_sec`, `priority`, `cron`, `branch`, `protocols`, and the watch routine's `filter` block, which is where another plugin's own routine-filter seed lands) are always the operator's: a re-run never overwrites what is recorded there, so the protocols you have set on the watch routine stay as you left them. A run that only refreshed an already-registered routine back onto its owned keys still reports itself as `installed`, not `already-installed` — "no changes worth reporting" only holds when every routine came back `unchanged` and nothing else moved either.

Install also keeps `review.watch_root` current on every run, not just at first setup — the same widening `/lazy-review.configure` applies when it adds a class. The new root is the common directory of the recorded root and each configured class's own glob root: a glob without `**` reduces to `.`, one with `**` reduces to its longest wildcard-free directory prefix. The change only ever widens the scanned tree, so an operator's narrower value survives as long as every class still sits under it, and a class another plugin adds later reaches the watch automatically on the next install — with no need to run `/lazy-review.configure` again just to pick it up.

Running install on a repo that was set up before the coordinator loop existed also migrates it in the same pass, unconditionally: it retires the old `lazy-review.scan` routine (its `process-file` consumer is gone with the script state machine), derives `review.watch_root` from that routine's former path globs so the new watch keeps scanning the same tree, and drops the retired `history` group from every class's expert assignments (the coordinator now writes `# Review log` itself, so a link to a dedicated historian expert points at nothing). None of this touches an operator-set `review.watch_root` — a value already on record always wins over the one-time migration derivation, independent of the every-run widening described above.

A watch routine registered by an earlier release filters on `review_active` alone, and install leaves that filter as it is. `/lazy-core.setup` runs a migration step after the installs that adds the condition for the parts of a split document.

The version stamp on the `review` settings section belongs to `lazycortex-core`. A `review` section that install creates is stamped with core's current version in `_version`. A section your settings file already carries keeps the `_version` it has, or stays without one.

**`/lazy-review.configure`** turns an empty `review.classes` block into a live class definition. It edits the nearest `.claude/lazy.settings.json` from where you run it, within the current checkout, and stops with a request to run `/lazy-review.install` first if that file does not exist. The wizard collects the glob pattern that identifies which documents belong to the class, a short unique identity token for the class (used to find and extend the entry on a later run), the main-writer assignments, any `validation` or `terminal` section definitions, and the edit-marker style when none is on record. A token of the form `<type>@<product>` scopes the class to one product; when several such classes cover the same typed document, the class whose globs anchor on the most leading literal path segments — the innermost product's — takes priority, so a nested product's own class always outranks an ancestor's whatever order the classes were configured in.

Every question is read-first: if a value is already recorded in the settings file the wizard skips the prompt and reuses the persisted value silently, and every prompt it does ask opens with a short context block — where in the wizard you are, what's already on record, and why the question can't be derived — before the question itself. A fully-configured class reruns silently, while a genuinely new one explains itself as it goes. Once all values are collected, the skill writes them back in one step: a class with the same identity token is replaced (keeping its `protocols`, `report`, and `source_verdicts` keys), a recorded `edit_marker_style` is never overwritten, and the same step runs the install bootstrap so `review.watch_root` widens to cover the new class's paths (the widening is monotonic: it only grows the scanned tree, never narrows it away from a class configured earlier). It then calls `/lazy-review.audit` so you see any configuration inconsistencies before the first review round starts.

A class can carry keys the wizard never asks for, and a configure run preserves them:

- A `protocols` list holds extra plugin-namespaced references the coordinator folds into every writer dispatch for that class's documents. It is seeded by whichever plugin owns the document kind.
- `report: true` marks a class whose documents are reports on finished work: their review is a discussion that closes on an `accept` or `fix` decision instead of an approve. The owning plugin seeds it. Any other value, or no key, reads as a plain class.
- `source_verdicts: true` lets the class's validators answer that the document under review is right and their own document must change, and the review closes as `sent-to-source`. The owning plugin seeds it. Any other value, or an absent key, keeps every validator to findings against the document itself.

A validation slot may also carry an optional `when` condition, written in plain words, naming the circumstances under which the coordinator wakes that validator. The wizard never asks for it, so a slot without one is unconditional, and the skill documents it as something you add to the slot yourself.

**`/lazy-review.audit`** is the read-only health check for the review configuration. It checks the settings of the nearest `.claude/lazy.settings.json` from where you run it, within the current checkout (the checkout root's when none is nearer), with the `.claude/lazy.settings.local.json` overlay merged on. It reports:

- Schema problems: a class without a non-empty list of `paths`, two classes sharing one identity token, a class with no token, or no classes at all.
- Expert problems: a name a class references that is missing from the top-level `experts` dictionary, an expert without an `agent`, or an incomplete `git_author`.
- An unsupported `edit_marker_style`.
- Section-writer problems: each `validation` / `terminal` entry is checked for its section-id alphabet and uniqueness, its position (`top` / `bottom`), its heading, and an expert name that resolves and flattens to a tag-safe string.
- `validator-when-shape`, when a slot's `when` value is empty or not a string, and `when-not-allowed`, when `when` sits on a terminal slot or on a main writer.
- Callout problems in the documents matched by each class's `paths`: a `#review/<tag>` outside the closed vocabulary of operator/coordinator markers and banner states fails, and an agent callout without its author's signature warns. A typed spec document that is the note of its own folder also counts as matched by a glob that names it as a single file.
- `watch_root_coverage`, when a class's `paths` glob can match a document outside `review.watch_root`. The coordinator's git-watch never sees a commit to a document like that, so review stalls on it silently until the root is widened; re-running `/lazy-review.install` is the fix.
- `override_glob_depth`, a warning when a product-scoped `<type>@<key>` class carries a glob without `**`, so an asset at the product root or nested deeper falls out of it and loses the product's own experts. The `system-` types are exempt, because each names one file at the product root. The finding names `/lazy-review.configure` as the route for fixing the class's `paths`.

It returns `PASS`, `WARN`, or `FAIL` with per-finding detail grouped by severity. You can run it at any time; it never touches your configuration and writes no file at all.

## How they work together

The typical setup path is linear: install once per repo, configure once per document class, then audit to confirm. Run `/lazy-review.install` immediately after enabling the plugin. It prints the `.gitignore` lines you should add by hand (`.experts/` and `.logs/lazy-review/`) and tells you when it is done. Then run `/lazy-review.configure`. The wizard walks you through each required value one question at a time — you only see prompts for values that aren't already on record, so a fully-configured class reruns silently. At the end, the wizard surfaces the audit findings so you can fix any FAIL-level issues before starting a review.

Once a class is configured, you can run `/lazy-review.audit` on its own whenever the settings for a class change, you add a new expert to the registry, or you want to confirm nothing has drifted. If configure ends with `audit: FAIL`, re-enter the wizard (`/lazy-review.configure`) and supply the missing values — the wizard is read-first, so it asks only for what is absent.

You can run configure multiple times to register additional document classes. Each invocation with a new identity token appends a class to `review.classes` and widens the watched tree to keep covering it; classes with other tokens are left untouched, and re-using an existing token replaces that class's entry. Re-running `/lazy-review.install` widens the watch on its own, so a class another plugin adds directly to `review.classes` still reaches it on the next install even without a matching configure run.

## Common adjustments

- **Set up review for a nested project with its own settings** — run `/lazy-review.install`, `/lazy-review.configure`, and `/lazy-review.audit` from inside that project. The nested project's classes and watch root stay separate from the enclosing one, and the checkout's single watch routine carries a path entry for each.
- **Change which experts are assigned to a class** — run `/lazy-review.configure` and say which class and which role you want to change. A plain re-run asks nothing about recorded values. Applying a class with the same identity token replaces the recorded entry.
- **Add a new section (validation or terminal) to a class** — the wizard's section loop runs only for a class that has no sections recorded. For a class that already has some, tell `/lazy-review.configure` which section you want added.
- **Edit-marker style** — the supported values are `simple`, `diff`, `criticmarkup`, and `html`. Install seeds `simple`, and `/lazy-review.configure` asks only when no style is on record and never overwrites a recorded one. `/lazy-review.start` (and `/lazy-review.submit`) stamps the style into the document's own frontmatter as `review_marker_style` the moment its cycle opens, and the coordinator writes that document's edit markers against the pinned value from then on, so a style change never rewrites the markers on a document already mid-review.
- **Make the review routines actually run** — `/lazy-review.install` always registers `lazy-review.coordinator-watch`, `lazy-review.collect`, and `lazy-review.sanitize`, whether or not the core daemon is on; a registered-but-idle routine just means nothing is consuming it yet. What decides whether they fire on schedule is the `lazycortex-core` runtime daemon itself — set it up with `/lazy-core.daemon-setup`, or use `/lazy-runtime.tick` to fire the same routines by hand on a checkout with no daemon running.
- **A routine's dispatch shape, CLI verb, or watch path filter looks wrong** — re-run `/lazy-review.install`. Those keys are the ones each routine owns, and install corrects them on every run; recorded `interval_sec`, `timeout_sec`, `priority`, `cron`, `branch`, `protocols`, and the watch routine's `filter` block are never overwritten, since install doesn't own them.
- **Answers in a part of a split spec document wake nobody** — the watch was registered by an earlier release and filters on `review_active` alone → run `/lazy-core.setup`, which applies the migration step.
- **Audit reports `watch_root_coverage FAIL`** — a class's `paths` glob can match documents outside `review.watch_root`, so the coordinator's git-watch never sees their commits and review stalls on them silently → re-run `/lazy-review.install`; every run widens the root to the common directory covering every configured class, not just at first setup.
- **Audit reports `validator-when-shape FAIL` or `when-not-allowed FAIL`** — a slot's `when` condition is empty or not a string, or `when` sits on a terminal slot or on a main writer → give the condition as a non-empty string on a validation slot, or remove the key, then re-run `/lazy-review.audit`.
- **Attach an extra protocol to the coordinator's watch routine** — `/lazy-review.install` attaches nothing itself and never asks about protocols — its seed already supplies the coordination playbook and the `review.protocols` set; run `/lazy-routine.offer-protocols` afterwards to add anything beyond that.
- **Register the CLI allow-pattern after a settings reset** — re-run `/lazy-review.install`. It adds `Bash("${LAZYCORTEX_PYTHON:-python3}" *)` to `settings.local.json` only if the pattern is absent; re-running is safe.
- **Review callouts still look alike after install** — in a vault, the snippet is enabled on disk but Obsidian doesn't watch its config mid-session; reload the vault, or click the reload icon next to `review-callouts` in Settings → Appearance → CSS snippets.
- **Install reports the snippet as `deferred-no-obsidian`** — `lazycortex-obsidian` is not installed, so the snippet was copied but not enabled. Install that plugin and re-run `/lazy-review.install`; review works meanwhile with Obsidian's default callout look.
- **Install or configure reports `refused`** — a settings file or the vault's Obsidian config does not parse, and the skill left it untouched; the message names the file and the parse error. Fix the reported file, then re-run the same skill.
- **Repo has no `.obsidian/` directory** — install skips the callout-styling step entirely; review still works, the callouts just render with Obsidian's default look.
- **Snippet conflict during an unattended install** — when a hand-edited `review-callouts.css` conflicts with the shipped update, `/lazy-review.install` normally asks which side wins. Running it non-interactively (for example via `/lazy-core.autosetup`) skips that question instead of stalling: it keeps your local region, still applies the rest of the shipped delta, and names the file so you can resolve the conflict later by running `/lazy-review.install` yourself.
- **A class covers a typed document nested inside another product** — when two `<type>@<product>` classes could both match the same document, it goes to whichever class's globs anchor on more leading literal path segments — the innermost product's — so a nested product's own class wins regardless of the order the classes were configured in.

## How install, configure, and audit fit together

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  runLazyReviewInstall["/lazy-review.install"]
  seedSettingsAndDirs["Seed settings, dirs, routine trio (unconditional)"]
  runLazyReviewConfigure["/lazy-review.configure"]
  addReviewClasses["Add review classes via wizard"]
  runLazyReviewAudit["/lazy-review.audit"]
  reportPass["Report PASS"]
  reportFail["Report WARN/FAIL"]

  runLazyReviewInstall -->|bootstrap| seedSettingsAndDirs
  seedSettingsAndDirs -->|next| runLazyReviewConfigure
  runLazyReviewConfigure -->|wizard| addReviewClasses
  addReviewClasses -->|next| runLazyReviewAudit
  runLazyReviewAudit -->|valid config| reportPass
  runLazyReviewAudit -->|invalid config| reportFail

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class runLazyReviewInstall entry
  class seedSettingsAndDirs action
  class runLazyReviewConfigure action
  class addReviewClasses action
  class runLazyReviewAudit guard
  class reportPass success
  class reportFail error
```

## See also

- The `review-cycle` block covers `/lazy-review.start`, `/lazy-review.submit`, `/lazy-review.status`, `/lazy-review.stop`, and `/lazy-review.finalize` — the day-to-day verbs you reach for after install-and-audit is complete.
