---
name: lazy-core.inbox-protocol
version: 1
description: Wire contract of a job an `inbox` routine dispatches on one inbox item — a file in the inbox root or a folder asset with its manifest — and what the expert may do to that item.
---
# lazy-core.inbox-protocol protocol v1

Canonical contract for jobs an `inbox` routine dispatches to an expert through lazycortex-core's expert runtime queue, one job per inbox item.

## Request shape (`request.json`)

The request is the routine's own `request` template rendered for one item: every `{file}` placeholder is replaced by the item's absolute path. The item is never copied into the job: `source/` and `context/` stay empty, and the expert reads the item where it lies.

No extra fields.

## Response shape (`response.json`)

The response envelope belongs to the expert-runtime contract. The values `outcome` takes here:

- a success outcome — the item is handled; the routine then removes it from the inbox (a file is deleted, a folder is deleted whole) unless the expert already moved it away;
- `deferred` — the item is not actionable yet; the expert leaves it exactly as it found it, and the routine offers it again later;
- `duplicate` — the item is already in the domain data and there is nothing to import; the expert leaves it exactly as it found it, and the routine moves it into the inbox's `_quarantine/duplicates/` folder. A duplicate is not a failure: nothing is reported, and the routine deletes it from there 30 days later;
- `error` — the work failed. A `transient` error (the work could not start) is retried; any other error moves the item into the inbox's `_quarantine/errors/` folder at once, where the operator finds it.

No extra fields.

## The inbox item

An item is one of two things:

- **A file** in the inbox root.
- **A folder asset**: a folder in the inbox root, handed over whole — a mail with its attachments, say. Every file of the folder, at any depth, belongs to the one item.

A folder asset carries a manifest at its root, `.folder-manifest.json`: a JSON object whose key `files` lists one record per file of the folder, `{"path", "size", "sha256"}`. `path` is the file's path relative to the folder, written with `/`; `size` is its size in bytes; `sha256` is the hex digest of its content. The manifest does not list itself. A job is dispatched only once every listed file lies at its path with that size and digest and the folder holds no other file, so the expert always receives a complete folder. The manifest is the producer's description of the folder, not part of the work: the expert reads it, never changes it.

## Side-effect rules

- The expert MAY move or delete the item, or a file of a folder asset, only as its last action on success.
- The expert MUST NOT change the item on any failure, deferral or duplicate: it is the only copy left to process again, and the routine moves a duplicate itself.
- The expert MUST NOT write into the inbox's `_quarantine/` folder or any folder in it, or touch any other inbox item.

## Error categories

| Category | Used when |
|---|---|
| `logical` | the item cannot be handled as it is: the work ran and failed on this input |
| `transient` | the work could not run: the item is retried, and after five such failures in a row it goes to quarantine |
| `technical` | not used |
