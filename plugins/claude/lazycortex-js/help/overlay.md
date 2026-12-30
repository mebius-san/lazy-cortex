---
chapter_type: block
summary: "Add your project's own JavaScript style rules on top of the shipped canon through guideline files under docs/guidelines/js/."
no_diagram: true
source_skills:
  - lazy-js.install
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: d6fd36a48478a9d784dac5195970e9a76acebd653236d30bba783f6159acadb5
code_sha: 5ea7695ec11f9fccf38470bde0b6e95f54bead7951c81fb14f658a47cb328a18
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

Each stub is a starting point for you to fill in. Write only what differs from the canon; the canon is not copied here. Keep the `# Project additions to <topic> guidelines` header as the first line, because the audit looks for it.

**Who reads them.** The plugin's agents and skills consult the canon first and then the overlay:

- `lazy-js.docblock-writer`, `lazy-js.domain-writer` and `lazy-js.contract-writer` read the documenting overlay.
- `lazy-js.test-writer` reads all four overlay files.
- `lazy-js.code-reviewer` reads every file under `docs/guidelines/js/` and treats each clause the overlay adds as a clause to check. It never reports a violation of a canon clause your overlay has overridden.
- `lazy-js.bug-hunter` reads the testing, coding and checking overlays, for example to learn about a test environment your project adds.
- `/lazy-js.check-style` reads the coding and documenting overlays.

The plugin rules that load when Claude works on JavaScript or tests also point at these files, so Claude is reminded of them as it edits.

**A third layer in CLAUDE.md.** For project-wide notes that do not belong to one topic, you can add a section to your `CLAUDE.md`. `lazy-js.docblock-writer` reads `## Documenting`, `lazy-js.test-writer` reads `## Testing`, and `/lazy-js.check-style` reads `## Style`. `/lazy-js.install` never writes to `CLAUDE.md`; these sections are yours to add if you want them.

**Section markers.** An overlay section may carry two optional HTML comments. Put each on its own line, right after the section's heading and before its first text.

- `<!-- overrides: <heading> -->` names the canon heading the section changes. You need it only when your own heading differs from the canon's; a section with the same heading is matched without it. If the canon uses that heading more than once, add the enclosing headings, outermost first, as `A > B`.
- `<!-- when: <case> -->` names the case in which the section is needed, in the words of the work, for example `a test needs shared setup`.

For instance, a section headed `Our builders` can change the canon's `Test Support` section:

```markdown
## Our builders
<!-- overrides: Test Support -->
<!-- when: several test files need the same builder -->
```

The markers matter for background expert jobs, which receive the guidelines cut into one piece per section, with a table of contents. A matched section arrives together with the canon text it changes, and your text wins on conflict. The `when` case is what the table of contents shows; a section without one is listed by its heading. The `lazy-js` agents and skills in your session read the whole files.

## How they work together

You run `/lazy-js.install` once. For every overlay stub that is absent it writes the file; for every one that already exists it leaves the file exactly as it is, whatever it contains. The install receipt reports `overlay-created-N` when stubs were written and `overlay-already-present` when none were needed; `overlay-failed` means a stub write did not land, and the install reports it instead of claiming success. Re-running the install after a plugin update is therefore always safe: it never overwrites your edits, and it never compares your file with the stub.

After that you edit the overlay by hand, in a normal editor. These are ordinary project documents, not configuration owned by a skill, so no verb is needed to change them. The next time an agent runs, it picks up the change. There is nothing to register or refresh.

When to reach for the overlay:

- Your project adds a rule the canon does not have. Write it in the matching file; the reviewer will then enforce it.
- Your project needs to do something differently from the canon. State the override plainly in the overlay; the writers follow it and the reviewer stops flagging the canon clause.
- Your project declares its own check or test runner. An overlay can say so in prose, and it has the same effect as a project-level runner setting. If your project also sets the `check_cmd` or `test_cmd` runner keys, those take precedence, and both must name the same command.

A rule that applies to every JavaScript project belongs in the canon, not in your overlay. The overlay is only for what is specific to your repo.

## Where this fits

The overlay is created by the install step described in the install-and-audit block, and its files are what the agents block's writers and reviewer consult. `/lazy-js.audit` checks two things in the overlay. First, the four files exist and open with their canonical header. A missing stub is restored by re-running `/lazy-js.install`. A header you changed in an edited file is yours to put back.

Second, every `<!-- overrides: <heading> -->` marker must name exactly one heading of the canon file that the overlay refines. The audit warns when the canon lacks that heading or repeats it, and names the overlay, the section and the canon. Correct the marker by hand, adding the enclosing headings as `A > B` when the heading repeats. The audit also warns when it cannot check the markers, and its message says why.

The domain-groups dictionary used by `Domain(…)` blocks is not an overlay file and `/lazy-js.install` does not seed it. It is a language-neutral project registry owned by the wiki plugin, and `/lazy-wiki.knowledge-sweep` builds it when a repo adopts markers before a dictionary exists.
