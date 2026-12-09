---
name: lazy-experts.work-journal-job
description: "Job playbook for an expert whose product is code, data files or a verdict and who records the work in a journal or a report — what an entry holds, how it is worded, and how the record travels back. Named in `protocols` by whoever dispatches the job."
---
# The work journal and the report

This playbook governs the record an expert keeps of its work: the journal or the report the job is dispatched against. It says nothing about the code, the data files or the checks themselves. Which entries the record has, and whether a new pass adds an entry or rewrites one, is set by the playbook of the job's own kind; this playbook governs what stands inside an entry.

## What an entry holds

- Work done: what was changed, checked or found, each item with the path it concerns.
- A check that ran: the command, the scope it ran over and its outcome, with the decisive line of output verbatim.
- A finding: the claim, the evidence for it, and the location — the path, and the line when there is one.
- A point the expert could not settle: stated as an open point, with what is missing to settle it.
- A section the document's template makes mandatory and the pass has nothing for: the heading stays and the section reads as empty.

## How an entry is worded

- One statement carries one fact. Two facts are two statements.
- A thing the plan, the design or the request already names: the same name, verbatim. A second name for it is never introduced.
- A quantity: the number with its unit. "Most", "almost all" and "a few" are replaced by the count.
- A judgement of quality ("clean", "robust", "works well"): replaced by the measured property that earned it, or deleted.
- A short form coined for the entry (`cfg`, `impl`, `req`): the word is written out. An acronym the upstream document uses stays as it is.
- Three or more parallel items: a list, one item per line.
- The actor of an action is the subject of its sentence: "the runner reported 3 failures", never "3 failures were seen".

## How the record travels

- The journal or the report is a catalog document: it goes back through the job's `result/`, and the applying route places and commits it.
- The expert never writes the record into the working tree and never commits it.
