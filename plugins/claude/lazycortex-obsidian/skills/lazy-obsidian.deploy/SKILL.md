---
name: lazy-obsidian.deploy
description: "Run on a checkout whose vault config is missing or stale — a fresh clone of a vault repo, a machine that never opened this vault, a teammate setting up from the repo alone — or when the operator asks to deploy / restore / rebuild the Obsidian config. The sibling `/lazy-obsidian.capture` records the manifest this rebuilds from."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(git rev-parse*), Bash(ls *), Bash(mkdir -p *), Bash(date *), Write, AskUserQuestion, Agent
argument-hint: "[<repo-root>]"
dirty-tree-waiver: "writes only into `.obsidian/`, which the manifest workflow keeps gitignored; on a vault that still tracks it, restoring the operator's own recorded config is theirs to commit"
---
# Deploy the vault config from its manifest

Rebuilds the current repo's Obsidian config directory from `.obsidian.manifest.json`: every plugin at its latest release, the captured settings on top, snippets, and the top-level config files. The theme is fetched the way Obsidian fetches one: the manifest carries only its name, which deploy resolves through the community theme catalogue before reading the theme's two files off its repository's default branch. A copy already sitting in the vault is replaced, exactly as a plugin's bundle is.

Never pins a version. The manifest records what a plugin was captured under, not what to install — a plugin migrates its own settings forward when Obsidian first opens it.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Locate the manifest`
   - `Step 2 — Guard an existing vault`
   - `Step 3 — Run the deploy worker`
   - `Step 4 — Report what landed`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means the step's logic ran AND an outcome word was produced.
3. **Do not reach the Report until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.**
4. **The Report is a structural verifier.** Its output MUST contain one line per task above.

## Input

Optional positional argument: the vault repo root. Omitted means the current repo.

## Step 1 — Locate the manifest

- `repo_root = git rev-parse --show-toplevel` (or the passed argument).
- `Bash(ls -d <repo_root>/.obsidian.manifest.json)` — present when the command lists it; absent when it fails with "No such file or directory" → **FAIL**: "No `.obsidian.manifest.json` at `<repo_root>` — run `/lazy-obsidian.capture` on a machine that has this vault configured."

Outcome: `manifest: <repo_root>/.obsidian.manifest.json`.

## Step 2 — Guard an existing vault

`Bash(ls -d <repo_root>/.obsidian)` — present when the command lists it, absent when it fails with "No such file or directory". Absent is the normal case (fresh checkout); proceed with outcome `fresh`.

Present means the checkout already has a configured vault, and deploy would overwrite its config files with the manifest's. Ask once:

```
Context (print before asking):
- Where: /lazy-obsidian.deploy · Step 2 — Guard an existing vault; target <repo_root>/.obsidian/
- Found: `.obsidian/` present at <repo_root>; manifest located in Step 1 at <repo_root>/.obsidian.manifest.json
- Why asking: overwriting a live config is destructive — local changes made since the last capture are lost
- Answers: `Deploy anyway` — Step 3 rewrites the config files from the manifest (outcome `overwrite-approved`); `Cancel` — nothing written, outcome `cancelled-by-operator`, straight to the Report; not persisted, asked on every run that finds a vault
AskUserQuestion: header "Existing vault", question ".obsidian/ already exists at <repo_root>. Deploy overwrites its config from .obsidian.manifest.json — local changes made since the last capture are lost. Proceed?", options `Deploy anyway` — "overwrite the live config from the manifest", `Cancel` — "leave the vault untouched" (default).
```

On cancel, stop the skill with outcome `cancelled-by-operator` and go straight to the Report.

Outcome: `fresh`, `overwrite-approved`, or `cancelled-by-operator`.

## Step 3 — Run the deploy worker

```
"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/vault_manifest.py" deploy <repo_root>
```

The worker prints a JSON report. A non-zero exit means `errors` is non-empty; every error names one plugin, snippet, or theme that was skipped — the rest of the vault was still written.

The worker never touches `workspace*`, `bookmarks.json`, caches, or obsidian-git authentication — bookmarks are each device's own, and a manifest from an older capture that still carries them does not bring them back. Iconize's `data.json` is laid down like any other plugin's settings, but carries only its `settings` and `rules` blocks — the per-path icon entries were never captured, and `iconize-reloader` rebuilds them from note frontmatter; the recently used icons are each device's own.

Outcome: `deployed` or `deployed-with-errors: <N>`.

## Step 4 — Report what landed

Surface in the final summary:

- `plugins` — one line per plugin with the source it came from: `upstream` (GitHub latest), `cache` (vendored fallback, upstream unreachable), `bundled` (shipped inside this plugin).
- `theme` — the theme that is now in the vault: already present, freshly fetched, or served from the cache. A theme neither upstream nor the cache could serve is named in `errors` instead.
- `secrets_omitted` — **always surface this list in full when non-empty.** Each entry is a settings value the manifest deliberately does not carry: an API token, a password. Name them so the operator enters them in Obsidian by hand; nothing else will.
- `errors` — verbatim.

Then tell the operator to open Obsidian once: plugins load their settings and run their own schema migrations on first launch, which is what makes a captured-under-an-older-version snapshot land correctly.

Outcome: `reported`.

## Report

One line per task in the canonical list, with its outcome word, followed by the per-plugin source lines and any omitted secrets.

## Failure modes

- **"No `.obsidian.manifest.json`"** — this vault was never captured. Run `/lazy-obsidian.capture` where it is configured, commit, pull here, re-run.
- **A plugin reports `served from cache`** — GitHub was unreachable or the release lacked assets; the vendored copy under the user's cache was used instead. Re-run when the network is back to pull latest.
- **A plugin reports `not in the community catalog`** — it has no public catalog entry. Add a `repo` key (`owner/name`) to that plugin's entry in the manifest, or ship it bundled under the plugin's own templates.
- **A theme is named in `errors`** — neither its repository nor the cache could serve it; the message says which failed. Re-run with network access, since the first successful fetch caches the theme for later offline deploys. A theme absent from the community catalogue has no repository to read and must be copied into `.obsidian/themes/` by hand.
- **Icons and folder colours are missing after deploy** — the per-path icon entries are expected to be absent: `iconize-reloader` rebuilds them from note frontmatter when Obsidian opens. Open Obsidian, or run `/lazy-obsidian.iconize-sync reconcile`. If they stay missing, check Iconize's `settings` block in `.obsidian/plugins/obsidian-icon-folder/data.json`: `iconInFrontmatterEnabled` must be `true` and the field names `iconize_icon` / `iconize_color`. A manifest captured before Iconize settings were recorded carries `data: null` for it — fix the live vault, then re-run `/lazy-obsidian.capture`. With Obsidian open, `iconize-reloader` also corrects those three keys on its own whenever Iconize rewrites the file.
