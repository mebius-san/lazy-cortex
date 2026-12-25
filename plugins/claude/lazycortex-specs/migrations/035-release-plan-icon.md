---
since: 24.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-release-plan-icon, --check]}
writes:
  - "{spec_root}/**/releases/plan.md"
wake: false
---
## Why

A product's release plan, `<spec_path>/releases/plan.md`, now carries an icon like every other document of the catalog. A plan written earlier is plain text with no frontmatter and stands in the file explorer without one.

The `migrate-release-plan-icon` verb adds the icon to the frontmatter of every plan that names none, and creates the block where there is none. The text of the plan stays as it is, so the conditions translated from it stay valid and no plan is translated again. A plan that already names an icon keeps it. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-plan-icon --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-release-plan-icon --check --cwd "<repo-root>"` exits 1: every release plan names an icon.
- The JSON answer of step 2 names the changed plans in `painted`.
- A catalog or a plan that cannot be read makes step 2 and the check exit 2, never 1, with the error on standard error.
