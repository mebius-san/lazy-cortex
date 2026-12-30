---
tags:
  - {{product_tag}}
  - spec/empty
spec_role: code-plan
spec_doc_type: code-plan
wiki_pinned_topics:
  - wiki/doc-kind/code-plan
  - wiki/product/{{product}}
  - wiki/category/{{category}}
spec_stage: empty
spec_source_requests: []
spec_source_docs: []
---
# {{slug}} — code-plan
<!-- The development plan for the release implementer: the goals the work is judged against, the ordered tasks, the verification, and the way back. It is written once the sibling design is approved. What is built lives in the design, never here. -->

## Goals
<!-- Every goal of the design, the whole of it, each with the check that shows the product doing it: a behaviour test that runs, or the command itself. One line per goal, verbatim from the design and in its order, followed by that check; this list is what the final verification task and the test-plan are judged against. A goal not in the design does not belong here, and a check that only finds a test of a given name, such as a search over test names, verifies no goal. -->

## Already implemented
<!-- Optional. When the document has nothing to say here, the section is removed together with its heading. Every included asset whose goals the current code already implements: one entry per asset, each of its goals with the code paths that cover it, never a bare claim. Such an asset gets no task; it goes through the build with nothing to do and ships as the spec of the code that exists. When the code covers every included asset, Tasks stays empty and the build implements nothing. An asset the code covers only in part is not listed here: its remainder is planned in Tasks. -->

## Tasks
<!-- The work, in order, over the product as a whole. One `###` subsection per task, headed by the word for a task and its number (`Task 3. <name>`), because the build's report answers for each task by that label, and naming the exact files it creates, modifies or deletes before its steps begin, plus a line `Specialist: <role>` when the task's material is the one an entry of `context/specialists.json` makes, naming that entry's role. What proves the work done lives in Verification, and the list of specialists lives in the settings, never in this document. -->

## Verification
<!-- The repository's own check and test commands, cited as they exist in the repo. One command per line; the last task runs the whole check sweep and the entire test suite. A command the repository does not ship does not belong here, and neither does any manual, live, smoke or functional check, which the release's test plan carries. -->

## Rollback
<!-- Optional. When the document has nothing to say here, the section is removed together with its heading. How to back the change out. A revert command for a small commit, or a step-by-step sequence for a migration. What lands lives in Tasks. -->

# Sources
#protected/spec/sources

## Requests
<!-- auto:spec-requests:start -->
<!-- auto:spec-requests:end -->

## Docs
<!-- auto:spec-docs:start -->
<!-- auto:spec-docs:end -->
