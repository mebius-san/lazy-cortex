#!/usr/bin/env python3

"""
file_sync — deterministic triage for install-managed file mirrors.

Compares a shipped source (file or flat directory) against its consumer-side target,
copies what is mechanically safe (absent targets; diverged targets under
--copy-diverged), and emits a machine-readable receipt so the calling skill only
exercises judgment on genuinely diverged files.
"""

from __future__ import annotations

import argparse
import filecmp
import fnmatch
import json
import os
import shutil
import stat
import sys

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from rights_guard import refuse_from_routine  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


STATE_INSTALLED = "installed"
STATE_UNCHANGED = "unchanged"
STATE_DIVERGED = "diverged"
STATE_REFRESHED = "refreshed"
STATE_KEPT_ORPHAN = "kept-orphan"
STATE_PROTECTED = "protected"
STATE_FAILED = "failed"

EXIT_SRC_MISSING = 2
EXIT_VERIFY_FAILED = 3

KEY_FILE = "file"
KEY_SRC = "src"
KEY_DST = "dst"
KEY_STATE = "state"


def norm_path(path: str) -> str:
  """
  Reduce a path to the absolute, user-expanded, normalised form that identifies a target.

  Args:
    path: Path to reduce; a leading `~` is expanded.

  Returns:
    The absolute, normalised path.
  """
  return os.path.normpath(os.path.abspath(os.path.expanduser(path)))


def _ensure_exec(path: str) -> None:
  """
  Set the executable bits (user/group/other) on a file, preserving its other mode bits.

  Args:
    path: Filesystem path of the file to mark executable.
  """
  mode = os.stat(path).st_mode
  os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _equal(src: str, dst: str) -> bool:
  """
  Byte-compare two files, ignoring any cached comparison result.

  Args:
    src: Path of the first file.
    dst: Path of the second file.

  Returns:
    True when both files hold identical bytes.
  """
  # a target written moments ago must never be judged from a stale cache entry
  filecmp.clear_cache()
  return filecmp.cmp(src, dst, shallow = False)


def sync_one(
  src: str,
  dst: str,
  *,
  copy_diverged: bool = False,
  chmod_x: bool = False,
  protected: frozenset[str] = frozenset(),
) -> str:
  """
  Triage a single source/target pair and copy when mechanically safe.

  Guarantees:
    - A returned state of `installed` or `refreshed` means the target's bytes are verified
      to match the source by a second byte comparison after the write; a target whose bytes
      still differ is reported as `failed` rather than as a successful write.
    - `chmod_x` is never applied to a target left in the `diverged` state.
    - A target the caller declared protected is neither read, written, nor re-permissioned;
      its only outcome is the `protected` state.
    - In a process the daemon started for a routine a target that grants rights is refused and left as it is.

  Args:
    src: Path of the shipped source file.
    dst: Path of the consumer-side target file.
    copy_diverged: When True, a diverged target is overwritten with the source
      (state `refreshed`) instead of being reported for merge judgment.
    chmod_x: When True, ensure the target carries executable bits after sync.
    protected: Normalised target paths (see `norm_path`) the caller declared foreign;
      a matching target is reported as `protected` and left as it is on disk.

  Returns:
    One of `installed`, `unchanged`, `refreshed`, `diverged`, `protected`, `failed`.

  Raises:
    RightsWriteError: If a routine's process names a target that grants rights.
  """

  # Contract:
  # A state of `installed` or `refreshed` MUST mean the target's bytes are verified to
  # match the source by a second, independent byte comparison performed after the write;
  # a mismatch MUST downgrade the outcome to `failed`, regardless of which branch wrote it. A write
  # the file system refuses is `failed` too: it NEVER raises, so one unwritable target never stops
  # the sync of the others.

  # Contract:
  # `chmod_x` MUST NEVER be applied to a target left in the `diverged` state — permission
  # bits are only touched once the target's content is settled to match the source.

  # Contract:
  # A target whose normalised path appears in `protected` MUST NEVER be read, written, or
  # re-permissioned by this call, and MUST be reported as `protected` — the caller has
  # declared it foreign content, and a same-named source confers no claim on it.

  # Domain(install.reconciliation):
  # # A name collision never transfers ownership
  # A target the caller has declared foreign belongs to whoever authored it, and a shipped source
  # that happens to carry the same file name gives the installer no claim over it. Such a target is
  # neither compared, nor overwritten, nor re-permissioned — matching by name is not evidence of
  # ownership. The outcome is reported as left alone, so an operator reading the receipt can see
  # that their own file survived an install that shipped a namesake.

  # guard: a target the caller declared foreign is left exactly as it is on disk
  if protected and norm_path(dst) in protected:
    return STATE_PROTECTED

  # a routine never copies itself a right; the refusal leaves the call instead of becoming a failed state
  refuse_from_routine(dst)

  # an absent, an identical, and a drifted target each get their own verdict before any write; a write the
  # file system refuses is a failed sync of this one target, never an error of the whole run
  try:
    os.makedirs(os.path.dirname(dst) or ".", exist_ok = True)
    if not os.path.exists(dst):
      shutil.copyfile(src, dst)
      state = STATE_INSTALLED
    elif _equal(src, dst):
      state = STATE_UNCHANGED
    elif copy_diverged:
      shutil.copyfile(src, dst)
      state = STATE_REFRESHED
    else:
      state = STATE_DIVERGED
  except OSError:
    return STATE_FAILED

  # Domain(install.reconciliation):
  # # A write only counts once it is verified
  # Copying a shipped source into a consumer-side target is judged by a second, independent byte
  # comparison performed after the write completes, never by the write call succeeding alone. When
  # that comparison still finds a difference, the outcome is downgraded to a failure regardless of
  # which triage branch attempted the write — a caller must never be able to read a state as
  # successfully applied when the target's bytes do not actually match the source. Permission bits
  # follow the same caution: they are only touched on an outcome whose content is already settled,
  # never on a target still awaiting a human merge decision.

  # a write that did not land is a failure, not a sync: the caller must never read it as applied
  if state in (STATE_INSTALLED, STATE_REFRESHED) and not _equal(src, dst):
    return STATE_FAILED

  # mode bits follow content: a diverged target awaiting merge judgment must not be mutated at all
  if chmod_x and state != STATE_DIVERGED:
    _ensure_exec(dst)
  return state


def sync_dir(
  src_dir: str,
  dst_dir: str,
  *,
  excludes: frozenset[str] = frozenset(),
  owned_globs: tuple[str, ...] = (),
  copy_diverged: bool = False,
  chmod_x: bool = False,
  protected: frozenset[str] = frozenset(),
) -> list[dict[str, str]]:
  """
  Triage every file of a flat source directory against the target directory.

  Guarantees:
    - A target-side file reported as `kept-orphan` is never deleted or modified by this
      call; it is only ever surfaced for a human to judge.
    - A target the caller declared protected never appears in the results as `kept-orphan`,
      whether or not the shipped set still carries a file of that name.

  Args:
    src_dir: Directory holding the shipped source files (flat — subdirectories are ignored).
    dst_dir: Consumer-side target directory (created when missing).
    excludes: Basenames to skip entirely (e.g. plugin-internal manifests).
    owned_globs: fnmatch patterns naming the caller's owned namespaces; target files
      matching one of them with no same-name source are reported as `kept-orphan`.
    copy_diverged: Forwarded to the per-file triage.
    chmod_x: Forwarded to the per-file triage.
    protected: Normalised target paths (see `norm_path`) the caller declared foreign;
      each is left untouched, and none is ever reported as an owned-namespace orphan.

  Returns:
    One result dict per file: `{"file", "src", "dst", "state"}`.

  Raises:
    RightsWriteError: If a routine's process meets a target that grants rights.
    OSError: If a directory cannot be listed or the target directory cannot be created.
  """

  # Contract:
  # A target-side file reported as `kept-orphan` MUST NEVER be deleted or modified by this
  # call — removing installed content without operator consent is out of scope for an
  # automated reconciliation; the orphan is surfaced for a human to judge, nothing more.

  # Contract:
  # A target whose normalised path appears in `protected` MUST NEVER be reported as
  # `kept-orphan`, regardless of the owned-namespace patterns its name matches and
  # regardless of whether the shipped set still carries a file of that name.

  # the shipped set is flat and sorted, so the receipt order is stable across runs
  results = []
  names = sorted(
    entry for entry in os.listdir(src_dir)
    if entry not in excludes and os.path.isfile(os.path.join(src_dir, entry))
  )

  # every shipped file is triaged against its same-named target
  for name in names:
    src = os.path.join(src_dir, name)
    dst = os.path.join(dst_dir, name)
    state = sync_one(src, dst, copy_diverged = copy_diverged, chmod_x = chmod_x, protected = protected)
    results.append({ KEY_FILE: name, KEY_SRC: src, KEY_DST: dst, KEY_STATE: state })

  # a name that was just synced can never be an orphan
  synced = { entry[KEY_FILE] for entry in results }

  # guard: orphan detection is reporting-only and needs both patterns and an existing target dir
  if not owned_globs or not os.path.isdir(dst_dir):
    return results

  # Domain(install.reconciliation):
  # # Owned-namespace orphans are reported, never reclaimed
  # A target-side file that matches none of the caller's declared owned-namespace patterns is
  # invisible to this reconciliation — it belongs to something else entirely and is left alone
  # without comment. A file that does match one of those patterns but has no same-named source
  # anymore is a leftover of a namespace the caller owns; it is surfaced as an orphan for a human
  # to judge, and is never deleted automatically, because removing installed content without
  # consent is a stronger action than this reconciliation is trusted to take on its own. A target
  # the caller declared foreign is outside the owned namespace by that declaration alone, so a
  # pattern its name happens to match says nothing about it and it is never called an orphan.

  # target-side leftovers inside an owned namespace are reported, never removed
  for name in sorted(os.listdir(dst_dir)):
    # guard: only owned, not-just-synced plain files count as orphans
    if name in synced or name in excludes or not os.path.isfile(os.path.join(dst_dir, name)):
      continue

    # guard: a declared-foreign target is outside the owned namespace whatever its name matches
    if protected and norm_path(os.path.join(dst_dir, name)) in protected:
      continue
    if any(fnmatch.fnmatch(name, pattern) for pattern in owned_globs):
      orphan = os.path.join(dst_dir, name)
      results.append({ KEY_FILE: name, KEY_SRC: "", KEY_DST: orphan, KEY_STATE: STATE_KEPT_ORPHAN })

  # synced files first, owned orphans appended after them
  return results


def main(argv: list[str]) -> int:
  """
  Run the file-sync CLI and print its JSON triage receipt to stdout.

  Args:
    argv: Command-line arguments (without the program name).

  Returns:
    Process exit code — 0 on success, 2 on a missing source path, 3 when at
    least one written target failed its post-write byte comparison.

  Raises:
    RightsWriteError: If a routine's process names a target that grants rights.
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
    OSError: If a directory cannot be listed or the target directory cannot be created.
  """
  # the CLI surface: the source/target pair plus the dir-mode filters, the guard list, and the copy switches
  # waiver: argparse CLI signature and help strings, not domain keys (whole block below)
  parser = argparse.ArgumentParser(description = "Deterministic file-sync triage for install-managed mirrors.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--src", required = True, help = "shipped source: a file, or a flat directory")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dst", required = True,
                      help = "consumer target: a file path (file mode) or directory (dir mode)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--exclude", action = "append", default = [], metavar = "NAME",
                      help = "basename to skip (repeatable; dir mode)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--owned-glob", action = "append", default = [], metavar = "PATTERN",
                      help = "fnmatch pattern of an owned namespace for orphan reporting (repeatable; dir mode)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--protect", action = "append", default = [], metavar = "PATH",
                      help = "target path this run must leave untouched (repeatable)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--copy-diverged", action = "store_true",
                      help = "overwrite diverged targets with the source (state 'refreshed')")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--chmod-x", action = "store_true", help = "ensure executable bits on synced targets")
  args = parser.parse_args(argv)

  # guard: a missing source is a caller error, not a triage state
  if not os.path.exists(args.src):
    print(json.dumps({ "error": f"source not found: {args.src}" }))
    return EXIT_SRC_MISSING

  # a declared-foreign target is recognised by its normalised path, never by its bare name
  protected = frozenset(norm_path(path) for path in args.protect)

  # a directory source triages its whole flat content; a file source is a single pair
  if os.path.isdir(args.src):
    results = sync_dir(
      args.src, args.dst,
      excludes = frozenset(args.exclude),
      owned_globs = tuple(args.owned_glob),
      copy_diverged = args.copy_diverged,
      chmod_x = args.chmod_x,
      protected = protected,
    )
  else:
    state = sync_one(args.src, args.dst, copy_diverged = args.copy_diverged,
                     chmod_x = args.chmod_x, protected = protected)
    results = [ { KEY_FILE: os.path.basename(args.dst), KEY_SRC: args.src, KEY_DST: args.dst, KEY_STATE: state } ]

  # per-state tallies so the caller can read the outcome without walking the results
  counts: dict[str, int] = {}
  for entry in results:
    counts[entry[KEY_STATE]] = counts.get(entry[KEY_STATE], 0) + 1

  # the receipt hoists the two lists a caller must act on: unresolved drift and failed writes
  failed = [ entry[KEY_DST] for entry in results if entry[KEY_STATE] == STATE_FAILED ]
  receipt = {
    "results": results,
    "counts": counts,
    "diverged": [ entry[KEY_DST] for entry in results if entry[KEY_STATE] == STATE_DIVERGED ],
    "failed": failed,
  }
  print(json.dumps(receipt, indent = 2))

  # guard: a write that did not verify must not exit clean
  if failed:
    return EXIT_VERIFY_FAILED
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
