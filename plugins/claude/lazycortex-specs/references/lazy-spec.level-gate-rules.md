---
name: lazy-spec.level-gate-rules
description: The level gates of a catalog or product note — which document closes each of the five, why all five are derived, how an absent optional document closes its gate, and why they keep no ladder.
---
# Level gates

Taken from `lazy-spec.gate-rules.md` § 5. A `spec.catalog-coordinator` job woken on a level note carries this file in its input beside `lazy-spec.gate-rules.md`; an asset's coordinator never needs it.

- **One document per gate**, loose beside the level note: `spec_vision_done` from `vision.md`, `spec_use_cases_done` from `use-cases.md`, `spec_design_done` from `design.md`, `spec_ui_design_done` from `ui-design.md`, `spec_tech_done` from `tech.md`.
- **All five are derived.** `spec.catalog-coordinator` flips each with `flip-gate --auto` and `--off --auto`; no operator gesture closes one.
- **An absent optional document closes its gate.** `use-cases.md`, `design.md`, `ui-design.md` and `tech.md` are optional: the gate closes when its document is absent or `approved`, and is open only while the document exists at another stage.
- **`vision.md` is mandatory.** `spec_vision_done` closes only on an approved `vision.md`, never on absence.
- **A document leaving `approved`** — freshly seeded or parked — opens its gate: turn it off with `flip-gate --off --auto` on the wake that sees it; it closes again when the review approves the document.
- **No ladder among them.** `vision` gates the launch rows that write the other four documents, never their gate values; any of the other four may close before another or never. `use-cases.md` holding the review of `design.md` on a product root is a hold on a review, never on a gate. No precedence check applies.
- **An undeclared gate.** A level's `# Coordinator rules` may declare that it needs no `use-cases`, `design`, `ui-design` or `tech` document; a `tech.md` or `use-cases.md` at `cancelled` says the same. `use-cases.md` and `ui-design.md` are product-root documents only: on the catalog root their gates read closed on absence. An undeclared gate is never a finding.
- **`architecture.md` and `test-plan.md`** of a level carry no gate.
