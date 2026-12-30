---
since: 25.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-document-folders, --check]}
writes:
  - "{spec_root}/**"
---
## Why

A document with further files used to lie beside a folder of its own name that held them: `ui-design.md` next to `ui-design/` with the mockups, its markdown attachments loose among the asset's other documents. A document with further files is now a folder and the document is that folder's note, `ui-design/ui-design.md`, with every further file inside. The `migrate-document-folders` verb moves every such document into its folder, in every product, nested ones and archives included, together with the markdown attachments that name it in `spec_owner_doc`, and rewrites every link to and from the moved files across the catalog, the `# Attachments` registries included. A document's role, stage, review verdict and approval stay as they are. A document whose review is open, or that an unfinished job names, and one whose place is already taken stay where they are and are listed under `skipped` in the verb's result with the reason; the daily `lazy-spec.runtime-gc` routine moves the first two once their review and jobs are over. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-document-folders --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-document-folders --check --cwd "<repo-root>"` exits 1: no document that can move now still lies beside a folder of its name. The documents under `skipped` in the result of step 2 are named to the operator.
