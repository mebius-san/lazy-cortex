---
chapter_type: faq
summary: "Short answers about filing requests, routing decisions, rejected or stuck requests, and mirrored design sources."
no_diagram: true
source_skills:
  - lazy-pilot.audit
  - lazy-pilot.create-request
  - lazy-pilot.install
  - lazy-pilot.request-classify
  - lazy-pilot.request-find-candidates
  - lazy-pilot.upstream-run
last_regen: 2026-12-30
source_sha: 609b202da14ee0f1cb5e7624d24385d1a1834a0d
surface_sha: 78df1cbf6b099abce62a47f6e2014485bb6118dc516ee25e0b0934a85e722448
code_sha: 396f2b72be2265424d344e0bd5d26be11354d48cd53be11fbe599615cf867dc2
---
# Frequently asked questions

## Do I have to use `/lazy-pilot.create-request` to file a request?

No. You can write the file yourself, either as `pilot/requests/<name>.md` or as `pilot/requests/<name>/<name>.md` with attachments in the same folder. Write the body only, because the frontmatter is added when you open the request's review with the `open-request` command. The names `archive` and `requests` are reserved.

The skill is useful when your idea is still rough. It asks three to five questions and keeps your original words as you typed them. It does not commit the file, and it does not start the review. It prints the `open-request` command for you to run after you commit.

---

## Why has nothing happened to my new request?

A new request stays outside review until you open it. No routine does that for you, and `/lazy-runtime.tick` does not do it either. Commit the request with its attachments, then run the `open-request` command of `lazycortex-pilot` on the note:

```
"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request <note>
```

`/lazy-pilot.create-request` prints this command with every value filled in, and you can also ask Claude to run it. The command commits the opened request. If your daemon works in its own checkout, push that commit.

If the command does not open the request, check where the file lies. In the folder form, the note must carry the folder's name. A file that already has your own frontmatter without `request_status` is left alone. `/lazy-pilot.audit` reports nothing for a request that is simply not opened yet.

---

## Can I attach screenshots, PDFs or tables?

Yes. Use the folder form and put the files beside the note, in subfolders if you like. The experts read them and never edit, rename or delete them. Hidden files are not counted as attachments, and a single-file request has none.

---

## Why was my request opened but the text not rewritten?

The raw text is rewritten only when an interpreter expert is registered for the project. Without one, the text is reviewed as you wrote it. To add one, run `/lazy-experts.install` from the `lazycortex-experts` plugin, then run `/lazy-pilot.install` again.

---

## Will it change my existing features without asking?

No. For every existing asset that a request would modify, you get a question with two options. `attach` revises the asset's own documents, and may name documents to delete. `spawn change` creates a separate change, so the asset's documents stay as they are until that change's design is approved.

Tick one option per asset. If you tick both, neither is applied, the boxes are cleared, and you are asked to tick one. A recommendation marked `★` is only advice.

---

## What if the behaviour I asked for already exists?

The router checks your specs and code before it proposes anything new. When an existing asset already covers the request, it names that asset and explains the evidence. The request is accepted with a link to the asset, and the asset itself is not touched. When the evidence is only partial, you get a question instead.

If you later find that the asset does not cover your need, file a new request that says why. The closed request stays as a record.

---

## Where did my request go after it was applied?

It moved to `pilot/requests/archive/`, whether it was accepted or rejected. It may carry a clearer name than the one you gave it, and links to it are updated. A callout above its title shows the outcome, and an accepted request links everything it led to. Your text stays in the request and is not copied into catalog documents.

---

## My request was rejected. How do I open it again?

A request is rejected when the routing decision names no target. The callout in the archived file tells you how to reopen it. Move the request back to `pilot/requests/`, set `request_status: draft`, delete `review_result`, and commit. Then run the `open-request` command of `lazycortex-pilot` on it. The review does not reopen until you do.

---

## Why are no documents created for my new feature or bug?

Applying a request creates the asset's folder and its status note only. You launch each document from the checkboxes on that status note, and its writer reads your request directly.

If nothing was created at all and an approved request is still in `pilot/requests/`, the decision could not be applied. A halted or cancelled target is one cause. Nothing has changed in that case, so resolve the cause that the error names.

---

## Can one request concern several products?

Yes. There is one `pilot/requests/` folder for the whole project, and one request can create assets in several products. You do not need a folder per product.

---

## Why do my old requests still sit in the spec catalog?

Requests from an earlier `lazycortex-specs` layout are still processed where they lie, and each is archived beside its old folder. New requests go to `pilot/requests/`. Run `/lazy-core.setup` to move the old ones through the plugin's migration step.

---

## I deleted a note from `pilot/`. Will the install bring it back?

It depends on the note. After the first install has finished, your own notes stay deleted: `deploys/plan.md`, `rules/goals.md` and `rules/general.md`. The notes the plugin maintains are created again by `/lazy-pilot.install`. A note that exists is never overwritten.

Note that this version processes requests and mirrored sources. It keeps your deploy plan, goals and rules, but does not act on them.

---

## How do I mirror designs from another team's repository?

Add the source under `pilot.upstream` in `.claude/lazy.settings.json`. Each source needs a `url` and at least one mount with a `source_path` and `units` globs. Then run `/lazy-pilot.install` again, which registers the scheduled pass. To run a pass at once, use `/lazy-pilot.upstream-run`.

The mirror lands in `pilot/upstream/`. It only becomes part of your spec catalog through a request.

---

## How do I turn a mirrored unit into work?

A new unit offers `Take into work`, and a changed one offers `Process update`. The checkbox is on the unit's own note under `pilot/upstream/`. Tick it, then run `/lazy-pilot.upstream-run` or wait for the next pass. The pass creates a request in `pilot/requests/`, and the unit reads `in-review` until that request is closed.

The new request is not under review yet, and no later pass changes that. Run the `open-request` command of `lazycortex-pilot` on its note to start the review.

If the request is rejected, or you stop its review without a verdict, the unit goes back to `new` or `drifted`. You can tick it again.

---

## Can I put off a change I do not want yet?

Yes, tick `Postpone` on the unit's note. The postponement holds for that exact content, so a later change in the source offers the unit again. To release it sooner, untick `Postpone`, or tick the take-into-work box to start on it.

---

## Why is a unit from the source missing or without a checkbox?

A unit whose own root note is a spec status note is held back until its source marks it `spec_released: true`. It does not appear at all if it was never mirrored before. A unit can also be left out by your `units` and `exclude` globs, or have no markdown files, which makes it `invalid`.

A pass also does real work on only seven units by default, and the next pass continues from there. The `max_units_per_tick` setting changes that limit.

---

## Why were some source files not copied?

Files that are binary, larger than the size limit (1 MiB by default), symlinks, or ignored by your repository's `.gitignore` are skipped. The unit's note lists them. A difference in line endings alone never counts as a change.

---

## What happens when the upstream repository cannot be reached?

The units of that source stay as the last successful fetch left them, and other sources are processed as usual. After five failed fetches in a row, the source's note reads `failing`. If you changed a source's `url`, its old working clone is not re-pointed. Remove the clone under `.runtime/lazy-pilot/upstreams/` or correct the `url`.
