#!/usr/bin/env python3

"""
Aspect reassignment for the lazycortex-experts plugin.

Backs the `assign-aspects` verb, which brings the `experts` entries of an older install to the current assignment:
aspects by role, no aspect the plugin has dropped, and one interpreter expert per project. It works on the tracked
settings and on the gitignored local overlay at the toplevel of the checkout the run works in, and repoints the
review classes that named a merged interpreter, in those two files and in the tracked settings of every nested
project.
"""

from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling imports follow the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import experts_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: the same deferred sibling import as the line above
import role_aspects  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The plugin root this module ships in, the root the role table is read from.
_OWN_ROOT = _BIN.parent

# The aspects no entry carries any more, and the memory aspect a role may lose.
RETIRED_REFS = ( "lazycortex-experts:lazy-experts.terms-aspect", "lazycortex-experts:lazy-experts.structure-aspect" )
_PERSONA_REF = "lazycortex-core:lazy-memory.persona-aspect"

# The shape of an aspect ref this plugin ships, and the prefix of an agent ref it ships.
_OWN_ASPECT_PREFIX = "lazycortex-experts:lazy-experts."
_OWN_ASPECT_SUFFIX = "-aspect"
_OWN_AGENT_PREFIX = "lazycortex-experts:"

# The role registered once per project, and the separator between the domain and the role of an expert key.
_COMMON_ROLE = "interpreter"
_ROLE_SEP = "."

# The settings sections and fields read and written.
_EXPERTS_SECTION = "experts"
_REVIEW_SECTION = "review"
_CLASSES_KEY = "classes"
_CLASS_FIELD = "class"
_CLASS_EXPERTS_FIELD = "experts"
_NAME_FIELD = "name"
_AGENT_FIELD = "agent"
_ASPECTS_FIELD = "aspects"
_AUTHOR_FIELD = "git_author"
_AUTHOR_NAME = "name"
_AUTHOR_EMAIL = "email"

# The review class whose writer decides which interpreter entry survives.
_REQUEST_CLASS = "request"

# The email domain of a seeded expert identity, and the separators of an expert key turned into spaces in its name.
_BOT_DOMAIN = "bot.invalid"
_NAME_SEPARATORS = ( ".", "-" )

# The tracked settings file and its gitignored local overlay, relative to the repository root.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"

# The core verb a value is written through, and its arguments.
_CORE_SET = "settings-set"
_KEY_FLAG = "--key"
_VALUE_FLAG = "--value"
_DELETE_FLAG = "--delete"
_CWD_FLAG = "--cwd"
_SCOPE_FLAG = "--scope"
_KEY_SEP = "/"

# The settings layer each file is written through.
_TRACKED_SCOPE = "tracked"
_LOCAL_SCOPE = "local"

# The git listing of the tracked settings files of nested projects: NUL-separated paths under any directory.
_GIT = "git"
_GIT_DIR_FLAG = "-C"
_LS_FILES = ( "ls-files", "-z", "--" )
_NESTED_PATTERN = f"*/{_SETTINGS_REL.as_posix()}"
_NUL = "\0"

# The seconds a core call may run before it counts as failed.
_CORE_TIMEOUT_S = 120

# How subprocess output is decoded.
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"

# The keys of one layer's plan and of the answer.
PLAN_ASPECTS = "aspects"
PLAN_REMOVED = "removed"
PLAN_MERGED = "merged"
PLAN_COMMON = "common"
PLAN_CLASSES = "classes"
PLAN_REPOINTED = "repointed"
PLAN_LEFTOVER = "leftover"
_LOCAL_PREFIX = "local_"
_ANSWER_KEYS = ( PLAN_REMOVED, PLAN_MERGED, PLAN_REPOINTED )
_INFO_KEYS = ( PLAN_LEFTOVER, f"{_LOCAL_PREFIX}{PLAN_LEFTOVER}" )
NESTED_REPOINTED = "nested_repointed"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def _build_seed_author(expert_key: str) -> dict[str, str]:
  """
  Build the git identity install seeds for one expert key.

  Args:
    expert_key: The expert key.

  Returns:
    The seeded `git_author` object.
  """
  # the name is the key with its separators turned into spaces, title-cased
  name = expert_key
  for separator in _NAME_SEPARATORS:
    name = name.replace(separator, " ")
  return { _AUTHOR_NAME: name.title(), _AUTHOR_EMAIL: f"{expert_key}@{_BOT_DOMAIN}" }


# waiver: a value of operator-edited settings JSON
def _is_shipped(ref: object) -> bool:
  """
  Tell whether an aspect ref names an aspect the assignment governs.

  Args:
    ref: One item of an entry's aspects.

  Returns:
    True for an aspect of this plugin and for the memory persona aspect.
  """
  # guard: only a string can be a ref
  if not isinstance(ref, str):
    return False
  return ref == _PERSONA_REF or (ref.startswith(_OWN_ASPECT_PREFIX) and ref.endswith(_OWN_ASPECT_SUFFIX))


# waiver: parsed JSON, shape is not ours
def _trim_aspects(table: dict, key: str, entry: dict) -> list | None:
  """
  Compute the aspects one expert entry keeps.

  Args:
    table: The role table.
    key: The expert key.
    entry: The expert entry.

  Returns:
    The kept aspects, in their order; None when the entry carries no list of aspects.
  """
  # guard: an entry without a list of aspects holds nothing to trim
  if not isinstance(aspects := entry.get(_ASPECTS_FIELD), list):
    return None

  # the retired aspects leave every entry
  kept = [ ref for ref in aspects if ref not in RETIRED_REFS ]
  role = role_aspects.find_role(table, key)
  agent = entry.get(_AGENT_FIELD)

  # guard: only an entry of a role of the table running one of this plugin's agents is trimmed to its role
  if role is None or not isinstance(agent, str) or not agent.startswith(_OWN_AGENT_PREFIX):
    return kept

  # Domain(experts.composition):
  # # Aspects by role
  # An aspect is assigned to a role, never to a whole class of experts: a role composes the aspects that govern its
  # own work and no other. The product aspect of the expert's class goes to the roles that shape the product, and a
  # role that only executes or checks carries none. A role whose input is shared by every product of the project is
  # registered once for the project, under the common domain, and carries no product aspect at all.

  # the refs the role keeps: its own aspects, and every class's product aspect when the role takes one
  spec = table[role_aspects.ROLES_KEY][role]
  allowed = set(spec[role_aspects.ASPECTS_KEY])
  if spec[role_aspects.PRODUCT_KEY]:
    allowed.update(role_aspects.build_product_refs(table))

  # a shipped aspect outside that set goes; an aspect of the project or of another plugin stays
  return [ ref for ref in kept if not _is_shipped(ref) or ref in allowed ]


# waiver: a subtree of operator-edited settings JSON
def _collect_names(node: object, names: list[str]) -> None:
  """
  Collect every writer name under one subtree of a review class.

  Args:
    node: The subtree.
    names: The list the names are appended to.
  """
  # an object contributes its own name and the names below it
  if isinstance(node, dict):
    if isinstance(node.get(_NAME_FIELD), str):
      names.append(node[_NAME_FIELD])
    for value in node.values():
      _collect_names(value, names)

  # a list contributes the names of its items
  elif isinstance(node, list):
    for item in node:
      _collect_names(item, names)


# waiver: parsed settings JSON, shape is not ours
def _find_classes(settings: dict | None) -> list | None:
  """
  Read the review classes of one settings layer.

  Args:
    settings: The parsed settings layer, or None for an absent one.

  Returns:
    The `review.classes` list; None when the layer is absent or holds no such list.
  """
  review = settings.get(_REVIEW_SECTION) if settings else None
  classes = review.get(_CLASSES_KEY) if isinstance(review, dict) else None
  return classes if isinstance(classes, list) else None


# waiver: parsed settings JSON, shape is not ours
def _find_all_request_writers(settings: dict | None) -> list[str]:
  """
  List the expert names the `request` review class of one settings layer names.

  Args:
    settings: The parsed settings layer, or None for an absent one.

  Returns:
    The names, in the order the class lists them; empty when the layer has no such class.
  """
  names: list[str] = []

  # only the request class contributes the names its writers carry
  for entry in _find_classes(settings) or []:
    if isinstance(entry, dict) and entry.get(_CLASS_FIELD) == _REQUEST_CLASS:
      _collect_names(entry.get(_CLASS_EXPERTS_FIELD), names)
  return names


# waiver: a subtree of settings JSON
def _repoint(node: object, renamed: set[str], target: str) -> bool:
  """
  Point every writer under one subtree that names a merged expert at the surviving one, in place.

  Args:
    node: The subtree.
    renamed: The keys of the merged experts.
    target: The key of the surviving expert.

  Returns:
    Whether any name was changed.
  """
  changed = False

  # an object is repointed itself, then searched below
  if isinstance(node, dict):
    name = node.get(_NAME_FIELD)
    if isinstance(name, str) and name in renamed:
      node[_NAME_FIELD] = target
      changed = True
    for value in node.values():
      changed = _repoint(value, renamed, target) or changed

  # a list is searched item by item
  elif isinstance(node, list):
    for item in node:
      changed = _repoint(item, renamed, target) or changed
  return changed


# waiver: parsed settings JSON, shape is not ours
def _find_entries(settings: dict | None) -> dict:
  """
  Read the expert entries of one settings layer.

  Args:
    settings: The parsed settings layer, or None for an absent one.

  Returns:
    The `experts` section; empty when the layer is absent or holds no such object.
  """
  experts = settings.get(_EXPERTS_SECTION) if settings else None
  return experts if isinstance(experts, dict) else {}


# waiver: a value of operator-edited settings JSON
def _is_runnable(entry: object) -> bool:
  """
  Tell whether an expert entry names the agent it runs.

  Args:
    entry: The value settings hold under an expert key, or None for no entry.

  Returns:
    True for an object with an agent; False for a partial entry that only overrides fields, and for no entry.
  """
  return isinstance(entry, dict) and isinstance(entry.get(_AGENT_FIELD), str)


# waiver: parsed table JSON, validated by its reader
def _build_product_keys(table: dict) -> set[str]:
  """
  Build the interpreter keys of the product domains.

  Args:
    table: The role table.

  Returns:
    One `<domain>.interpreter` key per product domain of the table.
  """
  return { f"{domain}{_ROLE_SEP}{_COMMON_ROLE}" for domain in table[role_aspects.DOMAINS_KEY].values() }


# waiver: parsed table and settings JSON, shapes are not ours
def _find_all_merged(table: dict, entries: dict) -> list[str]:
  """
  List the interpreter entries of the product domains.

  Args:
    table: The role table.
    entries: The expert entries of one layer.

  Returns:
    The keys, in the layer's order, of the entries that are the interpreter of a product domain of the table and
    run an agent this plugin ships.
  """
  product = _build_product_keys(table)

  # an interpreter under any other domain is the operator's own and stays
  return [
      key for key, entry in entries.items()
      if key in product and isinstance(entry, dict) and isinstance(entry.get(_AGENT_FIELD), str)
      and entry[_AGENT_FIELD].startswith(_OWN_AGENT_PREFIX)
  ]


# waiver: parsed table and settings JSON, shapes are not ours
def _find_all_stale(table: dict, *, merged: set[str], known: set[str]) -> set[str]:
  """
  List the interpreter keys a review class may still name although no expert answers to them.

  Args:
    table: The role table.
    merged: The interpreter keys merged in this run, in either layer.
    known: The expert keys either layer of the checkout's root holds.

  Returns:
    The merged keys, and the interpreter key of every product domain that no root entry carries.
  """
  # an interpreter key of a product domain with no entry is what an interrupted earlier run left named
  return merged | ( _build_product_keys(table) - known )


# waiver: parsed table and settings JSON, shapes are not ours
def _find_survivor(table: dict, settings: dict) -> str | None:
  """
  Find the product interpreter of the tracked file whose entry becomes the common interpreter.

  Args:
    table: The role table.
    settings: The tracked settings layer.

  Returns:
    The key the layer's `request` review class names among its full product interpreters, else the first of
    them; None when the layer holds none.
  """
  full = _find_all_merged(table, _find_entries(settings))
  return next(( name for name in _find_all_request_writers(settings) if name in full ), full[0] if full else None)


# waiver: parsed settings JSON, shape is not ours
def _build_common(settings: dict, *, plan: dict, base_key: str, common_key: str) -> dict:
  """
  Build the common interpreter entry from the surviving interpreter entry of one layer.

  Args:
    settings: The parsed settings layer.
    plan: The plan computed so far, read for the trimmed aspects.
    base_key: The key of the surviving interpreter, a full entry of this layer.
    common_key: The key of the common entry.

  Returns:
    The entry to write under the common key.
  """
  entry = copy.deepcopy(settings[_EXPERTS_SECTION][base_key])

  # the survivor carries the aspects its role keeps
  if base_key in plan[PLAN_ASPECTS]:
    entry[_ASPECTS_FIELD] = plan[PLAN_ASPECTS][base_key]

  # Domain(runtime.bot-identity):
  # # Seeded expert identity follows the expert key
  # An expert's git identity is seeded from its key: the author name is the key spelled as words, and the address
  # is the key at a reserved domain that cannot receive mail. When an entry moves to a new key, its identity moves
  # with it only while it is still exactly what would have been seeded for the old key. An identity the operator
  # changed in any way is their decision and stays as it was.

  # an identity install seeded follows the key; one the operator set stays
  if entry.get(_AUTHOR_FIELD) == _build_seed_author(base_key):
    entry[_AUTHOR_FIELD] = _build_seed_author(common_key)
  return entry


# waiver: parsed table and settings JSON, shapes are not ours
def _plan_common(table: dict, settings: dict, *, plan: dict, common_key: str) -> None:
  """
  Record in the plan the interpreter entries of the tracked file that go and the common entry built from them.

  Args:
    table: The role table.
    settings: The tracked settings layer.
    plan: The plan to complete, read for the trimmed aspects.
    common_key: The key of the common entry.
  """
  entries = _find_entries(settings)
  plan[PLAN_MERGED] = _find_all_merged(table, entries)
  current = entries.get(common_key)

  # Domain(experts.composition):
  # # The interpreters of the tracked settings become one
  # The interpreters of the product classes become the one interpreter of the project in the tracked settings
  # file alone. One of them survives: the one the request class names, else the first; the common interpreter is
  # built from it, and the others go. A common interpreter that already names its agent is never rebuilt, so a
  # run that was interrupted is finished without choosing a survivor a second time. The local settings file is
  # the operator's own machine: an interpreter entry kept there is never merged, only reported for the operator
  # to move by hand.

  # guard: nothing goes, or the layer's common interpreter can already run
  if not plan[PLAN_MERGED] or _is_runnable(current):
    return

  # a partial common entry already here keeps its own fields over the built ones
  built = _build_common(settings, plan = plan, base_key = str(_find_survivor(table, settings)),
                        common_key = common_key)
  if isinstance(current, dict):
    built = { **built, **copy.deepcopy(current) }
    if (kept := _trim_aspects(table, common_key, built)) is not None:
      built[_ASPECTS_FIELD] = kept
  plan[PLAN_COMMON] = built


# waiver: parsed table and settings JSON, shapes are not ours
def _find_all_leftover(table: dict, entries: dict, *, renamed: set[str], is_overlay: bool) -> list[str]:
  """
  List the interpreter entries of one layer that are left in place for the operator.

  Args:
    table: The role table.
    entries: The expert entries of the layer.
    renamed: The interpreter keys no expert answers to any more.
    is_overlay: Whether the layer is the local overlay.

  Returns:
    In the overlay, every entry under a product interpreter key that names no agent or one of this plugin's
    agents; in the tracked file, every partial entry under such a key nobody runs under any more. In the
    layer's order.
  """
  product = _build_product_keys(table)
  leftover: list[str] = []

  # an entry that runs a project agent is the operator's live expert and is never a leftover
  for key, entry in entries.items():
    if key not in product or not isinstance(entry, dict):
      continue
    agent = entry.get(_AGENT_FIELD)
    is_ours = not isinstance(agent, str) or agent.startswith(_OWN_AGENT_PREFIX)
    if ( is_overlay and is_ours ) or ( not is_overlay and not isinstance(agent, str) and key in renamed ):
      leftover.append(key)
  return leftover


# waiver: parsed settings JSON, shape is not ours
def _plan_classes(settings: dict | None, plan: dict, *, renamed: set[str], common_key: str) -> None:
  """
  Record in the plan the review classes of one layer repointed at the common interpreter.

  Args:
    settings: The parsed settings layer, or None for an absent one.
    plan: The plan to complete.
    renamed: The interpreter keys no expert answers to any more.
    common_key: The key of the common entry.
  """
  # guard: no interpreter is gone, or the layer has no list of review classes
  if not renamed or (classes := _find_classes(settings)) is None:
    return

  # a copy is repointed, so the layer as read stays untouched
  updated = copy.deepcopy(classes)
  for entry in updated:
    if isinstance(entry, dict) and _repoint(entry.get(_CLASS_EXPERTS_FIELD), renamed, common_key):
      plan[PLAN_REPOINTED].append(str(entry.get(_CLASS_FIELD)))

  # the list is written only when a writer changed
  if plan[PLAN_REPOINTED]:
    plan[PLAN_CLASSES] = updated


# waiver: parsed settings JSON, shape is not ours
def compute_plan(settings: dict, table: dict, *, other: dict | None = None, is_overlay: bool = False) -> dict:
  """
  Compute what the reassignment changes in one parsed settings layer.

  Guarantees:
    - A retired aspect leaves every entry; an entry of a role of the table running one of this plugin's agents
      also loses every shipped aspect its role does not compose; nothing is added or reordered.
    - An aspect of the project or of another plugin is never removed; an entry that names no role of the table,
      or runs another agent, loses the retired aspects only.
    - In the tracked file, every entry that is the interpreter of a product domain and runs one of this plugin's
      agents goes; one survives, the one the `request` review class names, else the first, and the common entry
      is built from it unless the layer's common entry already names its agent.
    - In the local overlay nothing is merged, built or deleted.
    - An interpreter entry left in place for the operator is reported in `leftover`.
    - Every review class writer that names an interpreter no expert answers to names the common entry, while
      either layer holds or builds a common entry that names its agent.
    - The inputs are never modified.

  Args:
    settings: The parsed settings layer.
    table: The role table.
    other: The other settings layer of the same checkout, read for the interpreters that go and for the entries
      this layer does not hold.
    is_overlay: Whether `settings` is the local overlay and `other` the tracked file.

  Returns:
    The plan: `aspects` maps each changed entry to its new aspects, `removed` lists `<expert key>/<aspect ref>`
    pairs, `merged` lists the interpreter keys that go, `common` holds the common entry to write or None,
    `classes` holds the review classes to write or None, `repointed` lists the class tokens changed, and
    `leftover` lists the interpreter entries left in place.
  """

  # Contract:
  # A retired aspect leaves every entry. An entry of a role of the table that runs one of this plugin's
  # agents also loses every aspect this plugin ships, and the memory persona aspect, that its role does not
  # compose. Nothing is added and the order of what stays is kept.

  # Contract:
  # An aspect of the project or of another plugin is never removed, and an entry that names no role of
  # the table, or runs another agent, loses the retired aspects only.

  # Contract:
  # Only the tracked file merges. In it, every entry that is the interpreter of a product domain and runs
  # one of this plugin's agents goes; an interpreter under a domain the table does not list is never
  # touched. One of them survives, the one the file's `request` review class names, else the first, and
  # the entry under the common domain is built from it.

  # Contract:
  # A common entry that names its agent is never rebuilt, so a run that resumes an interrupted one never
  # chooses a second survivor; it is only trimmed like any other entry. A partial common entry keeps its
  # own fields over the built ones.

  # Contract:
  # In the local overlay nothing is merged, built or deleted, whatever it holds. Its aspects are trimmed
  # and its review classes repointed like the tracked file's.

  # Contract:
  # An interpreter entry left in place is reported in `leftover` while a common entry that names its agent
  # stands or is built: in the overlay, every entry under a product interpreter key that names no agent or
  # one of this plugin's agents; in the tracked file, a partial entry under such a key nobody runs under
  # any more. An entry that runs a project agent is never reported.

  # Contract:
  # Every review class writer that names an interpreter no expert answers to — one that goes from the
  # tracked file, or one of a product domain under whose key no entry of either layer names an agent — names the
  # common entry, while
  # either layer holds or builds a common entry that names its agent.

  # Contract:
  # The settings layers, the role table and everything inside them are never modified, so a caller may plan
  # two layers from the same parsed objects; the plan holds copies of whatever it carries over.

  plan: dict = { PLAN_ASPECTS: {}, PLAN_REMOVED: [], PLAN_MERGED: [], PLAN_COMMON: None, PLAN_CLASSES: None,
                 PLAN_REPOINTED: [], PLAN_LEFTOVER: [] }
  common_key = f"{table[role_aspects.COMMON_DOMAIN_KEY]}{_ROLE_SEP}{_COMMON_ROLE}"
  entries = _find_entries(settings)
  other_entries = _find_entries(other)

  # every object entry is trimmed; a changed list is recorded with the refs it lost
  for key, entry in entries.items():
    kept = _trim_aspects(table, key, entry) if isinstance(entry, dict) else None
    if kept is not None and kept != entry[_ASPECTS_FIELD]:
      plan[PLAN_ASPECTS][key] = copy.deepcopy(kept)
      plan[PLAN_REMOVED].extend(f"{key}{_KEY_SEP}{ref}" for ref in entry[_ASPECTS_FIELD] if ref not in kept)

  # only the tracked file merges its interpreters; the overlay's are left in place and reported below
  if not is_overlay:
    _plan_common(table, settings, plan = plan, common_key = common_key)

  # an entry that goes is deleted, so its trimmed aspects are not written
  for key in plan[PLAN_MERGED]:
    plan[PLAN_ASPECTS].pop(key, None)

  # the interpreters that go are the tracked file's, whichever layer is planned
  gone = set(_find_all_merged(table, other_entries)) if is_overlay else set(plan[PLAN_MERGED])

  # the checkout is served while a common interpreter that can run stands in either layer or is built now
  is_served = bool(gone) or any(
      _is_runnable(entry) for entry in ( plan[PLAN_COMMON], entries.get(common_key), other_entries.get(common_key) ))

  # the review classes follow every interpreter nobody answers to any more
  alive = { key for key, entry in ( *entries.items(), *other_entries.items() ) if _is_runnable(entry) } - gone
  renamed = _find_all_stale(table, merged = gone, known = alive) if is_served else gone
  _plan_classes(settings, plan, renamed = renamed, common_key = common_key)

  # what stays in place for the operator is reported, while the checkout is served
  if is_served:
    plan[PLAN_LEFTOVER] = _find_all_leftover(table, entries, renamed = renamed, is_overlay = is_overlay)
  return plan


# waiver: `value` is a JSON value copied from operator-edited settings and goes back through `json.dumps` as read
def _core_set(core_cli: Path, repo: Path, *, scope: str, section: str, path: list[str], value: object = None,
              delete: bool = False) -> None:
  """
  Write or remove one nested value through the core `settings-set` verb.

  Args:
    core_cli: The core plugin's CLI file.
    repo: The repository root.
    scope: The settings layer written, `tracked` or `local`.
    section: The settings section.
    path: The keys from the section down to the value.
    value: The value to store; unused when deleting.
    delete: Whether to remove the value instead.

  Raises:
    RuntimeError: When the core CLI cannot run, runs past its time limit, or exits non-zero.
  """
  tail = [ _DELETE_FLAG ] if delete else [ _VALUE_FLAG, json.dumps(value) ]

  # a spawn the system refuses, or a call past its time limit, is a failed core call like any other
  try:
    res = subprocess.run(
        [ sys.executable, str(core_cli), _CORE_SET, section, _SCOPE_FLAG, scope, _KEY_FLAG, _KEY_SEP.join(path),
          *tail, _CWD_FLAG, str(repo) ],
        cwd = str(repo), capture_output = True, text = True, check = False, encoding = _ENCODING,
        errors = _DECODE_ERRORS, timeout = _CORE_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{_CORE_SET} {section} timed out after {_CORE_TIMEOUT_S}s") from error
  except (OSError, ValueError) as error:
    raise RuntimeError(f"{_CORE_SET} {section} could not run: {error}") from error

  # guard: a failed core call leaves the value as it was
  if res.returncode != 0:
    raise RuntimeError(f"{_CORE_SET} {section} failed: exit={res.returncode} stderr={res.stderr.strip()[:240]} "
                       f"stdout={res.stdout.strip()[:240]}")


# waiver: parsed settings JSON, shape is not ours
def _read_layer(settings_path: Path) -> dict | None:
  """
  Read one settings layer as a JSON object.

  Args:
    settings_path: The tracked settings file or the local overlay.

  Returns:
    The parsed settings object; None when the file is absent.

  Raises:
    ValueError: When the file cannot be read, does not parse as JSON, or is not a JSON object.
  """
  # guard: an absent file holds nothing to change and is never created
  if not settings_path.is_file():
    return None

  # an unreadable or unparseable file fails the run
  try:
    settings = json.loads(settings_path.read_text(encoding = _ENCODING))
  except (OSError, ValueError) as error:
    raise ValueError(f"{settings_path} does not parse as JSON: {error}") from error

  # guard: only an object can carry the sections
  if not isinstance(settings, dict):
    raise ValueError(f"{settings_path} is not a JSON object")
  return settings


def _find_all_nested_roots(repo: Path) -> list[Path]:
  """
  List the nested projects of a checkout that keep a tracked settings file of their own.

  Args:
    repo: The repository root.

  Returns:
    The project directories, sorted; empty outside a git checkout and where git is not installed.

  Raises:
    RuntimeError: When the git listing runs past its time limit.
  """
  # a machine without git tracks no file; a listing past its time limit leaves the nested projects unknown
  try:
    res = subprocess.run(
        [ _GIT, _GIT_DIR_FLAG, str(repo), *_LS_FILES, _NESTED_PATTERN ],
        capture_output = True, text = True, check = False, encoding = _ENCODING, errors = _DECODE_ERRORS,
        timeout = _CORE_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{_GIT} {_LS_FILES[0]} timed out after {_CORE_TIMEOUT_S}s") from error
  except OSError:
    return []

  # guard: outside a git checkout nothing is tracked
  if res.returncode != 0:
    return []

  # the project is the directory two levels above its settings file
  return sorted(repo / Path(item).parent.parent for item in res.stdout.split(_NUL) if item)


def _plan_nested(repo: Path, *, stale: set[str], common_key: str) -> list[tuple[Path, list, list[str]]]:
  """
  Plan the review classes of every nested tracked settings file that still name an interpreter that is gone.

  Args:
    repo: The repository root.
    stale: The interpreter keys no expert entry of the checkout answers to any more.
    common_key: The key of the common interpreter entry.

  Returns:
    One item per settings file that changes: the nested project directory, the review classes to write and the
    `<settings file>/<class>` pairs changed, the file named relative to the repository root.

  Raises:
    RuntimeError: When the git listing runs past its time limit.
    ValueError: When a nested settings file does not parse as a JSON object.
  """
  planned: list[tuple[Path, list, list[str]]] = []

  # guard: with no interpreter gone, no nested file can name one
  if not stale:
    return planned

  # only the tracked file of a nested project is planned: the overlay beside it is the operator's own and no
  # migration step may write it
  for nested in _find_all_nested_roots(repo):
    plan: dict = { PLAN_CLASSES: None, PLAN_REPOINTED: [] }
    _plan_classes(_read_layer(nested / _SETTINGS_REL), plan, renamed = stale, common_key = common_key)
    if plan[PLAN_CLASSES] is not None:
      name = (nested / _SETTINGS_REL).relative_to(repo).as_posix()
      pairs = [ f"{name}{_KEY_SEP}{token}" for token in plan[PLAN_REPOINTED] ]
      planned.append(( nested, plan[PLAN_CLASSES], pairs ))
  return planned


# waiver: parsed plan JSON, shape checked where it is built
def _apply(core_cli: Path, repo: Path, *, scope: str, plan: dict, common_key: str) -> None:
  """
  Write the trimmed aspects and the common interpreter of one layer through the core CLI.

  Args:
    core_cli: The core plugin's CLI file.
    repo: The repository root.
    scope: The settings layer written, `tracked` or `local`.
    plan: The layer's plan.
    common_key: The key of the common interpreter entry.

  Raises:
    RuntimeError: When a core call fails.
  """
  # the trimmed aspects of every surviving entry, then the common interpreter
  for key, aspects in plan[PLAN_ASPECTS].items():
    _core_set(core_cli, repo, scope = scope, section = _EXPERTS_SECTION, path = [ key, _ASPECTS_FIELD ],
              value = aspects)
  if plan[PLAN_COMMON] is not None:
    _core_set(core_cli, repo, scope = scope, section = _EXPERTS_SECTION, path = [ common_key ],
              value = plan[PLAN_COMMON])


# waiver: parsed plan JSON, shape checked where it is built
def _apply_classes(core_cli: Path, repo: Path, *, scope: str, plan: dict) -> None:
  """
  Write the repointed review classes of one layer through the core CLI.

  Args:
    core_cli: The core plugin's CLI file.
    repo: The repository root.
    scope: The settings layer written, `tracked` or `local`.
    plan: The layer's plan.

  Raises:
    RuntimeError: When the core call fails.
  """
  # guard: a layer whose classes did not change is not written
  if plan[PLAN_CLASSES] is None:
    return
  _core_set(core_cli, repo, scope = scope, section = _REVIEW_SECTION, path = [ _CLASSES_KEY ],
            value = plan[PLAN_CLASSES])


# waiver: parsed plan JSON, shape checked where it is built
def _apply_deletes(core_cli: Path, repo: Path, *, scope: str, plan: dict) -> None:
  """
  Delete the interpreter entries of one layer that go, through the core CLI.

  Args:
    core_cli: The core plugin's CLI file.
    repo: The repository root.
    scope: The settings layer written, `tracked` or `local`.
    plan: The layer's plan.

  Raises:
    RuntimeError: When a core call fails.
  """
  for key in plan[PLAN_MERGED]:
    _core_set(core_cli, repo, scope = scope, section = _EXPERTS_SECTION, path = [ key ], delete = True)


def migrate(repo: Path, core_cli: Path | None, *, dry_run: bool = False) -> dict[str, list[str]]:
  """
  Bring the expert entries of the repository's settings to the aspects their roles compose.

  Guarantees:
    - The tracked file and the local overlay are each written through their own layer; an absent overlay is never
      created.
    - A review class in the tracked settings file of a nested project that names an interpreter no expert
      answers to names the common one, while the checkout has a common interpreter; the local overlay of a nested
      project is never read or written.
    - A run that stopped midway is finished by the next one.
    - A dry run writes nothing.
    - A second run finds nothing to do.

  Args:
    repo: The repository root.
    core_cli: The core plugin's CLI file; required unless the run is dry.
    dry_run: Report without writing.

  Returns:
    For the tracked file, `removed` (the `<expert key>/<aspect ref>` pairs), `merged` (the interpreter keys that
    went) and `repointed` (the review class tokens changed); the same three for the overlay under a `local_`
    prefix; `nested_repointed`, the `<settings file>/<class>` pairs changed in nested projects; and `leftover`
    with `local_leftover`, the interpreter entries left in place, which are information and never work.
    An absent layer reports empty lists.

  Raises:
    RuntimeError: When a write is due and no usable core CLI is given, a core call fails, or the git listing of
      nested projects runs past its time limit.
    ValueError: When a settings file does not parse as a JSON object, or the role table cannot be read.
  """

  # Contract:
  # The tracked settings file and the local overlay are each written through their own layer, and an
  # absent overlay is never created.

  # Contract:
  # In every nested project of the checkout that keeps a git-tracked settings file of its own, a review
  # class writer in that file that names an interpreter no expert of the checkout answers to names the
  # common interpreter, while the checkout has one. Nothing else in a nested file changes.

  # Contract:
  # The local overlay of a nested project is never read or written: the migration step that runs this
  # verb may write only the files it declares, and that overlay is not one of them.

  # Contract:
  # A run that stopped midway is finished by the next one: no state it can leave reports nothing to do
  # while a review class still names an entry that is gone.

  # Contract:
  # A dry run writes nothing.

  # Contract:
  # A second run right after a successful one finds nothing to do: every list of work is empty, and only
  # the `leftover` lists may repeat.

  table = role_aspects.read_table(_OWN_ROOT)
  common_key = f"{table[role_aspects.COMMON_DOMAIN_KEY]}{_ROLE_SEP}{_COMMON_ROLE}"

  # each layer is planned on its own, against the other
  tracked = _read_layer(repo / _SETTINGS_REL)
  local = _read_layer(repo / _LOCAL_REL)
  tracked_plan = compute_plan(tracked or {}, table, other = local)
  local_plan = compute_plan(local or {}, table, other = tracked, is_overlay = True)

  # Domain(experts.composition):
  # # A nested project follows the one interpreter of its checkout
  # The experts of a checkout are registered once, at its root, and every project nested in it is served by them.
  # So when the interpreters of the product classes become the one interpreter of the project, a review class of a
  # nested project that named one of them is pointed at the common one too — but only while the checkout has a
  # common interpreter, and only for a name no expert of the checkout answers to any more.

  # nested files follow only while the checkout has, or is about to have, the common interpreter
  is_served = any(_is_runnable(entry) for entry in (
      tracked_plan[PLAN_COMMON], local_plan[PLAN_COMMON], _find_entries(tracked).get(common_key),
      _find_entries(local).get(common_key) ))
  merged = set(tracked_plan[PLAN_MERGED]) | set(local_plan[PLAN_MERGED])
  alive = { key for layer in ( tracked, local ) for key, entry in _find_entries(layer).items()
            if _is_runnable(entry) } - merged
  stale = _find_all_stale(table, merged = merged, known = alive) if is_served else set()
  nested = _plan_nested(repo, stale = stale, common_key = common_key)

  # the answer carries the three lists of each root layer and the pairs of the nested files
  result = { key: tracked_plan[key] for key in _ANSWER_KEYS }
  result.update({ f"{_LOCAL_PREFIX}{key}": local_plan[key] for key in _ANSWER_KEYS })
  result[NESTED_REPOINTED] = [ pair for _root, _classes, pairs in nested for pair in pairs ]
  work = any(result.values())
  result[PLAN_LEFTOVER] = tracked_plan[PLAN_LEFTOVER]
  result[f"{_LOCAL_PREFIX}{PLAN_LEFTOVER}"] = local_plan[PLAN_LEFTOVER]

  # a dry run, or a run with nothing to change, returns the report as it stands
  if dry_run or not work:
    return result

  # guard: a write needs the core CLI
  if core_cli is None or not core_cli.is_file():
    raise RuntimeError(f"core CLI not usable: {core_cli}")

  # three passes, each over both root layers through their own scopes: the common interpreter first, the review
  # classes next, the entries that go last, so a run that stops midway never leaves a layer whose interpreter is
  # gone while the common one is not yet written anywhere
  layers = ( (_TRACKED_SCOPE, tracked_plan), (_LOCAL_SCOPE, local_plan) )
  for scope, plan in layers:
    _apply(core_cli, repo, scope = scope, plan = plan, common_key = common_key)
  for scope, plan in layers:
    _apply_classes(core_cli, repo, scope = scope, plan = plan)

  # each nested tracked file gets its review classes back as one list, through its own project
  for nested_root, classes, _pairs in nested:
    _core_set(core_cli, nested_root, scope = _TRACKED_SCOPE, section = _REVIEW_SECTION, path = [ _CLASSES_KEY ],
              value = classes)

  # the entries that go are deleted last
  for scope, plan in layers:
    _apply_deletes(core_cli, repo, scope = scope, plan = plan)
  return result


def main(argv: list[str]) -> int:
  """
  Run the `assign-aspects` command and print its result as one JSON line.

  Guarantees:
    - With `--check`, writes nothing.
    - With `--check`, exits 0 when a layer has work left and 1 when none does.
    - Any failure exits 2 under every flag, never an answer `--check` gives.

  Notes:
    - The tracked settings and the local overlay are those at the toplevel of the checkout that `--cwd`, else
      `$LAZY_REPO_ROOT`, else the working directory sits in, even inside a nested project with settings of its own:
      the expert entries are read by the daemon, which keeps them at the checkout's toplevel. The review classes of
      every nested project with a tracked settings file of its own are repointed too.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    With `--check`, 0 when work remains and 1 when none does; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the command writes nothing.

  # Contract:
  # With `--check` the command exits 0 when work remains and 1 when none does.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer
  # "nothing to do".

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-experts assign-aspects")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--core-cli", default = None)
  args = parser.parse_args(argv)

  # the core CLI to call, when the caller names one
  core_cli = Path(args.core_cli) if args.core_cli else None

  # a check runs dry against the checkout toplevel of `--cwd`, else of the daemon's env var, else of the process cwd,
  # where the daemon-read sections live; any failure exits 2
  try:
    result = migrate(experts_locator.query_repo_root(args.cwd), core_cli, dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"assign-aspects: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if any(value for key, value in result.items() if key not in _INFO_KEYS) else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
