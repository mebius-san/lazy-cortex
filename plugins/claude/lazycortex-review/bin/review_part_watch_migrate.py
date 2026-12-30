"""
Migration behind the `lazycortex-review migrate-part-watch` verb: the watch that wakes the review coordinator also
notices the parts of a split document.

A part carries only the name of the document it belongs to, so a watch installed by an earlier release, which filters
on the document's own keys, never fires on a change of a part.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import configure_apply as _configure_apply  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The settings section of the routines, the watch the migration repairs and the frontmatter key its filter names.
_SECTION = "routines"
_ROUTINE = "lazy-review.coordinator-watch"
_WATCHED = "review_active"

# The keys of a routine's filter.
_FILTER_KEY = "filter"
_ANY_OF = "any_of"
_FRONTMATTER = "frontmatter"

# The key every part carries, and the predicate that accepts any value of it.
_OWNER_DOC = "spec_owner_doc"
_ANY_OWNER = { "in": [], "not_in": [ None, "" ] }

# The result's key, read by the migration step and the tests.
_ROUTINES_KEY = "routines"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Make the watch of a repository's settings notice the parts of split documents.

  Guarantees:
    - Only the filter of `lazy-review.coordinator-watch` changes: the member that watches documents gets a twin for
      parts with every other condition the operator gave it, and the members keep their order.
    - A filter that already names the parts, or that watches documents in no way the migration knows, stays as it is.
    - A dry run and a run with nothing to change write nothing.

  Args:
    repo: The repository root.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"routines": [...]}` with the name of the changed routine, or an empty list.

  Raises:
    RuntimeError: When the core CLI cannot be found.
    SettingsRefusedError: When the settings cannot be read or written.
  """

  # Contract:
  # Only the filter of the watch changes: the member that watches documents gets a twin for parts, which keeps every
  # other condition the operator gave that member. Members keep their order, and a second run changes nothing.

  # Domain(review.config):
  # # The watch of a review notices changes in the parts
  # A change in a part of a split document has to wake the review of that document. A part carries the name of its
  # owner and none of the keys a document in review carries, so a watch set up before documents had parts never sees
  # it. Such a watch is widened for parts under the same conditions the operator set for documents. The conditions
  # keep their order, and a watch that already notices parts is left as it is.

  # the section goes through core, which owns the settings file
  install = _configure_apply.load_install_module()
  cli = install.resolve_core_cli(repo)
  routines = install.read_section(cli, repo, _SECTION)

  # guard: a repository without the watch has nothing to repair
  if not isinstance(routines, dict) or not isinstance(routine := routines.get(_ROUTINE), dict):
    return { _ROUTINES_KEY: [] }
  widened = _widen(routine.get(_FILTER_KEY))

  # guard: the watch notices parts already, or accepts every file
  if widened is None:
    return { _ROUTINES_KEY: [] }
  if not dry_run:
    routine[_FILTER_KEY] = widened
    install.write_section(cli, repo, _SECTION, value = routines)
  return { _ROUTINES_KEY: [ _ROUTINE ] }


# waiver: `flt` is any node of operator-edited JSON; the body narrows it
def _widen(flt: object) -> dict | None:
  """
  Add the parts of documents to a routine's filter.

  Args:
    flt: The filter as the settings hold it.

  Returns:
    The filter with a member for parts at its end; None when it needs none or has no member that watches documents.
  """
  # guard: a missing filter accepts every file
  if not isinstance(flt, dict):
    return None
  members = flt.get(_ANY_OF, [ flt ])

  # guard: a list the daemon itself refuses is not repaired here
  if not isinstance(members, list):
    return None
  predicates = [ member.get(_FRONTMATTER) if isinstance(member, dict) else None for member in members ]
  keyed = [ predicate if isinstance(predicate, dict) else {} for predicate in predicates ]

  # guard: the operator, or an earlier run, has the parts watched
  if any(_OWNER_DOC in predicate for predicate in keyed):
    return None

  # guard: no member watches documents by the key install wrote, so there is nothing to double
  if ( place := next(( index for index, predicate in enumerate(keyed) if _WATCHED in predicate ), None) ) is None:
    return None

  # the twin asks for an owner in the place of the document's own key
  twin = copy.deepcopy(members[place])
  twin[_FRONTMATTER] = {
      ( _OWNER_DOC if key == _WATCHED else key ): ( _ANY_OWNER if key == _WATCHED else value )
      for key, value in keyed[place].items()
  }
  return { _ANY_OF: [ *members, twin ] }


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when the watch would change, 1 when it would not.
    - A failure of the migration exits 2, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository.

  Returns:
    Exit code: with `--check`, 0 when the watch would change and 1 when it would not; 0 otherwise; 2 when the
    migration failed.

  Raises:
    SystemExit: If the arguments are invalid.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when the watch would change, 1 when it would not; a
  # failure of the migration MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an
  # answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review migrate-part-watch")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry, and a failure is never an answer
  try:
    result = migrate(_review_locator.query_repo_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-part-watch: {error}\n")
    return _EXIT_FAILED
  print(json.dumps(result))

  # only a check answers through its exit code
  return 1 if args.check and not result[_ROUTINES_KEY] else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
