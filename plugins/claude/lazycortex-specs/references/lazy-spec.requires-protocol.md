---
name: lazy-spec.requires-protocol
version: 1
description: Needed-asset search protocol for the spec.coherence-checker expert — the request, bucket and result contract of the `requires` job queued after a feature's start document is approved, naming the features of other products it cannot work without.
---
# lazy-spec.requires-protocol v1

Canonical contract for jobs of kind `requires` dispatched to `spec.coherence-checker` through lazycortex-core's expert runtime queue. One job reads the approved start document of one feature and the unreleased features of other products, and returns the ones the feature cannot work without. The answer decides which release waits for which, so a wrong entry holds a release back.

## Request shape (`request.json`)

```json
{
  "kind":        "requires",
  "role":        "<free-form string transported from the expert's config>",
  "checked":     "<repo-relative path of the approved start document>",
  "fingerprint": "<digest of the document's text>",
  "candidates":  ["<repo-relative path of a feature's status note>", "..."],
  "result":      [{"path": "result/requires.json", "description": "..."}]
}
```

- `checked` — required string. The document's text stands in the first message of the job.
- `candidates` — required non-empty list of strings: the status notes of every feature of another product that is neither released nor cancelled. Nothing is copied: read each note from the working tree at the path listed. A note's folder holds the feature's own start document.
- `fingerprint` — carried for the consumer; the expert ignores it.

## What a needed feature is

Read every candidate's `# Summary` first. Open a candidate's start document only when its summary touches what the checked document relies on.

A candidate is needed when the checked feature, built as its document describes, would not work for its users while the candidate is unreleased: it calls something only the candidate provides, reads data only the candidate produces, or extends a screen or a flow only the candidate creates.

Never needed:

- a feature on the same subject that each side can ship alone;
- a feature the document names as a later improvement or an optional addition;
- a capability of another product that is already released, whatever unreleased feature also touches it;
- a feature that needs the checked one, not the other way round.

A dependency you are unsure of is left out.

## Kind enum

- `requires` — name the candidates the checked feature cannot work without.

## Outcome by kind

| kind | valid outcomes |
|---|---|
| `requires` | `done`, `error` |

- `done` — `result/requires.json` is written and `result` lists it. An empty array is `done`.
- `error` — the job could not be completed; `error.category` per `## Error categories`.

## Per-kind contents

### `requires`

- **source/** — empty. The manifest declares `checked`, and the runtime embeds its text in the first message.
- **context/** — empty. The candidates are read in place.
- **result/** — `result/requires.json`: a JSON array of strings, each spelled exactly as in `candidates`. `[]` when the feature needs none. A path outside `candidates` is dropped by the consumer.

## Side-effect rules

- The expert MAY write `result/requires.json` and `response.json` inside its job dir.
- The expert MUST NOT edit any tracked file, and makes no commit.

## Attachments

This channel permits no attachments.

## Error categories

| Category | Used when |
|---|---|
| `logical` | `checked` or `candidates` is absent or empty, or a listed note is missing from the working tree. |
| `transient` | The Claude subprocess crashed or timed out — the runner should retry. |
| `technical` | not used |
