---
description: "Run when the operator asks what lazycortex-pilot can do, how to file a request, how a request reaches the specs, or how external design sources are mirrored — lists the plugin's skills, its agent and its routines."
execution-discipline-waiver: "static help text — no executable steps"
---
Output the block below verbatim to the user. Do not summarize, rephrase, or add commentary. Do not invoke any tools. Do not log this run.

---

**lazycortex-pilot** — requests and external design sources for Claude Code.

You write what you want in your own words into `pilot/requests/`. Once you start its review, the text is worked through, a route into the spec catalog is chosen with you, and the approved request is applied through `lazycortex-specs`. Designs that live in other git repositories are mirrored into `pilot/upstream/` and reach the catalog the same way, through a request.

## Setup

- `lazy-pilot.install` — Create the `pilot/` folder with its notes and wire request processing: the routine that applies approved requests, the router expert, the `request` review class and the settings they need. Idempotent. This version keeps the deploy plan, product instructions, goals and rules you write in that folder, but does not act on them.
- `lazy-pilot.audit` — Check the `pilot/` folder, the requests, the upstream mirror and the plugin's own artifacts. Read-only: every finding names its repair.

## Requests

- `lazy-pilot.create-request` — Write a raw idea down as a request, with a few clarifying questions on the way. A file you create in `pilot/requests/` by hand works just as well.
- `pilot.router` (agent `lazy-pilot.router`) — Chooses what an approved request becomes: new assets, a new product, a revision of an existing asset, or nothing because it is already built. Asks you wherever the choice is yours.
- `lazy-pilot.request-classify` — Primitive of the router: labels a request with its class.
- `lazy-pilot.request-find-candidates` — Primitive of the router: finds the existing assets a request may concern.
- `open-request <note>` (command of `bin/lazycortex-pilot`) — Opens the review of one committed request. Nothing opens it by itself; ask Claude to run the command on the note.
- `lazy-pilot.request-apply` (routine) — Applies the route of an approved request and moves the request to `pilot/requests/archive/`.

## External design sources

- `lazy-pilot.upstream-run` — Fetch every configured source now and show what changed.
- `lazy-pilot.upstream-tick` (routine) — The same pass on a schedule, registered once a source is configured in the `pilot.upstream` settings.

<!-- help-block:start -->
**Documentation:**

- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-pilot/help/troubleshooting.md) — Fix requests that never open, route or apply, upstream units that stay stuck, and lazycortex-pilot installs that stop short.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-pilot/help/faq.md) — Short answers about filing requests, routing decisions, rejected or stuck requests, and mirrored design sources.

Offline copy at `~/.claude/plugins/cache/.../plugins/claude/lazycortex-pilot/help/`.
<!-- help-block:end -->

See `${CLAUDE_PLUGIN_ROOT}/references/` for the request format, the routing rules and the shape of the upstream settings.
