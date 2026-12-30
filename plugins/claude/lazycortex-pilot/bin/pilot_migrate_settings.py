"""
The settings changes of this plugin's migrations.

They cover a project whose requests and upstream mirror move from the spec catalog to this plugin, and the removal of
the routine that opened the review of every new request.
"""
from __future__ import annotations

from typing import NamedTuple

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

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The two settings files of a directory.
_TRACKED_REL = Path(".claude") / "lazy.settings.json"
_LOCAL_REL = Path(".claude") / "lazy.settings.local.json"

# The sections the migration changes, in the order they are written. The old section that names the upstream sources
# goes last: until then the sources are known from one of the two places.
_EXPERTS = "experts"
_ROUTINES = "routines"
_REVIEW = "review"
_PILOT = "pilot"
_TERMS = "terms"
_SPEC = "spec"
_ORDER = ( _EXPERTS, _ROUTINES, _REVIEW, _PILOT, _TERMS, _SPEC )
# The sections the daemon reads, which stand in the settings at the root of the checkout.
_DAEMON_SECTIONS = frozenset({ _EXPERTS, _ROUTINES })

# The plugin the commands belonged to, the one they belong to now, and the command moved in the review classes.
_OLD_PLUGIN = "lazycortex-specs"
_NEW_PLUGIN = "lazycortex-pilot"
_ATTACHMENTS_VERB = "request-attachments"

# The masks of a request file and of a folder request.
_MASKS = ( f"{pilot_keys.PILOT_DIR}/requests/*.md", f"{pilot_keys.PILOT_DIR}/requests/*/*.md" )
_OLD_MASKS = ( "requests/*.md", "requests/*/*.md" )
_OLD_FOLDER = "requests/"
_NEW_FOLDER = f"{pilot_keys.PILOT_DIR}/requests/"

# The keys read or written inside the sections.
_PATHS = "paths"
_COMMAND = "command"
_NAME = "name"
_CLASS = "class"
_CLASSES = "classes"
_CONTEXTS = "context_from_verbs"
_TERMINAL = "terminal"
_UPSTREAM = "upstream"
_LINKED = "linked_documents"
_SCOPES = "scopes"
_LINK_EXCLUDE = "link_exclude"
# The review class of a request, and the separator of a product-scoped `<kind>@<key>` token.
_REQUEST_CLASS = "request"
_SCOPE_SEP = "@"

# The settings this plugin owns on each routine, by the routine's old name; a value here replaces the recorded one.
_SHIPPED: dict[str, tuple[str, dict]] = {
    "lazy-spec.request-apply": ( "lazy-pilot.request-apply", {
        "type": "md-scan", _PATHS: list(_MASKS),
        "filter": { "frontmatter": {
            "request_status": { "in": [ "draft" ], "not_in": [] },
            "review_result": { "in": [ "approved", "approved-with-concerns" ], "not_in": [] },
        } },
        _COMMAND: [ _NEW_PLUGIN, "apply-request" ],
    } ),
    "lazy-spec.upstream-tick": ( "lazy-pilot.upstream-tick", {
        "type": "schedule", _COMMAND: [ _NEW_PLUGIN, "upstream-tick" ],
    } ),
}

# The routine that opened the review of every new request, by its name in the specs plugin and by its name here.
_OLD_OPENING = "lazy-spec.request-open"
_OPENING = "lazy-pilot.request-open"

# The expert that routes a request, its shipped entry, and the experts the specs plugin routed one with.
_ROUTER = "pilot.router"
_ROUTER_ENTRY = {
    "agent": "lazycortex-pilot:lazy-pilot.router",
    "git_author": { "name": _ROUTER, "email": f"{_ROUTER}@bot.invalid" },
}
_OLD_ROUTERS = frozenset({ "spec.catalog-coordinator", "spec.asset-coordinator", "spec.coordinator" })
# The command that lists the documents linking into the spec catalog from this plugin's folder.
_LINKED_COMMAND = [ _NEW_PLUGIN, "linked-documents" ]
_LINKED_KEPT = "names another command"

# The core verb that writes one section, and how each settings file is named to it.
_SET_VERB = "settings-set"
_VERBATIM_ARG = "--verbatim"
_LOCAL_ARGS = ( "--scope", "local" )
_CWD_FLAG = "--cwd"
_LOCAL_LABEL = " (local)"
# The seconds a core call may run before it counts as failed, and how much of its error output a refusal quotes.
_CORE_TIMEOUT_S = 120
_ERROR_TAIL = 240


# ----------------------------------------------------------------------------------------
class SectionWrite(NamedTuple):
  """
  One settings section the migration writes.

  Attributes:
    root: The directory whose settings file holds the section.
    section: The section's name.
    is_local: Whether the local overlay is written, not the tracked file.
    is_known: Whether the file has the section already.
    value: The section's new content.
  """

  # The directory whose settings file holds the section
  root: Path
  # The section's name
  section: str
  # Whether the local overlay is written, not the tracked file
  is_local: bool
  # Whether the file has the section already
  is_known: bool
  # The section's new content
  value: dict


# ----------------------------------------------------------------------------------------
class SettingsPlan(NamedTuple):
  """
  Everything the migration changes in the settings of one project.

  Attributes:
    writes: The sections to write, in the order they are written.
    kept: The settings left as the operator has them, each with the reason.
  """

  # The sections to write, in the order they are written
  writes: list[SectionWrite]
  # The settings left as the operator has them, each with the reason
  kept: list[tuple[str, str]]


  def labels(self, settings_root: Path, checkout: Path) -> list[str]:
    """
    Name the changed sections for the operator.

    Args:
      settings_root: The settings root of the project.
      checkout: The root of its checkout.

    Returns:
      Each section's name, marked when it stands in a local overlay, and followed by the directory when that is
      another checkout's.
    """
    # a section of the project's own files needs no directory beside its name
    home = ( settings_root, checkout )
    return [ f"{item.section}{_LOCAL_LABEL if item.is_local else ''}{'' if item.root in home else f' {item.root}'}"
             for item in self.writes ]


def plan(settings_root: Path, checkout: Path, other_checkout: Path | None) -> SettingsPlan:
  """
  Work out what the settings of a project become, writing nothing.

  Guarantees:
    - Every settings file is read before the answer is given, so a broken one stops the migration with nothing
      written.
    - The tracked settings of the daemon's other checkout are never among the writes.
    - A settings file that does not exist is never among the writes.

  Args:
    settings_root: The settings root of the project, resolved.
    checkout: The root of the project's checkout, resolved.
    other_checkout: Another checkout on this host the project's daemon runs from; None when there is none.

  Returns:
    The sections that change and the settings left alone.

  Raises:
    pilot_paths.SettingsError: When a settings file does not read as a JSON object.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """

  # Contract:
  # Every settings file MUST be read before the answer is given, so a broken one stops the migration with nothing
  # written.

  # Contract:
  # The tracked settings of the daemon's other checkout are NEVER among the writes: a tracked write dirties the
  # daemon's tree and halts it, and the change reaches it through git. A settings file that does not exist is never
  # among the writes either.

  prefix = settings_root.relative_to(checkout).as_posix()
  vault = pilot_paths.spec_content_root(settings_root).relative_to(settings_root).as_posix()
  move = _Transform(vault = vault, prefix = "" if prefix == "." else f"{prefix}/")

  # the settings left alone are known only once every layer has been worked out
  return SettingsPlan(_plan_layers(settings_root, checkout, other_checkout, move), move.kept)


def plan_opening_removal(settings_root: Path, checkout: Path, other_checkout: Path | None) -> SettingsPlan:
  """
  Work out what the settings of a project become without the routine that opened reviews, writing nothing.

  Guarantees:
    - Every settings file is read before the answer is given, so a broken one stops the migration with nothing
      written.
    - The tracked settings of the daemon's other checkout are never among the writes.
    - A settings file that does not exist is never among the writes.

  Args:
    settings_root: The settings root of the project, resolved.
    checkout: The root of the project's checkout, resolved.
    other_checkout: Another checkout on this host the project's daemon runs from; None when there is none.

  Returns:
    The sections that change, with nothing reported as left for the operator.

  Raises:
    pilot_paths.SettingsError: When a settings file does not read as a JSON object.
  """

  # Contract:
  # Every settings file MUST be read before the answer is given, so a broken one stops the migration with nothing
  # written.

  # Contract:
  # The tracked settings of the daemon's other checkout are NEVER among the writes: a tracked write dirties the
  # daemon's tree and halts it, and the change reaches it through git. A settings file that does not exist is never
  # among the writes either.

  return SettingsPlan(_plan_layers(settings_root, checkout, other_checkout, _OpeningRemoval()), [])


def _plan_layers(settings_root: Path, checkout: Path, other_checkout: Path | None,
                 move: _Transform | _OpeningRemoval) -> list[SectionWrite]:
  """
  Work out the changes of every layer of settings a migration may write.

  Args:
    settings_root: The settings root of the project.
    checkout: The root of the project's checkout.
    other_checkout: Another checkout on this host the project's daemon runs from; None when there is none.
    move: The transformation.

  Returns:
    The changed sections in the order they are written.

  Raises:
    pilot_paths.SettingsError: When a settings file does not read as a JSON object.
  """
  # the tracked file first, then the overlay beside it
  writes = _plan_layer(settings_root, checkout, is_local = False, move = move)
  writes += _plan_layer(settings_root, checkout, is_local = True, move = move)

  # then the overlay the daemon reads elsewhere, whose tracked file gets the change through git
  if other_checkout is not None:
    home = other_checkout / settings_root.relative_to(checkout)
    writes += _plan_layer(home, other_checkout, is_local = True, move = move)
  return writes


def _plan_layer(home: Path, checkout: Path, *, is_local: bool,
                move: _Transform | _OpeningRemoval) -> list[SectionWrite]:
  """
  Work out the changes of one layer of settings.

  Args:
    home: The directory whose settings hold the sections the daemon does not read.
    checkout: The directory whose settings hold the sections it reads.
    is_local: Whether the layer is the local overlay.
    move: The transformation.

  Returns:
    The changed sections in the order they are written.

  Raises:
    pilot_paths.SettingsError: When a settings file does not read as a JSON object.
  """
  # each section from the file it stands in
  rel = _LOCAL_REL if is_local else _TRACKED_REL
  files = { root: pilot_paths.read_settings(root / rel) if (root / rel).is_file() else None
            for root in dict.fromkeys(( home, checkout )) }
  homes = { section: checkout if section in _DAEMON_SECTIONS else home for section in _ORDER }
  before = { section: found for section in _ORDER
             if isinstance(found := ( files[homes[section]] or {} ).get(section), dict) }

  # a section is written when it changed, and only into a file that exists
  after = move.apply(copy.deepcopy(before), is_local = is_local)
  return [
      SectionWrite(homes[section], section, is_local, section in before, after[section]) for section in _ORDER
      if section in after and after[section] != before.get(section) and files[homes[section]] is not None
  ]


# ----------------------------------------------------------------------------------------
class _Transform:
  """
  The change of names and places, applied to one layer of settings at a time.

  Attributes:
    kept: The settings left as the operator has them, each with the reason; grows as layers are changed.
  """

  def __init__(self, *, vault: str, prefix: str) -> None:
    """
    Keep the places the settings name.

    Args:
      vault: The spec content root, relative to the settings root.
      prefix: The settings root, relative to the checkout and ended by a slash; empty when they are one.
    """
    # what an old mask or glob starts with, and what every routine mask is written after
    self._old_folders = ( f"{vault}/{_OLD_FOLDER}", _OLD_FOLDER )
    self._old_masks = frozenset( f"{start}{mask}" for mask in _OLD_MASKS for start in ( "", f"{vault}/" ) )
    self._prefix = prefix

    # the settings left as the operator has them
    self.kept: list[tuple[str, str]] = []


  def apply(self, sections: dict[str, dict], *, is_local: bool) -> dict[str, dict]:
    """
    Change one layer of settings.

    Notes:
      - A setting left as the operator has it is added to `kept`.

    Args:
      sections: The layer's sections by name, changed in place.
      is_local: Whether the layer is a local overlay, which holds only what differs from the tracked file.

    Returns:
      The sections, with the ones the change adds.
    """

    # Domain(pilot.requests):
    # # What the settings of a migrated project keep
    # When requests and upstream sources change their owner, the project's settings follow. A schedule keeps its
    # place in the list and everything the operator has tuned in it: how often it runs, its priority, its time
    # limit. What the plugin itself decides, namely which files it watches and which command it runs, is replaced.
    # When the new schedule was already set up beside the old one, the two become one and the operator's tuning
    # stays. A reviewer the operator chose for the routing of requests stays too; only the former owner's reviewer
    # is replaced. The shared settings and the ones kept on one machine are changed each on its own, so a personal
    # choice never reaches the shared file.
    # The schedule that put every new request under review is the exception. It is removed together with the
    # operator's tuning of it, and nothing takes its place. A project whose requests had already changed their owner
    # loses that schedule too, and keeps every other schedule as it was.

    if _ROUTINES in sections:
      sections[_ROUTINES] = self._routines(sections[_ROUTINES], is_local = is_local)
    if isinstance(classes := sections.get(_REVIEW, {}).get(_CLASSES), list):
      sections[_REVIEW][_CLASSES] = [ self._review_class(entry) for entry in classes ]
      self._ensure_router(sections, is_local = is_local)
    for scope in _objects(sections.get(_TERMS, {}).get(_SCOPES)):
      if isinstance(globs := scope.get(_LINK_EXCLUDE), list):
        scope[_LINK_EXCLUDE] = list(dict.fromkeys(self._glob(glob) for glob in globs))
    self._upstream(sections)
    self._linked_documents(sections, is_local = is_local)
    return sections


  def _routines(self, routines: dict, *, is_local: bool) -> dict:
    """
    Rename the apply and upstream routines where they stand, and drop the specs plugin's one that opened reviews.

    Args:
      routines: The routines by name.
      is_local: Whether they stand in a local overlay.

    Returns:
      The routines, each renamed one in the old one's place.
    """
    seeded = { new for old, ( new, _shape ) in _SHIPPED.items() if old in routines }
    renamed: dict = {}
    for name, entry in routines.items():
      # guard: an entry install added beside the old one is folded into the old one's place, and the routine that
      # opened reviews has no successor
      if name in seeded or name == _OLD_OPENING:
        continue

      # any other routine stays as it is
      if name not in _SHIPPED:
        renamed[name] = entry
        continue
      new, shape = _SHIPPED[name]

      # an overlay names only what it changes, so nothing it does not name is added to it
      if isinstance(entry, dict):
        shipped = { key: value for key, value in copy.deepcopy(shape).items() if not is_local or key in entry }
        if _PATHS in shipped:
          shipped[_PATHS] = [ f"{self._prefix}{mask}" for mask in shipped[_PATHS] ]
        renamed[new] = { **entry, **shipped }
      else:
        renamed[new] = routines.get(new, entry)
    return renamed


  # waiver: `entry` is one item of operator-edited JSON and may be any JSON value; the body narrows it
  def _review_class(self, entry: object) -> object:
    """
    Give one review class the new masks, the new router and the new attachments command.

    Args:
      entry: One item of the classes list, changed in place.

    Returns:
      The entry; a value that is no review class comes back as it is.
    """
    # guard: only an object is a review class
    if not isinstance(entry, dict):
      return entry

    # the attachments command changes in every class that reads requests
    for context in _objects(entry.get(_CONTEXTS)):
      command = context.get(_COMMAND)
      if isinstance(command, list) and command[:2] == [ _OLD_PLUGIN, _ATTACHMENTS_VERB ]:
        context[_COMMAND] = [ _NEW_PLUGIN, *command[1:] ]

    # guard: masks and routing belong to the class of requests alone
    if str(entry.get(_CLASS, "")).split(_SCOPE_SEP, 1)[0] != _REQUEST_CLASS:
      return entry

    # the new masks stand where the first old one stood, the operator's own ones around them
    if isinstance(paths := entry.get(_PATHS), list) and any(self._is_old_mask(mask) for mask in paths):
      first = next(index for index, mask in enumerate(paths) if self._is_old_mask(mask))
      rest = [ mask for mask in paths[first:] if not self._is_old_mask(mask) and mask not in _MASKS ]
      entry[_PATHS] = [ *( mask for mask in paths[:first] if mask not in _MASKS ), *_MASKS, *rest ]

    # an expert the operator put in the routing slot stays
    experts = entry.get(_EXPERTS)
    for writer in _objects(experts.get(_TERMINAL) if isinstance(experts, dict) else None):
      if writer.get(_NAME) in _OLD_ROUTERS:
        writer[_NAME] = _ROUTER
    return entry


  # waiver: `mask` is one item of operator-edited JSON and may be any JSON value; the body narrows it
  def _is_old_mask(self, mask: object) -> bool:
    """
    Tell whether a class mask is one the specs plugin installed.

    Args:
      mask: One item of the class's paths.

    Returns:
      True for a mask of the old requests folder.
    """
    return isinstance(mask, str) and mask in self._old_masks


  # waiver: `glob` is one item of operator-edited JSON and may be any JSON value; the body narrows it
  def _glob(self, glob: object) -> object:
    """
    Move one glob of the old requests folder to the new one.

    Args:
      glob: One item of a terms scope's list.

    Returns:
      The new glob; any other value as it is.
    """
    # guard: only text can name a folder
    if not isinstance(glob, str):
      return glob
    old = next(( folder for folder in self._old_folders if glob.startswith(folder) ), None)
    return glob if old is None else f"{_NEW_FOLDER}{glob.removeprefix(old)}"


  @staticmethod
  def _ensure_router(sections: dict[str, dict], *, is_local: bool) -> None:
    """
    Register the router when the tracked review classes name it and nobody has.

    Args:
      sections: The layer's sections by name, changed in place.
      is_local: Whether the layer is a local overlay, which never needs the entry.
    """
    # guard: the shared settings alone carry the shipped expert
    if is_local or _ROUTER in sections.get(_EXPERTS, {}):
      return

    # the class of requests names it as one of the writers that close a review
    classes = [ entry for entry in _objects(sections[_REVIEW][_CLASSES]) if isinstance(entry.get(_EXPERTS), dict) ]
    if any(writer.get(_NAME) == _ROUTER for entry in classes for writer in _objects(entry[_EXPERTS].get(_TERMINAL))):
      sections.setdefault(_EXPERTS, {})[_ROUTER] = copy.deepcopy(_ROUTER_ENTRY)


  @staticmethod
  def _upstream(sections: dict[str, dict]) -> None:
    """
    Move the upstream sources to this plugin's section.

    Args:
      sections: The layer's sections by name, changed in place.
    """
    # guard: no source was ever configured here
    if _UPSTREAM not in ( spec := sections.get(_SPEC, {}) ) or not isinstance(spec[_UPSTREAM], dict):
      return
    old = spec.pop(_UPSTREAM)

    # what the new place already says about a source or a limit wins
    current = sections.get(_PILOT, {}).get(_UPSTREAM)
    if old:
      sections.setdefault(_PILOT, {})[_UPSTREAM] = { **old, **( current if isinstance(current, dict) else {} ) }


  def _linked_documents(self, sections: dict[str, dict], *, is_local: bool) -> None:
    """
    Name the command that lists this plugin's documents to the specs plugin.

    Notes:
      - Another command already in the slot stays and is added to `kept`.

    Args:
      sections: The layer's sections by name, changed in place.
      is_local: Whether the layer is a local overlay, which never needs the setting.
    """
    # guard: a project without a spec catalog has nobody to ask for the list
    if is_local or _SPEC not in sections:
      return

    # another command in the slot is the operator's
    if sections[_SPEC].setdefault(_LINKED, list(_LINKED_COMMAND)) != _LINKED_COMMAND:
      self.kept.append(( f"{_TRACKED_REL.as_posix()}: {_SPEC}.{_LINKED}", _LINKED_KEPT ))


# ----------------------------------------------------------------------------------------
class _OpeningRemoval:
  """
  The removal of the routine that opened reviews, applied to one layer of settings at a time.
  """

  @staticmethod
  def apply(sections: dict[str, dict], *, is_local: bool) -> dict[str, dict]:
    """
    Take the routine out of one layer of settings.

    Args:
      sections: The layer's sections by name, changed in place.
      is_local: Whether the layer is a local overlay, which loses the routine as the tracked file does.

    Returns:
      The sections.
    """
    del is_local

    # every other routine keeps its place and its values
    sections.get(_ROUTINES, {}).pop(_OPENING, None)
    return sections


# waiver: `value` is any node of operator-edited JSON; the body narrows it
def _objects(value: object) -> list[dict]:
  """
  List the objects a JSON list or object holds.

  Args:
    value: The list or object.

  Returns:
    Its object members; empty for any other value.
  """
  # guard: only a list or an object has members
  if not isinstance(value, ( list, dict )):
    return []
  return [ item for item in ( value.values() if isinstance(value, dict) else value ) if isinstance(item, dict) ]


def write(plan_: SettingsPlan) -> None:
  """
  Write the planned sections through the core plugin.

  Args:
    plan_: The plan.

  Raises:
    RuntimeError: When a core call fails; the sections before it are written already.
  """
  # each call writes one section and leaves the rest of the file alone
  for item in plan_.writes:
    scope = _LOCAL_ARGS if item.is_local else ( _VERBATIM_ARG, ) if item.is_known else ()
    call_core(item.root, _SET_VERB, item.section, *scope, payload = json.dumps(item.value, ensure_ascii = False))


def call_core(root: Path, verb: str, *args: str, payload: str = "") -> str:
  """
  Run one verb of the core CLI against a checkout.

  Args:
    root: The directory the verb acts on.
    verb: The core verb.
    *args: The verb's arguments.
    payload: The text handed to the verb on standard input.

  Returns:
    What the verb printed on standard output.

  Raises:
    RuntimeError: When the core CLI cannot be found or started, runs past its time limit, or exits non-zero.
  """
  # a spawn the system refuses, or a call that runs past its time limit, is a failed core call like any other
  try:
    done = subprocess.run(
        [ sys.executable, str(pilot_paths.resolve_core_cli(root)), verb, *args, _CWD_FLAG, str(root) ],
        input = payload, cwd = str(root), capture_output = True, text = True, check = False,
        # waiver: stdlib encoding name, not a domain constant
        encoding = "utf-8", errors = pilot_keys.DECODE_ERRORS, timeout = _CORE_TIMEOUT_S,
    )
  except subprocess.TimeoutExpired as error:
    raise RuntimeError(f"{verb} timed out after {_CORE_TIMEOUT_S}s") from error
  except OSError as error:
    raise RuntimeError(f"{verb} could not run: {error}") from error

  # guard: a failed core call stops the run
  if done.returncode != 0:
    tail = ( done.stderr or done.stdout ).strip()[-_ERROR_TAIL:]
    raise RuntimeError(f"{verb} {' '.join(args)} failed: exit={done.returncode} {tail}")
  return done.stdout
