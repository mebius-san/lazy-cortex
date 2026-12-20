---
chapter_type: block
summary: "Protect your repo's git index from Claude Code — pathspec-only commits by default, an optional staging lock for concurrent sessions, and the two skills to inspect and break it."
last_regen: 2026-12-20
diagram_spec:
  anchor: "Lock lifecycle"
  request: "State diagram of the lazy-core.git staging-window lock, scoped to the mutex row only (git.pathspec_enabled=false, git.mutex_enabled=true — the lock never exists on the default pathspec row). NO_LOCK → HELD (a hook or skill acquires .git/lazy-git.lock before touching the git index) → auto-released when the staging window closes (commit/reset empties the index) OR auto-broken by heuristics (dead PID / stale-and-idle / different host) → NO_LOCK. Show the manual break path via /lazy-core.git-unlock as an alternative exit from HELD, guarded by /lazy-core.git-status inspection first."
  kind_hint: state
source_skills:
  - lazy-core.git-status
  - lazy-core.git-unlock
source_sha: ce4f4eb40b71492e32a7ae93e9e378ba050211be
surface_sha: f47228289d31ec1c90036ee824c2843e5e626ce24ab685a53ad13bccaff873c8
---
# git staging coordination

Your git index is not Claude Code's to sweep up. When you have files staged for something else — a manual commit-in-progress, a partial `git add` you're still curating — a careless agent commit could snapshot all of it in one bare `git commit`. `lazy-core.git-guard` is the hook that stops that from happening, and it runs one of two independent behaviours per repo: **pathspec discipline**, on by default, which requires every Claude Code commit to name its files explicitly and leaves everything else in the index alone; or the **staging-window mutex**, an opt-in per-repo lock that instead serializes concurrent Claude Code sessions racing to stage at the same time. This block covers what each row means for you, and the two skills — `/lazy-core.git-status` and `/lazy-core.git-unlock` — you reach for when the mutex row is active and a lock looks stuck.

## When you'd use this

- You notice Claude Code always commits with explicit file paths and never runs `git commit -am` or `git add .`, and you want to understand why — this is the default pathspec discipline protecting whatever you already have staged.
- A commit is refused with a message about the shared index not being clean, and you want to know why — pathspec discipline also requires a clean index before it lets a commit through, so anything staged there for another reason (your own parked work, a peer session, a stray leftover) blocks it until it clears.
- You want to go back to the older lock-based behavior (or turn coordination off entirely) for a repo where you know only one Claude Code session ever touches it.
- You notice `index (…conflicted copy…)` files sitting next to `.git/index` after a cloud-sync client (Dropbox and similar) has touched the repo, and want to know whether you need to intervene — you don't; this now heals itself automatically before any staged-content diagnosis runs.
- In a repo running the mutex row: a commit or hook appears to hang, or a git command is refused with a message that another Claude Code session is staging, and you want to confirm whether the staging lock is the cause before reaching for a heavier tool. The first move is to wait and retry once; if the refusal persists, inspect the holder with `/lazy-core.git-status`.
- `/lazy-core.doctor` surfaces a stale-lock warning and you want to inspect the holder before deciding whether to act.
- A Claude Code session was interrupted mid-staging-window — crash, forced kill, IDE restart — and you want to verify the PID is dead before breaking the lock yourself.
- You want to confirm a lock has already cleared before re-triggering a blocked operation.

## What's in this block

**Pathspec discipline** is not a skill you invoke — it's the default behavior of every Claude Code git action in your repo. A new file gets registered with `git add -N <path>` (no content staged) rather than a plain `git add` — the one exception is resolving a conflict mid-merge, mid-rebase, or mid-cherry-pick, where Claude Code may run `git add <path>` for a path that git itself still lists as an unmerged index entry, since git has no other verb for recording a resolved conflict; a path that isn't actually conflicted stays refused even during one of those operations. A rename or delete happens as a plain filesystem `mv`/`rm` rather than `git mv`/`git rm`, both of which auto-stage; and every commit names its paths explicitly (`git commit -m "..." -- <path> <path>`) rather than going bare, `-a`, or against a directory. Reverting a file follows the same logic: `git restore --worktree -- <path>` is allowed, since it only touches the working tree, but `git checkout <tree-ish> -- <path>` and `git restore --staged --source=<tree-ish>` are refused — both rewrite the index entry, silently re-staging a revision's content nobody asked Claude Code to stage. `git restore --staged` without `--source` stays allowed, since it only unstages. The two exceptions to the discipline overall are a commit mid-merge/rebase/cherry-pick (git itself refuses a partial commit there) and `--amend` against a clean index or with its own pathspec. Anything that would snapshot content you didn't ask Claude Code to touch is refused outright, with a message telling the agent to rephrase — never to bypass with `--no-verify` or a raw wrapper. The guard also only judges commands against the repo they actually target — a command that points at a different checkout (its own `-C <dir>` resolving elsewhere) is left alone, so it stays out of the way of tooling that manages other repos alongside yours.

A commit on this row also requires a clean index before it runs — intent-to-add registrations don't count, but any other staged content is presumed to belong to you, not the session: parked work, an intentional untrack, or a stray leftover, and Claude Code can't tell those apart. The hook waits up to 15 seconds for that content to clear (`LAZYCORTEX_GIT_GUARD_WAIT_SECONDS` overrides the window if you need it shorter or longer), then denies the commit and tells the agent to stop and escalate to you rather than touch the index itself — the denial doesn't prescribe a recovery command, since staged content could equally be your parked work, an intentional untrack, or a swapped index, and Claude Code has no way to tell those apart. After a commit does go through clean, the hook also checks that the index came out the way it should: staged content reappearing immediately afterward, when the index was clean going in, is the signature of a rare failure — a crashed or raced partial commit leaving its own temporary index in place instead of discarding it, which shows up as nearly every tracked file reading as staged for deletion even though nothing changed on disk. The hook raises an alarm for you rather than fixing it; the cure is `git reset` (rebuilds the index from HEAD, worktree untouched), and it's a move only you make, never the session.

Before any of that diagnosis runs, the hook also self-heals a different kind of index corruption: a **sync-displaced index**. If a cloud-sync client (Dropbox and the like) races git while it's mid-write to `.git/index`, it can resurrect a stale copy and leave `index (…conflicted copy…)` litter beside the real file. The `lazy-core.index-guard` routine, and the git-guard hook's own pre-flight check on every invocation, restore the newest copy automatically and clean up the conflicted-copy files — you never need to hand-copy one back into place, and the hook never treats this litter as staged content worth escalating to you. This heal always runs first, so the "commit requires a clean index" diagnosis above only ever fires once a real staging conflict is left.

**The staging-window mutex** is the older, opt-in behavior: a per-repo lock at `.git/lazy-git.lock` that serializes the interval from the first staging action to the commit that empties the index, so two concurrent Claude Code sessions never corrupt each other's staged changes. It only takes effect once you've turned pathspec discipline off for that repo (see Common adjustments) — the two rows don't run at the same time.

**`/lazy-core.git-status`** is a pure read-only inspector, useful only on the mutex row. It reads `lazy-git.lock` in the repository's shared git directory (`<main checkout>/.git/`, the same file from every linked worktree) and reports the current holder's session ID and PID, the branch, how long the lock has been held, when the index was last touched, whether the holder process is still alive on this host, whether the automatic break-the-lock heuristics would fire right now, and whether the holder is this session or a peer. When the guard is disabled for the repo it reports "Lock: N/A". On the default pathspec row it also reports "Lock: N/A", explains that no staging window is ever opened, and adds a hint line. Running it is always safe — it never writes, deletes, or modifies any state.

**`/lazy-core.git-unlock`** is the manual break-glass for the mutex row. It runs the same inspection internally, then prints the holder details — session, PID, age, host, branch, liveness, whether the auto-break heuristics would already qualify it — before asking you to confirm the break. Approve and it force-deletes `.git/lazy-git.lock`; decline and nothing changes. If no lock exists it simply says there is no lock to break; if the lock vanishes between the inspection and the delete (another tool got there first), it reports that race instead of failing. The lock file lives in the shared git directory under `.git/` and is never tracked by git, so this has no effect on your working tree or staged changes. On the pathspec row, or when the guard is disabled for the repo, it prints the same "Lock: N/A" line and stops without asking anything.

## How they work together

Which row is active for a repo comes down to one setting your Claude Code session doesn't decide for itself — `/lazy-core.install` seeds it. By default `git.pathspec_enabled` is `true`, so pathspec discipline runs and the two lock skills are dormant. If you (or an older install) have `git.pathspec_enabled` set to `false`, the mutex takes over instead, and that's when `/lazy-core.git-status` and `/lazy-core.git-unlock` do real work.

On the mutex row, start with `/lazy-core.git-status`. Three outcomes are possible:

- **"Lock: NONE"** — nothing is held. Whatever stall you were seeing has already resolved; no action needed.
- **"Breakable: YES"** — the heuristics already qualify this lock for removal (dead PID, stale-and-idle, or different host). The next hook invocation will auto-break it; you don't need to act, but you can run `/lazy-core.git-unlock` immediately if you'd rather not wait.
- **"Breakable: NO (within thresholds)"** — the holder process appears alive and the lock isn't yet stale. If you have independent knowledge that the holder has genuinely abandoned the staging window — the session crashed, the Claude Code instance that held it is no longer running — reach for `/lazy-core.git-unlock`.

Run `/lazy-core.git-unlock`, confirm at the prompt, and the lock is gone; any queued operation resumes on its next attempt. Cancel, and nothing changes. On the mutex row, a session also can't end its own turn with staged changes still sitting in the index from its own work — it gets nagged to commit or unstage first, so a stray lock left behind by an abrupt session end is rare.

## Common adjustments

`/lazy-core.install` writes the `git` section of `<repo>/.claude/lazy.settings.json` with three keys the first time it runs, and only fills in whichever of them are still absent on a re-run — `enabled` (master kill-switch, default `true`), `pathspec_enabled` (default `true`), and `mutex_enabled` (default `true`, but dormant while `pathspec_enabled` is `true`). Because they're plain tunables rather than a skill-managed schema, you edit them directly:

- **Go back to the older lock-based behavior** — set `"pathspec_enabled": false` in the `git` section. `mutex_enabled` is already `true` by default, so the mutex row activates immediately.
- **Turn coordination off entirely for a single-session repo** — set `"enabled": false`. The hook short-circuits on every call; both rows become a no-op.
- **Tune how quickly a stuck mutex lock is treated as stale** — `max_hold_seconds` and `max_idle_seconds` in the same section, relevant only once you're on the mutex row.
- **Tune how long a commit waits on a dirty index before it's refused** — the `LAZYCORTEX_GIT_GUARD_WAIT_SECONDS` environment variable, relevant only on the pathspec row (default 15 seconds).

## Where this fits

Pathspec discipline is silent infrastructure — it applies to every git action Claude Code takes in your repo, whether you notice it or not, and its only visible effect is that agent commits always name their files. The sync-displaced-index heal is the same kind of silent infrastructure, running ahead of every guard decision so a cloud-sync race never masquerades as a dirty-index refusal. The staging mutex, when a repo opts into it, is what the rest of the lazycortex-core surface leans on for concurrent-session safety — the pre-commit pipeline, the install-and-audit lifecycle, the runtime daemon, and the expert job queue all pass through it. It becomes relevant when a commit or hook appears to hang, when `/lazy-core.doctor` surfaces a stale-lock warning, or when `/lazy-runtime.recover` notes a staging-lock conflict as part of a daemon halt.

## Lock lifecycle

```mermaid
%%{init: {'themeVariables':{'background':'transparent','transitionColor':'#000','transitionLabelColor':'#000','labelBackgroundColor':'#fff','edgeLabelBackground':'#fff','stateLabelColor':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','state':{'diagramPadding':5,'useMaxWidth':true}}}%%
stateDiagram-v2
  [*] --> noLock
  noLock --> held : hook or skill acquires .git/lazy-git.lock before touching index
  held --> noLock : staging window closes, commit or reset empties the index
  held --> noLock : auto-break, dead PID, stale-and-idle, or different host
  held --> inspecting : operator runs /lazy-core.git-status
  inspecting --> held : lock is alive and recent, no break
  inspecting --> noLock : operator confirms /lazy-core.git-unlock
  style noLock fill:#1e3a5f,stroke:#4a90e2,color:#fff
  style held fill:#5f4a1e,stroke:#e2a14a,color:#fff
  style inspecting fill:#1e5f3a,stroke:#4ae290,color:#fff
```
