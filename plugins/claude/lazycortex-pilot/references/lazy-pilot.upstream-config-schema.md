---
description: Shape of the `pilot.upstream` settings section — the upstream sources, their mounts, unit globs and limits — with the place of the mirror and the clones and the way each tick enumerates units.
---
# Upstream sources (`pilot.upstream`)

`pilot/upstream/` mirrors the design content of one or more foreign git repositories. Every path here is relative to the settings directory, the one that holds `.claude/`. A mirrored source is not part of the spec catalog: it reaches the catalog only through a request, once the operator accepts it.

The configuration lives in the plugin-owned `pilot` settings section, under `upstream`. The section absent or without a source means the feature is off.

```json
"pilot": {
  "upstream": {
    "max_units_per_tick": 7,
    "max_text_file_bytes": 1048576,
    "fetch_failure_threshold": 5,
    "product-docs": {
      "url": "git@github.com:example-org/product-docs.git",
      "branch": "main",
      "mounts": {
        "specs": {
          "source_path": "specs",
          "units": [ "features/*", "services/*" ],
          "exclude": [ "features/_shared" ]
        }
      }
    }
  }
}
```

| Key | Scope | Required | Description |
|---|---|---|---|
| `max_units_per_tick` | the whole section | no (default `7`) | Units one tick does actual work on, shared across every source. A unit that needed no work is free. |
| `max_text_file_bytes` | the whole section | no (default `1048576`) | A larger source file is mirrored as skipped (`too-large`). |
| `fetch_failure_threshold` | the whole section | no (default `5`) | Consecutive failed fetches after which a source's note reads `failing`. |
| `<repo-key>` | one entry per source | — | Any key outside the three above names one source. Renaming it, or a mount, is a manual operation: the key is part of the mirror path `pilot/upstream/<repo-key>/<mount>/…`. |
| `<repo-key>.url` | per source | yes | Git URL or local path to clone and fetch. |
| `<repo-key>.branch` | per source | no | Branch to track; absent follows the remote's default. |
| `<repo-key>.mounts.<mount>.source_path` | per mount | yes | Path inside the source repository the mount roots at. |
| `<repo-key>.mounts.<mount>.units` | per mount | yes | Globs relative to `source_path`; each match is one whole unit directory. `*` matches within one path segment, `**` zero or more segments. Directories above a match contribute only path segments, their own content is never mirrored. Two patterns that match nested or identical directories refuse that mount for the tick; the others still run. |
| `<repo-key>.mounts.<mount>.exclude` | per mount | no | Globs of the same shape that take matches out of `units`. |

- **Clones.** One working clone per source lies at `.runtime/lazy-pilot/upstreams/<repo-key>/`, outside git, shared by the source's mounts. A clone whose `origin` differs from the configured `url` is reported as a fetch error for that source; it is never re-pointed or deleted.
- **Registration.** A source is added by editing the section. `/lazy-pilot.install` registers the `lazy-pilot.upstream-tick` routine once at least one source is present, and checks again on every run.
- **A manual pass.** `/lazy-pilot.upstream-run` runs the same tick at once.
- **Ignored files.** Only git's own mechanism counts, on both sides: a file the source's `.gitignore` excludes is never fetched, and one this repository's `.gitignore` would exclude goes to the skip list. `.lazyignore` is never consulted, since it hides a path from tree walks and not from git.

## Which units a tick sees

The unit list is the union of two trees, sorted and without repeats by `(repo-key, mount, unit-path)`: every directory the `units` globs match in the fetched source, and every unit directory that already exists under `pilot/upstream/<repo-key>/<mount>/`. Both are needed to tell three cases apart:

- **`new`** — matched in the source, never landed here.
- **`excluded`** — landed here, still in the source, no longer matched: dropped from `units` or caught by `exclude`.
- **`orphaned`** — landed here, its directory gone from the source.
