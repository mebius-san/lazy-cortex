---
chapter_type: block
summary: "Mirror design sources from other git repositories, see what is new or changed, and turn a unit you tick into a request."
no_diagram: true
source_skills:
  - lazy-pilot.upstream-run
last_regen: 2026-12-30
source_sha: 609b202da14ee0f1cb5e7624d24385d1a1834a0d
surface_sha: a45fed1a2e8ceeca97d6c60e9fd1a04c6dbf6590ea1bd7e0adb09e79121a07d9
code_sha: bd0cab15a303dccfd825ebac5d8f166c6383375d3226a965c1a4a91741c85b58
---
# Upstream sources

Another team keeps its designs in its own git repository, and you build from them. This block mirrors those designs into `pilot/upstream/`, shows what is new or changed since you last took it in, and writes a request for whatever you choose. Nothing from a source reaches your spec catalog until you accept it through that request.

## What's in this block

`/lazy-pilot.upstream-run` runs one full pass over every configured source and reports what it found. In one pass it:

1. fetches each source and brings the mirrored files of its units up to date;
2. marks each unit's status and hangs checkboxes on the units that are new or changed;
3. writes a request note for each unit whose checkbox you have ticked, without starting its review;
4. releases a unit whose request has been decided.

A **unit** is one whole directory of a source, such as one feature's folder. You decide which directories count as units.

The command asks you nothing and is safe to repeat. With the runtime daemon, the `lazy-pilot.upstream-tick` routine runs the same pass on a schedule, every 30 minutes by default. Without the daemon, you run the command whenever you want to check.

## Add a source

Add the source under `pilot.upstream` in `.claude/lazy.settings.json`:

```json
"pilot": {
  "upstream": {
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

Then run `/lazy-pilot.install` again. It registers the scheduled routine once at least one source is configured.

The settings of a source are these:

1. `url` is a git URL or a local path, and is required.
2. `branch` is optional. Without it the source's default branch is followed.
3. A mount's `source_path` is the folder inside the source that the mount starts at.
4. A mount's `units` lists globs, relative to `source_path`, and each matching directory is one unit. `*` stays within one path segment, and `**` spans any number of them.
5. A mount's `exclude` takes matches back out.

Three limits sit beside the sources, directly under `upstream`:

1. `max_units_per_tick` (default 7) caps how many units one pass does work on. A unit that needs no work costs nothing, and the next pass continues where this one stopped.
2. `max_text_file_bytes` (default 1048576) is the size above which a file is not mirrored.
3. `fetch_failure_threshold` (default 5) is the number of failed fetches in a row after which the source's note reads `failing`.

Choose the source name and mount names with care. They are part of the mirror's paths, so renaming one later is manual work.

## What you see in the mirror

Each source has its own note, `pilot/upstream/<repo-key>/<repo-key>.md`. It shows the outcome of the last fetch, the directories that were refused, and a live table of the source's units (the table needs Dataview in Obsidian).

Each unit has a note of the same name as its directory, under `pilot/upstream/<repo-key>/<mount>/<unit-path>/`. Beside it, `source/` holds the current files and `processed/` holds the version you last accepted. The note carries one of these statuses:

| Status | Meaning |
|---|---|
| `new` | Landed and never processed. |
| `drifted` | The source differs from what you last accepted. |
| `in-review` | A request is open for this unit. |
| `postponed` | You put this exact state aside. |
| `processed` | Up to date. |
| `orphaned` | The directory is gone from the source. |
| `invalid` | The directory holds no markdown file. |
| `excluded` | The unit no longer matches `units`, is caught by `exclude`, or its mount has overlapping globs. |

A difference in line endings alone never makes a text file count as changed.

Some files are left out of the mirror: files over the size limit, binary files, symlinks, and files your repository ignores through git. The unit note lists them under `# Not mirrored (current)`, so judge the unit knowing they are absent.

## Take a unit into work

A `new` unit carries `Take into work` and a `drifted` unit carries `Process update`, both under `# Actions` in its note. Each has a `Postpone` box beside it.

1. Tick the box you want and commit the note.
2. Run `/lazy-pilot.upstream-run`, or wait for the next scheduled pass.
3. The pass writes a request note in `pilot/requests/`, commits it, and moves the unit to `in-review`.
4. Start the review yourself by running the `open-request` command on that note. The unit note links to it.
5. Review the request as you review any other.

The new request is not under review yet. No scheduled routine and no upstream pass starts a review, so the request waits until you run the command:

```
"${LAZYCORTEX_PYTHON:-python3}" <path-to-cli> open-request pilot/requests/<name>.md
```

Here `<path-to-cli>` is the `bin/lazycortex-pilot` file of the installed plugin. Until the review has run and the request is decided, the unit stays `in-review`.

The request does not copy the files. It names the unit and lists what was added, modified, removed, or changed among the files not mirrored. While it is open, the unit's mirror is not refreshed.

When the review ends, a later pass updates the unit:

1. **Accepted.** The current files become the new `processed/` version, and the unit reads `processed`.
2. **No target found, or the review stopped without a verdict.** The unit returns to `drifted` or `new`, and you can tick it again.

In both cases the outcome is recorded under `# History` in the unit note.

### Postpone a unit

Tick `Postpone` to set a unit aside. It stays `postponed` for as long as its content is the same. When the content changes, it shows up as `new` or `drifted` again.

To release a postponed unit without opening a request, untick `Postpone`. To take it into work, tick the box above. If you tick both boxes on a `new` or `drifted` unit, taking it into work wins.

## How they work together

The usual routine is to run `/lazy-pilot.upstream-run`, read the report, and open the notes of the units that turned `new` or `drifted`. The report gives the number of units considered, visited, and changed, a count per status, and any errors. If fewer units were visited than considered, the pass reached its limit and the next run continues.

A source that cannot be fetched does not stop the others, and its units stay as they were. A `url` that differs from the origin of the existing local clone is reported as an error. The clone under `.runtime/lazy-pilot/upstreams/<repo-key>/` is never re-pointed for you.

A few cases look odd until you know the reason:

1. **A unit never appears.** Its own note in the source may be an asset status note (`spec_role: status`) without `spec_released: true`. Such a unit is not landed until the source releases it.
2. **A unit that had landed stops updating.** The same readiness rule holds it: no checkbox and no refresh until it is released.
3. **A directory is listed under `# Invalid names`.** Its name contains `#`, `[`, `]`, `|` or `:`, or it differs from a landed unit only in letter case. Rename it in the source.
4. **A mount's units all read `excluded`.** Two `units` globs match nested directories. Narrow them; the source note names the refused mount.
5. **A unit stays `in-review` after its request was deleted.** Run `/lazy-pilot.audit`, which reports it and names the repair.

## Where this fits

Once you run `open-request` on them, the requests written here go through the same review and routing as the requests you write yourself. For a changed unit, the router first looks at the assets that earlier requests from that unit produced. An orphaned unit opens no request, and nothing you built from it is cancelled or removed because of it.

`/lazy-pilot.install` sets up the scheduled routine, and `/lazy-pilot.audit` checks the health of the mirror.

Projects that configured their sources under the earlier `spec` settings, with the mirror in `upstream/` at the project root, keep working until they are migrated. `/lazy-core.setup` runs that migration.
