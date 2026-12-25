---
description: "Run when the operator asks what lazycortex-js enforces, how JavaScript is checked in this repo, which verb runs the checkers, or where domain and contract markers come from."
execution-discipline-waiver: "static help text — no executable steps"
---
Output the block below verbatim to the user. Do not summarize, rephrase, or add commentary. Do not invoke any tools. Do not log this run.

---

**lazycortex-js** — JavaScript coding discipline as a plugin, for plain JavaScript (browser ES modules and Node, no TypeScript sources, no bundler). Ships four path-scoped rules, the reference guidelines, `cfg-js` / `chk-js` / `tst-js` / `prf-js` runner wrappers, a PostToolUse hook, docblock-writer / test-writer / code-reviewer / bug-hunter / domain-writer / contract-writer agents, canonical file templates, and the JavaScript language provider other lazycortex plugins read knowledge blocks through. Install once per repo via `/lazy-js.install`.

**Skills** (invoke as `/<name>` or via Skill tool):

- `lazy-js.install` — quiet install: mirrors the rules, deploys the `cfg-js` / `chk-js` / `tst-js` / `prf-js` wrappers and the shared ESLint and TypeScript base configs into `cli/`, completes `package.json`, `eslint.config.mjs` and `tsconfig.json`, gitignores `node_modules/`, scaffolds `docs/guidelines/js/` overlay stubs, syncs the scaffold templates, registers the `js.code-reviewer` expert and brings `node_modules` up to date. The PostToolUse hook auto-registers from the plugin manifest. Idempotent.
- `lazy-js.audit` — read-only 19-check health report: rules mirror, references, plugin artifacts, wrappers and config mirrors, project config, JetBrains `inspect.sh`, overlay headers, scaffold registry, CLAUDE.md pointer, hook manifest, modules state, job worktrees reaching `node_modules`, the registered expert, agent model tiers, the `.gitignore` line, the `js.env_source` script, the Node requirement, the seeded checker settings, the per-user wrappers. Every finding names its own repair route.
- `lazy-js.check-style` — manual 6-step review: reads canon + overlay, identifies modified JavaScript files, walks the manual inspection categories, then gates with `chk-js` + `tst-js`.

**Agents** (dispatched via `Agent(subagent_type: "lazycortex-js:<name>")`):

- `lazy-js.docblock-writer` — adds or fixes documentation blocks on classes, methods, functions, getters and setters; reads canonical guidelines + project overlay on every dispatch.
- `lazy-js.test-writer` — writes `node:test` test files under the testing guidelines + project overlay. Never modifies production code.
- `lazy-js.code-reviewer` — reviews new or changed code against the canon plus the project overlay — the guideline layer no checker can prove. Runs as the `chk-js review` phase of the check pipeline; reports findings only, never edits code.
- `lazy-js.bug-hunter` — a free bug hunt as a task of its own, apart from the review: invents inputs and scenarios for the code in scope, writes tests for them, and fixes what a red test proves.
- `lazy-js.domain-writer` — writes `Domain(<group>):` blocks for domain mechanics, formulas, and rules, validating every group against the project's domain-groups dictionary; parks knowledge under `Domain(unfiled):` when no listed group fits, and refiles parked blocks when dispatched with `refile=true`.
- `lazy-js.contract-writer` — writes `Contract:` blocks for caller-visible guarantees and syncs the owning documentation block in the same pass.

**Rules** (loaded automatically):

- `lazy-js.style` — JavaScript style critical reminders + Verification Order. Triggers on JavaScript sources.
- `lazy-js.docblocks` — documentation-block discipline; use the `lazy-js.docblock-writer` agent. Triggers on JavaScript sources.
- `lazy-js.tests` — test placement, naming, and writing discipline; use the `lazy-js.test-writer` agent. Triggers on test files.
- `lazy-js.failing-tests` — what to do when a test fails: judge which side is wrong first, never bend correct code to an outdated test, never change what a test asserts without the user's explicit yes.

**Hook** (auto-registered from `hooks/hooks.json` when the plugin is enabled):

- `lazy-js.check-style` (`Edit|Write`) — PostToolUse: runs the `jscf` format checker on every edited JavaScript file and returns violations as `additionalContext` in the next turn.

<!-- help-block:start -->
**Documentation:**

- [add-project-overlay](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/add-project-overlay.md) — Layer your project's own documentation-block rules on top of the shipped canon and confirm the writer agent honors them.
- [install-and-first-check](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/install-and-first-check.md) — Install the JavaScript tooling in a clean repo, prove the checker stack is wired up, then review your first edit against the guidelines.
- [migrate-existing-repo](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/migrate-existing-repo.md) — Adopt the JavaScript discipline in a repo whose code already drifted - install, surface every violation, fix in chunks, then backfill Domain and Contract markers.
- [write-tests-for-new-class](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/walkthroughs/write-tests-for-new-class.md) — Have lazy-js.test-writer produce a test file for a new class from the testing guidelines, then verify it with chk-js and tst-js.
- [troubleshooting](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/troubleshooting.md) — Symptoms, causes and fixes for the lazycortex-js install, audit and check-style flows.
- [faq](https://github.com/mebius-san/lazy-cortex/blob/main/plugins/claude/lazycortex-js/help/faq.md) — Short answers to common questions about setting up, checking and documenting JavaScript with lazycortex-js.

Offline copy at `~/.claude/plugins/cache/.../plugins/claude/lazycortex-js/help/`.
<!-- help-block:end -->

See `README.md` in the plugin for full scenarios and examples.
