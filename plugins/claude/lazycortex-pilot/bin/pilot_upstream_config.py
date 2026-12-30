"""
The configured upstream sources and the places their mirror takes in the project.
"""
from __future__ import annotations

import os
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
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_keys import (  # noqa: E402
    UpstreamRole, UpstreamSetting, UnitDir,
)


# The settings sections holding the sources: this plugin's own, and the one they stood in before they moved to this
# plugin.
_PILOT_SECTION = "pilot"
_LEGACY_SECTION = "spec"
_UPSTREAM_SECTION = "upstream"

# The keys of the section that name no source.
_RESERVED_KEYS = frozenset({
    UpstreamSetting.MAX_UNITS, UpstreamSetting.MAX_TEXT_BYTES, UpstreamSetting.FETCH_FAILURE_THRESHOLD,
})

# The mirror's folder under a settings root, and the one it had before it moved to this plugin.
_MIRROR_REL = Path(pilot_keys.PILOT_DIR) / "upstream"
_LEGACY_MIRROR_REL = Path("upstream")


def load_config(repo: Path) -> dict:
  """
  Read the configured upstream sources and their limits.

  Args:
    repo: The settings root.

  Returns:
    The sources by key beside the limit keys, or `{}` when nothing is configured, or when the settings file cannot be
    read, is not UTF-8 text, is not valid JSON or is not a JSON object.
  """

  # Domain(pilot.upstream):
  # # Sources of a project that has not been migrated yet
  # The sources used to be configured in the settings of the spec catalog and their mirror used to lie at the root of
  # the project. Until a project is migrated, sources found in either settings place count, so none is left waiting
  # for the migration. A source named in both places is one source, and what the new place says about it wins, so it
  # is never worked on twice.

  return { **_read_upstream(repo, _LEGACY_SECTION), **_read_upstream(repo, _PILOT_SECTION) }


def _read_upstream(repo: Path, section: str) -> dict:
  """
  Read the upstream part of one settings section.

  Args:
    repo: The settings root.
    section: The section's name.

  Returns:
    The part as it stands, or `{}` when it is absent or not a mapping, or the settings do not read as an object.
  """
  # settings that cannot be read or do not parse configure nothing here; the verbs refuse them before they start
  try:
    upstream = pilot_paths.read_section(repo, section).get(_UPSTREAM_SECTION)
  except pilot_paths.SettingsError:
    return {}
  return upstream if isinstance(upstream, dict) else {}


def is_mount_configured(cfg: dict, unit: str) -> bool:
  """
  Tell whether a unit's source and mount are still configured.

  Args:
    cfg: The configured sources.
    unit: The unit as `<source key>/<mount>/<unit path>`.

  Returns:
    True when the settings hold the mount the unit belongs to.
  """
  return any(unit.startswith(f"{repo_key}/{mount}/") for repo_key in source_keys(cfg)
             for mount in mount_source_paths(cfg[repo_key]))


def source_keys(cfg: dict) -> list[str]:
  """
  List configured `<repo-key>` entries, in deterministic order.

  Args:
    cfg: Parsed `pilot.upstream` section.

  Returns:
    Sorted repo-key names, skipping the reserved limit keys.
  """
  return sorted(k for k, v in cfg.items() if k not in _RESERVED_KEYS and isinstance(v, dict))


def mount_source_paths(cfg: dict) -> dict[str, str]:
  """
  Map every configured mount name to its `source_path`.

  Args:
    cfg: One source's config record.

  Returns:
    `{mount_name: source_path}`.
  """
  mounts = cfg.get(UpstreamSetting.MOUNTS) or {}
  return { name: rec.get(UpstreamSetting.SOURCE_PATH, "") for name, rec in mounts.items() if isinstance(rec, dict) }


def mirror_dirs(repo: Path) -> list[Path]:
  """
  Name the folders a mirror may lie in.

  Args:
    repo: The settings root.

  Returns:
    The mirror's folder, then the one it had before it moved to this plugin; neither need exist.
  """
  return [ repo / _MIRROR_REL, repo / _LEGACY_MIRROR_REL ]


def _folder_note(folder: Path) -> Path:
  """
  Name the note a folder of the mirror carries.

  Args:
    folder: The folder.

  Returns:
    The markdown file inside it that has the folder's own name.
  """
  return folder / f"{folder.name}{pilot_keys.MD_SUFFIX}"


def is_source_dir(folder: Path) -> bool:
  """
  Tell whether a folder is a source's own folder in a mirror.

  Args:
    folder: The folder to judge.

  Returns:
    True when its folder-note carries the source role.

  Raises:
    OSError: When the note cannot be read.
    UnicodeDecodeError: When the note is not UTF-8 text.
  """
  note = _folder_note(folder)

  # guard: a folder without its own note was never a source of the mirror
  if not note.is_file():
    return False
  return pilot_frontmatter.parse(pilot_paths.read_text(note))[0].get(pilot_keys.DocKey.ROLE) == UpstreamRole.SOURCE


def is_mirror_dir(repo: Path, folder: Path) -> bool:
  """
  Tell whether a folder in one of the places a mirror may lie in belongs to the mirror.

  Args:
    repo: The settings root.
    folder: A folder directly in one of the places a mirror may lie in.

  Returns:
    True for every folder in the mirror's own place. In the former place only while the project's settings still name
    sources there, or when the folder carries a source's note; any other folder there is the project's own.

  Raises:
    OSError: When the folder's note cannot be read.
    UnicodeDecodeError: When the folder's note is not UTF-8 text.
  """
  if folder.parent == repo / _MIRROR_REL:
    return True
  return bool(_read_upstream(repo, _LEGACY_SECTION)) or is_source_dir(folder)


def source_dir_of(repo: Path, repo_key: str) -> Path:
  """
  Resolve the folder a source's own note lies in, and new units of the source go to.

  Args:
    repo: The settings root.
    repo_key: The source's key.

  Returns:
    The source's folder in the former place while its note lies only there, else the one in the mirror's own place.

  Raises:
    OSError: When a note in the former place cannot be read.
    UnicodeDecodeError: When a note in the former place is not UTF-8 text.
  """
  home, legacy = ( root / repo_key for root in mirror_dirs(repo) )
  return legacy if not _folder_note(home).is_file() and is_source_dir(legacy) else home


def unit_dir_of(repo: Path, repo_key: str, mount: str, unit_path: str) -> Path:
  """
  Resolve one unit's own directory.

  Guarantees:
    - A unit that has landed is answered where its note lies, and one unit is answered in one place only, so an
      interrupted migration never leaves a unit worked on twice or not at all.

  Args:
    repo: The settings root.
    repo_key: The source's key.
    mount: The mount name.
    unit_path: Unit path, relative to the mount's `source_path`.

  Returns:
    `<mount>/<unit_path>` in the folder of the source that holds the unit's note, the mirror's own place
    first; beside the source's own note when the unit has none yet.

  Raises:
    OSError: When a note in the former place cannot be read.
    UnicodeDecodeError: When the source's note in the former place is not UTF-8 text.
  """

  # Domain(pilot.upstream):
  # # Where a unit lies before and after the migration
  # The mirror used to lie at the root of the project and now has a folder of its own. A unit is always worked on
  # where its note lies, so a project that has not been migrated yet, or one whose migration stopped halfway, loses
  # nothing: no unit lands a second time, no status is forgotten and no unit waits. A unit seen for the first time
  # goes beside the other units of its source.

  # Contract:
  # A unit that has landed is answered where its note lies, and one unit is answered in one place only, so an
  # interrupted migration never leaves a unit worked on twice or not at all.

  for root in mirror_dirs(repo):
    unit_dir = root / repo_key / mount / unit_path
    if _folder_note(unit_dir).is_file():
      return unit_dir
  return source_dir_of(repo, repo_key) / mount / unit_path


def find_landed_units(repo: Path, repo_key: str, mount: str) -> set[str]:
  """
  Enumerate the units of one mount that landed in an earlier tick, wherever the mirror lies.

  Args:
    repo: The settings root.
    repo_key: The source's key.
    mount: The mount name.

  Returns:
    The paths of the units whose folder-note exists, relative to the mount; a folder-note among a unit's mirrored
    files is no unit.
  """
  found: set[str] = set()
  for root in mirror_dirs(repo):
    base = root / repo_key / mount
    for current, dirs, files in os.walk(base):
      unit_dir = Path(current)

      # only a folder below the mount carrying its own note is a unit, and what is mirrored inside it is foreign text
      if unit_dir != base and _folder_note(unit_dir).name in files:
        found.add(unit_dir.relative_to(base).as_posix())
        dirs[:] = [ name for name in dirs if name not in ( UnitDir.SOURCE, UnitDir.PROCESSED ) ]
  return found


def source_note_path(repo: Path, repo_key: str) -> Path:
  """
  Resolve one configured source's own folder-note.

  Args:
    repo: The settings root.
    repo_key: The source's key.

  Returns:
    `<repo-key>/<repo-key>.md` in the place the source lies in.

  Raises:
    OSError: When a note in the former place cannot be read.
    UnicodeDecodeError: When a note in the former place is not UTF-8 text.
  """
  return _folder_note(source_dir_of(repo, repo_key))


def root_note_path(repo: Path) -> Path:
  """
  Resolve the root folder-note of the mirror.

  Args:
    repo: The settings root.

  Returns:
    `upstream.md` in the mirror's own place, or in the former one while a source still lies there and the
    mirror's own place has no such note.

  Raises:
    OSError: When a note in the former place cannot be read.
    UnicodeDecodeError: When a note in the former place is not UTF-8 text.
  """
  home, legacy = ( _folder_note(root) for root in mirror_dirs(repo) )
  in_former_place = any(
      source_dir_of(repo, repo_key).parent == legacy.parent for repo_key in source_keys(load_config(repo))
  )
  return legacy if in_former_place and not home.is_file() else home
