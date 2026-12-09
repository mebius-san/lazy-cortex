---
description: Meta-spec for aspect files — what every `<plugin>/references/<name>-aspect.md` instance must declare so any expert composing the aspect inherits a well-defined behavior layer.
---
# Expert aspect contract

An aspect file is a composable system-prompt layer that shapes an expert's behavior on top of its protocol-defined work. This document is the meta-contract: what every aspect file must declare, and what every expert composing the aspect can rely on.

Aspects and protocols are sibling categories. A **protocol** defines the request/response contract for a job (`kind`, `role`, fields, outcomes). An **aspect** shapes how the expert *acts* — what it may write outside the job dir, what universal kinds/roles/outcomes it must handle, what tools it must consult.

---

## 1. What an aspect file is

An aspect file is a plain markdown file at:

```
<plugin>/references/<name>-aspect.md
```

It is referenced from an **expert entry** in `lazy.settings.json[experts][<expert>].aspects[]` as `<plugin>:<name>-aspect`. The runtime resolver (`reference_resolver.resolve(ref, category="aspects", ...)`) maps the `aspects` category to the plugin's `references/` dir — same on-disk location as protocols, distinct semantic category.

**Scope**: aspects are **expert-side** config (the expert opts into a behavior layer), while protocols are **routine-side** config (the routine declares the contract for the jobs it dispatches). The dispatcher reads `aspects` from the expert entry and writes them through to each job's `<jdir>/config.json`. The pump resolves each aspect ref when it claims the job and embeds the file's text in the user-message prompt, so the aspect reaches the expert without a read of its own.

**Versioning by filename** (§ 5). Incompatible changes ship as a new file with a new name; the old file stays until all consumers migrate.

---

## 2. Required structure

Every instance of this artifact must declare:

### 2.1 Frontmatter

- `name:` — bare reference key (matches the filename basename without `-aspect.md`).
- `description:` — one-line summary; surfaces in `lazy-core.audit` and `/lazy-core.doctor`.

### 2.2 Body sections

In order:

1. **Purpose** — one paragraph stating what behavior the aspect adds.
2. **Side-effect rules** — what the expert MAY write outside its job dir (carved out from the universal "must not touch" rule in `lazy-core.expert-runtime-contract.md`), and what it MUST NOT write.
3. **Kind / role / outcome additions** (optional) — new universal `kind` / `role` / `outcome` values the composing expert must handle. State "No additions." when none.
4. **Discovery and tooling** — paths the expert reads, skills/CLIs available.
5. **Obligations** — explicit "you must …" statements binding every expert composing this aspect.

---

## 3. Schema

```yaml
# frontmatter
name: <aspect-short-name>
description: <one-line>

# body sections (in order)
- "## Purpose"
- "## Side-effect rules"
- "## Kind / role / outcome additions"  # optional; required heading even when "No additions."
- "## Discovery and tooling"
- "## Obligations"
```

---

## 4. Composition model

Each expert may carry zero or more aspects. The dispatcher copies the expert's `aspects[]` verbatim into `<jdir>/config.json.aspects[]`. The pump resolves each ref via `reference_resolver.resolve(..., category="aspects", ...)` and embeds each file's text in the user-message prompt as a block: a header line with the resolved path, then the text inside a backtick fence longer than any fence in the file. An aspect file that cannot be read as text is named by its path instead, with the reason.

The expert applies the layered behavior of each embedded aspect on top of its protocol-defined work. Composition is additive — overlapping obligations stack; conflicting rules surface as a `lazy-core.audit` finding (`aspects-conflict`, INFO severity).

Aspects compose only onto an agent that takes them:

- The agent's frontmatter carries the literal `aspects: false`: the pump leaves the entry's `aspects[]` out of the job — not resolved, not embedded in the prompt — and runs the job; it records no incident.
- The agent's frontmatter carries no `aspects:` key, or any other value: the pump composes the entry's `aspects[]` as above.
- The entry lists the persona aspect and its agent carries `aspects: false`: the memory verbs do not treat the expert as persona.

---

## 5. Versioning

Aspects are versioned **by filename**. There is no version field in the reference string.

- **Backward-compatible changes** (clarify prose, add an obligation): edit the existing file.
- **Incompatible changes** (remove an obligation consumers rely on, change a kind's semantics): create a new file with a new name (e.g. `lazy-memory.persona-v2-aspect.md`). The old file stays. Consumers migrate by updating `lazy.settings.json[experts][<expert>].aspects[]`.

---

## 6. Validation expectations

`lazy-core.audit` Agent D enforces:

- Aspect file is valid markdown and parses without error → `FAIL` on malformed.
- All required sections (§ 2.2) are present → `FAIL` on missing.
- Every `aspects[]` entry across `lazy.settings.json[experts]` resolves via `reference_resolver` → `FAIL` on unresolvable.
- Aspect filename matches `^[a-z0-9._-]+-aspect\.md$` → `WARN` on suffix mismatch.
- Two aspects composed into one expert entry carry obligations or side-effect rules that cannot both be obeyed (§ 4) → `INFO` `aspects-conflict`, one finding per conflicting pair, naming the repair: edit or drop one aspect, or change the entry.
- An expert entry assigns `aspects[]` to an agent whose frontmatter carries `aspects: false` (§ 4) → `WARN`, naming the repair: drop the aspects from the entry, or point the entry at an agent that takes aspects.

`lazy-core.doctor` Phase 3 surfaces findings and prompts for fixes.

---

## 7. Worked example

See `plugins/claude/lazycortex-core/references/lazy-memory.persona-aspect.md` — the canonical implementation of a full aspect against this contract.
