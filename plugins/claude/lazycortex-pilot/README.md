---
iconize_icon: LiInfo
iconize_color: "#eab308"
---
# lazycortex-pilot

Takes requests and external design sources into a project: reviews each request, picks its route and applies it to the spec catalog through lazycortex-specs.

## Why this plugin

A spec catalog needs its input in a certain shape: a product, an asset type, a place in the tree. An idea arrives in none of that. `lazycortex-pilot` takes the idea as you wrote it and does the sorting. You drop a note into `pilot/requests/`; once you start its review, the text is cleared up, a router works out what it means for the specs, and the approved request is applied through `lazycortex-specs`. Wherever the route is a real choice, such as revising a feature or opening a separate change for it, you get a question with checkboxes instead of a guess.

Designs that other teams keep in their own git repositories come in the same way. The plugin mirrors them into `pilot/upstream/`, shows what is new or changed, and turns a unit you tick into a request.

## Who it's for

- **Owners of a spec catalog** who want to write down what they need and leave the sorting into features, bugs and changes to the tooling.
- **Teams that build from someone else's designs** kept in another repository, and need to see what changed there since they last took it in.

## Scenarios

- *"I had an idea on the way home and don't want to lose it."* — `/lazy-pilot.create-request` asks a few questions and writes the note; or create the file in `pilot/requests/` yourself, as `<name>/<name>.md` when it has attachments beside it. Commit it and run the `open-request` command on it when you want its review to start.
- *"This ask touches a feature we already have."* — the router finds the feature and offers both ways, revising its documents or a separate change, each with its consequence. The option you tick is the one that is applied.
- *"Half of what they designed is already built."* — before proposing a new asset for a mirrored design the router checks the specs and the code, and names the existing asset, with its evidence, when one covers the request.

## Blocks

- **requests** — Write down what you want and have it reviewed, routed and applied to the spec catalog. Members: lazy-pilot.create-request, lazy-pilot.router, lazy-pilot.request-classify, lazy-pilot.request-find-candidates.
- **upstream** — Mirror design sources from other git repositories and turn their changes into requests. Members: lazy-pilot.upstream-run.
- **install-and-audit** — Set the plugin up in a repo and check that its `pilot/` folder, requests and mirrors are in order. Members: lazy-pilot.install, lazy-pilot.audit, lazy-pilot.help.

## Requirements

- **Claude Code** with plugin support.
- **lazycortex-core** — the settings, the expert runtime and the daemon that runs the routines; without the daemon, `/lazy-runtime.tick` runs them by hand.
- **lazycortex-review** — the review every request goes through.
- **lazycortex-specs** — the spec catalog a request is applied to.
- **lazycortex-experts** *(optional)* — supplies the interpreter that turns a raw request into a clear text.
- **git** — every step of a request is a commit.

## Quick start

1. `/lazy-pilot.install` — create the `pilot/` folder with its notes and wire request processing. This version keeps the deploy plan, product instructions, goals and rules you write in that folder, but does not act on them.
2. `/lazy-pilot.create-request` — write your first request, or put a note into `pilot/requests/` yourself.
3. Answer the questions in the note, approve its text, tick a route when one is asked for. The request then moves to `pilot/requests/archive/` with links to what it led to.
4. To mirror an external design source, add it under `pilot.upstream` in `.claude/lazy.settings.json` and run `/lazy-pilot.install` again.

## Dependencies

Requires these plugins from the same marketplace:

- [`lazycortex-core`](../lazycortex-core/) — Core skills, agents, and runtime daemon for Claude Code (expert runtime + agent-model routing + settings management)
- [`lazycortex-review`](../lazycortex-review/) — Coordinator-driven markdown document review loop: a closed set of Python primitive verbs (parse-note / set-key / paint-banner / collect-job), an LLM coordinator that owns every decision from a prose playbook, and a git-watch wake plus an interval postman that carry commits and finished expert jobs back into the loop.
- [`lazycortex-specs`](../lazycortex-specs/) — Specification and design skills for Claude Code

## Skills

| Skill | Description |
|---|---|
| `lazy-pilot.audit` | Run when the operator asks whether the `pilot/` folder, requests or the upstream mirror are in order, when an approved request is never applied, when a mirrored unit is stuck, or when the lazycortex-pilot setup misbehaves in a way that smells like config. Read-only; each finding names its repair route. |
| `lazy-pilot.create-request` | Use when the user has a raw idea, complaint, or ask they want written down as a request in `pilot/requests/` rather than acted on now — 'note this down', 'file a request for X', 'I want this somewhere so it does not get lost'. Runs a 3-5 question wizard first, then writes a body-only file and names the command that opens its review. |
| `lazy-pilot.install` | Run when the operator asks to set up lazycortex-pilot in a repo, after enabling or updating the plugin, when a note of the `pilot/` folder is missing, or when requests in `pilot/requests/` are never routed or applied because the apply routine, the `pilot.router` expert or the `request` review class is missing. |
| `lazy-pilot.request-classify` | Dispatched by the `lazy-pilot.router` agent to label a request with a `request_class`; not for direct use. |
| `lazy-pilot.request-find-candidates` | Dispatched by the `lazy-pilot.router` agent to find assets a request could attach to; not for direct use. |
| `lazy-pilot.upstream-run` | Run when the operator asks to fetch upstream sources now, check what changed in a configured `pilot.upstream` source, or force a pass without waiting for the next `lazy-pilot.upstream-tick` schedule tick. The manual counterpart of that routine, for a session without the daemon too — same verb, same result. |

## Documentation

Step-by-step walkthroughs, troubleshooting decision-tree, and FAQ for the scenarios above:

- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-pilot/help/troubleshooting.md) — Fix requests that never open, route or apply, upstream units that stay stuck, and lazycortex-pilot installs that stop short.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-pilot/help/faq.md) — Short answers about filing requests, routing decisions, rejected or stuck requests, and mirrored design sources.

## Agents

| Agent | Description |
|---|---|
| `lazy-pilot.router` | Dispatched by the review runtime at the terminal group of a request's own review; not for direct use. |

## Commands

| Command | Description |
|---|---|
| `lazy-pilot.help` | Run when the operator asks what lazycortex-pilot can do, how to file a request, how a request reaches the specs, or how external design sources are mirrored — lists the plugin's skills, its agent and its routines. |

## Installation

Add the marketplace once, then install this plugin — run inside Claude Code:

```
/plugin marketplace add mebius-san/lazy-cortex
/plugin install lazycortex-pilot@lazycortex
/reload-plugins
```

Skills appear as `lazycortex-pilot:<skill.name>`.

## Usage

Invoke skills with slash commands:

```
/lazy-pilot.audit
/lazy-pilot.create-request
/lazy-pilot.install
/lazy-pilot.request-classify
/lazy-pilot.request-find-candidates
/lazy-pilot.upstream-run
```
