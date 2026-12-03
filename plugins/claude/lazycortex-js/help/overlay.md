---
chapter_type: block
summary: Add your project's own JavaScript style rules on top of the shipped canon through guideline files under docs/guidelines/js/.
no_diagram: true
source_skills:
  - lazy-js.install
last_regen: 2026-12-03
source_sha: 1b62453c4ad8bc1505ed6d5a52d3757a589215a2
surface_sha: 167a163ce39cf9060ca791a989c89208504689ac311bbbe0a74e536216b5e1b3
---
# Project overlay: your own rules on top of the canon

The shipped JavaScript guidelines are the same for every repo. Your project almost always has a few rules of its own: a naming prefix, a test-support layout, a runner that replaces the default one, an exception to a general rule. The overlay is where those go. It is a small set of markdown files in your repo, read by the plugin's writer and reviewer agents after the canon, and where the two disagree, your overlay wins.

The overlay ships no code of its own. `/lazy-js.install` creates the starter files once, and from then on they are yours.

## What's in this block

**The overlay files.** `/lazy-js.install` (Step 5) creates four stubs under `docs/guidelines/js/` in your repo:

- `coding_guidelines.md` for style and naming deltas.
- `documenting_guidelines.md` for documentation-block, `Domain(…)` and `Contract:` deltas.
- `testing_guidelines.md` for test structure, test support and unit-scope deltas.
- `checking_guidelines.md` for deltas to the check pipeline.

Each stub is a starting point for you to fill in. Write only what differs from the canon; the canon is not copied here.

**Who reads them.** The plugin's agents consult the canon first and then the overlay file for their topic:

- `lazy-js.docblock-writer`, `lazy-js.domain-writer` and `lazy-js.contract-writer` read the documenting overlay.
- `lazy-js.test-writer` reads the testing overlay.
- `lazy-js.code-reviewer` reads every file under `docs/guidelines/js/` and treats each clause the overlay adds as a clause to check. It never reports a violation of a canon clause your overlay has overridden.
- `lazy-js.bug-hunter` reads the overlay files of the topics it works on, for example to learn about a test environment your project adds.

The always-loaded plugin rules also point at these files, so Claude is reminded of them when it edits JavaScript or tests.

**A third layer in CLAUDE.md.** For project-wide notes that do not belong to one topic, `lazy-js.docblock-writer` and `lazy-js.test-writer` also read a `## Documenting` or `## Testing` section of your `CLAUDE.md` when it exists. `/lazy-js.install` never writes to `CLAUDE.md`; the section is yours to add if you want it.

## How they work together

You run `/lazy-js.install` once. For every overlay stub that is absent it writes the file; for every one that already exists it leaves the file exactly as it is, whatever it contains. The install receipt reports `overlay-created-N` when stubs were written and `overlay-already-present` when none were needed; `overlay-failed` means a stub write did not land, and the install reports it instead of claiming success. Re-running the install after a plugin update is therefore always safe: it never overwrites your edits, and it never compares your file with the stub.

After that you edit the overlay by hand, in a normal editor. These are ordinary project documents, not configuration owned by a skill, so no verb is needed to change them. The next time an agent runs, it picks up the change. There is nothing to register or refresh.

When to reach for the overlay:

- Your project adds a rule the canon does not have. Write it in the matching file; the reviewer will then enforce it.
- Your project needs to do something differently from the canon. State the override plainly in the overlay; the writers follow it and the reviewer stops flagging the canon clause.
- Your project declares its own check or test runner. The overlay is where that is written down; the plugin's rules treat an overlay that declares its own runner the same as a project-level runner setting.

A rule that applies to every JavaScript project belongs in the canon, not in your overlay. The overlay is only for what is specific to your repo.

## Where this fits

The overlay is created by the install step described in the install-and-audit block, and its files are what the agents block's writers and reviewer consult. The audit checks the overlay stubs exist; it does not judge their content.

The domain-groups dictionary used by `Domain(…)` blocks is not an overlay file and `/lazy-js.install` does not seed it. It is a language-neutral project registry owned by the wiki plugin, and `/lazy-wiki.knowledge-sweep` builds it when a repo adopts markers before a dictionary exists.
