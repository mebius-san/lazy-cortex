"""
External-directory surface for the `lazycortex-core` CLI.

This module backs the `external-dirs` subcommand family — `check`, `apply`, `status`,
`fix-ignore`, `set-root`, and `confirm` — over the `external_dirs` module and the local-only settings
overlay. Every verb prints JSON to stdout except `status`, whose single token is meant to be
branched on directly; `in-place` names the checkout that holds every declared path as a real
directory and so is the source the other checkouts link from. The repository root is the toplevel of the
checkout that `--cwd`, else `LAZY_REPO_ROOT`, else the process working directory sits in (the directory itself
outside git), whose settings the daemon reads; the declared paths are relative to it.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  EnvVar,
  ExternalDirFindingKey,
  ExternalDirsKey,
  SettingsFile,
  SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from external_dirs import (  # pylint: disable=import-error
  append_ignore_lines,
  apply,
  confirmed_paths,
  declared_paths,
  query_dir_states,
  ignore_fix_lines,
  source_root,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_local_only_section, save_local_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from sandbox_scope import find_changeable_link  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# waiver: closed-set status tokens printed by `external-dirs status`, consumed verbatim by the install skill
_NO_DECLARATION = "no-declaration"
_CONFIGURED = "configured"
_IN_PLACE = "in-place"
_DECLINED = "declined"
_UNCONFIGURED = "unconfigured"
# waiver: argparse verb tokens of the `external-dirs` subcommand family, not domain keys
_VERB_CHECK = "check"
_VERB_APPLY = "apply"
_VERB_STATUS = "status"
_VERB_FIX_IGNORE = "fix-ignore"
_VERB_SET_ROOT = "set-root"
_VERB_CONFIRM = "confirm"
# waiver: JSON keys of the `fix-ignore` wire shape, not domain constants
_ROWS = "rows"
_PROPOSED = "proposed"
_APPENDED = "appended"
# waiver: JSON key of one `confirm` row, not a domain constant
_TARGET = "target"
# waiver: git's entry at the root of a checkout, an external filesystem name
_GIT_ENTRY = ".git"
# waiver: the runtime dispatcher's repo-root export, an environment name
_REPO_ROOT_ENV = "LAZY_REPO_ROOT"


def compute_status(repo: Path) -> str:
  """
  Classify how far a checkout has gone in configuring its declared external directories.

  Args:
    repo: Repository root whose declaration and overlay are read.

  Returns:
    One of `no-declaration`, `configured`, `in-place`, `declined`, or `unconfigured`, checked in
    that order.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """

  # Domain(install.reconciliation):
  # # A checkout's external-directory state is one of five, checked in order
  # A checkout that declares no external directories is outside the feature entirely, whatever
  # its personal overlay records. Otherwise a recorded source root means the operator already
  # configured the directories; failing that, a checkout that holds every declared path as a real
  # directory is the source itself and needs no link; failing that, a recorded refusal means the
  # operator declined; and a checkout with a declaration but none of these is still unconfigured.
  # The order is fixed so that a recorded root always outranks a stale refusal, and the install
  # skill branches on the single resulting word.

  # guard: nothing declared — the whole feature is inert for this repository
  if not declared_paths(repo):
    return _NO_DECLARATION

  # guard: a recorded source root means the operator already answered
  if source_root(repo) is not None:
    return _CONFIGURED

  # guard: every declared path already sits here as a real directory — this checkout is the source
  if all(os.path.isdir(repo / rel) and not os.path.islink(repo / rel) for rel in declared_paths(repo)):
    return _IN_PLACE

  # a recorded refusal in the personal overlay is the only other answer the operator can have given
  return _DECLINED if load_local_only_section(
    repo / SettingsFile.REL, SettingsKey.EXTERNAL_DIRS,
  ).get(ExternalDirsKey.DECLINED) else _UNCONFIGURED


def set_root(repo: Path, root: str) -> dict[str, object]:
  """
  Record the absolute source root for this checkout in the local-only overlay.

  Args:
    repo: Repository root whose overlay is written.
    root: Operator-supplied absolute or `~`-anchored path that holds the declared directories.

  Returns:
    A confirmation dict of the shape `{"status": "written", "root": <root>}`.

  Raises:
    ValueError: If `root` is neither an absolute nor a `~`-anchored path.
    json.JSONDecodeError: If the local settings overlay is not valid JSON.
    RightsWriteError: If the call comes from a routine's process.
  """
  # guard: a relative root would anchor to whatever the reader's repo is — the operator names an absolute source
  if not os.path.isabs(os.path.expanduser(root)):
    raise ValueError(f"root must be an absolute path, got {root!r}")

  # the root is personal to this machine, so it lands in the local overlay and never in the tracked file
  section = load_local_only_section(repo / SettingsFile.REL, SettingsKey.EXTERNAL_DIRS)
  section[ExternalDirsKey.ROOT] = root
  save_local_section(repo / SettingsFile.REL, SettingsKey.EXTERNAL_DIRS, section)
  # waiver: JSON keys of the confirmation wire shape, not domain constants
  return { "status": "written", "root": root }


def _find_source(repo: Path, rel: str) -> str:
  """
  Return the directory one declared external directory is linked from, checked as fit to be opened to jobs.

  Args:
    repo: Repository root whose declaration and overlay are read.
    rel: Declared repo-relative path.

  Returns:
    The absolute resolved source directory.

  Raises:
    ValueError: If the path is not declared, no source root is on record, the source is no directory, or a link a job
      could have made leads to it; the message names the reason.
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  # guard: only a directory the project declares has a slot in the checkout
  if rel not in declared_paths(repo):
    raise ValueError(f"{rel!r} is not declared in {SettingsKey.EXTERNAL_DIRS}.{ExternalDirsKey.PATHS}")

  # guard: without a recorded source there is no directory to open
  root = source_root(repo)
  if root is None:
    raise ValueError(f"no source root is on record; run `external-dirs {_VERB_SET_ROOT}` first")
  source = root / rel
  if not source.is_dir():
    raise ValueError(f"{source} is not a directory")

  # guard: a link in the directory's place, or one a job could have made on the way, would be opened wherever it
  # leads
  if (link := find_changeable_link(repo, str(source))) is not None:
    raise ValueError(f"{source} is reached through the link {link}, which a job could redirect")
  return os.path.realpath(source)


def _check_checkout(repo: Path, start: str | None) -> None:
  """
  Refuse a call whose checkout git's configuration moved away from the directory the operator named.

  Args:
    repo: Repository root the call resolved to.
    start: Directory the operator named, or None when the call takes the environment's.

  Raises:
    ValueError: If the checkout around the named directory is another one than `repo`.
  """
  # git follows `core.worktree`, so the checkout is found again by the directory that carries git's own entry
  place = Path(start or os.environ.get(_REPO_ROOT_ENV) or Path.cwd()).expanduser().resolve()
  found = next((above for above in [ place, *place.parents ] if os.path.lexists(above / _GIT_ENTRY)), None)
  if found is not None and not found.samefile(repo):
    raise ValueError(f"git answers {repo} for the checkout {found}; remove `core.worktree` from its configuration")


def confirm(repo: Path, names: list[str]) -> dict[str, object]:
  """
  Open declared external directories to the jobs of this checkout, each named by the operator.

  Guarantees:
    - Only the directories named in `names` are opened, never the tracked declaration as a whole.
    - One name that cannot be opened leaves the local overlay untouched.
    - A call made from a job is refused and writes nothing.

  Notes:
    - Records the directories in the local overlay and keeps the ones confirmed before. The recorded sandbox file
      grants them from its next rebuild.

  Args:
    repo: Repository root whose overlay is written.
    names: Declared repo-relative paths to open.

  Returns:
    `{"status": "confirmed", "file": <overlay>, "rows": [{"path": <name>, "target": <directory>}]}`, one row per
    distinct name.

  Raises:
    ValueError: If the call comes from a job, or any of the directories cannot be opened; nothing is written then.
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
    OSError: If the local overlay cannot be written.
    RightsWriteError: If the call comes from a routine's process.
  """

  # Contract:
  # Only the directories named in `names` are opened, NEVER the tracked declaration as a whole: a job writes the
  # declaration, so opening everything it lists would let a job choose what the next one may write.

  # Contract:
  # One name that cannot be opened leaves the local overlay untouched, so no other name of the call is opened.

  # Contract:
  # A call made from a job is refused with `ValueError` and writes nothing: a job NEVER widens the confinement of
  # the next one.

  # Domain(runtime.preflight):
  # # The operator opens an external directory by naming it
  # The operator confirms only the directories named one by one, and nothing confirms all that a project declares
  # at once, since a job can add to that declaration. A directory can be confirmed only when the project declares
  # it, its source exists, and no link a job could have made leads to the source. When one of the named directories
  # fails, none of them is recorded. A job can never confirm a directory, because a job never widens the
  # confinement of the next one.

  # guard: a job never widens the confinement of the next one
  if os.environ.get(EnvVar.JOB_CACHE_DIR):
    raise ValueError("a job cannot open a directory to jobs; the operator runs this command")

  # every directory is checked before the first is recorded
  rels = list(dict.fromkeys(name.strip("/") for name in names))
  rows = [ { ExternalDirFindingKey.PATH: rel, _TARGET: _find_source(repo, rel) } for rel in rels ]

  # the consent is personal to this machine, so it lands in the local overlay and never in the tracked file
  section = load_local_only_section(repo / SettingsFile.REL, SettingsKey.EXTERNAL_DIRS)
  section[ExternalDirsKey.CONFIRMED] = list(dict.fromkeys([ *confirmed_paths(repo), *rels ]))
  save_local_section(repo / SettingsFile.REL, SettingsKey.EXTERNAL_DIRS, section)
  # waiver: JSON keys of the confirmation wire shape, not domain constants
  return { "status": "confirmed", "file": str(repo / SettingsFile.LOCAL_REL), _ROWS: rows }


def fix_ignore(repo: Path, *, write: bool) -> dict[str, object]:
  """
  Report the ignore coverage of every declared path and the `.gitignore` lines still missing.

  Notes:
    - Reads the tracked `lazy.settings.json`, its local overlay and the repository's ignore rules;
      with `write` set, appends the proposed lines to `.gitignore`.

  Args:
    repo: Repository root whose declaration and ignore rules are read.
    write: When true, append the proposed lines to `.gitignore` and report what was appended.

  Returns:
    `{"rows": <check rows>, "proposed": <lines>}`, plus `"appended": <lines>` when `write` is set.

  Raises:
    json.JSONDecodeError: If the tracked `lazy.settings.json` or its local overlay is not valid JSON.
  """
  # the missing lines are computed once so the report and the append share the same list
  proposed = ignore_fix_lines(repo)
  out: dict[str, object] = { _ROWS: query_dir_states(repo), _PROPOSED: proposed }

  # the lines reach .gitignore only under --apply, and the report then says what was appended
  if write:
    out[_APPENDED] = append_ignore_lines(repo, proposed)

  # the coverage report, with the appended lines when a write happened
  return out


def cmd_external_dirs(argv: list[str]) -> int:
  """
  Run the `external-dirs` subcommand family and print the verb's result to stdout.

  Args:
    argv: Argument vector after the subcommand name (verb, its arguments, optional `--cwd`).

  Returns:
    Process exit code: 0 on success, 1 when `set-root` rejects its path, finds the local
    settings overlay malformed or cannot write it, or `confirm` cannot open or record a directory.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
    json.JSONDecodeError: If `status`, `check`, `apply` or `fix-ignore` finds the tracked
      `lazy.settings.json` or its local overlay malformed; only `set-root` and `confirm` report
      that as an error document.
  """
  # the family's command line: the repo-root override and one sub-verb with its own arguments
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core external-dirs")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature, not a domain key
  verbs = parser.add_subparsers(dest = "verb", required = True)
  verbs.add_parser(_VERB_CHECK)
  verbs.add_parser(_VERB_APPLY)
  verbs.add_parser(_VERB_STATUS)
  # waiver: argparse CLI signature, not a domain key
  verbs.add_parser(_VERB_FIX_IGNORE).add_argument("--apply", action = "store_true", dest = "write")
  # waiver: argparse CLI signature, not a domain key
  verbs.add_parser(_VERB_SET_ROOT).add_argument("root")
  # waiver: argparse CLI signature and help strings, not domain keys
  verbs.add_parser(_VERB_CONFIRM, help = "Open declared directories to jobs, each by name; names go after `--`",
                   ).add_argument("names", nargs = "+")
  args = parser.parse_args(argv)
  repo = query_repo_root(args.cwd)

  # `status` prints a bare token so a shell can branch on it; every other verb prints JSON
  if args.verb == _VERB_STATUS:
    print(compute_status(repo))
    return 0

  # a refused or failed write of the overlay is reported as an error document, never as a traceback
  if args.verb in ( _VERB_SET_ROOT, _VERB_CONFIRM ):
    try:
      _check_checkout(repo, args.cwd)
      print(json.dumps(set_root(repo, args.root) if args.verb == _VERB_SET_ROOT else confirm(repo, args.names),
                       ensure_ascii = False))
    except (OSError, ValueError) as error:
      # waiver: JSON key of the error wire shape, not a domain constant
      print(json.dumps({ "error": str(error) }))
      return 1
    return 0

  # `fix-ignore` reports the coverage rows and the proposed lines, appending them only under --apply
  if args.verb == _VERB_FIX_IGNORE:
    print(json.dumps(fix_ignore(repo, write = args.write), ensure_ascii = False))
    return 0

  # `apply` and `check` share one wire shape — the per-path rows
  print(json.dumps(apply(repo) if args.verb == _VERB_APPLY else query_dir_states(repo), ensure_ascii = False))
  return 0
