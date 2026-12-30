---
chapter_type: block
summary: "Two path-scoped rules load on every data file and point at the reference canon for YAML, JSON, TOML, comments and checking."
diagram_spec:
  anchor: "How the layers connect"
  request: "Flow showing a data file edit pulling in the two path-scoped rules, the rules pointing at the reference guidelines, project overlays refining them, and the chk-data verification steps that follow"
source_skills:
  - lazy-data.style
  - lazy-data.comments
  - lazy-data.yaml-guidelines
  - lazy-data.json-guidelines
  - lazy-data.toml-guidelines
  - lazy-data.comment-guidelines
  - lazy-data.checking-guidelines
  - lazy-data.guidelines-index
last_regen: 2026-12-30
source_sha: 1379ad65deead12bd389ffe17c89caefc95e5c19
surface_sha: c70067f2fe95cf8795e4b9769e12062aa9724daed3dfa4089ebd21724f302ccd
code_sha: e70378d59133fcf14fde6624f53f1e5416aaff2a60796427c650f4a06d4bd031
---

# Data-file discipline

Claude writes data files the way the project wants them only if the standard is in front of it at the moment it edits one. The discipline block is that standard: two short rules that load on their own whenever a data file is touched, and a set of reference guidelines behind them that hold the full canon for YAML, JSON, JSONC, JSON5, JSON Lines and TOML. You do not invoke anything. Open or edit a data file and the reminders are already in context.

## What's in this block

**`lazy-data.style`** is the layout-and-process rule. It loads for every `.yaml`, `.yml`, `.json`, `.webmanifest`, `.jsonc`, `.json5`, `.jsonl` and `.toml` file. It carries the most-violated layout rules (two-space indentation, one member per line in multi-line JSON objects, one space on each side of `=` in TOML, `true` and `false` as the only YAML truth values, one blank line between blocks, exactly one newline at the end of a file), the rules about keys that carry nothing or repeat a value, the verification order, the cadence of the guideline review, and the hard prohibitions around checks. It tells Claude to read the full canon before a non-trivial change.

**`lazy-data.comments`** is the comment rule. It loads only for the formats that can hold comments: YAML, TOML, JSONC and JSON5. It states which comment syntax each format uses, that a comment stands on lines of its own, that comments are English whatever language the values hold, and that every block after a blank line opens with a purpose comment. It lists the markers (`TODO:`, `TMP:`, `DBG:`, `ref:`, `opt:`, `limit:`, `Decision:`, `waiver:`), each of which needs a clause after the colon. It covers where a `waiver:` goes and how far it reaches, and the shape and placement of `Domain(<group>):` and `Contract:` knowledge blocks. It also says what a comment never contains: the path of a spec file (state the rule instead; the one allowed link is the `<path>#D-NNN` token on a `Decision:` marker's line) and a double-backtick pair for inline code (use a single backtick).

**`lazy-data.yaml-guidelines`**, **`lazy-data.json-guidelines`** and **`lazy-data.toml-guidelines`** are the per-format canon. Each covers layout (indentation, line length, blank lines, whitespace), structure, and an "AI output contract" for files Claude writes. The JSON guideline also defines the variants: a `.json` file, like a `.webmanifest` file, is strict JSON with no comments or trailing commas, and a file that needs comments is `.jsonc` or `.json5`. A JSON Lines file holds one value per line. The YAML guideline covers the syntax the `yml` phase enforces, such as truth values, octal numbers and flow-brace spacing. Rules are tagged with the check that enforces them; a rule with no tag is judged in review.

**`lazy-data.comment-guidelines`** is the full comment canon behind the comments rule: which syntax to use, what a purpose comment must say, every marker, the waiver mechanism and its waivable findings, the `Domain(…):` and `Contract:` block formats, and the language rule. It also holds the two markup rules: a comment never names a spec file by path (`spec-link`, active only when `spec_link_paths` is configured), and inline code in a comment takes a single backtick, never a run of exactly two (`comment-markup`; a triple-backtick fence is fine). Neither finding is waivable.

**`lazy-data.checking-guidelines`** documents the `chk-data` runner: the `dcf` and `yml` phases, every check, the verification order, the guideline review phase, configuration (`exclude`, `include`, `allowed_languages`, `max_line_length` and `spec_link_paths`) and the optional project runner. `spec_link_paths` lists the project's spec directories, such as `docs/specs/`; it switches on the `spec-link` check, and absent or empty it leaves that check off. It also covers how a file's ending picks its format: a file named on the command line whose ending names no format stops the check with a setup error instead of passing silently, and `--format <name>` tells the check which format to treat that file as. A named file that is skipped by default, because of the folder it sits in or because of its own name, is refused the same way, with or without `--format`, unless `include` brings it back.

**`lazy-data.guidelines-index`** is the entry point. It lists the sub-files and says which to read for which job: writing YAML, writing JSON or JSONC, writing TOML, running checks, reviewing.

## How they work together

When Claude edits a data file, the path matches the `lazy-data.style` rule and, for a format with comments, `lazy-data.comments` as well. The rules are deliberately short: they restate the rules that are broken most often and name the reference file to read before a non-trivial change. The reference files are where the detail lives.

Reach for the pieces like this:

- **Writing or changing a YAML file** — read the YAML guideline and the comment guideline.
- **Writing or changing JSON, JSONC, JSON5 or JSON Lines** — read the JSON guideline; for JSONC and JSON5 also the comment guideline.
- **Writing or changing TOML** — read the TOML guideline and the comment guideline.
- **Running or understanding checks** — read the checking guideline.
- **Reviewing data files** — read the four format and comment files.

The canon is split by what enforces it. The `dcf` phase of `chk-data` proves layout, parsing, duplicate keys and comment form. The `yml` phase runs yamllint with the canon's rule set. Rules that depend on meaning, such as whether a purpose comment states a purpose, whether a key says what its value is, or whether a waiver's reason holds, are judged in the guideline review, which `chk-data review` prepares for the `lazy-data.code-reviewer` agent. With `CHK_REVIEW=headless` set, the command runs the reviewer itself through the Claude CLI and renders the findings in the same run.

The verification order in `lazy-data.style` ties it together:

1. After every task or fix, run `bash ./cli/chk-data all <file> -q` on the files edited, and bring each one fully clean, old findings included.
2. When the implementation is complete, after each cycle of review and fixes, and before any commit, run `bash ./cli/chk-data all -q` over the whole project.
3. At the end of a logical piece of work, and always at the end of a planned cycle, run `bash ./cli/chk-data review`, dispatch the named agent, and render its findings with `--render`. The command exits 2 while the review is pending, and a pending review is never left undecided.
4. Once, when the whole work is finished, run the whole-project check again as the final gate, with no path, from the project root. It starts only when nothing is left open: the implementation is complete, the review has run as many rounds as the rule of the session or the job calls for, and every fix is done. It is never run after a single task, a single fix or one review round, and never as a pre-commit step. Claude reads the full output, because a filtered view hides findings. Green means exit 0 and a `Success` summary line from every phase, or findings left only in data files that code writes, each named together with the code that writes it. The `dcf` phase reports its findings in the summary line, not in the exit status, so the summary line is the signal to read. Anything else red keeps the work open and is reported with the failing names, never presented as passing or dismissed as pre-existing.

The work leaves the whole project clean. A finding in any file keeps the work open until it is fixed, or waived with a real reason where its check allows a waiver. That holds whether or not the change opened the finding and however old it is. A finding stays unfixed only on your direct order, never on the decision of whoever does the work. The one exception is a data file that code writes: a hand fix is useless there because the code rewrites the file, so such a finding may stay, with the file and its writer named.

For a review of a unit of work that spans intermediate commits, `chk-data review --base <ref>` names the commit the work started from. Without it the review covers only the working tree against `HEAD`, so only the tail of the work would be judged.

A project that keeps its own check aggregator declares it once, and that command replaces `chk-data` at every step.

Some files are written by programs, so they are never checked unless you name them in `include`:

1. Every file inside a folder whose name starts with a dot is skipped, at any depth, such as `.claude/`, `.obsidian/` or `.venv/`. The only exceptions are `.claude-plugin/` and `.github/`.
2. Every file inside `node_modules/` or `vendor/` is skipped, at any depth.
3. Every `package-lock.json` and `.obsidian.manifest.json` is skipped, wherever it sits.

The `include` setting is a list of path globs, relative to the repository root, such as `[".chezmoidata/**"]`. It brings skipped files back into every run: a whole project, a named file, the review, the changed-files listing and the edit hook. When a path matches both `include` and `exclude`, `exclude` wins. No setting brings back a skipped file that git ignores, or anything inside `.git/`.

A directory walk also passes over every file git ignores. The install step seeds `exclude = ["tests/**", "specs/**"]`, so test fixtures and the spec catalog in the project root stay out of the walk, while a `specs` directory deeper in the tree is still checked. A project installed before the catalog entry existed gets it when you run `/lazy-core.setup`, which adds the directory `spec.vault_root` names, else `specs`; if it cannot extend your list in place, it names the entry for you to add by hand. A file named explicitly on the command line is still checked when git ignores it or an `exclude` glob matches it. It is refused when it is skipped by default, whether for its folder or its own name, and `include` does not bring it back.

A few prohibitions are worth knowing as a user. Claude never runs yamllint directly, because the plugin applies its own rule set and waiver mechanism, and it passes `-q` on every run. The `yml` phase finds yamllint at the pinned version on `PATH`, or through `uvx`; with neither it stops with a line naming the version and both install routes rather than passing silently. It never disables or relaxes a check (an `exclude` or `include` entry, an extra allowed language, a higher line limit, a change to `spec_link_paths`) without your explicit approval for that exact change; when the data is right and the check is wrong, it proposes a narrow waiver and asks. It never removes, rewords or moves a marker comment that is already in a file without your approval. It never writes a `Domain(…):` or `Contract:` block by hand: those go through the `lazy-data.domain-writer` and `lazy-data.contract-writer` agents. And it never leaves a pending review undecided: when `chk-data review` exits 2, Claude either dispatches the reviewer agent and renders its findings, or, when it cannot dispatch the agent in its current context, asks you what to do with that scope. How many review rounds run is set by the rule of the session or the job, not by the check.

## Where this fits

Your project refines the canon with overlays: `docs/guidelines/data/yaml_guidelines.md`, `json_guidelines.md` and `toml_guidelines.md`. They are read after the canon and win on a conflict, but an overlay never switches a check off. An overlay section may open with `<!-- when: … -->` to name the case it is needed in, and with `<!-- overrides: … -->` to name the canon heading it changes when its own heading differs. The install step scaffolds them as stubs; see the overlay and install-and-audit chapters. The `chk-data` runner and its phases are described in the checkers chapter, the hook that runs `dcf` after every edit in the hook chapter, and the reviewer and writer agents in the agents chapter.

## How the layers connect

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  editDataFile["Claude edits a data file"]
  styleRule["lazy-data.style rule loads"]
  hasComments{"Format has comments?"}
  commentsRule["lazy-data.comments rule loads"]
  referenceGuidelines["Reference guidelines: yaml, json, toml, comment, checking"]
  projectOverlays["Project overlays refine the guidelines"]
  chkDataFile["chk-data all on the edited files"]
  fileClean{"Edited files clean?"}
  fixFindings["Fix findings"]
  chkDataAll["chk-data all over the whole project"]
  chkDataReview["chk-data review and code-reviewer agent"]
  reviewDone["Review findings rendered"]

  editDataFile -->|path matches| styleRule
  styleRule -->|check format| hasComments
  hasComments -->|yes| commentsRule
  hasComments -->|no| referenceGuidelines
  commentsRule -->|names reference file| referenceGuidelines
  referenceGuidelines -->|refined by| projectOverlays
  projectOverlays -->|edit done| chkDataFile
  chkDataFile -->|report| fileClean
  fileClean -->|no| fixFindings
  fixFindings -->|re-run| chkDataFile
  fileClean -->|yes| chkDataAll
  chkDataAll -->|pass| chkDataReview
  chkDataReview -->|render| reviewDone

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef sub fill:#2e2240,stroke:#7e63a8,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class editDataFile entry
  class hasComments guard
  class fileClean guard
  class styleRule action
  class commentsRule action
  class referenceGuidelines action
  class chkDataFile action
  class chkDataAll action
  class chkDataReview action
  class projectOverlays sub
  class fixFindings error
  class reviewDone success
```
