---
chapter_type: walkthrough
summary: "Make a repo public safely and keep it audited: audit, fix secrets, set your public author identity, create the waiver file, flip visibility, re-audit."
last_regen: 2026-12-20
diagram_spec:
  anchor: "How the flow works"
  request: "End-to-end participant exchange when /lazy-repo.mark-public runs: user invokes the skill, skill checks git and GitHub visibility (preflight), determines scope (whole-repo vs. subtree), dispatches four parallel security scans (secrets, PII, infra, local paths) via /lazy-guard.check-public, presents unified findings table, loops per FAIL for resolution (encrypt/template/redact) and per WARN for fix/waive/skip, writes .guard-public.json with public_author and accepted waivers activating the pre-commit hook, then in whole-repo mode flips visibility via gh repo edit. Five participants: User, /lazy-repo.mark-public, /lazy-guard.check-public, Security Scan Agents, GitHub."
  kind_hint: sequence
source_skills:
  - lazy-repo.mark-public
  - lazy-guard.check-public
source_sha: 3fadd77433a2100975275f22c7c7e8cb8e544c9d
surface_sha: b19ebbf4620e3d9bcfd2f66d23b44eccef06dd43c09b411a3bbbc299b94da9e4
---
# Making a Repo Public Safely

You are about to make a private repository public. Before flipping the visibility switch you need to know what is hiding in those files — API keys, internal hostnames, personal email addresses, hardcoded paths that only exist on your machine, and your real name buried in a manifest. `/lazy-repo.mark-public` walks you through all of it in one session: security audit, guided resolution, waiver file creation, and an optional GitHub visibility flip. Literal secrets are blocked on every commit, in every repo, from the moment `lazycortex-core` is installed — that protection needs no setup from this walkthrough. What this walkthrough sets up is the second layer: catching PII, internal infrastructure details, and hardcoded local paths before they reach a public repo, and creating your public author identity record — protection that activates only once `.guard-public.json` exists.

## Outcome

After completing this walkthrough you have a `.guard-public.json` committed at the repo root, every secret resolved (encrypted, templated, or redacted), your public author identity recorded so it auto-waives future author-field findings, and — in whole-repo mode — the repository flipped to public on GitHub. The PII/infrastructure/local-paths pre-commit hook is active from the moment `.guard-public.json` lands: it watches for `git commit` anywhere you run it — a bare `git commit`, a chained command like `git add … && git commit … && git push`, or a flag form like `git -C <dir> commit` — and scans staged changes automatically, blocking on new findings that are not waived. This is a separate, additional layer: the secrets-blocking hook is already active in every repo regardless of `.guard-public.json`, and stays active even if you later delete the file.

## What you need

- Claude Code with `lazycortex-core` enabled
- `git` — the repo must be a git repository
- `gh` (GitHub CLI) — optional; only needed if you want the skill to flip visibility for you; skip if you prefer to flip visibility manually when you are ready. If `gh` is not on PATH or is unauthenticated, the skill prints the exact `gh repo edit` command for you to run at any point

## The journey

### 1 — Invoke the skill

Run the skill with no arguments to put the entire repo through the flow:

```
/lazy-repo.mark-public
```

If you only want to declare a subtree as the public surface — for example, a `plugins/claude/**` plugin directory you publish separately while the repo itself stays private on GitHub — pass the paths as glob arguments:

```
/lazy-repo.mark-public plugins/claude/** README.public.md .gitignore
```

### 2 — Preflight and scope confirmation

The skill confirms you are in a git repo, reads the current GitHub visibility, and tells you which mode it will run in:

- **Whole-repo mode** (no arguments): the entire repo goes through the audit, and GitHub visibility can change at the end.
- **Subtree-public mode** (glob arguments): only the listed paths are treated as the public surface. The repo stays private on GitHub; the visibility flip is skipped.

If the repo is already public and you passed no scope arguments, the skill asks whether you want to re-audit with `/lazy-guard.check-public` instead of repeating the full setup flow.

The skill confirms its reading back to you in one line before continuing (for example, that it is auditing only the listed paths and that repo visibility will not change). In subtree-public mode it also records your globs as the public scopes right away, creating `.guard-public.json` if it does not exist yet, so the audit and the hook see the scope immediately. The file is completed with your accepted waivers in step 5.

### 3 — Security audit

The skill invokes `/lazy-guard.check-public`, which dispatches four parallel scan agents — one each for secrets, PII, infrastructure details, and hardcoded local paths. The full findings table appears before any fix work begins.

Findings come back in three severities:

- **FAIL** (secrets) — private keys, AWS access keys, API tokens, high-entropy base64 on secret-context lines, connection strings with credentials, bearer token literals. These block going public and must be resolved.
- **WARN** (PII, infrastructure, local paths) — email addresses, internal hostnames, Tailscale or public IPs, hardcoded `/Users/…` paths, home-subdirectory refs like `~/Dropbox/`, author identity in manifests. You decide whether to fix or waive each one.
- **INFO** — lower-confidence signals such as personal names in git config inside dotfiles. Shown for awareness; auto-waive or skip as you prefer.

Before scanning, the audit builds its file list from the tracked files: when public scopes are set it keeps only files inside them, and it always drops encrypted `*.age` files, paths listed as globally skipped (vendored or third-party code), and binary files. The report opens with how many files were scanned and how many each filter excluded, plus how many waivers were loaded. Findings already covered by a waiver are counted but not listed unless you ask.

Verification gate: review the findings table before moving on. If a finding looks like a false positive, flag it — the skill can waive it in the next step.

### 4 — Resolve findings

**For each FAIL finding** the skill offers three fix strategies:

- S1 Encrypt — move the secret to an encrypted store and reference it via a template variable
- S2 Template-ize — replace the literal with a config or template variable
- S3 Redact — remove the value entirely

You pick one and the skill applies it. The next step will not proceed until every FAIL is resolved.

**For each WARN finding** you choose: fix it, waive it, or skip it for now. Waiving adds an entry to `.guard-public.json` with your justification. Skipping leaves the finding unresolved, and the skill holds it against the visibility flip in step 6. A waiver can carry an optional expiry date; after that day it stops applying. After the fixes are applied, the audit re-scans so you see the updated summary.

**Author identity findings (check B4)**: if the same name appears in multiple manifests, setting a `public_author` record once is better than writing one waiver per file. When you confirm your intended public name, the skill records it as a top-level `public_author` block in `.guard-public.json`. That single record auto-waives every B4 finding whose captured match equals your public name — including in files added later — without scattering individual waiver entries across the file.

### 5 — Create `.guard-public.json`

The skill writes the waiver file to the repo root in one pass: every accepted waiver from the previous step, your public scopes (subtree-public mode) or a whole-repo marker (whole-repo mode), and any vendored or third-party directories the audit identified as safe to skip. Waivers and skip paths merge into what the file already holds, so re-running never drops earlier entries. It then commits the file for you with the message `chore: mark repo public (lazy-guard)`; the step counts as done only when git reports the commit. You never write or edit this file by hand.

Your public author identity lives in the same file as a record separate from the waiver list. It governs every author-field finding under the declared scopes automatically — no per-file waiver entry needed.

Creating this file activates the PII/infrastructure/local-paths pre-commit hook: from this point forward, that hook scans staged changes and blocks on new PII, infrastructure, or local-path findings that are not waived, whenever a `git commit` shows up in a command you run — not just a bare `git commit` at the start. It also catches `git commit` buried in a chained command (`git add … && git commit … && git push`) and `git commit` invoked with flags before the subcommand (`git -C <dir> commit`), so there is no accidental gap between "the hook is on" and "the command I actually type gets scanned". This is on top of, not instead of, the secrets-blocking hook — that one runs in every repo unconditionally and does not depend on this file existing. To disable the PII/infrastructure/local-paths scanning, delete `.guard-public.json` via a tracked commit; secrets scanning stays on regardless. To add new accepted exceptions later, re-run `/lazy-guard.check-public` and choose the waiver option for any finding you want to accept — the skill appends the entry.

Verification gate: confirm `.guard-public.json` is committed and the hook is active before continuing.

### 6 — Go public on GitHub (whole-repo mode only)

This step is skipped entirely in subtree-public mode — the skill prints the active `public_scopes` and you are done.

In whole-repo mode, after all FAIL findings are resolved, the skill asks for your confirmation before changing visibility. If you confirm, it runs `gh repo edit --visibility public` on your behalf.

If you prefer to flip visibility yourself later, say no — the repo is audit-clean and ready whenever you are. The skill prints the exact command to run.

If `gh` is not on PATH or is unauthenticated, install the GitHub CLI and run `gh auth login`, then execute `gh repo edit --visibility public` manually.

### 7 — Post-flight

The skill reports one outcome line per step, so a step that was skipped shows up as skipped rather than silently missing. It confirms the pre-commit hook is active and reminds you to run `/lazy-guard.check-public` periodically or after major configuration changes. In subtree-public mode it confirms which `public_scopes` the hook is protecting on every commit.

## After you're done

The `.guard-public.json` file is the ongoing contract for this repo — keep it tracked in git. When a new accepted exception appears after a config change (a new email address, a new author field in a manifest), re-run `/lazy-guard.check-public` and add the waiver through the skill.

Run `/lazy-guard.check-public` again after any major configuration change, after adding a new plugin, or after pulling in a third-party subtree that might introduce new paths or credentials.

Each re-run follows the same shape as the first audit: the report opens with the scanned-file counts and the number of waivers loaded, lists FAIL findings first, then WARN and INFO, and ends with the fix options (encrypt, template-ize, redact, accept with a waiver, or convert a hardcoded path). Waived findings are counted but not listed unless you ask. A waiver that carried an expiry date stops applying after that day, so its finding reappears in the next audit and needs a fresh decision.

## How the flow works

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant user as User
  participant markPublic as /lazy-repo.mark-public
  participant checkPublic as /lazy-guard.check-public
  participant scanAgents as Security Scan Agents
  participant github as GitHub

  user->>markPublic: invoke /lazy-repo.mark-public
  markPublic->>github: check GitHub visibility
  github-->>markPublic: visibility state
  markPublic->>markPublic: preflight git check
  markPublic->>markPublic: determine scope (whole-repo vs subtree)
  markPublic->>checkPublic: dispatch /lazy-guard.check-public
  checkPublic->>scanAgents: dispatch secrets scan
  checkPublic->>scanAgents: dispatch PII scan
  checkPublic->>scanAgents: dispatch infra scan
  checkPublic->>scanAgents: dispatch local paths scan
  scanAgents-->>checkPublic: secrets findings
  scanAgents-->>checkPublic: PII findings
  scanAgents-->>checkPublic: infra findings
  scanAgents-->>checkPublic: local paths findings
  checkPublic-->>markPublic: unified findings table
  markPublic->>user: present findings table
  loop per FAIL
    user->>markPublic: resolve (encrypt, template, redact)
  end
  loop per WARN
    user->>markPublic: fix, waive, or skip
  end
  markPublic->>markPublic: write .guard-public.json with public_author and waivers
  Note over markPublic: pre-commit hook activated
  alt whole-repo mode
    markPublic->>github: gh repo edit visibility
    github-->>markPublic: visibility flipped
  else subtree-public mode
    markPublic->>markPublic: skip visibility flip
  end
```
