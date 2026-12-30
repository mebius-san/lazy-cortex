---
tags:
  - {{product_tag}}
spec_role: test-report
spec_doc_type: test-report
wiki_pinned_topics:
  - wiki/doc-kind/test-report
  - wiki/product/{{product}}
  - wiki/category/{{category}}
---
# {{slug}} — test-report
<!-- The working journal of a release's test runs, one `#### build <k>` entry per build: the verdict against the plan's exit criteria, the defects found, what stayed open, and the log of every step, written for the operator during execution and never after the fact. Each build's entry lands in a file of its own beside this note, the list of builds names them from the newest to the oldest, and a new run goes first inside its build's entry. What was to be tested lives in the sibling test-plan, and no plugin path, plugin version or environment variable belongs anywhere in this journal. -->

## Verdict
<!-- The evaluation of the run against the plan's exit criteria, each shown by what the running product did. One line per criterion: met or not, with the evidence in plain words — what was checked and how it ended —, never a bare tool name, an internal step name or raw command output in place of a result. The defects behind an unmet criterion live in Defects. -->

## Defects
<!-- The defects the run found. One bullet per defect: the occurrence, its nature, and its status. A problem of the run itself, not of the product, lives in Unresolved problems. -->

## Open questions
<!-- Optional. When the document has nothing to say here, the section is removed together with its heading. The questions against the plan or the spec that only the operator can answer and that are still unanswered. One bullet per question, naming the test it blocks. A departure already made lives in Decisions taken alone. -->

## Unresolved problems
<!-- Optional. When the document has nothing to say here, the section is removed together with its heading. What obstructed the run and was not solved, limited to checks the current plan owed the run: an environment that could not be reached, a step nothing could execute, a case that stayed flaky without explanation. One bullet per problem: what obstructed, and what was tried. A defect of the product lives in Defects, and a step the current plan no longer contains is not mentioned. -->

## Decisions taken alone
<!-- Optional. When the document has nothing to say here, the section is removed together with its heading. The departures from the plan made without the operator: substituted data, a skipped step, a chosen environment. One bullet per departure, with the grounds. A question left for the operator lives in Open questions. -->

## Log
<!-- The record of the run's tests and what each returned. One entry per test executed, in the order the tests ran, each stated in plain words as in Verdict. The evaluation of the whole lives in Verdict. -->
