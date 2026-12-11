---
tags:
  - {{product_tag}}
  - spec/draft
product: {{product}}
spec_role: test-plan
spec_doc_type: system-test-plan
wiki_pinned_topics:
  - wiki/doc-kind/test-plan
  - wiki/product/{{product}}
spec_stage: draft
spec_source_requests: []
spec_source_docs: []
---
# {{product}} — test-plan
<!-- The standing instructions for testing the product: the mechanisms the repository ships, the environment a run needs, what counts as a smoke test and the parts the regression is chosen from. It is read first by every release's tester and holds what does not change from release to release. The test cases of one asset live in that asset's test-plan, and the plan of one run lives in the release's test-plan. -->

## Mechanisms
<!-- The paths to everything a release run needs — the scenarios folder `trials/<product key>/`, its bring-up harness and launch script, the fakes the harness imports, the browser steps — and the runners, harnesses and CI targets the repository ships. One bullet per mechanism with its path, verified present before it is named. A mechanism the repository does not ship, and the unit-test runner of the build, do not belong here. -->

## Environment
<!-- Where a test run happens: the staging target when the product has one, otherwise how a local instance is brought up, and what it needs to be seeded with. One bullet per environment or step, in the order a tester performs them. The command of a deploy target lives in the product's settings, never here. -->

## Smoke
<!-- The checks that prove the product is up at all after a deploy, before any deeper test runs. One bullet per check with its expected outcome. A check that exercises one asset's behaviour lives in that asset's test-plan. -->

## Regression
<!-- The menu of the product's parts a release's regression is chosen from: each release runs only the parts it changes and what directly depends on them. One bullet per part naming the part's asset folder by path, with the scenario or route that checks it and the parts that directly depend on it. The tests of the delta itself live in the release's test-plan, and the parts a release leaves untouched are held by the build's unit tests. -->

## Exit criteria
<!-- The conditions under which any release's test run counts as complete. One bullet per condition, checkable from the release's test-report. A condition specific to one release lives in that release's test-plan. -->

# Sources
#protected/spec/sources

## Requests
<!-- auto:spec-requests:start -->
<!-- auto:spec-requests:end -->

## Docs
<!-- auto:spec-docs:start -->
<!-- auto:spec-docs:end -->
