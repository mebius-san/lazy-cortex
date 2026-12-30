"""
Externally-sourced working directories of a runtime checkout.

A repository whose working directories are partly untracked — bulk data, an inbox,
secrets — declares those repo-relative paths in the tracked `external_dirs.paths`
list, and each checkout names the absolute source they are linked to in its own
gitignored overlay under `external_dirs.root`. This module reports the state of
every declared path and repairs the mechanically repairable ones. Operator content
found in a declared slot is always reported, never touched.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  ExternalDirAction,
  ExternalDirFindingKey,
  ExternalDirIgnore,
  ExternalDirsKey,
  ExternalDirStatus,
  SettingsFile,
  SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# a parent that no repository contains, used to ask the directory form of an ignore question about
# a name whose own slot git can no longer resolve through
_PROBE_PARENT = ".lazycortex-ignore-probe"


def _section(repo: Path) -> dict:
  """
  Return the effective `external_dirs` section of a repository.

  Args:
    repo: Repository root whose settings are read.

  Returns:
    The merged section dict — tracked layer with the local overlay applied.
  """
  return load_section(repo / SettingsFile.REL, SettingsKey.EXTERNAL_DIRS)


def _is_contained(rel: str) -> bool:
  """
  Report whether one declared path stays inside the repository it is declared in.

  Args:
    rel: Declared path with surrounding slashes already stripped.

  Returns:
    True when the path resolves to a place inside the repository; False when it climbs out of it or names its root.
  """

  # Domain(install.reconciliation):
  # # Containment invariant for declared external directories
  # A declaration naming where a repository sources one of its directories from travels with
  # every clone of that repository, so it must never be able to point the repair mechanism
  # outside the repository it was written for. Surrounding slashes are stripped from every entry
  # before it is judged, so a leading slash does not make a path absolute: it is read as a path
  # relative to the repository root. A declared path that climbs above the repository root, that
  # is the root itself, or that still names an absolute location after the slashes are stripped,
  # names something other than a slot inside this checkout, and is treated as if it had never
  # been declared at all — dropped silently rather than surfaced as a broken or repairable entry.

  norm = os.path.normpath(rel)

  # guard: an absolute entry names a location of its own, not a slot in the repository
  if os.path.isabs(norm):
    return False
  return norm not in ( os.curdir, os.pardir ) and not norm.startswith(os.pardir + os.sep)


def declared_paths(repo: Path | str) -> list[str]:
  """
  List the repo-relative paths a repository sources from outside itself.

  Guarantees:
    - A declared entry that resolves outside the repository (absolute, or climbing above the
      root) or to its root is dropped rather than reported, so nothing downstream ever acts on it.

  Args:
    repo: Repository root whose declaration is read.

  Returns:
    The declared paths with surrounding slashes stripped, in declaration order;
    empty when the repository declares none.
  """

  # Contract:
  # A declared path that resolves outside the repository (absolute, or climbing above the
  # root) or to its root MUST be dropped from the result silently, never surfaced as a broken or repairable
  # entry — the declaration travels with every clone, and repair plants symlinks and creates
  # directories from it.

  # a job can write this list, so a value of another type counts as none instead of failing every reader
  raw = _section(Path(repo)).get(ExternalDirsKey.PATHS)
  stripped = [ str(entry).strip("/") for entry in (raw if isinstance(raw, list) else []) if str(entry).strip("/") ]
  return [ rel for rel in stripped if _is_contained(rel) ]


def confirmed_paths(repo: Path | str) -> list[str]:
  """
  List the external directories the operator opened to jobs on this checkout.

  Guarantees:
    - Only the untracked local overlay confirms a directory; a list in the tracked settings never does.
    - A confirmed path that resolves outside the repository, or to its root, is dropped from the result.

  Args:
    repo: Repository root whose local overlay is read.

  Returns:
    The confirmed paths with surrounding slashes stripped, in recorded order; empty when none is confirmed.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """

  # Contract:
  # Only the untracked local overlay confirms a directory; a list in the tracked settings, which a job can write,
  # NEVER confirms one.

  # Contract:
  # A confirmed path that resolves outside the repository, or to its root, is dropped from the result.

  # Domain(runtime.preflight):
  # # An external directory opens to jobs only on the operator's word
  # A project declares in its shared settings which of its directories live outside the checkout, and a link in the
  # checkout leads to each. A job can write both the shared settings and the links, so neither of them opens a
  # directory. Only the directories the operator confirmed in the machine's own settings are open to jobs. Each is
  # opened at its place under the source root that the machine records, wherever the link in the checkout points at
  # that moment, and a link a job could have made on the way there keeps it closed. Where a source root is
  # recorded, a declared directory nobody confirmed stays closed, unless another grant already reaches it, and is
  # reported with the command that opens it.

  raw = _section(Path(repo)).get(ExternalDirsKey.CONFIRMED)
  stripped = [ str(entry).strip("/") for entry in (raw if isinstance(raw, list) else []) ]
  return [ rel for rel in stripped if rel and _is_contained(rel) ]


def is_declared(repo: Path | str, rel: str) -> bool:
  """
  Report whether one repo-relative path is declared as externally sourced.

  Args:
    repo: Repository root whose declaration is read.
    rel: Repo-relative path to look up.

  Returns:
    True when the path appears in the declaration.
  """
  return str(rel).strip("/") in declared_paths(repo)


def source_root(repo: Path | str) -> Path | None:
  """
  Return the absolute source root recorded for this checkout.

  Guarantees:
    - A relative recorded value is anchored to the repository, never to the working
      directory of the reading process.

  Args:
    repo: Repository root whose overlay is read.

  Returns:
    The expanded absolute path, or None when no source root is on record.
  """

  # Contract:
  # A relative source root MUST resolve against the repository root, never against the
  # working directory of the reading process — the daemon and an interactive install run
  # from different cwds and MUST agree on where the same declaration points.

  repo = Path(repo)
  raw = _section(repo).get(ExternalDirsKey.ROOT)

  # guard: no source root on record — this checkout is unconfigured
  if not raw:
    return None
  expanded = Path(os.path.expandvars(str(raw))).expanduser()

  # a relative root is anchored at the repository, not the process cwd, so the daemon and an
  # interactive install agree on where the same declaration points
  if not expanded.is_absolute():
    return repo / expanded
  return expanded


def _check_ignore(repo: Path | str, pathname: str) -> int:
  """
  Ask git whether the ignore rules of a repository cover one pathname.

  Args:
    repo: Repository root the check runs in.
    pathname: Pathname to test, handed to git after the `--` separator so a leading dash is
      read as part of the name rather than as an option.

  Returns:
    The exit status git reported — 0 when a rule matches, 1 when none does, 128 outside a
    working tree — and 1 when git could not be run at all.
  """
  try:
    # waiver: git plumbing invocation, not a domain constant
    proc = subprocess.run(
      ["git", "check-ignore", "-q", "--", pathname],
      cwd = str(repo), capture_output = True, check = False,
    )
  except OSError:
    # waiver: inline numeric/default literal, not a domain constant
    return 1
  return proc.returncode


def is_gitignored(repo: Path | str, rel: str) -> bool:
  """
  Report whether git ignores one repo-relative path in a repository.

  Args:
    repo: Repository root the check runs in.
    rel: Repo-relative path to test against the ignore rules.

  Returns:
    True when git ignores the path, and when the directory is not a git repository at all —
    outside a working tree there is nothing linked content could dirty. False when the path is
    tracked, unmatched, or git is unavailable.
  """
  code = _check_ignore(repo, rel)

  # guard: `check-ignore` exits 128 outside a working tree — reporting that as "not ignored" would
  # raise a dirty-tree warning about a tree that does not exist
  # waiver: inline numeric/default literal, not a domain constant
  if code == 128:
    return True
  return code == 0


def ignore_state(repo: Path | str, rel: str) -> str:
  """
  Report how far the ignore rules of a repository reach around one declared path.

  Notes:
    - A rule written with a trailing slash matches directories only, while a repaired slot holds
      a symlink, which git classifies as a file. Testing the same name in both forms tells a
      missing rule apart from a rule that cannot reach what the repair plants.
    - The verdict describes the name, not the slot: a declared path absent from the tree is
      classified the same way it will be once the repair creates the link.
    - Once the link exists git refuses any pathname that traverses it, so the directory form of
      the question is asked again about the same name under a parent that does not exist. A
      directory rule anchored to the repository root is out of reach of that second form and
      reads as no rule at all; the line the operator is offered is the same either way.

  Args:
    repo: Repository root the check runs in.
    rel: Repo-relative declared path to test against the ignore rules.

  Returns:
    One token from `ExternalDirIgnore`.
  """
  # the path as it stands is covered, whichever rule form did it
  if is_gitignored(repo, rel):
    return ExternalDirIgnore.IGNORED
  name = str(rel).rstrip("/")
  code = _check_ignore(repo, f"{name}/")

  # 128 means the pathname led through the planted symlink, which git refuses to resolve — re-ask
  # the same question under a parent that does not exist
  # waiver: inline numeric/default literal, not a domain constant
  if code == 128:
    code = _check_ignore(repo, f"{_PROBE_PARENT}/{name}/")
  if code == 0:
    return ExternalDirIgnore.DIR_ONLY
  return ExternalDirIgnore.ABSENT


def ignore_fix_lines(repo: Path | str) -> list[str]:
  """
  List the `.gitignore` lines a repository still needs for its declared external directories.

  Notes:
    - Every proposed line is anchored to the repository root, so it covers the declared slot
      and never a same-named path at a deeper level.

  Args:
    repo: Repository root whose declaration and ignore rules are read.

  Returns:
    One line per declared path git would still see, in declaration order; empty when every
    declared path is already covered.
  """
  repo = Path(repo)
  return [ f"/{rel}" for rel in declared_paths(repo)
           if ignore_state(repo, rel) != ExternalDirIgnore.IGNORED ]


def append_ignore_lines(repo: Path | str, lines: list[str]) -> list[str]:
  """
  Append ignore lines to the `.gitignore` of a repository, leaving every existing line alone.

  Guarantees:
    - The file's existing line-ending style is preserved — a CRLF `.gitignore` is written back
      CRLF, an LF one LF, including any line this call appends.
    - The write is atomic: an interrupted call never corrupts or truncates the file.

  Notes:
    - A line already present verbatim is not written twice, so a repeated pass is a no-op.
      The comparison is exact: a directory-only rule for the same name is a different line and
      does not suppress the anchored one, which is the whole point of adding it.
    - The file is created when it does not exist yet.

  Args:
    repo: Repository root whose `.gitignore` is extended.
    lines: Ignore lines to record, each already in the form it should carry in the file.

  Returns:
    The lines actually appended, in the given order; empty when the file already carried them all.
  """
  # waiver: filesystem filename idiom, not a domain constant
  path = Path(repo) / ".gitignore"
  # read untranslated so a CRLF file is written back CRLF
  # waiver: stdlib encoding idiom
  existing = path.read_bytes().decode("utf-8") if path.exists() else ""
  newline = "\r\n" if "\r\n" in existing else "\n"
  present = { line.strip() for line in existing.splitlines() }
  fresh = [ line for line in lines if line.strip() not in present ]

  # guard: nothing new to record — leave the file byte-identical
  if not fresh:
    return []

  # Contract:
  # The file's existing line-ending style is preserved: a CRLF `.gitignore` is written back
  # CRLF throughout, an LF one LF, including any line this call appends.

  # assemble the appended body using the file's own line ending, then write it atomically
  separator = "" if existing.endswith("\n") or not existing else newline
  body = "".join(f"{line}{newline}" for line in fresh)
  runtime_state.atomic_write_text(path, f"{existing}{separator}{body}")
  return fresh


def _link_target(link: Path) -> Path:
  """
  Return the absolute path a symlink points at.

  Args:
    link: Path known to be a symlink.

  Returns:
    The link target, resolved against the link's own directory when it is relative.
  """
  raw = Path(os.readlink(link))

  # a relative target resolves against the directory holding the link
  if not raw.is_absolute():
    return link.parent / raw
  return raw


def _status_for(link: Path, source: Path) -> str:
  """
  Diagnose one declared slot against its expected source.

  Args:
    link: Absolute path of the declared slot inside the repository.
    source: Absolute path the slot is expected to point at.

  Returns:
    One token from `ExternalDirStatus`, never `UNCONFIGURED`.
  """

  # Domain(install.reconciliation):
  # # External-directory link status classification
  # A declared external directory has exactly one of a small set of states, checked in a fixed
  # order: what is actually a symlink is diagnosed by where it points, never by what else might
  # exist at the same path, and a link is broken before it is checked for pointing at the wrong
  # place. Real content sitting where a link should be belongs to the operator and is never
  # confused with a link that is merely wrong. Only once neither a link nor real content is
  # found does the absence of a source itself become the reported condition, ahead of a plain
  # missing link.

  # a symlink is diagnosed by its target, whatever else is on disk
  if link.is_symlink():
    target = _link_target(link)

    # a broken link is the operational failure regardless of where it aimed
    if not target.exists():
      return ExternalDirStatus.DANGLING

    # a live link aimed somewhere else is repairable by re-pointing
    if target != source:
      return ExternalDirStatus.WRONG_TARGET
    return ExternalDirStatus.OK

  # real content in the declared slot belongs to the operator
  if link.exists():
    return ExternalDirStatus.NOT_A_SYMLINK

  # an empty slot with no source has nothing to link to
  if not source.exists():
    return ExternalDirStatus.SOURCE_MISSING
  return ExternalDirStatus.MISSING


def query_dir_states(repo: Path | str) -> list[dict]:
  """
  Report the state of every declared external directory of a repository.

  Args:
    repo: Repository root to diagnose.

  Returns:
    One finding dict per declared path, carrying `ExternalDirFindingKey` fields;
    empty when the repository declares no external directories.
  """
  repo = Path(repo)
  root = source_root(repo)
  confirmed = confirmed_paths(repo)
  findings: list[dict] = []
  for rel in declared_paths(repo):
    # without a source root every declared path is unconfigured, not broken
    if root is None:
      findings.append({
        ExternalDirFindingKey.PATH: rel,
        ExternalDirFindingKey.STATUS: ExternalDirStatus.UNCONFIGURED,
        ExternalDirFindingKey.SOURCE: None,
        ExternalDirFindingKey.GITIGNORED: is_gitignored(repo, rel),
        ExternalDirFindingKey.IGNORE_RULE: ignore_state(repo, rel),
        ExternalDirFindingKey.CONFIRMED: rel in confirmed,
      })
      continue
    source = root / rel
    findings.append({
      ExternalDirFindingKey.PATH: rel,
      ExternalDirFindingKey.STATUS: _status_for(repo / rel, source),
      ExternalDirFindingKey.SOURCE: str(source),
      ExternalDirFindingKey.GITIGNORED: is_gitignored(repo, rel),
      ExternalDirFindingKey.IGNORE_RULE: ignore_state(repo, rel),
      ExternalDirFindingKey.CONFIRMED: rel in confirmed,
    })
  return findings


def _record(rel: str, status: str, action: str, *, confirmed: bool) -> dict:
  """
  Build one repair record.

  Args:
    rel: Declared repo-relative path the record describes.
    status: Status observed before the repair, followed by the reason when the repair itself
      could not be carried out.
    action: Repair outcome from `ExternalDirAction`.
    confirmed: Whether the operator opened the directory to jobs.

  Returns:
    A record dict carrying the path, the pre-repair status, and the action taken.
  """
  return {
    ExternalDirFindingKey.PATH: rel,
    ExternalDirFindingKey.STATUS: status,
    ExternalDirFindingKey.ACTION: action,
    ExternalDirFindingKey.CONFIRMED: confirmed,
  }


def apply(repo: Path | str) -> list[dict]:
  """
  Create or re-point the symlinks for every repairable declared external directory.

  Guarantees:
    - Never removes or overwrites anything other than a symlink it is repairing: operator
      content in a declared slot, an absent source, and an unconfigured checkout are left
      untouched and reported as skipped, and only a symlink is ever unlinked.

  Notes:
    - A path whose repair the filesystem refuses is reported as skipped with the reason
      appended to its observed status, and the remaining declared paths are still repaired.

  Args:
    repo: Repository root to repair.

  Returns:
    One repair record per declared path, carrying the pre-repair status and the action taken.
  """

  # Contract:
  # This repair MUST NEVER remove or overwrite anything other than a symlink it is
  # repairing. Operator content in a declared slot, an absent source, and an unconfigured
  # checkout are always left untouched and reported as skipped rather than guessed at.

  # Domain(install.reconciliation):
  # # External-directory repair safety boundary
  # An automated repair of a declared external directory is only ever allowed to create or
  # re-point a symlink; it is never allowed to remove or overwrite real content. A slot that
  # already holds something other than a symlink is the operator's, a checkout with no source
  # root on record has nothing safe to link to yet, and a declared source that does not exist
  # has nothing to link at all — every one of these is reported and left exactly as found rather
  # than guessed at.

  repo = Path(repo)
  records: list[dict] = []
  for finding in query_dir_states(repo):
    rel = finding[ExternalDirFindingKey.PATH]
    status = finding[ExternalDirFindingKey.STATUS]
    raw_source = finding[ExternalDirFindingKey.SOURCE]
    confirmed = finding[ExternalDirFindingKey.CONFIRMED]

    # an entry already correct is recorded unchanged
    if status == ExternalDirStatus.OK:
      records.append(_record(rel, status, ExternalDirAction.UNCHANGED, confirmed = confirmed))
      continue

    # operator content and an unconfigured checkout are the operator's call
    if status in (ExternalDirStatus.NOT_A_SYMLINK, ExternalDirStatus.UNCONFIGURED):
      records.append(_record(rel, status, ExternalDirAction.SKIPPED, confirmed = confirmed))
      continue
    source = Path(str(raw_source))

    # nothing to point at — repair is impossible, report instead
    if not source.exists():
      records.append(_record(rel, status, ExternalDirAction.SKIPPED, confirmed = confirmed))
      continue
    link = repo / rel
    relinked = link.is_symlink()
    try:
      # clear the slot before planting: only a symlink is ever removed — never a real directory
      if relinked:
        link.unlink()
      link.parent.mkdir(parents = True, exist_ok = True)
      os.symlink(str(source), str(link))
    except OSError as error:
      # a refused repair is reported like every other unrepairable state instead of aborting the
      # pass, so the paths after it are still repaired and the operator sees what blocked this one
      # waiver: reporting the type name of an arbitrary value; type(x).__name__ is the right idiom here —
      # no class-system object
      records.append(_record(rel, f"{status}: {type(error).__name__}: {error}", ExternalDirAction.SKIPPED,
                             confirmed = confirmed))
      continue
    action = ExternalDirAction.RELINKED if relinked else ExternalDirAction.LINKED
    records.append(_record(rel, status, action, confirmed = confirmed))
  return records
