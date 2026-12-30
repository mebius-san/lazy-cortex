---
chapter_type: block
summary: "Keep Claude Code off your git index: explicit-path commits by default, an opt-in staging lock, and two skills to inspect and break it."
last_regen: 2026-12-30
diagram_spec:
  anchor: "Lock lifecycle"
  request: "State diagram of the lazy-core.git staging-window lock, scoped to the mutex row only (git.pathspec_enabled=false, git.mutex_enabled=true — the lock never exists on the default pathspec row). NO_LOCK → HELD (the git-guard hook, never a skill, acquires .git/lazy-git.lock before a session's staging command touches the git index) → released when the staging window closes (commit/reset leaves the index empty) OR broken automatically when another session's staging command finds it breakable (dead PID / stale-and-idle / different host). Show the manual break path via /lazy-core.git-unlock as an alternative exit from HELD, guarded by /lazy-core.git-status inspection first."
  kind_hint: state
source_skills:
  - lazy-core.git-status
  - lazy-core.git-unlock
source_sha: f20de49f0dbc27a2ad1ab8c23ac1963199dcf037
surface_sha: f47228289d31ec1c90036ee824c2843e5e626ce24ab685a53ad13bccaff873c8
code_sha: a5d3dac302ee0b9a3c4805ccac100810ac01e49fe32c571d4eadbfa69a32c0d2
---
# git staging coordination

Your git index is not Claude Code's to sweep up. You may have files staged for something else, such as a half-finished commit or a partial `git add` you are still curating. A careless bare `git commit` from an agent would snapshot all of it. The `lazy-core.git-guard` hook prevents that, and it runs one of two behaviours per repo. **Pathspec discipline** is on by default: every Claude Code commit must name its files, and the rest of the index is left alone. The **staging-window mutex** is opt-in: a per-repo lock that serializes Claude Code sessions that want to stage at the same time. This block covers what each behaviour means for you, and the two skills you reach for when a lock looks stuck: `/lazy-core.git-status` and `/lazy-core.git-unlock`.

## When you'd use this

- You notice Claude Code always commits with explicit file paths and never runs `git commit -am` or `git add .`, and you want to know why. This is pathspec discipline protecting what you already have staged.
- A commit is refused because the shared index is not clean. Pathspec discipline requires a clean index before a commit, so anything staged for another reason blocks it until it clears.
- You want the lock-based behaviour instead, or no coordination at all, for a repo where you know only one session ever works.
- You see `index (…conflicted copy…)` files next to `.git/index` after a cloud-sync client such as Dropbox touched the repo, and you want to know whether you need to act.
- In a repo running the mutex: a staging command hangs, or is refused with a message that another Claude session is staging. Wait and retry once. If the refusal persists, inspect the holder with `/lazy-core.git-status`.
- A Claude Code session was interrupted in the middle of staging (crash, forced kill, IDE restart), and you want to check that its process is gone before breaking the lock yourself.
- You want to confirm a lock has cleared before you re-trigger a blocked operation.

## What's in this block

**Pathspec discipline** is not a skill you invoke. It is how every Claude Code git action behaves in your repo by default:

- A new file is registered with `git add -N <path>`, which stages no content. A plain `git add` is allowed only to record a resolved conflict: during a merge, rebase, cherry-pick or revert, and only for paths git still lists as unmerged.
- Renames and deletions are plain filesystem `mv` and `rm`. `git mv` and `git rm` are refused because both stage.
- Every commit names its files (`git commit -m "..." -- <path> <path>`). Bare commits, `-a`, `-i`, whole-tree pathspecs and directory pathspecs are refused.
- `git restore --worktree -- <path>` is allowed because it only touches the working tree. A `git checkout` that names an existing file or directory is refused, and so is `git restore --staged --source=<tree-ish>`, because both write into the index. `git restore --staged` without `--source` and `git reset` stay allowed.
- The MCP git tools for adding and committing are refused, since they cannot name paths.

Two commits are exempt: a commit in the middle of a merge, rebase, cherry-pick or revert (git itself refuses a partial commit there), and an `--amend` without paths while nothing is staged. A refusal tells the agent to rephrase, never to bypass the guard with `--no-verify` or a wrapper. A command aimed at a different checkout (a `git -C <dir>` that resolves elsewhere) is left alone.

A commit also requires a clean index. Intent-to-add registrations do not count. Any other staged content is presumed to be yours: parked work, an intentional untrack, or a stray leftover. The hook waits up to 15 seconds for it to clear, then denies the commit and tells the agent to stop and escalate to you. The denial prescribes no recovery command, because the agent cannot tell those cases apart.

The hook also watches the index after git has run. Staged content right after a commit that started clean suggests the shared index was swapped for the commit's temporary one, typically showing as many files staged for deletion while nothing changed on disk. Staged content after a pull, merge or rebase, where the files on disk match the last commit, suggests the index lagged behind. In both cases the hook raises an alarm and leaves the fix to you: `git reset` rebuilds the index from the last commit without touching your files.

Before judging a git command, the hook also repairs a **sync-displaced index**. A cloud-sync client that races git can resurrect an old `.git/index` and leave conflicted-copy files beside it. When the newest copy agrees with the last commit, it is restored and the copies are removed. A copy that is plainly litter is just removed. When neither the newest copy nor the live index agrees with the last commit, nothing can rank them, so every copy stays for you to sort out. Nothing is repaired while git holds its `index.lock`. The `lazy-core.index-guard` routine does the same repair in the background.

**The staging-window mutex** is the opt-in behaviour: a lock file `lazy-git.lock` in the repository's shared git directory (`<main checkout>/.git/`). It covers the span from a session's first staging command to the commit or reset that empties the index. It applies only after you turn pathspec discipline off (see Common adjustments). The two never run at the same time. The mutex watches Bash commands that start with `git`, plus the MCP git add, reset and commit tools. It never blocks a commit: if another session holds the lock, the commit goes ahead with a note.

**The guard stays out of linked worktrees.** A linked worktree has its own index, so neither behaviour applies inside it.

**`/lazy-core.git-status`** is a read-only inspector for the mutex. It reports the holder's session ID and process ID, the branch, how long the lock has been held, when the holder's index was last touched, whether the holder process is alive on this host, whether the lock would be broken automatically, and whether the holder is this session or a peer. It prints `Lock: NONE` when nothing is held. It prints `Lock: N/A` when the guard is disabled, or when the repo runs pathspec discipline (with a hint line on how to switch). It never changes anything.

**`/lazy-core.git-unlock`** is the manual override for the mutex. It runs the same inspection, shows the holder's details, and asks you to confirm. If you approve, `.git/lazy-git.lock` is deleted. If you decline, nothing changes. If there is no lock, it says so. If the lock disappears between the inspection and the delete, it reports the race. The lock file is never tracked by git, so your working tree and staged changes are untouched. With no mutex in play it prints the same `Lock: N/A` line and stops.

## How they work together

Which behaviour is active depends on the `git` section of the repo's settings. By default `git.pathspec_enabled` is `true`, so pathspec discipline runs and the two lock skills have nothing to do. With `git.pathspec_enabled` set to `false` and `git.mutex_enabled` left `true`, the mutex takes over, and the two skills do real work.

On the mutex, start with `/lazy-core.git-status`. There are three outcomes:

- **`Lock: NONE`**: nothing is held. Whatever stalled has already resolved.
- **`Breakable: YES`**: the lock already qualifies for automatic removal (dead process, different host, or old and idle). The next staging command from another session breaks it. Run `/lazy-core.git-unlock` if you would rather not wait.
- **`Breakable: NO (within thresholds)`**: the holder looks alive and the lock is not stale. Use `/lazy-core.git-unlock` only if you know the holder has abandoned its staging.

Confirm at the prompt and the lock is gone, so a queued operation succeeds on its next attempt. Cancel and nothing changes.

On the mutex, a session also cannot end its turn while it holds the lock and files are still staged. It is asked to commit or unstage first.

## Common adjustments

`/lazy-core.install` writes a `git` section into `<repo>/.claude/lazy.settings.json` for project installs. It adds three keys, each only when absent, so your own values survive a re-run: `enabled` (the master switch), `pathspec_enabled`, and `mutex_enabled`. All three default to `true`, and `mutex_enabled` is dormant while `pathspec_enabled` is `true`. These are your switches, and you edit them directly:

- **Use the lock-based behaviour**: set `"pathspec_enabled": false`.
- **Turn coordination off for a single-session repo**: set `"enabled": false`. The guard then does nothing at all.
- **Tune when a mutex lock counts as stale**: `max_hold_seconds` (default 600) and `max_idle_seconds` (default 300). Both conditions must be met.
- **Tune how long a session waits for a peer's lock before it is refused**: `wait_seconds` (default 30).
- **Tune how long a commit waits on a dirty index before it is refused**: the `LAZYCORTEX_GIT_GUARD_WAIT_SECONDS` environment variable (default 15, pathspec discipline only). Keep it under 60 seconds, the time limit of the hook itself.

## Where this fits

Pathspec discipline is silent infrastructure for your interactive sessions. Its most visible effect is that agent commits always name their files. The index repair is equally quiet and runs ahead of the guard's judgement, so a cloud-sync race does not look like your own staged work. Background expert jobs run by the runtime daemon do not run this guard by default.

## Lock lifecycle

```mermaid
%%{init: {'themeVariables':{'background':'transparent','transitionColor':'#000','transitionLabelColor':'#000','labelBackgroundColor':'#fff','edgeLabelBackground':'#fff','stateLabelColor':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','state':{'diagramPadding':5,'useMaxWidth':true}}}%%
stateDiagram-v2
  state "NO_LOCK" as noLock
  state "HELD" as held
  state "Inspected via /lazy-core.git-status" as statusInspected

  [*] --> noLock : git.mutex_enabled=true, git.pathspec_enabled=false
  noLock --> held : git-guard hook acquires .git/lazy-git.lock before staging command touches the git index
  held --> noLock : staging window closes, commit/reset leaves the index empty
  held --> noLock : another session's staging command breaks it (dead PID / stale-and-idle / different host)
  held --> statusInspected : /lazy-core.git-status
  statusInspected --> noLock : /lazy-core.git-unlock

  style noLock fill:#1e3a5f,stroke:#4a90e2,color:#fff
  style held fill:#5f4a1e,stroke:#e2a14a,color:#fff
  style statusInspected fill:#1e5f3a,stroke:#4ae290,color:#fff
```
