---
since: 16.0.0
supersedes: []
applies_when:
  - {path_exists: ".logs/commits.jsonl*"}
writes:
  - ".logs/commits.jsonl"
  - ".logs/commits.jsonl.lock"
---
## Why

Core no longer keeps a commit journal. The `lazy-log.commit-recorder` hook, which appended one line per session commit to `.logs/commits.jsonl`, is removed, and the history agents `lazy-log.recall`, `lazy-log.summary` and `lazy-log.timeline` read the run logs under `.logs/claude/` and git instead. A repository that ran the hook keeps the journal and its lock file `.logs/commits.jsonl.lock`, which nothing writes or reads any more.

This step deletes both files. Every other file under `.logs/` stays. The hook was registered only through the plugin's own hook list and never written into the consumer's settings, so no settings file changes.

## Steps

1. `rm -f "<repo-root>/.logs/commits.jsonl" "<repo-root>/.logs/commits.jsonl.lock"`

## Done when

- Neither `<repo-root>/.logs/commits.jsonl` nor `<repo-root>/.logs/commits.jsonl.lock` exists.
