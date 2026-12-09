---
description: Guideline for the planner of a release — what the design material of a release is, how the plan lists it, how each task names the part of it the task builds, and how a part of the material no task covers is reported.
---
# The design material in a release plan

This guideline is read by the writer of a release's plan and by whoever validates that plan. It adds to the plan's own playbook and overrides none of its rules.

## 1. What the design material is

The design material of a release is everything that states what is built:

- the design documents of the product that owns the release;
- the design documents of every asset the release includes;
- the attachments beside those documents, of any type.

`context/product-chain.json` lists it under `material`: `files`, every file that lies directly in a product's folder, and `folders`, the folder of every included asset. An included asset's folder is read whole.

## 2. An attachment illustrates its document

- An attachment illustrates a decision its document already states, never the reverse.
- The attachment shows something the document does not state: the plan names it as a gap of the document, and no task builds it.
- The attachment and the document disagree: the document holds, and the plan names the disagreement.

## 3. What the plan holds

- `# Sources` lists the design documents of the included assets and every attachment, those of the included assets and those of the product; the product's own documents are read by rule and are named in `material`.
- A task builds or changes something the material describes: the task names the document, its section and the attachment that illustrates it, by path.
- A task names the elements of that part it builds, in the words the document uses for them.
- A general line that sends every task to the material at once names nothing: each task carries its own references.

## 4. Coverage

- Every part of the material that describes something to build has a task that builds it.
- A part has no task, and the release is meant to leave it out: the plan says so and names the part.
- A part has no task for any other reason: it is a gap in the plan, and the plan is not ready for review.
