---
description: Authoring contract for experts and aspects — what belongs in an aspect, how aspects are assigned to roles, and what goes into an agent's text, a protocol, a skill or a plugin rule instead.
paths:
  - ".claude/agents/**"
  - ".claude/references/*-aspect.md"
---
# Expert and aspect authoring

Read before writing an expert's agent text, writing an aspect, or assigning aspects to an expert entry under `experts` in the project settings. An expert is an agent plus the aspects its entry names; each clause below says where one kind of text belongs.

## 1. An aspect is part of who the expert is

- The text says how the expert thinks, judges or weighs across every job it takes: it is an aspect.
- The text says how to use one tool or one skill: it goes into that skill, or into a rule of the plugin that ships the tool. It is never an aspect.
- The text sets the order of the steps of one kind of job, or the form of what that job returns: it is a protocol or a job playbook, named by whoever dispatches the job.

## 2. Aspects are assigned by role

- An aspect is assigned to a role: the roles whose work it governs get it, the others do not. One list for a whole class of experts is never the assignment.
- A role needs one or two sentences of an aspect: write those sentences into the agent's own text and do not assign the aspect.
- A role needs none of an aspect's sections: do not assign it, whatever the other roles of the class carry.

## 3. A role that no product owns is one per project

- The role's input is shared by every product of the project: register one expert entry for the project, never one per product class.
- That entry carries no product aspect.

## 4. Journal and report rules travel with the job

- The role's product is code, data files or a verdict, and it records its work in a journal or a report: the rules of that record reach it as a job playbook in the job's `protocols`. `lazycortex-experts:lazy-experts.work-journal-job` is the shipped one.
- A writing aspect is never assigned to such a role for the sake of its journal.

## 5. Memory belongs to the roles that shape the product

- The role decides what the product is or how it reads, or it is a creative role: it gets `lazycortex-core:lazy-memory.persona-aspect`.
- The role executes what another role decided: it does not get it.

## Enforcement

`/lazy-experts.audit` reports, for every expert entry whose agent this plugin ships: a shipped aspect the role's assignment does not name — the memory persona aspect on a role § 5 leaves out and a product aspect on a role § 3 covers included (`WARN aspect-not-for-role`) — and an entry of a § 3 role registered under a product class (`WARN common-role-per-class`). The assignment itself is the plugin's role table, which the `list-roles` verb of the plugin's CLI prints. No tool checks § 1.
