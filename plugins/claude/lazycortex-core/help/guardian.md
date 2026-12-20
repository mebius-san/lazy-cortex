---
chapter_type: block
summary: "Catch secrets, PII, and internal paths before they reach a public repo; stop per-tool allow prompts for new MCP servers in one step."
last_regen: 2026-12-20
diagram_spec:
  anchor: "How the three skills fit together"
  request: "Flow diagram showing how lazy-guard.check-public feeds findings into lazy-repo.mark-public (which creates .guard-public.json and activates the pre-commit hook), and how lazy-guard.allow-mcp independently classifies MCP server tools into allow/ask/skip buckets and writes them to settings.local.json"
source_skills:
  - lazy-repo.mark-public
  - lazy-guard.check-public
  - lazy-guard.allow-mcp
source_sha: 902130049897392c176eceb5a8d7a8348db7a9bf
surface_sha: 89a670ed2d3de886ede8fc1d3be927de9a826f5121f41f0d970aa5960336ff3e
---
# Public-repo guardrails and MCP permission management

Two problems come up whenever you expand what Claude Code can see or share. Making a repo public without a prior scan can silently ship secrets, personal email addresses, internal hostnames, or hardcoded local paths — things that are easy to miss in a normal diff review. And every new MCP server floods you with per-tool allow prompts until you've classified each one.

The guardian block addresses both. Secrets are blocked at commit time in every repo, public or private, by an always-on hook that needs no setup. `/lazy-guard.check-public` is a parallel, four-category scanner that catches leaks before they land in a commit. `/lazy-repo.mark-public` wraps that scanner in a guided workflow that resolves every finding, writes the waiver file, and optionally flips GitHub visibility. `/lazy-guard.allow-mcp` classifies each MCP server's tools into three buckets — no-prompt, always-prompt, and default — so you stop deciding the same question on every call. All three skills write to the files they own (`.guard-public.json`, `settings.local.json`), so you never hand-edit config to use them.

## What's in this block

**`/lazy-guard.check-public`** is the scanner. It dispatches four parallel agents — one for secrets (FAIL severity), one for PII (WARN), one for infrastructure literals (WARN), and one for hardcoded local paths (WARN). After the agents return, it merges their results, deduplicates overlapping matches, applies any waivers already recorded in `.guard-public.json`, and presents a unified findings report with fix strategies. You can run it standalone at any time for an ad-hoc audit. Two pre-commit hooks back it. The secrets hook (`lazy-guard.secrets`) blocks secrets in every repo, with no opt-in file; it is silenced only through the `hooks.disabled` setting. The PII, infrastructure, and local-path hook (`lazy-guard.check-public`) is opt-in: it runs only once `.guard-public.json` exists at the repo root, and deleting that file turns it off. The scan can be narrowed to a subtree with `public_scopes`, and vendored or third-party directories can be recorded as skip paths so they are never scanned; encrypted `*.age` files and binaries are skipped too. When you record an accepted exception, the waiver can carry an expiry date; it still applies on that day and stops applying the day after. The commit-time scan doesn't just watch commands that start with `git commit` — it looks for a `git commit` invocation anywhere in the command, so a chained shell command like `git add . && git commit -m "..." && git push` still gets scanned, and so do flag forms like `git -C some/dir commit` or `git -c user.name=x commit`. It also fires on `git commit` issued through the git MCP server, not just Bash. After the report, the skill offers a short menu of fix strategies — encrypt a plaintext secret, template-ize an infrastructure detail, redact PII, accept a finding with a waiver, or convert a hardcoded path — applies only the ones you pick, and re-runs the scan so you see the updated totals. Waived findings are counted in the report but not listed unless you ask.

**`/lazy-repo.mark-public`** is the guided end-to-end workflow for taking a repo or subtree public. It calls `/lazy-guard.check-public` internally, then walks you through resolving every finding before it proceeds. FAIL findings (secrets) must be resolved — encrypted, template-ized, or redacted — before the workflow continues. WARN findings (PII, infrastructure literals, local paths) can be fixed, formally waived with a justification, or skipped for now — a skipped WARN blocks the GitHub visibility step until it is resolved. INFO findings are shown for awareness and can be auto-waived or left. Once all secrets are cleared it writes `.guard-public.json` — which records your waiver decisions, any vendored directories to skip, and simultaneously activates the PII, infrastructure, and path hook for all future commits (the secrets hook was already on) — commits that file for you, and in whole-repo mode it optionally asks whether to flip GitHub visibility via `gh`. If the repo is already public and you gave no scope, it offers to re-audit with `/lazy-guard.check-public` instead. It ends with a post-flight report confirming the hook is active. If you only want a subtree to be public (for example `plugins/claude/**` ships to the marketplace while the rest of the repo stays private), pass the scope glob: the workflow records the scope up front so the audit and the hook both see it, the hook then scans only those paths on every commit, and the GitHub visibility step is skipped. The workflow confirms its interpretation back to you in one line (scoped or whole-repo) before it starts the audit.

**`/lazy-guard.allow-mcp`** works independently of the other two. It enumerates every tool the target MCP server exposes in your current session and classifies each one into three buckets: safe or reversible reads and low-risk writes go into `permissions.allow` (no prompt), truly destructive operations go into `permissions.ask` (always prompt), and medium-risk tools are left out of both so Claude Code's default per-call prompt applies when you actually invoke them. If you've previously pinned one of those medium-risk tools into `allow` or `ask` yourself, the skill treats that as a deliberate trust decision and leaves it exactly where it is on every future run — it never re-asks about it or moves it back to the default bucket. Results land in `settings.local.json` — gitignored by default — so your personal permission choices never appear in commits your teammates inherit. Classification is tool-level, not server-level: a read-shaped tool on a "dangerous" server still goes to `allow`; a destructive tool on a "safe" server still goes to `ask`. For globally defined servers the skill checks existing state and infers the target scope before asking; it only prompts when scope is genuinely undetermined. Because classifying tools requires live MCP tool schemas that only exist in an interactive session, a headless cross-project rollout (`/lazy-core.autosetup`) skips this skill entirely and reports it as a live-session-only step — you run `/lazy-guard.allow-mcp` yourself, interactively, once per repo, after the rollout finishes.

## How they work together

Run `/lazy-repo.mark-public` when you're ready to publish. It calls `/lazy-guard.check-public` internally, surfaces all findings, and guides you through them one by one. FAIL findings must be resolved — encrypt, template-ize, or redact — before the workflow continues; the skill won't write `.guard-public.json` until every secret is cleared. WARN findings can be fixed or waived with a justification you provide. At the end of that process `/lazy-repo.mark-public` writes `.guard-public.json`, which immediately arms the PII, infrastructure, and path hook alongside the always-on secrets hook. From that point forward every commit whose command contains a `git commit` invocation — anywhere in it, including inside a chained `&&` sequence or behind flags like `git -C` — is scanned automatically, and you only return to `/lazy-repo.mark-public` if you want to re-examine scope or add waivers interactively.

For day-to-day auditing, run `/lazy-guard.check-public` directly. Run it after adding a config file, after pulling in new dependencies, or on any cadence that fits your workflow. It reads the existing `.guard-public.json` — including your accepted waivers — and skips everything already resolved.

Run `/lazy-guard.allow-mcp` once per MCP server, immediately after adding the server to your session. The skill reads the server name from your input, enumerates its live tools, shows you the planned diff (what goes to `allow`, what goes to `ask`, what gets skipped, and any cross-scope cleanup), and writes to the gitignored `settings.local.json`. If you need to revisit a prior classification — for example to promote a tool you previously allowed into the always-prompt bucket — re-run `/lazy-guard.allow-mcp` for that server; any reversal of a prior trust choice requires a per-tool explicit confirmation before it lands. A cross-project setup pass that brings a repo current headlessly does not run this classification at all — `/lazy-guard.allow-mcp` needs live MCP tool schemas only an interactive session has, so the rollout reports it as skipped (live-session-only) and you run `/lazy-guard.allow-mcp` yourself afterward, per repo.

Optionally, `/lazy-guard.allow-mcp` can also install a SessionStart preload hook that tells Claude Code to resolve the target server's tool schemas at session start. The cost is roughly 1.1k tokens per session, paid once up front; the benefit is that MCP tools become first-class for the rest of the session and Claude Code stops drifting to Bash equivalents when MCP schemas feel expensive to fetch mid-call. The alternative — loading all tool schemas upfront without the preload hook — costs roughly 13–16k tokens per session. The hook writes to the same gitignored `settings.local.json`, so it stays off shared commits.

## Common adjustments

**Subtree-only publish.** Pass a glob to `/lazy-repo.mark-public` — for example `plugins/claude/**` — and it runs in subtree-public mode: it audits only those paths, writes `public_scopes` into `.guard-public.json`, and skips the GitHub visibility step. The pre-commit hook then limits its checks to files under those globs on every future commit.

**Re-auditing an already-public repo.** Run `/lazy-guard.check-public` directly. It reads the existing waiver file and scans only the paths in scope. Run it after adding configs, after pulling in new dependencies, or before any release.

**Public author identity.** When the scanner finds your real name in a manifest (B4 check), run `/lazy-repo.mark-public` or `/lazy-guard.check-public` and confirm the public identity you want to use. It records that as `public_author` in `.guard-public.json`; every future B4 match equal to that name auto-waives without a per-file decision. Prefer this over one waiver per file.

**Vendored or third-party code.** Tell `/lazy-repo.mark-public` which directories are vendored and it records them as skip paths, so neither the audit nor the commit hook scans them.

**Previewing MCP registrations before writing.** Pass `--dry-run` to `/lazy-guard.allow-mcp` and it prints the full planned diff — what goes to `allow`, what goes to `ask`, what gets skipped, and what cross-scope leaks would be cleaned up — without touching any file.

**Reversing a prior allow decision.** Re-run `/lazy-guard.allow-mcp` for the server. If any tool the classifier considers destructive is still sitting in `allow` from a past run, the skill asks you per-tool whether to promote it to `ask`. Your prior `allow` entry is never silently removed — each reversal requires an explicit confirmation. A tool you've pinned into the default (medium-risk) bucket is never touched by this reversal flow at all — that pin stays exactly where you put it on every later run.

**Cleaning up leaked permissions.** If you previously registered MCP tool permissions in tracked `settings.json` instead of `settings.local.json`, re-running `/lazy-guard.allow-mcp` for that server will find the leaked entries and ask you per-entry whether to move them. Entries in the wrong-scope `settings.local.json` (for example a project server's entries sitting in the global file) are surfaced and cleaned up the same way.

**Server not found, or not loaded.** If the name you pass is not defined in your global or project MCP server definitions, `/lazy-guard.allow-mcp` stops and lists the servers it did find; correct the name or add the server, then re-run. If the server is defined but exposes no tools in the current session, the skill skips it with a warning; restart Claude Code so the server loads, then re-run. If the same server name is defined both globally and in the project, the skill asks once which definition is authoritative before routing its permissions.

**Managing the preload hook.** The hook lives in the gitignored `settings.local.json` at the scope you choose, and the skill asks for a separate confirmation before writing it. Once a hook exists at exactly one scope, later runs merge new tool names into it without asking about scope. Preloaded names are only ever added: the skill never removes a tool from the preload list. A "No" answer is not remembered, so the question comes back on the next run while no hook exists.

**Catching up after a non-interactive rollout.** A cross-project setup pass never registers MCP tools for you — `/lazy-guard.allow-mcp` needs live MCP tool schemas a headless agent doesn't have, so the rollout's report lists it as skipped (live-session-only) for every repo it touched. Run `/lazy-guard.allow-mcp` yourself, interactively, in each repo afterward.

## See also

- [install-and-audit](install-and-audit.md) — if the pre-commit hook is missing after a fresh install, see this block for hook installation details.
- [make-repo-public](walkthroughs/make-repo-public.md) — step-by-step walkthrough of the full publish flow: audit, fix secrets, set public author identity, create the waiver file, and flip GitHub visibility.

## How the three skills fit together

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  checkPublicScans[lazy-guard.check-public scans repo]
  findingsReady{Findings clean?}
  markPublicRuns[lazy-repo.mark-public runs]
  writeWaivers[Create .guard-public.json]
  activateHook[Activate pre-commit hook]
  blockPublish[Block publish, report findings]
  allowMcpRuns[lazy-guard.allow-mcp classifies MCP tools]
  classifyBucket{Tool bucket}
  bucketAllow[Add to allow bucket]
  bucketAsk[Add to ask bucket]
  bucketSkip[Add to skip bucket]
  writeSettingsLocal[Write settings.local.json]

  checkPublicScans -->|scan| findingsReady
  findingsReady -->|clean| markPublicRuns
  findingsReady -->|fail| blockPublish
  markPublicRuns -->|create| writeWaivers
  markPublicRuns -->|activate| activateHook
  allowMcpRuns -->|classify| classifyBucket
  classifyBucket -->|allow| bucketAllow
  classifyBucket -->|ask| bucketAsk
  classifyBucket -->|skip| bucketSkip
  bucketAllow -->|write| writeSettingsLocal
  bucketAsk -->|write| writeSettingsLocal
  bucketSkip -->|write| writeSettingsLocal

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px

  class checkPublicScans entry
  class allowMcpRuns entry
  class findingsReady guard
  class classifyBucket guard
  class markPublicRuns action
  class writeWaivers action
  class activateHook action
  class bucketAllow action
  class bucketAsk action
  class bucketSkip action
  class writeSettingsLocal success
  class blockPublish error
```
