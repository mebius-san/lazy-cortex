---
since: 20.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-specs, migrate-attachment-folders, --check]}
writes:
  - "{spec_root}/**"
---
## Why

The collectors used to land every attachment a job returned flat in the asset folder, beside the documents: a tester's screenshots lay among the release's documents, and a later build's snapshot of the same name replaced an earlier build's. A non-markdown attachment now sits in a folder named after the document that owns it, `ui-design/` for the mockups of `ui-design.md`, and a test report's in the folder of the build whose `#### build <k>` entry links it, `test-report/build-<k>/`. A markdown attachment stays beside its owner. The `migrate-attachment-folders` verb moves every non-markdown file still lying flat beside the documents into the attachment folder of the document that links it, or of the owner the folder note's `# Attachments` registry names, and rewrites every link to it in the folder's documents. A file no document claims, and a file whose new place is already taken, stays where it is and is listed in the verb's result. The verb never commits.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<specs-cli>` is `bin/lazycortex-specs` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-specs --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-attachment-folders --cwd "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <specs-cli> migrate-attachment-folders --check --cwd "<repo-root>"` exits 1: no non-markdown file that a document of its folder claims still lies flat beside the documents.
