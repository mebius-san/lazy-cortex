---
description: How a test job starts a live Claude session to check a skill or an agent, which failures are limits of the environment, and what to do when the session does not start
paths:
  - "**/test-plan.md"
  - "**/test-report.md"
  - "trials/**"
---
# Live sessions in a test job

A daemon job runs in a sandbox, and a Claude session started inside it cannot log in. One command runs outside: `~/.local/share/lazycortex/lazy-live-session`. It starts one session in a throwaway repository, in a sandbox of its own, with the access the operator declared for this checkout.

- A rule of this project names another command for such sessions: follow that rule, not this one.

## 1. One plain command

- A check needs a live session: run `~/.local/share/lazycortex/lazy-live-session <repository> "<request>" [<key file>]` as one Bash call, and start `claude` in no other way.
- The request is a skill call such as `/<plugin>:<skill>`, or plain text that names an agent to dispatch; it never starts with a dash.
- The call carries nothing else: no pipe, `2>&1`, redirection, `;`, `&&`, `cd`, `$(…)`, `sh -c`, `timeout` or environment prefix. Anything added leaves the command inside the job's sandbox.
- A scenario script never starts the session: a child of a sandboxed command stays in that sandbox. The script prepares the repository, you run the session, the script judges the result.
- A session may outlast the default limit of a Bash call: give the call a longer `timeout` parameter.

## 2. The repository

- It is a git repository of its own under `~/tmp`, not a linked worktree, with a git author set.
- Its `.claude/settings.json` carries only `enabledPlugins`.
- The repository declares the product's access in the `sandbox` part of its own local lazy settings, as a real project does: the session gets exactly that access. No such declaration: it gets everything the operator allowed.
- The product needs a key file: put it under `~/tmp` and pass its path as the third argument. The session finds the path in the variable the operator chose for it.

## 3. Reading the result

- The answer is on standard output, and the exit code is the session's own.
- Exit code `78` and a line `lazy-live-session: refused: <reason>`: no session ran. The reason names your repository, request or key file: correct it and run the command once more. Any other reason: record the session checks as blocked, with the line verbatim.
- The session reports that it is not logged in, or the command itself is denied or answers `Operation not permitted`: record the session checks as blocked, with the text verbatim.
- The session is refused a write to `.claude/settings.local.json`, or to a place outside the repository that the product does not declare: a limit of the environment, not a defect. Judge the rest of the run.
- The product is refused a host or a path it needs but the declaration of its access does not name: a defect of the product, since a real project gives it the same access.
- Hooks, MCP servers, web tools and commands embedded in skills are off in every session: check them another way.

## 4. Never around it

- The session did not start or was refused something: never try another launcher, a sandbox setting, a changed environment or a copied login. Blocked checks are reported as blocked, never as passed or failed.
