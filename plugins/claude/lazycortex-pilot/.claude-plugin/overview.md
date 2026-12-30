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
