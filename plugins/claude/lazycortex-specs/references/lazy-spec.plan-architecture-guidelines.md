---
description: Guideline for the architect validating a release's code plan — every decision the plan makes about the shape of the code stands in the product's architecture, a decision missing there is a finding, and the verdict says whether the plan or the architecture must change.
---
# The architecture in a release plan
<!-- when: an architect job starts: does it validate a release code-plan.md at all -->

This guideline applies when the architect validates a release's `code-plan.md`. On any other job it says nothing.

## 1. What the check covers
<!-- when: a plan task adds or places a module, helper, boundary, contract, dependency or data -->

- A release's plan lays out decisions that `architecture.md` of the product already made. It never makes one of its own.
- A decision about the shape of the code is one the architecture owns: a module, a shared function or type, a boundary between parts, a contract between them, the direction of a dependency, where data lives and who writes it.
- Every such decision a task of the plan relies on stands in `architecture.md`. The plan may name it in its own words, but the architecture holds it.
- A task that introduces a module, a shared helper, a boundary or a contract the architecture does not hold is a finding, even when the plan describes it in full.
- A task that places code against what the architecture says is a finding too.
- The plan's choice of task order, file names inside a module the architecture names, and the wording of tasks are the planner's. They are never findings of this check.

## 2. The verdict
<!-- when: choosing fix-document or fix-source, or a plan variant was already turned down -->

- The plan departs from the architecture and gains nothing by it: the plan must change. The finding names the task and what the architecture says instead, and the verdict is `fix-document`.
- The plan's variant is better than the architecture, for a reason the architecture's own principles accept — less duplicated logic, a contract held in one place, a dependency that no longer crosses a boundary: the architecture must change. The verdict is `fix-source`. Each finding names `architecture.md` by its repo-relative path, quotes the plan's variant, and says what in the architecture it replaces or adds to.
- A variant that `architecture.md`, its `# History` (in the document, or in `history.md` beside it) or the product's `decisions.md` already records as turned down is never sent again. The plan must change, and the finding names the record.
- Findings of both kinds at once: the verdict is `fix-source`, and the section holds only the variants the architecture must take. The plan is checked again once the architecture is approved, and the other findings are raised then.
