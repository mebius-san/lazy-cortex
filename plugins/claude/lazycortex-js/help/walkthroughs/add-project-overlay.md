---
chapter_type: walkthrough
summary: "Layer your project's own documentation-block rules on top of the shipped canon and confirm the writer agent honors them."
diagram_spec:
  anchor: "How the overlay reaches the documentation block"
  request: "Sequence of the journey: the install writes the overlay stub once, you add a project rule to it, the docblock writer reads the canon and then the overlay (and the CLAUDE.md Documenting section when present), writes the blocks, and the check run confirms the result"
source_skills:
  - lazy-js.docblock-writer
  - lazy-js.install
last_regen: 2026-12-30
source_sha: 35226961c24d0a56c88fa622497f9d959ef9c248
surface_sha: e4bf6a808d3b011b664f6f58b79c5a683b31af7d0ed9d5c656c9ee57cc10a0ea
code_sha: 5ea7695ec11f9fccf38470bde0b6e95f54bead7951c81fb14f658a47cb328a18
---
# Add a project rule on top of the canon

The shipped JavaScript documentation guidelines are the same for every repo, but your project probably has a convention of its own: a mandatory tag, a house phrasing for a summary line, an exception to a general rule. This walkthrough takes you from a fresh install to a documentation block that shows your rule. `/lazy-js.install` creates the overlay file, you write the rule into it, and the `lazy-js.docblock-writer` agent reads the canon first and your overlay second, so your rule wins wherever the two disagree.

## Outcome

- A `docs/guidelines/js/documenting_guidelines.md` file in your repo that carries your project-specific documentation rules.
- Documentation blocks written by `lazy-js.docblock-writer` that follow those rules, with the canon still applying everywhere your overlay is silent.
- A clean `chk-js` run on the files the agent touched.

## What you need

- `lazycortex-js` installed and enabled, with `lazycortex-core` alongside it.
- A JavaScript file with a class, function or method that has no documentation block yet, or has one you want to bring in line with the new rule. Pick a small file for the first run so the difference is easy to see.
- A decision on one concrete rule to add. Write only what differs from the canon; the canon is not copied into the overlay.

## The journey

1. **Run `/lazy-js.install`.** Step 5 of the install creates four overlay stubs under `docs/guidelines/js/`: `coding_guidelines.md`, `documenting_guidelines.md`, `testing_guidelines.md` and `checking_guidelines.md`. The receipt reports `overlay-created-N` when it wrote stubs and `overlay-already-present` when they were already there. A stub that exists is never overwritten, whatever it contains, so running the install again after a plugin update is always safe. If your repo already had the stubs, skip to step 2.

   Verification gate: `docs/guidelines/js/documenting_guidelines.md` exists. It starts with a header and a few orientation comments pointing at the canon.

2. **Write your rule into `docs/guidelines/js/documenting_guidelines.md`.** Open it in your editor and add your rule under the stub's comments. The overlay is an ordinary project document, not configuration owned by a skill, so you edit it by hand. State the rule plainly and say when it applies. For example: every exported function's summary line starts with a verb in the imperative, and every public method documents which errors it can throw. Where your rule overrides a canon clause, say so in so many words, so the agent and the reviewer both know the canon clause no longer applies.

   If you also have a project-wide note that does not belong to a single topic, `lazy-js.docblock-writer` reads a `## Documenting` section of your `CLAUDE.md` as a third layer. `/lazy-js.install` never writes to `CLAUDE.md`; that section is yours to add if you want it.

3. **Dispatch `lazy-js.docblock-writer` on the file.** Ask Claude to write or fix the documentation blocks of your chosen file, for example "write doc blocks for the `Parser` class in `src/parser.js`". The agent re-reads its inputs on every run, in this order: the canon documenting and comment guidelines shipped with the plugin, then your `docs/guidelines/js/documenting_guidelines.md`, then the `## Documenting` section of `CLAUDE.md` if there is one. Where your overlay and the canon conflict, your overlay wins. Nothing needs to be registered or refreshed after step 2; the next dispatch picks the change up.

4. **Verify the delta shows up.** Read the blocks the agent wrote and look for the rule you added: the verb-first summary line, the error documentation, or whatever you chose. The agent also runs `chk-js all <file> -q` on every file it changed and fixes findings about documentation blocks. Its report has one line per step with an outcome word, so you can see that it read the guidelines and what it wrote.

   Verification gate: the project-specific delta is visible in the generated block, and the agent's check step ends `clean` or `<N>-violations-fixed`. If the delta is missing, go to the next step.

5. **Tighten the rule and re-run if the delta is missing or wrong.** The usual causes are a rule that is too vague for the agent to apply, a rule written in the wrong overlay file (documentation rules belong in `documenting_guidelines.md`, not in `coding_guidelines.md`), or a rule that collides with a canon clause without saying it overrides it. Make the sentence more specific, name the clause it replaces, and dispatch the agent again.

6. **Check the whole change.** Run `/lazy-js.check-style` on the files you changed. It reviews them itself and fixes what it finds, then runs `chk-js` and the related tests. Of your overlays it reads `coding_guidelines.md` and `documenting_guidelines.md`, so your new rule is part of this pass. From `CLAUDE.md` it reads the `## Style` section, not `## Documenting`.

7. **Run the guideline review.** This is a separate pass from `/lazy-js.check-style`. Run `chk-js review <file>` on the files you changed. When it reports the review as pending, have Claude dispatch `lazy-js.code-reviewer` with the manifest it names, then run the `chk-js review --render` command it prints. The reviewer reads all your overlay files under `docs/guidelines/js/` and checks each clause they add. It does not report a violation of a canon clause your overlay has overridden, and it only reports findings, without editing your code.

## After you're done

- Your overlay is yours. `/lazy-js.install` never compares it with the stub and never rewrites it, so keep adding rules as the project grows.
- The same approach works for the other topics: `testing_guidelines.md` is read by `lazy-js.test-writer`, `coding_guidelines.md` and `checking_guidelines.md` by the reviewer and the other agents.
- A rule that every JavaScript project would want belongs in the shipped canon, not in your overlay. Keep the overlay for what is specific to your repo.
- Overlay rules apply to blocks written from now on. To bring older code in line, dispatch the writer on those files the same way.
- `/lazy-js.audit` checks that all four overlay files exist and that the first non-empty line of each is still its `# Project additions to <topic>` header, so keep that line when you edit.
- The audit also flags an `<!-- overrides: <heading> -->` marker that does not name exactly one heading of the matching canon file. You can put this marker in an overlay section whose own heading differs from the canon section it changes. When the canon repeats a heading, name the enclosing headings too, as `A > B`. The audit does not judge the rules themselves.

## How the overlay reaches the documentation block

```mermaid
%%{init: {'themeVariables':{'background':'transparent','primaryColor':'#1e3a5f','primaryBorderColor':'#4a90e2','primaryTextColor':'#fff','lineColor':'#4ae290','actorBkg':'#1e3a5f','actorBorder':'#4a90e2','actorTextColor':'#fff','actorLineColor':'#4a90e2','signalColor':'#4ae290','signalTextColor':'#000','noteBkgColor':'#5f4a1e','noteBorderColor':'#e2a14a','noteTextColor':'#fff','labelBoxBkgColor':'#5f4a1e','labelBoxBorderColor':'#e2a14a','labelTextColor':'#fff','loopTextColor':'#e2a14a'},'sequence':{'diagramPadding':5,'useMaxWidth':true}}}%%
sequenceDiagram
  participant operator as You
  participant install as Install
  participant overlay as Overlay stub
  participant docblockWriter as Docblock writer
  participant canon as Canon
  participant claudeMd as CLAUDE.md Documenting section
  participant checkRun as Check run

  operator->>install: run the install
  install->>overlay: write the stub once
  Note over install,overlay: the stub is written once and never rewritten
  operator->>overlay: add a project rule
  operator->>docblockWriter: ask for docblocks
  docblockWriter->>canon: read the canon
  canon-->>docblockWriter: canon rules
  docblockWriter->>overlay: read the overlay
  overlay-->>docblockWriter: project rules
  opt CLAUDE.md has a Documenting section
    docblockWriter->>claudeMd: read the Documenting section
    claudeMd-->>docblockWriter: documenting rules
  end
  docblockWriter->>docblockWriter: write the blocks
  operator->>checkRun: start the check run
  checkRun-->>operator: confirm the result
```
