---
description: Routing a request that came from an upstream unit — drifted units with produced assets, orphaned units, disputed reference decisions, retry after a failed routing. Read by the `pilot.router` expert when the request's body names an upstream unit.
---
# Requests from upstream units

`lazy-pilot.upstream-tick` owns the unit: its statuses, the mirror and the request it opens. It makes no judgment about assets. Everything that reaches from a unit to the assets its requests produced is decided here, during ordinary routing, with the means of `lazy-pilot.routing-playbook.md`: the same lines, the same question to the operator, the same research pass.

The unit's note is `pilot/upstream/<repo-key>/<mount>/<unit-path>/<unit-slug>.md`; its path stands in the request's body. The router reads its `# History` and writes nothing into it. The configuration of the sources is described in `lazy-pilot.upstream-config-schema.md`.

## A drifted unit that already produced assets

The source changed after the unit was `processed`, and the operator's tick opened a fresh request. The first move, before any candidate search, is to read the unit's `# History` for every asset earlier requests produced and to research those assets first: the delta most likely belongs to one of them.

- **An addition to a produced asset's own scope** → a `change` spawn naming that asset in `targets=`.
- **A materially new capability the asset never covered** → a fresh spawn, with the section's prose saying why it is not folded into the earlier asset, so the operator can tell "genuinely new" from "the connection was missed".
- **A non-functional delta** — only skipped files, a rename, a comment → a `reference` to the produced asset, the prose naming what changed and why it needs no work.
- **Not clearly one or the other** → a `[!question]` in the request's language that names the unit and the produced asset and carries exactly two options: fold the drift onto that asset as a change, or spawn a new asset for it. Each option carries its routing line in backticks.

## An orphaned unit whose assets are implemented

The unit's directory is gone from the source, yet its `# History` names real assets.

- An orphaned unit opens no request by itself, and the router proposes nothing against a produced asset because of it: no cancel, no gate, no removal. A design source disappearing says nothing about whether what was built from it should go.
- When a request under routing does name an orphaned unit, the section's prose lists every produced asset plainly.
- Removal of an asset is proposed, as a question, only when the operator's own words in the request or a rule layer ask for that judgment.

## A disputed `reference`

A `reference` was applied, and the operator later concludes that the asset does not cover what the request described.

- The closed request is never rewritten: `accepted` and its `spec_targets` stay as the record of what was decided.
- The dispute arrives as a fresh request, filed by the operator, that names the unit and says why the reference was wrong.
- The router proposes the corrected outcome, a real spawn or an attach, and never proposes the disputed `reference` again.
- The corrected decision passes the same operator question as any other routing call.

## Retry after a failed or stopped routing

When routing named no target, or the operator stopped the review without a verdict, the tick releases the unit back to `drifted` or `new` with a `# History` line naming the attempt. The operator ticks the unit again when ready, and an ordinary fresh request appears. There is no partial state to resume from, since a failed attempt never writes to `processed/`.

- Before proposing anything, the router reads the unit's `# History` for the earlier failure.
- The same routing — the same kind and slug, or the same attach target — with nothing new to justify it is not proposed a second time: the router asks, naming the repeated failure.
- A different target, a `reference` in place of a spawn, or a narrower scope is not a repeat and proceeds normally.
