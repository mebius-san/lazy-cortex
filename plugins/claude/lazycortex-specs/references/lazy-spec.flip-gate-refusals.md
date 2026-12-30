---
name: lazy-spec.flip-gate-refusals
description: Every `flip-gate` refusal with its verbatim reason and what to do about it, how the verb finishes a cancel or un-cancel made by hand, and what a refused or failed crossing leaves behind.
---
# `flip-gate` refusals

Taken from `lazy-spec.gate-rules.md` § 6. No coordinator job carries this file in its input: a coordinator reads it when a `flip-gate` call is refused or fails, and before it repairs a cancel or un-cancel made by hand.

Source: `bin/flip_gate.py` (`flip_gate`, `_role_refusal`, `_design_only_refusal`) and `bin/asset_uncancel.py` (the module's reason constants); gate sets in `bin/spec_keys.py` (`FLIPPABLE_GATES`, `ROLE_GATES`, `RELEASE_ONLY_GATES`).

- **Any refusal** prints `{"status": "refused", "gate", "reason"}`, exits 1 and writes nothing. Act on the `reason`; never retry the call unchanged.
- **Not a refusal**: a missing note or gate argument (stderr, exit 2); `--halt` (never refused); `spec_halted` (blocks no flip).

A gate flip checks, in this order:

- `unknown gate: <gate>` — the name is none of the eleven: the seven of a status note and the five of a level note, `spec_design_done` shared. Checked before the note is read. Pass a gate the note carries.
- `note role '<role>' carries no gates` — `spec_role` is not `status`, `product` or `catalog`; an empty role reads as `status`. Point the call at a status or level note.
- `gate <gate> is not on the '<role>' ladder` — an asset gate on a level note, or a level gate on a status note. Pass a gate of the note's own role.
- `gate <gate> is not on a design-only ladder` — `spec_plan_done`, `spec_develop_done`, `spec_tests_passing` or `spec_built` turned on on a note whose `spec_asset_type` is not `release`, an untyped note included. Turning one off passes. A design-only asset's code lands through a release.
- `asset is cancelled` — any flip, forward or `--off`, while `spec_cancelled` is true, except the un-cancel `spec_cancelled --off` and a cancel that finishes a cancel made by hand (below). Un-cancel first, then flip.

A cancel (`spec_cancelled`) or un-cancel (`spec_cancelled --off`) checks first:

- `a cancel or un-cancel commits its sweep together and takes no --no-commit` — called with `--no-commit`. Call it without the flag.

A cancel then checks, on a status note not yet cancelled or one whose cancel made by hand left work behind; any other note gets the gate flip's reasons:

- `the release is already closed` — a closed release is frozen. Changes go into the next release.
- `the release sits in the releases archive` — an archived release is finished history. Changes go into the next release.
- `a review in the asset folder could not be stopped` — `refused` names the first document whose review did not stop. Settle that review (`/lazy-review.status`), then cancel again.
- `the asset's running expert job could not be cancelled` — settle the job (`/lazy-expert.list-jobs`), then cancel again.

An un-cancel checks:

- `asset is not cancelled` — a status note whose `spec_cancelled` is not true and whose documents carry no `spec_cancelled_with_asset` or `spec_review_stopped_with_asset` mark. Nothing to take back; nothing is written and nobody is woken.
- `the release sits in the releases archive` — nothing to restore.
- `another release of the same owner is open` — one release is open per owner at a time. Cancel or close the open release first.
- the role reasons above, on a note that is not a status note.

A cancel or un-cancel made by hand is finished by the verb, in the same direction as the hand edit; the flag is written only by `flip-gate`, so the repair is that one call and nothing else:

- **A flag raised by hand** — the note reads `spec_cancelled: true` while the cancel's work is left behind: a staged document not at `cancelled`, a review still running, a job still tracked as running, or a pending wake. `flip-gate <asset> spec_cancelled` finishes the cancel in place: it stops the reviews, moves the documents with their `spec_cancelled_with_asset` marks, cancels the job and repaints the release members, all in one commit, without rewriting the flag. It answers `status: flipped`, `value: true`. With nothing left behind it is refused with `asset is cancelled`.
- **A flag lowered by hand** — the note reads `spec_cancelled: false` while documents still carry `spec_cancelled_with_asset` or `spec_review_stopped_with_asset`. `flip-gate <asset> spec_cancelled --off` finishes the un-cancel in place: it returns the documents, resumes the marked reviews and reopens the gates, all in one commit, without rewriting the flag. It wakes as an ordinary un-cancel does and answers `status: flipped`, `value: false`. The release refusals above apply to it as to any un-cancel.

A flip that succeeded may carry `moved_to`, the folder a bug or a change went to with its new marks. A move that could not be made never turns the flip into a refusal: the asset stays where it is and the daily `lazy-spec.runtime-gc` tries again.

What a refused or failed crossing leaves:

- **A refused cancel** puts the documents it already touched back byte for byte and raises their wakes again; their reviews are not resumed, since they are back as they were.
- **`killed_job`** appears in a refusal only when the cancel had already killed the job and the flip itself was refused afterwards. The review and job refusals never carry it.
- **An exception** in a cancel or un-cancel prints `{"status": "error", "error", "killed_job"?}` and exits 2.

## Characteristic lines

A file other than this one that holds two or more of these lines retells the refusals:

- `unknown gate`
- `carries no gates`
- `is not on the '`
- `is not on a design-only ladder`
- `asset is cancelled`
- `asset is not cancelled`
- `takes no --no-commit`
- `the release is already closed`
- `the release sits in the releases archive`
- `a review in the asset folder could not be stopped`
- `the asset's running expert job could not be cancelled`
- `another release of the same owner is open`
