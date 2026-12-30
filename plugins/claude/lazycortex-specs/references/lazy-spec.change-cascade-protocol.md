---
name: lazy-spec.change-cascade-protocol
version: 4
description: Change cascade wire shape — the `spec_targets` / `spec_cascade_done` / `spec_cascade_targets_done` / `spec_cascade_design_digest` / `spec_cascade_round_at` keys on a change asset's status note, the virtual dispatch labels a cascade job rides on, its `target_doc` into another asset's folder, and the halt a reported conflict raises. The order of the cascade's phases is the `change` type playbook's, never this file's.
---
# Change cascade protocol — `spec_targets`

Extracted from `lazy-spec.lifecycle-protocol.md` Part 4, which keeps a stub under that number.

An asset MAY declare `spec_targets` — the existing assets its own change modifies. **This section documents the frontmatter shape and the virtual dispatch labels the cascade rides on, and nothing else. The order of the cascade's phases belongs to the `change` type's playbook, not to this protocol.**

## Frontmatter (on the change asset's status folder-note)

```yaml
spec_targets: ["csv-export", "audit-log"]                      # optional; paths relative to the product's spec_path
spec_cascade_done: false                                       # true once every declared target has been folded
spec_cascade_targets_done: ["csv-export"]                      # tokens already folded, in fold order
spec_cascade_design_digest: "9f2c…"                            # digest of the change design.md content this round carries
spec_cascade_round_at: 2026-12-21T10:00:00Z                    # when the change design.md was approved with that content
```

Tokens are paths relative to the product's `spec_path` (`lazy-spec.lifecycle-protocol.md` Part 2 § Frontmatter), so a nested target is addressed by its full path.

`spec_cascade_done` and `spec_cascade_targets_done` are written by the coordinator through `note-set-key`, the same primitive that writes every other coordinator-owned frontmatter key on this note.

`spec_cascade_design_digest` and `spec_cascade_round_at` are written only by `promote-approved`, never through `note-set-key`. They record the round: the content of the change's `design.md` the cascade carries, and the moment that content was approved.

- `promote-approved` approves the change's `design.md`, for the first time or again, and the content differs from `spec_cascade_design_digest`: it records the new digest and the new `spec_approved_at` as the round. The content is the body without the frontmatter, trailing whitespace, surrounding blank lines and the `#protected/` H1 sections other workers own.
- The new round finds a cascade that had made progress (`spec_cascade_targets_done` non-empty or `spec_cascade_done: true`): it sets `spec_cascade_done: false` and keeps in `spec_cascade_targets_done` only the tokens that name no asset, so every target is folded again. The verb's answer carries `cascade_reopened: true`.
- The content equals the recorded digest: nothing changes, so a counter-check that returns the change's `design.md` unchanged closes the loop.
- `note-set-key` refuses `spec_cascade_done: true`, and a `spec_cascade_targets_done` list, while a named target's `design.md` is not approved strictly after `spec_cascade_round_at`. Without a recorded round, the change's own `design.md` `spec_approved_at` stands in. A token that names no asset, or a target without `design.md`, never blocks.

- `spec_cascade_done` changes value while `spec_design_done` is `true`: the dispatcher wakes the open release of the change's release owner with `release-start`, whether or not its `spec_includes` lists the change, since the change enters or leaves that release's delta.

## The virtual dispatch labels

A cascade job is dispatched through the same `dispatch-job` verb the launch-checkbox ladder uses, keyed by labels that are **virtual**: they are never ticked checkboxes and never appear in `# Gates` at all. The expert behind such a label resolves exactly as a launch checkbox's does (from the review class of the document the job writes), and the target token a cascade job concerns rides in the dispatched job's own payload — never in the `active_job` marker, whose shape is the same three keys for every dispatch.

The three labels:

- `Cascade design` — folds the change's delta into a target's `design.md`.
- `Cascade check` — the change's own writer checks the change's `design.md` against the target's approved `design.md`.
- `Cascade test-plan` — folds the delta into a target's `test-plan.md`.

## The input of a cascade job

`<specs-cli>` stands for the specs plugin's `bin/lazycortex-specs` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-specs/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-specs/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

The input of every cascade job is assembled by one command, `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> job-input <change-note> --label "<label>" --target <token>`, where `<token>` is the `spec_targets` entry the job concerns. It answers the whole `dispatch-job` bundle, `job_id` and `dedup_key` left to the caller, and refuses (exit 1, no bundle) when the token is not in `spec_targets` or names no asset, when the change's `design.md` or the document the job writes does not exist, or when that document's review class names no main writer.

| Label | `target_doc` | `source` | `context`, in this order |
|---|---|---|---|
| `Cascade design` | the target's `design.md` | the change's `design.md` | the change's folder, the target's folder, the product files |
| `Cascade check` | the change's `design.md` | the change's `design.md` | the target's folder, the change's folder, the product files |
| `Cascade test-plan` | the target's `test-plan.md` | the change's `design.md` | the change's folder, the target's folder, the product files |

- A folder travels whole: every document and attachment in it, the change's `ui-design.md` and its mockups included.
- A document split into parts comes as the text of its note, and its parts by path: open the parts the delta touches.
- The product files are the files lying directly in the folder of the product owning the change, a document's own folder with everything in it among them, then the same for each nested product down to the one owning the target. The rule is the one a release's design material follows (`lazy-spec.release-type.md`, "The input comes from one command").
- The expert is the main writer of the review class of the document the job writes; `protocols` are the `review.protocols` default and that class's own list.
- `payload` carries `target_doc`, the role's `guidelines`, which core hands the expert as pieces under a list, and the `decisions` of the change, of the target and of the owning product.
- The caller may add paths with `--source` and `--context` and removes nothing.

## Landing a fold

A cascade job carries `target_doc` like every other document-writing dispatch (`lazy-spec.launch-checkbox-protocol.md` § Dispatch), and it is the one case where that path points into ANOTHER asset's folder: the target's own `design.md` or `test-plan.md`, not the change asset's. The writer never touches that document in the working tree — it returns the folded document through its own `result/`, exactly as a launch job does. A target split into parts is returned as its note and the parts the fold changed, each under its own file name: a part that is not returned stays as it is, a new line in the note's `# Parts` list with a file returned under that name makes a new part, and every returned part is shown to the review as changed. Because the destination lies outside the dispatching asset's folder, the landing is the coordinator's own move on the job-done wake rather than `gate-tick`'s. `gate-tick` neither refuses nor halts on a `target_doc` inside the folder of an asset the note lists in `spec_targets`: it retires the job's marker, records `last_job` and raises `job-done`, leaving the bundle for the coordinator. A `target_doc` in any other asset's folder, or outside the catalog, is still refused and halts the note. On that wake the coordinator calls `land-result <job_dir> <asset_dir> --target <target asset>/<doc>`, which is the one route allowed to place a document outside one asset folder, bounded by the spec catalog. A landed fold retires the job's bundle; a refused one leaves it for diagnosis.

A cascade job reporting `conflict: true` (per `lazy-spec.expert-signals-protocol.md`) halts the asset (`HaltReason.MERGE_CONFLICT`, `lazy-spec.lifecycle-protocol.md` Part 5) via an ordinary `flip-gate --halt` call — the coordinator invokes the same primitive any other halting caller would, never a bespoke phrase.
