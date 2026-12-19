"""
Migrations behind the `lazycortex-specs` verbs `migrate-plan-design-validators` and
`migrate-plan-architect-validator`, which give the plan review classes the validators that check a plan against the
design and the architecture it is written from.

`migrate-plan-design-validators`: the review classes of the kinds `code-plan`, `test-plan` and `system-test-plan`,
shared or product-scoped as `<kind>@<key>`, gain the designer as a validator, and a `code-plan` class also gains the
ui-designer where a `ui-design` class of the same scope exists.

`migrate-plan-architect-validator`: every `code-plan` class gains the architect as a validator, and every plan class
of those kinds gains `source_verdicts: true`, which lets its validators answer that their own document must change.

With either verb, a validator the operator already wired, a `source_verdicts` value already set, every other key and
the key order stay as read. Both settings layers are migrated, the tracked settings and the gitignored local overlay
beside them, and a migration never commits.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# How a subprocess's output is decoded, and how its undecodable bytes are read: replaced, so odd output never raises.
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"

# The class kinds whose document is a plan, as the install seeds validators on them. The seed test module holds the
# install seed equal to what this verb writes.
PLAN_CLASSES = ( "code-plan", "test-plan", "system-test-plan" )

# The one plan kind that also gains the ui-designer, and the kind whose class says the scope has ui-design material.
_CODE_PLAN = "code-plan"
_UI_DESIGN = "ui-design"

# The slots the verb adds, the roles that fill them and the section each validator writes.
DESIGNER_SLOT = "designer_review"
UI_DESIGNER_SLOT = "ui-designer_review"
ARCHITECT_SLOT = "architect_review"
_DESIGNER_ROLE = "designer"
_UI_DESIGNER_ROLE = "ui-designer"
_ARCHITECT_ROLE = "architect"
_DESIGNER_SECTION = "Designer review"
_UI_DESIGNER_SECTION = "UI designer review"
_ARCHITECT_SECTION = "Architect review"

# The class key that lets a validator of the class answer that its own document must change.
SOURCE_VERDICTS_KEY = "source_verdicts"
_POSITION_BOTTOM = "bottom"

# The condition the review coordinator reads before it wakes the ui-designer on a code plan.
UI_DESIGN_WHEN = "the product has ui-design material"

# The separators of a product-scoped `<kind>@<key>` class token and of a `<domain>.<role>` expert key.
_SCOPE_SEP = "@"
_EXPERT_SEP = "."

# The keys of a review class entry and of a validator slot.
_CLASS_KEY = "class"
_EXPERTS_KEY = "experts"
_MAIN_KEY = "main"
_VALIDATION_KEY = "validation"
_NAME_KEY = "name"
_SECTION_KEY = "section"
_POSITION_KEY = "position"
_WHEN_KEY = "when"

# The settings sections and the key the verb reads and writes, through the core verbs that own them.
_SECTION = "review"
_EXPERTS_SECTION = "experts"
_CLASSES_KEY = "classes"
_CORE_GET = "settings-get"
_CORE_SET = "settings-set"
_KEY_FLAG = "--key"
_VALUE_FLAG = "--value"
_CWD_FLAG = "--cwd"
_SCOPE_FLAG = "--scope"

# The settings layers, each read and written alone through its scope, and the view that merges them.
_TRACKED_SCOPE = "tracked"
_LOCAL_SCOPE = "local"
_MERGED_SCOPE = "merged"

# The result's wire-shape keys, read by the migration step and the tests.
_CLASSES_UPDATED = "classes_updated"
_SKIPPED = "skipped"
_SKIP_EXPERT = "expert"

# The exit codes of `--check`, and of a run that failed, told apart from both `--check` answers.
_EXIT_OK = 0
_EXIT_PENDING = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2

# The names the two verbs of this module carry on the command line.
_DESIGN_VERB = "migrate-plan-design-validators"
_ARCHITECT_VERB = "migrate-plan-architect-validator"

# The seconds a core call may run before it counts as failed.
_CALL_TIMEOUT_S = 120


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Give the plan review classes the validators that check a plan against its design.

  Guarantees:
    - In each settings layer, every review class of a plan kind, shared or product-scoped, gains the designer of its
      writer's domain as the validator `designer_review`, without a condition.
    - A `code-plan` class also gains the ui-designer of its writer's domain as `ui-designer_review`, with the
      condition the review coordinator reads, only where a `ui-design` class of the same scope exists in either
      layer.
    - A slot already present, and a validator an existing slot already names, are left as read; new slots follow the
      existing ones, and every other key, the key order and a class of any other kind stay as read.
    - A validator whose expert is not registered is not added and is named in `skipped`; a skip is not a change.
    - The two settings layers are each read and written alone, and an absent local overlay is never created.
    - A dry run and a run with nothing to add write nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `classes_updated`, the tokens of the classes that gained a validator, and `skipped`, one
    `{"class", "expert"}` entry per validator left out for want of its expert; in both the tracked layer comes first
    and the local overlay after it.

  Raises:
    RuntimeError: When a core call cannot run, runs past its time limit or exits non-zero, or `settings-get` prints
      anything but JSON.
  """

  # Contract:
  # In each settings layer every review class of a plan kind, named by its token or by the part before `@` of a
  # product-scoped token, gains the designer of its writer's domain as `designer_review`, with no condition. A
  # `code-plan` class also gains the ui-designer of that domain as `ui-designer_review`, with the condition, only
  # where a `ui-design` class of the same scope exists in either layer.

  # Contract:
  # A slot already present, and a validator an existing slot already names, are left as read. New slots follow the
  # existing ones, the designer before the ui-designer, and every other key, the key order and a class of any other
  # kind stay as read.

  # Contract:
  # A validator whose expert is not registered is not added and is named in `skipped`; a skip alone is no change.

  # Contract:
  # The tracked settings file and the local overlay are each read and written alone, an absent local overlay MUST
  # never be created, and a dry run and a run with nothing to add MUST write nothing; a migration step's
  # `applies_when` predicate and its rerun rely on that.

  return _migrate_layers(repo, _migrate_entry, dry_run = dry_run)


def migrate_architect(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Give the code plan review classes the architect as a validator, and every plan class the right to send a
  validator's own document to be fixed.

  Guarantees:
    - In each settings layer, every `code-plan` class, shared or product-scoped, gains the architect of its writer's
      domain as the validator `architect_review`, without a condition, after the existing slots.
    - A slot already present, an architect an existing slot already names, and an architect that is not a registered
      expert leave the slots as read; the unregistered architect is named in `skipped`, and a skip is not a change.
    - Every class of a plan kind gains `source_verdicts: true` when it lacks the key, whatever its writer or its
      `validation` value; a value already set stays as read.
    - Every other key, the key order and a class of any other kind stay as read.
    - The two settings layers are each read and written alone, and an absent local overlay is never created.
    - A dry run and a run with nothing to add write nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `classes_updated`, the tokens of the classes that changed, and `skipped`, one
    `{"class", "expert"}` entry per architect left out for want of its expert; in both the tracked layer comes first
    and the local overlay after it.

  Raises:
    RuntimeError: When a core call cannot run, runs past its time limit or exits non-zero, or `settings-get` prints
      anything but JSON.
  """

  # Contract:
  # In each settings layer every `code-plan` class, named by its token or by the part before `@` of a product-scoped
  # token, gains the architect of its writer's domain as `architect_review`, with no condition, after the existing
  # slots. A slot already present, an architect an existing slot already names, and an architect that is not a
  # registered expert (named in `skipped`, no change) leave the slots as read.

  # Contract:
  # Every class of a plan kind gains `source_verdicts: true` when it lacks the key, whatever its writer or its
  # `validation` value; a value already set stays as read. Every other key, the key order and a class of any other
  # kind stay as read; the layers are read and written alone, an absent local overlay MUST never be created, and a
  # dry run and a run with nothing to add MUST write nothing.

  # every plan class of both layers goes through the architect migration of one entry
  return _migrate_layers(repo, _migrate_architect_entry, dry_run = dry_run)


def _migrate_layers(repo: Path, migrate_entry: Callable[[object, set[str], set[str], list[dict]], object], *,
                    dry_run: bool) -> dict:
  """
  Migrate every review class of both settings layers with one entry migration.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    migrate_entry: The migration of one review class entry, given the entry, the class tokens of both layers, the
      keys of the registered experts and the list a skipped validator is appended to.
    dry_run: When True, report what would change and write nothing.

  Returns:
    A mapping with `classes_updated`, the tokens of the classes that changed, and `skipped`, one
    `{"class", "expert"}` entry per validator left out for want of its expert.

  Raises:
    RuntimeError: When a core call cannot run, runs past its time limit or exits non-zero, or `settings-get` prints
      anything but JSON.
  """
  settings_root = spec_paths.find_settings_root(repo)

  # both layers are read before anything is written, so a layer that fails to read leaves every file unwritten
  layers = { scope: _read_classes(settings_root, scope) for scope in ( _TRACKED_SCOPE, _LOCAL_SCOPE ) }
  tokens = { entry[_CLASS_KEY] for classes in layers.values() if isinstance(classes, list)
             for entry in classes if isinstance(entry, dict) and isinstance(entry.get(_CLASS_KEY), str) }
  experts = _read_experts(settings_root)

  # each layer is migrated alone; one that changed goes back whole to itself unless the run is dry
  updated: list[str] = []
  skipped: list[dict] = []
  for scope, classes in layers.items():
    # guard: a layer without a classes list carries no class to extend
    if not isinstance(classes, list):
      continue
    migrated = [ migrate_entry(entry, tokens, experts, skipped) for entry in classes ]
    changed = [ old[_CLASS_KEY] for old, new in zip(classes, migrated, strict = True) if new is not old ]
    updated += changed
    if changed and not dry_run:
      _call_core(settings_root, _CORE_SET, _SECTION, _SCOPE_FLAG, scope, _KEY_FLAG, _CLASSES_KEY, _VALUE_FLAG,
                 json.dumps(migrated))

  # the result lists what changed, or in a dry run would change, and what was left out
  return { _CLASSES_UPDATED: updated, _SKIPPED: skipped }


# waiver: `entry` is one item of operator-edited JSON and may be any JSON value; the body narrows it
def _migrate_entry(entry: object, tokens: set[str], experts: set[str], skipped: list[dict]) -> object:
  """
  Give one review class entry its missing plan validators.

  Args:
    entry: One item of the classes list.
    tokens: The class tokens of both settings layers.
    experts: The keys of the registered experts.
    skipped: The list a validator left out for want of its expert is appended to.

  Returns:
    The entry itself when it is no plan class, names no writer with a domain, carries a `validation` value that is
    no object, or needs no validator; otherwise a new entry with the missing slots appended to `experts.validation`
    and the rest as read.
  """

  # Domain(spec.lifecycle):
  # # A plan is checked against the design it is written from
  # A release's plan is written from the design of what the release ships, so the people who wrote that design
  # check that the plan covers it. Every plan document — the code plan, the test plan of a release and the standing
  # test plan of a product — is validated by the designer. The code plan is also validated by the designer of the
  # interface, but only where the scope reviews interface designs at all, and then only for a product that has
  # such material: the condition travels with the validator and the review coordinator reads it. Each validator
  # comes from the same group of experts as the plan's writer. A validator the operator already chose stays theirs,
  # and a validator whose expert the project has not registered is left out and reported, never invented.

  # guard: only an object can name a class
  if not isinstance(entry, dict):
    return entry

  # guard: only a class of a plan kind, scoped or not, gains validators
  token = entry.get(_CLASS_KEY)
  if not isinstance(token, str) or token.split(_SCOPE_SEP, 1)[0] not in PLAN_CLASSES:
    return entry
  kind, _sep, scope = token.partition(_SCOPE_SEP)

  # guard: without a writer that names its domain there is no group to take a validator from
  domain = _read_writer_domain(entry.get(_EXPERTS_KEY))
  if domain is None:
    return entry

  # guard: a validation value that is no object is the operator's
  validation = entry[_EXPERTS_KEY].get(_VALIDATION_KEY, {})
  if not isinstance(validation, dict):
    return entry

  # the designer on every plan; the ui-designer on a code plan whose scope reviews interface designs
  wanted: list[tuple[str, str, str, str | None]] = [ ( DESIGNER_SLOT, _DESIGNER_ROLE, _DESIGNER_SECTION, None ) ]
  if kind == _CODE_PLAN and ( f"{_UI_DESIGN}{_SCOPE_SEP}{scope}" if scope else _UI_DESIGN ) in tokens:
    wanted.append(( UI_DESIGNER_SLOT, _UI_DESIGNER_ROLE, _UI_DESIGNER_SECTION, UI_DESIGN_WHEN ))

  # only what is missing is added: a slot already there and a validator already named stay as read
  named = { slot.get(_NAME_KEY) for slot in validation.values() if isinstance(slot, dict) }
  added: dict[str, dict] = {}
  for slot_id, role, section, when in wanted:
    expert = f"{domain}{_EXPERT_SEP}{role}"
    if slot_id in validation or expert in named:
      continue

    # a validator whose expert is not registered is left out and reported
    if expert not in experts:
      skipped.append({ _CLASS_KEY: token, _SKIP_EXPERT: expert })
      continue
    added[slot_id] = { _NAME_KEY: expert, _SECTION_KEY: section, _POSITION_KEY: _POSITION_BOTTOM,
                       **( { _WHEN_KEY: when } if when else {} ) }

  # guard: nothing missing leaves the entry as read
  if not added:
    return entry

  # a new entry with the new slots after the existing ones; `validation` keeps its place, or closes `experts`
  return { **entry, _EXPERTS_KEY: { **entry[_EXPERTS_KEY], _VALIDATION_KEY: { **validation, **added } } }


# waiver: `entry` is one item of operator-edited JSON and may be any JSON value; the body narrows it
def _migrate_architect_entry(entry: object, _tokens: set[str], experts: set[str], skipped: list[dict]) -> object:
  """
  Give one review class entry the architect validator and the source verdicts it is missing.

  Args:
    entry: One item of the classes list.
    _tokens: The class tokens of both settings layers; this migration does not read them.
    experts: The keys of the registered experts.
    skipped: The list an architect left out for want of its expert is appended to.

  Returns:
    The entry itself when it is no plan class, or when it needs nothing. Otherwise a new entry with
    `source_verdicts: true` set when the key was absent and, for a `code-plan` class whose writer names a domain and
    whose `validation` value is an object, the architect slot appended to `experts.validation`, the rest as read.
  """

  # Domain(spec.lifecycle):
  # # A plan is checked against the architecture, and its validators may send their own document to be fixed
  # A release's code plan lays out decisions the product's architecture already made, so the architect checks that
  # every decision of the plan about the shape of the code stands in the architecture. The architect comes from the
  # same group of experts as the plan's writer; one the operator already chose stays theirs, and one the project has
  # not registered is left out and reported. Every plan document also lets its validators answer that their own
  # document must change because the plan's variant is better; a choice the operator already made about that stays.

  # guard: only an object of a plan kind, scoped or not, is migrated
  if not isinstance(entry, dict) or not isinstance(token := entry.get(_CLASS_KEY), str) \
      or token.split(_SCOPE_SEP, 1)[0] not in PLAN_CLASSES:
    return entry

  # every plan class lets its validators send their own document to be fixed, unless the operator already decided
  migrated = entry if SOURCE_VERDICTS_KEY in entry else { **entry, SOURCE_VERDICTS_KEY: True }

  # guard: only a code plan gains the architect
  if token.split(_SCOPE_SEP, 1)[0] != _CODE_PLAN:
    return migrated

  # guard: without a writer that names its domain, or with a validation value that is no object, no slot is added
  domain = _read_writer_domain(entry.get(_EXPERTS_KEY))
  validation = entry[_EXPERTS_KEY].get(_VALIDATION_KEY, {}) if domain is not None else None
  if not isinstance(validation, dict):
    return migrated

  # guard: a slot already there, or an architect another slot already names, stays as read
  expert = f"{domain}{_EXPERT_SEP}{_ARCHITECT_ROLE}"
  if ARCHITECT_SLOT in validation \
      or expert in { slot.get(_NAME_KEY) for slot in validation.values() if isinstance(slot, dict) }:
    return migrated

  # guard: an architect the project has not registered is left out and reported
  if expert not in experts:
    skipped.append({ _CLASS_KEY: token, _SKIP_EXPERT: expert })
    return migrated

  # the slot follows the existing ones; `validation` keeps its place, or closes `experts`
  slot = { _NAME_KEY: expert, _SECTION_KEY: _ARCHITECT_SECTION, _POSITION_KEY: _POSITION_BOTTOM }
  experts_value = { **entry[_EXPERTS_KEY], _VALIDATION_KEY: { **validation, ARCHITECT_SLOT: slot } }
  return { **migrated, _EXPERTS_KEY: experts_value }


# waiver: `experts` is operator-edited JSON of any shape; the body narrows it
def _read_writer_domain(experts: object) -> str | None:
  """
  Read the domain of a class's writer.

  Args:
    experts: The `experts` value of a review class entry.

  Returns:
    The part of the first main writer's name before its first dot; None when the value is no object, names no first
    main writer, or that name carries no domain before a dot.
  """
  # guard: only an object can name writers
  if not isinstance(experts, dict):
    return None

  # guard: the writer is the first item of a non-empty main list, an object with a string name
  writers = experts.get(_MAIN_KEY)
  if not isinstance(writers, list) or not writers or not isinstance(writers[0], dict):
    return None
  name = writers[0].get(_NAME_KEY)

  # guard: a name without a dot, or with nothing before it, names no domain
  if not isinstance(name, str) or _EXPERT_SEP not in name:
    return None
  return name.split(_EXPERT_SEP, 1)[0] or None


# waiver: the value is operator-edited JSON of any shape; the caller narrows it
def _read_classes(repo: Path, scope: str) -> object:
  """
  Read one settings layer's review classes through the core `settings-get` verb.

  Args:
    repo: The settings root passed to the verb.
    scope: The settings layer read, `tracked` or `local`.

  Returns:
    The parsed `review.classes` value of that layer; None when the layer carries none.

  Raises:
    RuntimeError: When the core call fails or prints anything but JSON.
  """
  try:
    return json.loads(_call_core(repo, _CORE_GET, _SECTION, _SCOPE_FLAG, scope, _KEY_FLAG, _CLASSES_KEY) or "null")
  except json.JSONDecodeError as error:
    raise RuntimeError(f"{_CORE_GET} {_SECTION} returned malformed JSON: {error}") from error


def _read_experts(repo: Path) -> set[str]:
  """
  Read the keys of the registered experts, both settings layers merged.

  Args:
    repo: The settings root; the experts are read from the settings of the checkout it sits in.

  Returns:
    The keys of the `experts` section; empty when the section is absent or no object.

  Raises:
    RuntimeError: When the core call fails or prints anything but JSON.
  """
  # the expert registry is a daemon section, kept in the settings of the checkout's toplevel
  root = spec_locator.query_repo_root(repo)
  try:
    section = json.loads(_call_core(root, _CORE_GET, _EXPERTS_SECTION, _SCOPE_FLAG, _MERGED_SCOPE) or "null")
  except json.JSONDecodeError as error:
    raise RuntimeError(f"{_CORE_GET} {_EXPERTS_SECTION} returned malformed JSON: {error}") from error
  return set(section) if isinstance(section, dict) else set()


def _call_core(repo: Path, *args: str) -> str:
  """
  Run one core CLI verb against the repository and return what it printed.

  Args:
    repo: The repository root passed to the verb.
    *args: The verb and its arguments.

  Returns:
    The verb's stdout.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or started, runs past its time limit, or the verb exits
      non-zero.
  """
  # a spawn the system refuses, or a call that runs past its time limit, is a failed core call like any other;
  # undecodable output bytes are replaced, never raised on
  try:
    res = subprocess.run(
        [ sys.executable, str(spec_paths.resolve_core_cli(repo)), *args, _CWD_FLAG, str(repo) ],
        cwd = str(repo), capture_output = True, text = True, check = False, encoding = _ENCODING,
        errors = _DECODE_ERRORS, timeout = _CALL_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{args[0]} {args[1]} timed out after {_CALL_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{args[0]} {args[1]} could not run: {error}") from error

  # guard: a failed core call leaves the settings unknown, so the run stops
  if res.returncode != 0:
    raise RuntimeError(f"{args[0]} {args[1]} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]}")
  return res.stdout


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a class would change, 1 otherwise.
    - Any failure of the migration exits 2 under every flag, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when a class would change and 1 otherwise; 0 without it; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when a class in either settings layer would change, 1
  # otherwise; a validator left out for want of its expert is no change.

  # Contract:
  # Any failure of the migration MUST exit 2 under every flag, so a migration step's `applies_when` predicate never
  # reads a failure as an answer.

  return _run(argv, _DESIGN_VERB, migrate)


def main_architect(argv: list[str]) -> int:
  """
  Run `migrate_architect` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when a class would change, 1 otherwise.
    - Any failure of the migration exits 2 under every flag, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run`, `--check` and `--cwd` act as for
      `main`.

  Returns:
    Exit code: with `--check`, 0 when a class would change and 1 otherwise; 0 without it; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """
  return _run(argv, _ARCHITECT_VERB, migrate_architect)


def _run(argv: list[str], verb: str, run: Callable[..., dict]) -> int:
  """
  Run one migration from the command line and print its result as JSON.

  Args:
    argv: Command-line arguments, excluding the program name.
    verb: The verb name the usage line and a failure line carry.
    run: The migration to run, given the settings root and `dry_run`.

  Returns:
    Exit code: with `--check`, 0 when a class would change and 1 otherwise; 0 without it; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = f"lazycortex-specs {verb}")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = run(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"{verb}: {error}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return _EXIT_PENDING if result[_CLASSES_UPDATED] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
