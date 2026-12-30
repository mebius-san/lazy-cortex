"""
Routine type taxonomy + per-type schema validation for lazy-core.runtime.

Each entry under the `routines` section may carry an optional `type`
field. Default is `subprocess` (current behavior, unchanged). Allowed values:
`subprocess`, `inbox`, `schedule`, `git`, `md-scan`.

Validation is closed-set strict: unknown types or unknown fields raise
RoutineConfigError. Every type accepts EITHER `command` OR `expert` + `request`,
not both, not neither — enforced uniformly via `_validate_command_or_expert`.
"""
from __future__ import annotations

from typing import overload

import fnmatch
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path, PurePath
from string import Formatter

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import cron  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import expert_runtime  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import external_dirs  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import frontmatter_parser  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import inbox_items  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import incident_closers  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import job_parallel  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import routine_commands  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import repo_walk  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import routine_conditions  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import settings_cli  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import spawn_teardown  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_checkout_toplevel  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_section, load_tracked_section, save_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  BOT_EMAIL_DOMAIN, DEFAULT_TIMEOUT_SEC, PUMP_ROUTINE, ROUTINE_PROTOCOLS_ENV, ROUTINE_PROTOCOLS_SEP, EnvVar,
  JobCollectKey, JobConfigKey, JobErrorCategory, JobStatus, ParallelKey, RoutineKey, SettingsFile, SettingsKey,
  StateKey, TickResultKey,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Sequence


VALID_TYPES = { "subprocess", "inbox", "schedule", "git", "md-scan" }

# (routine name, flag) pairs whose retired-key warning already went out this process — the
# registry is re-validated every daemon iteration, so the warning must not repeat per pass
# waiver: module-level mutable state, one per process by design — it must outlive every validation pass of the daemon
_RETIRED_FLAGS_WARNED: set[tuple[str, str]] = set()
# Stderr warning for a retired routine key, filled with the routine name and the flag
RETIRED_FLAG_WARNING_TEMPLATE = (
  "routine '{name}': '{flag}' is retired and ignored — remove it "
  "(lazy-core.doctor offers the prune)\n"
)

# How long a transient-error inbox bundle stays parked before it is retired for a retry —
# matches the doctor's dead-job takeover threshold so both retry paths age out together
TRANSIENT_RETRY_AGE_SEC = 3600.0

# Default window a deferred inbox bundle stays parked before its input is re-dispatched.
# A deferral waits on the world changing by hand (an operator creating the record the
# import needs), so the default is a day rather than the transient path's hour; a routine
# overrides it with `deferred_retry_sec`.
DEFERRED_RETRY_AGE_SEC = 86400.0

# The inbox steps a failed tick names in its fixed error text: running the consumer, dispatching the job
_INBOX_CONSUMER_STEP = "consumer"
_INBOX_DISPATCH_STEP = "job dispatch"
# The fixed error text of a tick whose inbox bookkeeping could not be written
_INBOX_STATE_FAILED = "inbox: state write failed"
# The fault reason of an item whose move into quarantine failed
_QUARANTINE_MOVE_FAILED = "quarantine move failed"
# The fault reason of a duplicate whose move into the duplicates subfolder failed
_DUPLICATE_MOVE_FAILED = "duplicate move failed"


VALID_GIT_WATCH = {
  "new_commits", "new_files", "changed_files", "deleted_files", "renamed_files",
}

# The repository-relative trees the runtime writes and commits on its own behalf
RUNTIME_WRITTEN_TREES = ( ".memory", ".state" )

# The per-routine opt-out from the subtraction above
# waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
WATCH_RUNTIME_TREES_KEY = "watch_runtime_trees"

# The per-routine opt-in that drops renames from the file-level watches instead of splitting them
# waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
PAIR_RENAMES_KEY = "pair_renames"

# The per-routine opt-out from the md-scan change gate
# waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
CHANGE_GATE_KEY = "change_gate"

# The per-routine unit-of-work mode of a file-level git watch
# waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
GROUP_KEY = "group"

# The three named `group` modes; a list value names directory globs instead
GROUP_ALL = "all"
GROUP_FILE = "file"
GROUP_DIR = "dir"

# The `dir` a whole-tick unit carries: the repository root
GROUP_ROOT_DIR = "."

# The retired directory-glob key — named in the migration error, rewritten by `routine-migrate`
LEGACY_GROUP_GLOBS_KEY = "group_globs"

# The stdout key a command worker names its unhandled paths under, narrowing the retry unit
FAILED_PATHS_KEY = "failed_paths"

# The commit-message trailer that hides a commit from every git watch: `Lazy-Watch: skip`
SKIP_TRAILER_KEY = "Lazy-Watch"
SKIP_TRAILER_VALUE = "skip"

# The opening of git's trailer placeholder, which a git older than 2.22 prints as written instead of expanding it
_TRAILER_PLACEHOLDER = "%(trailers"
# One commit record of a message listing: its id, a NUL, the whole message, a record separator
_MESSAGE_LOG_FORMAT = "--format=%H%x00%B%x1e"
_RECORD_SEP = "\x1e"
_FIELD_SEP = "\x00"
# A paragraph break of a commit message, and one trailer line of its closing paragraph: a key, a colon, the value
_PARAGRAPH_BREAK_RE = re.compile(r"\n[ \t]*\n")
_TRAILER_LINE_RE = re.compile(r"^([A-Za-z0-9-]+)[ \t]*:[ \t]*(.*)$")
_CONTINUATION = ( " ", "\t" )

# Maps a file-level diff status to the `git log --no-renames --diff-filter=` flag that finds its
# last-changing commit; a rename item ("R") widens to the union of add/modify/delete, since with
# rename detection off its new path was added, modified or deleted, never renamed
_DIFF_FILTER_FLAGS = { "A": "A", "M": "M", "D": "D", "R": "AMD" }

# A `git diff --name-status -z` listing: NUL-separated fields, each path printed as written (never quoted);
# a rename or copy record carries two paths after its status, every other record one
_NUL = "\0"
_TWO_PATH_STATUSES = ( "R", "C" )

# The per-path pathspec magic that makes git take one path as written, never as a pattern
_LITERAL_MAGIC = ":(literal)"

# Per-type schemas. `command`, `expert`, `request` are all optional in every
# type — the EITHER/OR invariant is enforced separately by
# `_validate_command_or_expert`. Type-specific required fields (cron, branch,
# inbox_dir, paths, …) live in `required`; type-specific optional knobs
# (timeout_sec, path_filter, remote, …) live in `optional`.
SCHEMAS = {
  "subprocess": {
    "required": { "interval_sec" },
    "optional": { "command", "expert", "request", "timeout_sec" },
  },
  "inbox": {
    "required": { "inbox_dir", "interval_sec" },
    "optional": {
      "command", "expert", "request", "timeout_sec", "filter", "deferred_retry_sec", "folder_glob",
    },
  },
  "schedule": {
    "required": { "cron" },
    "optional": { "command", "expert", "request", "timeout_sec" },
  },
  "git": {
    "required": { "branch", "watch", "interval_sec" },
    "optional": {
      "command", "expert", "request", "timeout_sec",
      "repo_dir", "remote", "path_filter", "filter",
      WATCH_RUNTIME_TREES_KEY, PAIR_RENAMES_KEY, GROUP_KEY,
    },
  },
  "md-scan": {
    "required": { "paths", "interval_sec" },
    "optional": {
      "command", "expert", "request", "timeout_sec", "filter",
      JobConfigKey.CAN_COMMIT_IN_REPO, CHANGE_GATE_KEY,
    },
  },
}

COMMON_ALLOWED = {
  "type", "protocol", "protocols", "priority", "ignore_halt", "isolate", "allow_merge",
  RoutineKey.HOOKS_ENABLED, RoutineKey.GIT_AUTHOR, RoutineKey.PARALLEL,
  RoutineKey.PROVIDER, RoutineKey.MODEL, RoutineKey.RUN_WHEN,
}

# The item variables of a git watch that hold a path from the root of the watched repository
_WATCHED_PATH_VARIABLES = { "path", "paths", "old_path", "old_paths", "new_path", "dir" }

# Environment variable that tells a routine's subprocess how long the daemon waits for it, in
# seconds, so a worker over a large batch can stop early and report the rest for retry.
ROUTINE_TIMEOUT_ENV = "LAZY_ROUTINE_TIMEOUT_SEC"

# The note of a tick that queued nothing because the routine's conditions did not hold
_CONDITIONS_NOTE = f"no rule of {RoutineKey.RUN_WHEN} holds"

# How much of a worker's stderr tail, or of a spawn fault's text, a git watch keeps in the reason it
# stores with a failed item in `state.json`.
_REASON_MAX_CHARS = 300

# What a git watch reports for stored retry items its current request template can no longer render:
# the tick result's error text, and the stderr line, each filled with the number of items dropped.
STALE_ITEMS_DROPPED_TEMPLATE = "{count} stored retry item(s) dropped — the request template no longer renders them"
STALE_ITEMS_WARNING_TEMPLATE = (
  "routine '{name}': dropped {count} stored retry item(s) the current request template cannot render\n"
)

# How much of a consumer's stderr tail one entry of a tick result's `errors` list keeps, and how many
# entries that list carries; `errors_count` beside it always holds the full number of failed files.
_STDERR_TAIL_CHARS = 500
_ERRORS_REPORTED_MAX = 10

# The fixed detail a git watch puts after `command_dispatch_failed` in a tick result's `error` when a
# worker spawn raised; the text of the exception goes under the result's `errors` instead.
_SPAWN_FAULT_ERROR_TEXT = "a worker spawn raised — that item and every item not yet attempted are owed next tick"

# Seconds a routine's command worker that outlived its timeout is given, after SIGTERM, to finish the write it is in
# and exit on its own before it is killed. A worker outlives its timeout mostly on a starved host, where one commit
# takes many seconds, and a worker with nothing to finish exits at once, so the long wait costs nothing.
_WORKER_TERM_GRACE_SEC = 60

# Seconds between two looks at whether a worker asked to stop has exited, and the time its already written output is
# given to arrive once it has.
_WORKER_STOP_POLL_SEC = 0.1

# How much of a timed-out worker's stderr tail a spawn fault's detail keeps: short enough that the whole detail fits
# the stored reason's limit, so the stored reason keeps the end of the worker's stderr.
_FAULT_STDERR_TAIL_CHARS = 200

# The frontmatter key a typed spec document names its type with.
_DOC_TYPE_KEY = "spec_doc_type"

# The flat sub-keys a composite filter block accepts — reused for the top-level
# `filter` dict, each `filter.any_of[i]` member, and the any_of/flat-key exclusion check
_FILTER_COMPOSITE_SUBKEYS = { "frontmatter", "folder_note", "basename" }

# Walk-list cache shared by every md-scan routine of one daemon iteration: sibling
# routines tick back-to-back, and each RepoWalk costs git subprocesses. TTL sits
# below the minimum routine interval (60s) so every tick still re-walks once.
# opt: no tracked file is added or removed between two md-scan routines of one iteration closer
# than the TTL apart; a consumer that creates files only adds them to the next tick's walk.
# waiver: module-level mutable cache — the daemon main loop is serial by contract, no locking needed
_WALK_CACHE: dict[str, tuple[float, list[Path]]] = {}
_WALK_CACHE_TTL_SEC = 30.0
# waiver: filesystem sentinel path under the gitignored runtime log tree, not a reusable cross-module key
_MD_SCAN_STATE_DIR = ".logs/lazy-core/runtime/md-scan-state"


def routine_protocols(cfg: dict) -> list[str]:
  """
  Return the routine's declared protocols list.

  Routine config accepts either `protocol: <id>` (single) or
  `protocols: [<id>, ...]` (list). A single value is normalised to a one-item
  list. An empty list is returned when the routine did not declare a protocol;
  the caller decides whether that is an error for the given routine type.

  Args:
    cfg: Routine configuration dict.

  Returns:
    The declared protocol IDs, or an empty list when none were declared.
  """
  declared = cfg.get(RoutineKey.PROTOCOLS)
  if isinstance(declared, list):
    return list(declared)
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  single = cfg.get("protocol")
  if isinstance(single, str):
    return [ single ]
  return []


def build_routine_protocols_env(cfg: dict) -> dict[str, str]:
  """
  Build the environment overlay that propagates declared protocols to a subprocess.

  Callers pass this overlay into `subprocess.run(env = {**os.environ, **overlay})`
  so the spawned process inherits the rest of the environment and gains the
  protocol list. The subprocess reads the env var, parses on `;`, and uses the
  list when it queues its own expert jobs via `dispatch-job` — that is how
  routine-declared protocols reach the agent's `config.json` in `command:`-shape
  (the `expert:`-shape path threads protocols through `dispatch_job(protocols=...)`
  directly and does not need this overlay).

  Args:
    cfg: Routine configuration dict.

  Returns:
    `{LAZYCORTEX_ROUTINE_PROTOCOLS: "<id1>;<id2>;..."}` when the routine declared
    any protocols, else an empty dict.
  """
  protocols = routine_protocols(cfg)

  # guard: routine declared no protocols — overlay is empty
  if not protocols:
    return {}

  # encode the declared list
  return build_protocols_env(protocols)


def build_protocols_env(protocols: list[str]) -> dict[str, str]:
  """
  Build the environment overlay that hands an explicit protocol list to a subprocess.

  The overlay carries the list a spawned process reads when it queues expert jobs of its own
  via `dispatch-job`, so those jobs inherit the protocols of whatever spawned them.

  Guarantees:
    - The overlay entry is present in the returned dict on every call, even for an empty list;
      only its value is empty in that case, so a value the caller's process inherited from its
      own environment is always overridden.

  Args:
    protocols: Protocol IDs to encode; may be empty.

  Returns:
    `{LAZYCORTEX_ROUTINE_PROTOCOLS: "<id1>;<id2>;..."}`, the value empty when the list is.
  """

  # Contract:
  # The entry is emitted on every call, empty value included. A spawn built from a job that
  # declares no protocols must not pass on a stale value its own process inherited, so the
  # variable is always rewritten, never left as found.

  return { ROUTINE_PROTOCOLS_ENV: ROUTINE_PROTOCOLS_SEP.join(protocols) }


def build_routine_hooks_env(cfg: dict) -> dict[str, str]:
  """
  Build the environment overlay that gates lazycortex hooks inside a routine's subprocess.

  The overlay is emitted unconditionally, empty value included: `hook_gate.is_enabled` keys on
  the variable's *presence*, so an absent variable would leave every hook running while an empty
  one silences all of them. A routine therefore runs no lazycortex hook unless it names one.

  Guarantees:
    - The overlay entry is present in the returned dict on every call, even when the routine
      declares no hooks; only its value is empty in that case.

  Args:
    cfg: Routine configuration dict.

  Returns:
    `{LAZYCORTEX_HOOKS_ALLOW_LIST: "<name1>,<name2>,..."}` with the routine's declared hook short
    names, blank and whitespace-only names dropped, or an empty-value entry when it declared none.
  """

  # Contract:
  # The entry is emitted on every call, empty value included. `hook_gate.is_enabled` keys on the
  # variable's presence, so omitting it would leave every hook running instead of none.

  names = cfg.get(RoutineKey.HOOKS_ENABLED) or []
  return {
    EnvVar.HOOKS_ALLOW_LIST: ",".join(name.strip() for name in names if name.strip()),
  }


def build_routine_git_author_env(cfg: dict) -> dict[str, str]:
  """
  Build the environment overlay that stamps the routine's git identity on its commits.

  Mirrors the expert-job convention for automatic-commit identity. A routine without a
  `git_author` block commits under the daemon process's own identity, exactly as before this
  overlay existed.

  Guarantees:
    - Exports the author pair alone; no committer variable ever appears in the overlay.

  Args:
    cfg: Routine configuration dict.

  Returns:
    `{GIT_AUTHOR_NAME: ..., GIT_AUTHOR_EMAIL: ...}` when the routine declares a `git_author`
    block, else an empty dict.
  """

  # Domain(runtime.bot-identity):
  # # Routine commit identity
  # A routine that commits on its own behalf can carry its own recorded author identity, separate
  # from the identity of the process running it. Only the author side of a commit's identity is ever
  # exported this way — the committer side is deliberately left untouched, because every consumer that
  # needs to tell an automatic commit apart from an operator's own edit reads the author, never the
  # committer. A routine that declares no identity of its own commits under the identity of the
  # process that runs it, exactly as if this mechanism did not exist for it.

  author = cfg.get(RoutineKey.GIT_AUTHOR)

  # guard: routine declares no git identity — commit under the process identity, as before
  if not isinstance(author, dict):
    return {}

  # Contract:
  # The overlay carries the author pair alone; a committer variable is NEVER exported —
  # the committer stays the spawning process's own identity.

  # Decision: export the author pair only, not the committer too — loop-detect and the operator-vs-bot check both
  # attribute an automatic commit by its author, so a committer overlay would change nothing they see

  # stamp the declared identity onto every commit the subprocess makes
  # waiver: environment-variable names and small internal subkeys, not reusable domain keys
  return {
    "GIT_AUTHOR_NAME": author.get("name", ""),
    # waiver: small internal subkey, not a reusable domain key
    "GIT_AUTHOR_EMAIL": author.get("email", ""),
  }


def build_routine_subprocess_env(cfg: dict, name: str | None = None) -> dict[str, str]:
  """
  Build the full environment overlay a routine's spawned subprocess inherits.

  Callers pass this overlay into `subprocess.run(env = {**os.environ, **overlay})` so the
  spawned process inherits the rest of the environment plus every routine-scoped variable this
  module manages.

  Guarantees:
    - The overlay always carries `LAZY_ROUTINE_TIMEOUT_SEC` (`ROUTINE_TIMEOUT_ENV`), holding the routine's
      subprocess timeout in seconds: its `timeout_sec`, or the default when the key is absent.
    - The overlay always carries the mark of a routine's process, which bars it from the files that grant rights.

  Args:
    cfg: Routine configuration dict.
    name: Name of the routine, passed on to the jobs its subprocess queues; the pump routine leaves those jobs
      unbound, and None sets nothing about them.

  Returns:
    The merged overlay: the declared-protocols entry when the routine has any, the git-author
    pair when the routine declares one, plus three entries that are always present: the hook
    allow-list, the routine's subprocess timeout in seconds under `LAZY_ROUTINE_TIMEOUT_SEC`, and the
    mark of a routine's process. When `name` is given, it also carries the dispatching routine's name,
    empty for the pump routine.
  """

  # Contract:
  # The overlay always carries `LAZY_ROUTINE_TIMEOUT_SEC` (`ROUTINE_TIMEOUT_ENV`) holding the routine's
  # subprocess timeout in seconds — the routine's `timeout_sec`, or the default when the key is absent.
  # Workers in other plugins read it to stop before the daemon kills them.

  # Contract:
  # The overlay ALWAYS carries the mark of a routine's process, for every routine, the pump and a nameless one
  # included: a marked process is refused the files that grant rights.

  # the overlay entries, the timeout entry and the mark always among them
  return {
    **build_routine_protocols_env(cfg), **build_routine_git_author_env(cfg), **build_routine_hooks_env(cfg),
    ROUTINE_TIMEOUT_ENV: str(cfg.get(RoutineKey.TIMEOUT_SEC, DEFAULT_TIMEOUT_SEC)),
    EnvVar.ROUTINE_PROCESS: EnvVar.ROUTINE_PROCESS_ON,
    # the pump queues nothing of its own, so a job dispatched from inside a session it runs is bound to no routine
    # the empty value also hides a routine named in the daemon's own environment
    **({} if name is None else { EnvVar.DISPATCHING_ROUTINE: "" if name == PUMP_ROUTINE else name }),
  }


class RoutineConfigError(ValueError):
  """
  Raised when a routine entry's config does not conform to its type schema.
  """


class RoutineProviderError(RoutineConfigError):
  """
  Refusal of a routine entry that names a provider it cannot use in this repository.
  """
  pass


def _validate_filter_composite(name: str, flt: dict, ctx: str) -> None:
  """
  Validate one composite filter block's sub-keys.

  Shared by the top-level `filter` dict and each member of `filter.any_of` —
  both accept the same vocabulary: `frontmatter`, `folder_note`, `basename`.

  Args:
    name: Routine name (used in error messages).
    flt: The composite filter dict to validate.
    ctx: Dotted context label for error messages (`"filter"` or
      `"filter.any_of[<i>]"`).

  Raises:
    RoutineConfigError: On any structural violation or unknown sub-key.
  """
  # guard: composite filter member must be a dict
  if not isinstance(flt, dict):
    raise RoutineConfigError(f"routine '{name}': '{ctx}' must be a dict")
  unknown = set(flt) - _FILTER_COMPOSITE_SUBKEYS

  # guard: a sub-key outside the known vocabulary is rejected rather than ignored
  if unknown:
    raise RoutineConfigError(f"routine '{name}': unknown key(s) in '{ctx}': {sorted(unknown)}")

  # frontmatter is a per-key {in, not_in} predicate map — validated key by key
  # waiver: routine-config schema field name, single-source set in _FILTER_COMPOSITE_SUBKEYS,
  # not a reusable cross-module key
  frontmatter_flt = flt.get("frontmatter")
  if frontmatter_flt is not None:
    # guard: frontmatter sub-filter must be a dict of {in,not_in} predicates
    if not isinstance(frontmatter_flt, dict):
      raise RoutineConfigError(f"routine '{name}': '{ctx}.frontmatter' must be a dict")
    for key, pred in frontmatter_flt.items():
      # guard: legacy bare-list/scalar predicate is no longer accepted
      if not isinstance(pred, dict):
        raise RoutineConfigError(
          f"routine '{name}': {ctx}.frontmatter['{key}'] must be {{in:[...],not_in:[...]}}, "
          f"not a bare list/scalar"
        )
      for side in ( "in", "not_in" ):
        # guard: in/not_in, when present, must be a list
        if side in pred and not isinstance(pred[side], list):
          raise RoutineConfigError(f"routine '{name}': {ctx}.frontmatter['{key}'].{side} must be a list")

  # folder_note is a tri-state boolean sub-filter — validated independently of frontmatter/basename
  # waiver: routine-config schema field name, single-source set in _FILTER_COMPOSITE_SUBKEYS,
  # not a reusable cross-module key
  folder_note_flt = flt.get("folder_note")

  # guard: folder_note, when present, must be a boolean
  if folder_note_flt is not None and not isinstance(folder_note_flt, bool):
    raise RoutineConfigError(f"routine '{name}': '{ctx}.folder_note' must be a boolean")

  # basename is an {in, not_in} sub-filter, same shape as a single frontmatter predicate
  # waiver: routine-config schema field name, single-source set in _FILTER_COMPOSITE_SUBKEYS,
  # not a reusable cross-module key
  basename_flt = flt.get("basename")
  if basename_flt is not None:
    # guard: basename sub-filter must be a dict of {in,not_in}
    if not isinstance(basename_flt, dict):
      raise RoutineConfigError(
        f"routine '{name}': {ctx}.basename must be {{in:[...],not_in:[...]}}, not a bare list/scalar"
      )
    for side in ( "in", "not_in" ):
      # guard: in/not_in, when present, must be a list
      if side in basename_flt and not isinstance(basename_flt[side], list):
        raise RoutineConfigError(f"routine '{name}': {ctx}.basename.{side} must be a list")


def _validate_command_or_expert(name: str, cfg: dict, rtype: str) -> None:
  """
  Enforce the EITHER/OR contract that every routine type shares.

  Either `command` is set, or BOTH `expert` and `request` are set — never both
  shapes, never neither.

  Args:
    name: Routine name (used in error messages).
    cfg: Routine configuration dict.
    rtype: Routine type (used in error messages).

  Raises:
    RoutineConfigError: When both shapes are present or neither shape is present.
  """

  # Domain(runtime.routines):
  # # Command-or-expert dispatch shape
  # A routine's actual unit of work is dispatched in exactly one of two shapes, regardless of the routine's own kind:
  # a program with its arguments, spawned as a subprocess, or a named expert together with a request template it
  # submits as a job. The two shapes are mutually exclusive and jointly exhaustive — a routine that declares neither
  # has nothing to dispatch, and one that declares both is ambiguous about which shape actually runs. Both cases are
  # rejected before the routine is ever scheduled, rather than picking one shape by convention and silently ignoring
  # the other.

  has_command = RoutineKey.COMMAND in cfg
  has_expert = RoutineKey.EXPERT in cfg
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  has_request = "request" in cfg

  # guard: both shapes declared — ambiguous configuration
  if has_command and (has_expert or has_request):
    raise RoutineConfigError(
      f"routine '{name}' (type={rtype}): set EITHER 'command' OR 'expert' + 'request', not both"
    )

  # guard: neither shape declared — nothing to dispatch
  if not has_command and not (has_expert and has_request):
    raise RoutineConfigError(
      f"routine '{name}' (type={rtype}): must set EITHER 'command' OR 'expert' + 'request'"
    )


def _validate_parallel(name: str, cfg: dict, rtype: str) -> None:
  """
  Check the entry's `parallel` object, as far as it can be judged before an item is known.

  Args:
    name: Routine name (used in error messages).
    cfg: Routine configuration dict.
    rtype: Routine type, which decides whether the elements are templates.

  Raises:
    RoutineConfigError: When the object stands beside `command`, has the wrong shape, holds a malformed placeholder,
      or names a path without a placeholder that is absolute or leaves the repository root.
  """
  # guard: the entry marks none of its jobs
  if RoutineKey.PARALLEL not in cfg:
    return

  # guard: a command routine queues no job of its own, so there is nothing to mark
  if RoutineKey.COMMAND in cfg:
    raise RoutineConfigError(
      f"routine '{name}' (type={rtype}): '{RoutineKey.PARALLEL}' belongs to 'expert' + 'request', not to 'command'"
    )

  # every defect of the value, of one element or of a placeholder is a defect of the entry
  mark = cfg[RoutineKey.PARALLEL]
  try:
    job_parallel.check_shape(mark)
    for key, elements in mark.items():
      for element in elements:
        # a plain routine renders nothing, so its elements are the final text
        # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
        fields = [] if rtype == "subprocess" else _find_placeholders(element)

        # an element with a placeholder is judged at the tick, once it is rendered
        if key == ParallelKey.PATHS and not fields:
          job_parallel.check_path(element)
  except ValueError as error:
    raise RoutineConfigError(f"routine '{name}' (type={rtype}): {error}") from error


def _find_placeholders(template: str) -> list[str]:
  """
  Find the names of the placeholders of one template string, in order.

  Args:
    template: The template string.

  Returns:
    The variable name of each placeholder, without an index or an attribute.

  Raises:
    ValueError: If a brace is unbalanced or a placeholder names no variable.
  """
  # the text between placeholders carries no field
  names = [ re.split(r"[.\[]", field)[0] for _, field, _, _ in Formatter().parse(template) if field is not None ]

  # guard: a placeholder without a name has nothing to be replaced with
  if not all(name.isidentifier() for name in names):
    raise ValueError(f"{RoutineKey.PARALLEL}: {template!r} has a placeholder that names no variable")
  return names


# opt: the verdict depends only on the expression — it is searched over one full calendar cycle from a
# fixed start, never from the current moment, so no clock and no other input can change it.
@functools.cache
def _cron_defect(expression: str) -> str | None:
  """
  Tell what makes a cron expression unusable for the scheduler.

  An expression that cannot fire within a full 28-year calendar cycle is unusable, whatever the current date.

  Args:
    expression: The cron expression as written in the routine entry.

  Returns:
    The defect text when the expression is refused by the parser or can never fire, `None` when it
    is usable.
  """
  try:
    # the expression is parsed and searched for one fire over a full calendar cycle from a fixed
    # start: an expression that fires in any year fires inside that cycle, whatever today's date is
    cron.next_fire(cron.parse(expression), cron.CYCLE_START, horizon_days = cron.CYCLE_HORIZON_DAYS)
  except cron.CronError as error:
    return str(error)
  return None


def validate_routine_entry(name: str, cfg: dict, *, repo: Path | None = None) -> None:
  """
  Validate one entry from the `routines` section.

  Guarantees:
    - An entry that passes carries a recognised type, every field that type's schema requires, and
      no field outside that schema's closed vocabulary.
    - A `cron` expression is accepted when it can fire at least once within one full 28-year calendar cycle and
      refused with `RoutineConfigError` when it can never fire; the verdict depends on the expression alone, never
      on the current date.
    - `parallel` is accepted only on an entry of the `expert` + `request` shape, and is refused with
      `RoutineConfigError` beside `command`, when it is not an object of `paths` and `keys` lists of non-empty
      strings, when a templated element has a malformed placeholder, or when an element of `paths` without a
      placeholder is absolute or leaves the repository root.

  Args:
    name: Routine name (used in error messages).
    cfg: Routine configuration dict.
    repo: Repository root whose providers and experts the entry's `provider` and `run_when` are checked against; None
      checks the entry's own shape alone.

  Raises:
    RoutineConfigError: When the entry is not an object, the type is not a string or is unknown, required
      fields are missing, unknown fields are present, the EITHER/OR shape between `command` and
      `expert + request` is violated, a common field (`hooks_enabled`, `git_author`) has the wrong shape,
      `interval_sec` or `priority` is present and not a real number (a present `null` and a boolean are
      rejected), a `cron` expression is refused by the parser or cannot fire within a full 28-year calendar
      cycle, whatever the current date, the `filter` block's
      own shape is invalid, `parallel` is malformed or stands beside `command`, or a per-type constraint fails. Also
      when `provider`, `model` or `run_when` is malformed or stands on the pump routine.
    RoutineProviderError: When `repo` is given and the provider the entry runs on does not resolve or carries
      conditions although it is paid per token.
    ValueError: When `repo` is given and a settings file read for the check is not valid JSON or not a JSON object.
    OSError: When `repo` is given and a settings file read for the check exists and cannot be read.
  """

  # Domain(runtime.routines):
  # # Routine type taxonomy
  # A routine's type decides what shape of work it produces and which configuration fields it
  # accepts. A plain routine runs on a fixed polling interval alone; an inbox routine additionally
  # watches a directory for dropped files; a schedule routine fires on a cron expression instead of a
  # plain interval; a git routine watches local commit history for a chosen kind of change; a
  # markdown-scan routine walks a configured set of path globs looking for matching documents. Every
  # type accepts only its own declared fields plus a small shared vocabulary; a field outside that
  # closed set, or a type outside this fixed list, is rejected outright rather than silently ignored,
  # so a mistyped configuration key surfaces immediately instead of quietly doing nothing. The one
  # exception is the retired worktree flags: they stay in the shared vocabulary of every type so an
  # older settings file keeps validating, and are ignored with a warning.

  # Contract:
  # An entry that passes this call carries a recognised type, every field that type's
  # schema requires, and no field outside that schema's closed vocabulary (plus the
  # small shared vocabulary every type accepts). An entry violating any of these
  # conditions always raises `RoutineConfigError` — nothing is silently accepted with
  # an unrecognised or missing field ignored.

  # Contract:
  # A `cron` expression is accepted when it can fire at least once within one full 28-year calendar cycle and
  # refused with `RoutineConfigError` when it can never fire; the verdict depends on the expression alone,
  # never on the current date.

  # Contract:
  # `parallel` is accepted only on an entry of the `expert` + `request` shape. It MUST be refused with
  # `RoutineConfigError` beside `command`, when it is not an object of `paths` and `keys` lists of non-empty
  # strings, when a templated element has a malformed placeholder, or when an element of `paths` without a
  # placeholder is absolute or leaves the repository root.

  # guard: an entry that is not an object declares no routine at all
  if not isinstance(cfg, dict):
    raise RoutineConfigError(f"routine '{name}': the entry must be an object, got {type(cfg).__name__}")

  # the declared type picks the schema; an entry that names none is a plain subprocess routine
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  rtype = cfg.get(RoutineKey.TYPE, "subprocess")

  # guard: the type is looked up in a set, so it has to be a plain string
  if not isinstance(rtype, str):
    raise RoutineConfigError(f"routine '{name}': 'type' must be a string")

  # guard: unknown routine type — reject before further validation
  if rtype not in VALID_TYPES:
    raise RoutineConfigError(
      f"routine '{name}': unknown type '{rtype}'. "
      f"Valid: {sorted(VALID_TYPES)}."
    )

  # the type's schema splits the field vocabulary this routine is allowed to carry
  schema = SCHEMAS[rtype]
  # waiver: internal schema-dict subkey, single-source set in SCHEMAS
  required = schema["required"]
  # waiver: internal schema-dict subkey, single-source set in SCHEMAS
  allowed = required | schema["optional"] | COMMON_ALLOWED

  # the declared fields are checked against the schema in both directions
  keys = set(cfg)
  missing = required - keys

  # guard: required field(s) absent — closed-set rejection
  if missing:
    raise RoutineConfigError(
      f"routine '{name}' (type={rtype}): missing required field(s): {sorted(missing)}"
    )

  # guard: the retired glob key names the migration instead of the generic unknown-field message
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "git" and LEGACY_GROUP_GLOBS_KEY in keys:
    raise RoutineConfigError(
      f"routine '{name}' (type=git): '{LEGACY_GROUP_GLOBS_KEY}' was retired — the unit of work is "
      f"'{GROUP_KEY}' (\"{GROUP_ALL}\" | \"{GROUP_FILE}\" | \"{GROUP_DIR}\" | [<glob>, …]); "
      f"run `lazycortex-core routine-migrate --apply` to rewrite the registration"
    )

  # a field outside the schema is rejected rather than ignored
  unknown = keys - allowed

  # guard: caller passed an undeclared field — closed-set rejection
  if unknown:
    raise RoutineConfigError(
      f"routine '{name}' (type={rtype}): unknown field(s): {sorted(unknown)}"
    )

  # the command/expert pair carries its own cross-field rule
  _validate_command_or_expert(name, cfg, rtype)

  # so does the leave to run beside another job, which only an expert routine can give its jobs
  _validate_parallel(name, cfg, rtype)

  # and the provider, the model and the spend conditions, checked against the repository's providers when it is known
  _validate_provider_fields(name, cfg, repo)

  # the scheduler compares and sorts these two as numbers on every pass of the daemon loop, so a
  # hand-typed string here would raise there and stop every routine, not only this one
  for field in ( RoutineKey.INTERVAL_SEC, RoutineKey.PRIORITY ):
    # guard: an absent field takes the scheduler's default
    if field not in cfg:
      continue
    value = cfg[field]

    # guard: a scheduling number that is present must be a real number — a boolean is not one,
    # and neither is a null, which the scheduler would read in place of its default
    if isinstance(value, bool) or not isinstance(value, ( int, float )):
      raise RoutineConfigError(f"routine '{name}': '{field}' must be a number, got {value!r}")

  # the cron expression is parsed and searched for its next fire time on every pass too — an
  # expression the parser refuses, or one that parses and never fires, is this entry's own defect,
  # found here instead of inside the scheduler
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  if "cron" in cfg:
    try:
      # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
      defect = _cron_defect(cfg["cron"])
    except (TypeError, AttributeError) as error:
      # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
      raise RoutineConfigError(f"routine '{name}': invalid 'cron' {cfg['cron']!r}: {error}") from error

    # guard: the expression is refused by the parser or has no fire time
    if defect is not None:
      # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
      raise RoutineConfigError(f"routine '{name}': invalid 'cron' {cfg['cron']!r}: {defect}")

  # Domain(settings.versioning):
  # # Retired config field tolerance
  # A configuration field a later version drops must never break a consumer still carrying it in an
  # older settings file — an already-working setup does not start refusing to run just because the
  # schema moved on. Such a field is ignored rather than rejected, with a warning surfaced once per
  # process for each routine that carries it, so an operator eventually notices, rather than
  # repeated on every validation pass for the life of the process; several routines carrying the
  # field each produce their own warning. Removing the field from the file is left to a
  # maintenance pass.

  # Orphaned keys of the retired routine-side worktree path: still ALLOWED (a consumer's config
  # must not start failing validation over a dead flag) but ignored with a warning, until
  # `lazy-core.doctor` / `lazy-core.autocheckup` prunes them from the settings file. Once per
  # process, not per validation pass — the daemon re-validates the registry every iteration,
  # and a per-pass warning would write one stderr line per polling interval forever.
  for flag in ( "isolate", "allow_merge" ):
    if flag in cfg and (name, flag) not in _RETIRED_FLAGS_WARNED:
      _RETIRED_FLAGS_WARNED.add((name, flag))
      sys.stderr.write(RETIRED_FLAG_WARNING_TEMPLATE.format(name = name, flag = flag))

  # the hook allow-list reaches a subprocess environment as a joined string, where a bare string
  # would expand character by character into a list of nonsense hook names
  hooks = cfg.get(RoutineKey.HOOKS_ENABLED)

  # guard: hooks_enabled, when present, must be a list of strings
  if hooks is not None and (
      not isinstance(hooks, list) or not all(isinstance(entry, str) for entry in hooks)):
    raise RoutineConfigError(f"routine '{name}': 'hooks_enabled' must be a list of strings")

  # the folder masks are matched one by one against folder names, so a bare string would match
  # character by character and an empty mask would match nothing an operator could mean
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  globs = cfg.get("folder_glob")

  # guard: folder_glob, when present, must be a list of non-empty strings
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  if "folder_glob" in cfg and (
      not isinstance(globs, list) or not all(isinstance(entry, str) and entry for entry in globs)):
    raise RoutineConfigError(f"routine '{name}': 'folder_glob' must be a list of non-empty strings")

  # the git identity reaches the subprocess environment as two strings, so a malformed block
  # would silently stamp empty or nonsense author fields on every commit the routine makes
  author = cfg.get(RoutineKey.GIT_AUTHOR)

  # guard: git_author, when present, must be a dict of string name/email
  if author is not None and (
      not isinstance(author, dict)
      # waiver: small internal subkeys, not reusable domain keys
      or not all(isinstance(author.get(field), str) for field in ( "name", "email" ))):
    raise RoutineConfigError(
      f"routine '{name}': 'git_author' must be a dict with string 'name' and 'email'"
    )

  # Domain(runtime.bot-identity):
  # # A system identity is recognisable by its address
  # Several parts of the runtime decide whether a commit was made by a person or by the system,
  # and they decide it from the author's address. The system therefore commits under addresses
  # in one reserved domain that no person can receive mail at, and membership of that domain is
  # what the question actually asks. An address outside it, given to a part of the system, makes
  # that part indistinguishable from an operator: everything it commits reads as a human gesture,
  # including the commits it makes in answer to the previous one, and the exchange never ends.
  # The address is typed by hand into configuration, so the check belongs where the configuration
  # is accepted rather than where the mistake would eventually show.

  # guard: a system identity outside the reserved domain would read as an operator everywhere
  # waiver: the git_author sub-key, owned by the lazy.settings contract, not a reusable domain key
  if isinstance(author, dict) and not str(author.get("email", "")).endswith(BOT_EMAIL_DOMAIN):
    raise RoutineConfigError(
      f"routine '{name}': 'git_author.email' must end with '{BOT_EMAIL_DOMAIN}' — an address "
      f"outside that domain reads as an operator edit to every bot-vs-operator check"
    )

  # the optional filter sub-mapping is validated key by key
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  flt = cfg.get("filter")
  if flt is not None:
    # guard: filter must be a dict
    if not isinstance(flt, dict):
      raise RoutineConfigError(f"routine '{name}': 'filter' must be a dict")
    # waiver: filter-block sub-key literal, not a reusable cross-module key
    any_of = flt.get("any_of")
    if any_of is not None:
      flat_keys = set(flt) & _FILTER_COMPOSITE_SUBKEYS

      # guard: any_of is mutually exclusive with a flat sub-filter at the same level
      if flat_keys:
        raise RoutineConfigError(
          f"routine '{name}': 'filter.any_of' is mutually exclusive with flat "
          f"filter {sorted(flat_keys)} at the same level"
        )

      # guard: any_of must be a list of composite filters
      if not isinstance(any_of, list):
        raise RoutineConfigError(f"routine '{name}': 'filter.any_of' must be a list")

      # an empty any_of would match nothing forever (any([]) is False) — the inverted
      # polarity of an absent/empty flat filter, which accepts everything
      # guard: any_of must declare at least one member
      if not any_of:
        raise RoutineConfigError(f"routine '{name}': 'filter.any_of' must not be empty")
      for idx, member in enumerate(any_of):
        _validate_filter_composite(name, member, f"filter.any_of[{idx}]")
    else:
      # waiver: dotted-context label for error messages, not a reusable domain key
      _validate_filter_composite(name, flt, "filter")

  # a git routine carries a watch mode drawn from a closed set
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "git":
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    watch = cfg.get("watch")

    # guard: unrecognised git watch mode — closed-set rejection
    if watch not in VALID_GIT_WATCH:
      raise RoutineConfigError(
        f"routine '{name}' (type=git): invalid watch value '{watch}'. "
        f"Valid: {sorted(VALID_GIT_WATCH)}."
      )

    # the watch may be narrowed to a pathspec — one pattern or a list of them
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    path_filter = cfg.get("path_filter")
    if path_filter is not None:
      # guard: the key must be a pathspec string or a non-empty list of pathspec strings
      if not (
        (isinstance(path_filter, str) and path_filter.strip())
        or (isinstance(path_filter, list) and path_filter
            and all(isinstance(pat, str) and pat.strip() for pat in path_filter))
      ):
        raise RoutineConfigError(
          f"routine '{name}' (type=git): 'path_filter' must be a pathspec string or a "
          f"non-empty list of pathspec strings"
        )

    # guard: the rename-pairing opt-in is a plain boolean
    if not isinstance(cfg.get(PAIR_RENAMES_KEY, False), bool):
      raise RoutineConfigError(
        f"routine '{name}' (type=git): '{PAIR_RENAMES_KEY}' must be a boolean"
      )

    # the unit of work is one key with a closed vocabulary; absent means the whole tick
    group = cfg.get(GROUP_KEY)
    if group is not None:
      # guard: a boolean is the retired opt-out shape — name the migration rather than a type error
      if isinstance(group, bool):
        raise RoutineConfigError(
          f"routine '{name}' (type=git): '{GROUP_KEY}' is no longer a boolean — write "
          f"\"{GROUP_FILE}\" for one unit per file or \"{GROUP_DIR}\" for one per directory; "
          f"run `lazycortex-core routine-migrate --apply` to rewrite the registration"
        )
      # guard: a string names one of the three modes, a list names non-empty directory globs
      if not (
        (isinstance(group, str) and group in (GROUP_ALL, GROUP_FILE, GROUP_DIR))
        or (isinstance(group, list) and group
            and all(isinstance(glob_pat, str) and glob_pat.strip() for glob_pat in group))
      ):
        raise RoutineConfigError(
          f"routine '{name}' (type=git): '{GROUP_KEY}' must be \"{GROUP_ALL}\", "
          f"\"{GROUP_FILE}\", \"{GROUP_DIR}\" or a non-empty list of directory globs"
        )

      # guard: commit items carry no path — nothing to group
      # waiver: git watch-mode token, single-source set in VALID_GIT_WATCH, not a reusable cross-module key
      if watch == "new_commits":
        raise RoutineConfigError(
          f"routine '{name}' (type=git): '{GROUP_KEY}' cannot be combined with "
          f"watch 'new_commits' — commit items carry no path to group by"
        )

  # an md-scan routine carries the path globs its scan is bounded by
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "md-scan":
    # guard: paths must be a list of globs
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    if not isinstance(cfg.get("paths"), list):
      raise RoutineConfigError(
        f"routine '{name}' (type=md-scan): 'paths' must be a list of globs"
      )

    # guard: the change-gate opt-out is a plain boolean
    if not isinstance(cfg.get(CHANGE_GATE_KEY, True), bool):
      raise RoutineConfigError(
        f"routine '{name}' (type=md-scan): '{CHANGE_GATE_KEY}' must be a boolean"
      )


def _validate_provider_fields(name: str, cfg: dict, repo: Path | None) -> None:
  """
  Validate the provider, the model and the run conditions of a routine entry.

  Args:
    name: Routine name, used in error messages.
    cfg: Routine configuration dict.
    repo: Repository root whose providers the entry is checked against; None checks the entry's own shape alone.

  Raises:
    RoutineConfigError: When a field is malformed or stands on the pump routine.
    RoutineProviderError: When the provider does not resolve, or carries conditions although it is paid per token.
    ValueError: If a settings file of `repo` is not valid JSON or not a JSON object.
    OSError: If a settings file of `repo` exists and cannot be read.
  """
  fields = [ key for key in (RoutineKey.PROVIDER, RoutineKey.MODEL, RoutineKey.RUN_WHEN) if key in cfg ]

  # guard: the pump runs the jobs of every provider, so none of these can speak for it
  if name == PUMP_ROUTINE and fields:
    raise RoutineConfigError(
      f"routine '{name}': {fields} not allowed here — the pump runs the jobs of every provider; "
      f"set them on the routine that queues the jobs, or on its expert")

  # the entry's own shape first, then what it names in the repository
  if errors := routine_conditions.find_shape_errors(cfg):
    raise RoutineConfigError(f"routine '{name}': {'; '.join(errors)}")
  if repo is not None and (errors := routine_conditions.find_provider_errors(repo, cfg)):
    raise RoutineProviderError(f"routine '{name}': {'; '.join(errors)}")


def _routine_wait_sec(repo_root: Path, name: str, cfg: dict) -> float:
  """
  Return how long the daemon waits for one run of a command routine.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    name: Registered routine name.
    cfg: Routine configuration sub-section.

  Returns:
    For the pump routine, the longest expert session limit plus the settle grace; for any other routine, its own
    `timeout_sec`, or `DEFAULT_TIMEOUT_SEC`.
  """
  # guard: every routine but the pump is bounded by its own timeout
  if name != PUMP_ROUTINE:
    return cfg.get(RoutineKey.TIMEOUT_SEC, DEFAULT_TIMEOUT_SEC)

  # the pump bounds each session itself; the daemon waits for the longest one and the pump's settling after it
  return expert_runtime.longest_session_timeout_sec(repo_root) + spawn_teardown.SETTLE_GRACE_SEC


def dispatch_subprocess(repo_root: Path, name: str, cfg: dict, *, run: str | None = None) -> dict:
  """
  Run a `type='subprocess'` routine on the current tick and produce its result record.

  Supports two shapes, exactly one of which a routine declares:
    - `command`: run the plugin binary synchronously and report its exit code and the tails of its
      standard output and error.
    - `expert + request`: queue one job for the named expert, deduplicated by the routine name, so a
      still-active job from a prior tick blocks re-queueing on the next tick.

  Guarantees:
    - A `command` routine still running at its wait limit is first sent SIGTERM and given a grace period to finish
      or undo its write and exit on its own; only one still alive after the grace period is killed.

  Notes:
    - A `command` routine still running at its wait limit is reported with the error `timeout`. The pump routine
      is waited for by the longest expert session limit plus the settle grace, every other routine by its own
      `timeout_sec`, else `DEFAULT_TIMEOUT_SEC`.
    - A malformed expert `timeout_sec` is left out of the pump routine's wait and named on stderr; it never fails
      the run.

  Args:
    repo_root: Absolute path to the repository the daemon is driving.
    name: Registered routine name as it appears in `lazy.settings.json[routines]`.
    cfg: Routine configuration sub-section, carrying either `command` or `expert` + `request`.
    run: Identifier of the scheduled routine run a `command` serves, handed to it with the routine's name; None for
      any other invocation.

  Returns:
    A result record with `name`, `exit`, `duration_sec`, and shape-specific fields. The `command`
    shape includes `stdout_tail` and `stderr_tail`; the `expert` shape includes `dispatched_count`.
    Failures populate an `error` field and set `exit` to `-1`.
  """

  # Contract:
  # A `command` routine still running at its wait limit is first sent SIGTERM and given a grace period to finish
  # or undo its write and exit on its own; only one still alive after the grace period is killed.

  started = time.time()

  # an expert routine queues a job instead of running a subprocess
  if RoutineKey.EXPERT in cfg:
    try:
      result = expert_runtime.dispatch_job(
        # waiver: small internal subkey, not a reusable domain key
        Path(repo_root).resolve(), cfg[RoutineKey.EXPERT], dict(cfg["request"]),
        protocols = routine_protocols(cfg),
        dedup_key = name, dispatched_by = name,
        parallel = cfg.get(RoutineKey.PARALLEL),
      )
      return {
        TickResultKey.NAME: name, TickResultKey.EXIT: 0,
        TickResultKey.DURATION_SEC: time.time() - started,
        # waiver: small internal subkey, not a reusable domain key
        "dispatched_count": 0 if result.get("status") == "already-queued" else 1,
      }
    # any dispatch fault is reported in the tick result — the daemon must not die on one routine
    except Exception as error:
      return {
        TickResultKey.NAME: name, TickResultKey.EXIT: -1,
        TickResultKey.DURATION_SEC: time.time() - started,
        TickResultKey.ERROR: f"dispatch_job failed: {error}",
      }

  # a command routine resolves its binary through the plugin-dir registry and blocks on it
  try:
    argv = routine_commands.resolve_command(cfg[RoutineKey.COMMAND], repo_root)
    subprocess_env = {
      **os.environ, **build_routine_subprocess_env(cfg, name),
      **incident_closers.build_source_env(name if run else None, run),
    }
    with subprocess.Popen(
      argv, cwd = repo_root, stdout = subprocess.PIPE, stderr = subprocess.PIPE,
      text = True, env = subprocess_env, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ) as proc:
      try:
        stdout, stderr = proc.communicate(timeout = _routine_wait_sec(Path(repo_root), name, cfg))
      except subprocess.TimeoutExpired:
        # the timed-out routine is asked to stop before it is killed, so a write it is in the middle of is committed
        # or put back; the expert sessions it claimed are settled before the tick ends
        stdout, stderr = _stop_worker(proc)
        return {
          TickResultKey.NAME: name, TickResultKey.EXIT: -1,
          TickResultKey.DURATION_SEC: time.time() - started, TickResultKey.ERROR: "timeout",
          "stdout_tail": stdout[-2000:], "stderr_tail": stderr[-2000:],
          # waiver: small internal subkey, not a reusable domain key
          "killed_spawns": spawn_teardown.settle_claims_of(
            Path(repo_root), proc.pid, grace_sec = spawn_teardown.SETTLE_GRACE_SEC),
        }

    # the routine finished within its timeout; its exit code and output tails are the tick result
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: proc.returncode,
      TickResultKey.DURATION_SEC: time.time() - started,
      "stdout_tail": stdout[-2000:], "stderr_tail": stderr[-2000:],
    }
  except FileNotFoundError as error:
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: -1,
      TickResultKey.DURATION_SEC: time.time() - started, TickResultKey.ERROR: f"resolve: {error}",
    }
  except Exception as error:  # broad catch — daemon must not die on a single routine failure
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: -1,
      TickResultKey.DURATION_SEC: time.time() - started, TickResultKey.ERROR: f"unexpected: {error}",
    }


def dispatch_routine(repo: Path, name: str, cfg: dict) -> dict:
  """
  Dispatch one routine tick and return the standard tick result dict.

  Switches on `cfg["type"]` (default `subprocess`). For non-default types,
  delegates to the per-type handler in this module. For `subprocess`, delegates
  to `dispatch_subprocess`.

  A routine whose `run_when` conditions do not hold queues nothing: its result has `exit` 0, `dispatched_count` 0
  and a note, while an inbox routine still settles the jobs it queued before.

  Guarantees:
    - Every job queued for a routine that declares `parallel` carries that object rendered for the job's own item,
      its paths counted from the root of the repository the routine runs in.
    - An item whose `parallel` path lies outside that repository queues no job, and the tick result carries a
      non-zero `exit` and an `error`.

  Args:
    repo: Path-like reference to the repository the tick runs in.
    name: Routine name.
    cfg: Routine configuration dict.

  Returns:
    The tick result dict produced by the per-type handler.

  Raises:
    RoutineConfigError: When `cfg["type"]` is unknown at dispatch time (the
      validator should have caught this earlier; this is a defensive guard).
    ProviderConfigError: When the routine carries `run_when` and its provider or account is undeclared or invalid.
    ValueError: When the routine carries `run_when` and a settings file is not a valid JSON object.
  """

  # Contract:
  # Every job queued for a routine that declares `parallel` MUST carry that object rendered for the job's own
  # item, its paths counted from the root of the repository the routine runs in.

  # Contract:
  # An item whose `parallel` path lies outside that repository MUST queue no job, and the tick result carries a
  # non-zero `exit` and an `error`.

  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  rtype = cfg.get(RoutineKey.TYPE, "subprocess")

  # guard: the routine's conditions do not hold, so it queues nothing now; its next due time asks again
  started = time.time()
  if not routine_conditions.may_run(Path(repo), cfg, started):
    # finished jobs of an inbox are settled all the same, or a cleaned-up one would let its item be queued twice
    # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
    settled = dispatch_inbox(repo, name, cfg, is_held = True) if rtype == "inbox" else {
      TickResultKey.NAME: name, TickResultKey.EXIT: 0, TickResultKey.DURATION_SEC: time.time() - started,
      TickResultKey.DISPATCHED_COUNT: 0,
    }
    return { TickResultKey.NOTE: _CONDITIONS_NOTE, **settled }

  # every type has its own dispatcher
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "subprocess":
    return dispatch_subprocess(repo, name, cfg)
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "inbox":
    return dispatch_inbox(repo, name, cfg)
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "schedule":
    return dispatch_schedule(repo, name, cfg)
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "git":
    return dispatch_git(repo, name, cfg)
  # waiver: routine-type token, single-source set in VALID_TYPES/SCHEMAS, not a reusable cross-module key
  if rtype == "md-scan":
    return dispatch_md_scan(repo, name, cfg)

  # defensive last resort: the validator rejects an unknown type before dispatch
  raise RoutineConfigError(f"routine '{name}': unknown type '{rtype}' at dispatch time")


def _check_inout(pred: dict, actual: object) -> bool:
  """
  Apply a single `{ in, not_in }` allow/deny predicate against one value.

  `in` (when non-empty) is an allow-list; `not_in` (when non-empty) is a
  deny-list. Both AND together.

  Args:
    pred: Predicate dict — `{ in: [...], not_in: [...] }`.
    actual: The value under evaluation.

  Returns:
    True if the allow-list and deny-list both accept `actual`; False otherwise.
  """
  # waiver: predicate-filter schema subkey, not a reusable domain key
  include = pred.get("in") or []
  # waiver: predicate-filter schema subkey, not a reusable domain key
  exclude = pred.get("not_in") or []

  # a declared allow-list rejects a value outside it
  if include and actual not in include:
    return False

  # a declared deny-list rejects a value inside it
  if exclude and actual in exclude:
    return False
  return True


def _match_frontmatter_filter(flt: dict, frontmatter: dict) -> bool:
  """
  Apply a per-key `{ in, not_in }` frontmatter predicate.

  All keys AND together. `None` in either list matches a missing key or an
  explicit None. No legacy bare-list form.

  Args:
    flt: Per-key predicate dict — `{ <key>: { in: [...], not_in: [...] } }`.
    frontmatter: Parsed frontmatter dict from a candidate file.

  Returns:
    True if every key's allow-list and deny-list both accept the corresponding
    frontmatter value; False otherwise.
  """
  return all(
    _check_inout(pred, frontmatter.get(key))
    for key, pred in flt.items()
  )


def _is_folder_note(path: Path, frontmatter: dict) -> bool:
  """
  Tell whether an item stands for the folder it lies in.

  Args:
    path: The item's path.
    frontmatter: Parsed frontmatter dict of the item.

  Returns:
    True for a file named after its own folder whose frontmatter carries no non-empty `spec_doc_type`.
  """
  # a typed spec document keeps its further files in a folder of its own name, and stays a document there
  return path.stem == path.parent.name and not str(frontmatter.get(_DOC_TYPE_KEY) or "").strip()


def _match_filter(flt: dict, frontmatter: dict, path: object = None) -> bool:
  """
  Apply a composite routine filter against one item.

  Filter shape: `{ "frontmatter": { <key>: { in, not_in } }, "folder_note": <bool>,
  "basename": { in, not_in } }`, or `{ "any_of": [ <composite>, ... ] }`. `any_of`
  is mutually exclusive with the flat sub-keys at the same level (enforced by the
  validator) and passes when any one member composite passes (OR semantics).
  Absent `any_of`, every declared sub-filter must pass (AND semantics).
  `frontmatter` is evaluated against the item's parsed frontmatter; an item
  without frontmatter parses to `{}`. `folder_note` (tri-state) constrains
  whether the item is a folder note: a file named after its own folder
  (`Path(p).stem == Path(p).parent.name`) whose frontmatter carries no non-empty `spec_doc_type`.
  `basename` matches `Path(path).name`. When `path` is `None` the item is
  treated as not a folder note and as having no basename (`None`).

  Args:
    flt: Composite filter block from the routine config — may be empty.
    frontmatter: Parsed frontmatter dict from the item under evaluation.
    path: Optional file path used for folder-note and basename matching. When
      absent, the `folder_note` predicate treats the item as a non-folder-note
      and the `basename` predicate evaluates against `None`.

  Returns:
    True when the item passes the filter; False otherwise. An empty filter
    block accepts everything.
  """

  # Domain(runtime.routines):
  # # Composite routine filter semantics
  # A routine's filter narrows which items its tick acts on. At the flat level, every declared
  # sub-condition — a frontmatter field predicate, folder-note membership, basename — must all hold at
  # once for an item to pass; an item with no declared sub-conditions passes unconditionally. An
  # alternative-group block replaces the flat conditions at that level with a list of alternative
  # filter blocks, and the item passes when at least one alternative passes, layering an OR of
  # alternatives on top of the default AND of conditions. Each field-level predicate itself carries an
  # allow-list and a deny-list that both must accept the value, so a field can be constrained from
  # either or both directions independently.
  #
  # A folder note is a file named after the folder it lies in: it stands for that folder and is not a document of its
  # own. A spec document that has further files lies in a folder of its own name too. It names its document type, and
  # by that it stays a document and never counts as a folder note.

  # an OR-composite delegates to its members instead of the flat sub-keys below
  # waiver: filter-block sub-key literal, not a reusable cross-module key
  any_of = flt.get("any_of")
  if any_of is not None:
    return any(_match_filter(member, frontmatter, path) for member in any_of)

  # frontmatter sub-filter — evaluated against the item's parsed frontmatter
  # waiver: filter-block sub-key literal, single-source set in _FILTER_COMPOSITE_SUBKEYS,
  # not a reusable cross-module key
  frontmatter_flt = flt.get("frontmatter")

  # a declared frontmatter sub-filter must pass
  if isinstance(frontmatter_flt, dict) and not _match_frontmatter_filter(frontmatter_flt, frontmatter):
    return False

  # folder_note (tri-state) constrains matches by folder-note status; path_str below is shared
  # setup for both this block and the basename block that follows it
  path_str = str(path) if path is not None else None
  # waiver: filter-block sub-key literal, single-source set in _FILTER_COMPOSITE_SUBKEYS,
  # not a reusable cross-module key
  want_folder_note = flt.get("folder_note")
  if want_folder_note is not None:
    is_folder_note = path_str is not None and _is_folder_note(Path(path_str), frontmatter)

    # a folder-notes-only filter rejects any other file
    if want_folder_note and not is_folder_note:
      return False

    # a no-folder-notes filter rejects a folder-note
    if (not want_folder_note) and is_folder_note:
      return False

  # basename sub-filter — matches Path(path).name; path=None evaluates against None
  # waiver: filter-block sub-key literal, single-source set in _FILTER_COMPOSITE_SUBKEYS,
  # not a reusable cross-module key
  basename_flt = flt.get("basename")

  # a declared basename sub-filter must pass too
  if isinstance(basename_flt, dict) and not _check_inout(
    basename_flt, Path(path_str).name if path_str is not None else None
  ):
    return False
  return True


@overload
def _render_template(template: dict, values: dict) -> dict: ...
@overload
def _render_template(template: object, values: dict) -> object: ...
def _render_template(template: object, values: dict) -> object:
  """
  Substitute `{field}` placeholders in string values of a JSON-shaped template.

  Walks dicts and lists; runs `str.format(**values)` on string leaves. Literal `{`
  and `}` must be doubled (`{{`, `}}`). A placeholder referencing a var that
  isn't provided raises `KeyError` — caller treats this as a routine failure
  rather than silently emitting a malformed request.

  A leaf that is exactly one placeholder and nothing else substitutes the raw value
  instead of its text, so a list-valued item field (a grouped watch item's member
  paths) reaches the request as a JSON array rather than a Python list repr. A
  placeholder embedded in surrounding text still formats as text.

  Args:
    template: A dict, list, str, or other JSON-shaped value to render.
    values: Mapping of placeholder names to their substitution values.

  Returns:
    The rendered template with string leaves substituted.

  Raises:
    KeyError: When a string leaf references a placeholder absent from `values`.
  """
  if isinstance(template, dict):
    return { key: _render_template(value, values) for key, value in template.items() }
  if isinstance(template, list):
    return [ _render_template(value, values) for value in template ]
  if isinstance(template, str):
    # a lone placeholder carries the value itself — `"{paths}"` must reach the request as a
    # list, not as the string `"['a', 'b']"`; `"{{paths}}"` is an escaped literal and is
    # excluded because its inner text is not an identifier
    if (template.startswith("{") and template.endswith("}")
        and template[1:-1].isidentifier()):
      return values[template[1:-1]]
    return template.format(**values)
  return template


def _render_parallel(repo: Path, cfg: dict, values: dict, *, watched: Path | None = None) -> dict | None:
  """
  Render the routine's `parallel` object for one item.

  Args:
    repo: Resolved root of the repository the routine runs in.
    cfg: Routine configuration dict.
    values: Mapping of placeholder names to their substitution values.
    watched: Root of the watched repository when it is not `repo`; an element of `paths` that begins with a
      placeholder holding a watched path is counted from there.

  Returns:
    The object with flat lists of rendered text, its paths counted from the repository root; None when the routine
    declares none.

  Raises:
    KeyError: When an element references a placeholder absent from `values`.
    ValueError: When a path lies outside the repository, or a rendered element is empty or not a string.
  """

  # Domain(runtime.routines):
  # # One parallel declaration serves all jobs of a routine
  # A routine declares once, for all of its jobs, what they change and that they may run beside another job. Each
  # job receives that declaration filled in for its own item, so jobs for different items name different things.
  #
  # Paths are counted from the root of the repository the routine runs in. An item that lies outside the repository
  # has no such path, so it can be named only by a free name.

  # guard: the routine marks none of its jobs
  if (mark := cfg.get(RoutineKey.PARALLEL)) is None:
    return None

  # a placeholder standing alone may bring a whole list, whose members become elements of their own
  rendered: dict[str, list[str]] = { key: [] for key in mark }
  for key, elements in mark.items():
    for element in elements:
      value = _render_template(element, values)
      members = value if isinstance(value, list) else [ value ]

      # a key is free text and stays as rendered
      if key != ParallelKey.PATHS:
        rendered[key].extend(members)
        continue

      # a path of the watched repository is recognised by the variable the element begins with
      is_watched = watched is not None and _begins_with_watched_path(element)
      rendered[key].extend(_to_repo_path(repo, member, base = watched if is_watched else None) for member in members)

  # what the variables brought in is judged here, so a caller learns of a refusal before it queues anything
  job_parallel.validate_mark(rendered)
  return rendered


def _begins_with_watched_path(template: str) -> bool:
  """
  Tell whether a template string begins with an item variable that holds a watched path.

  Args:
    template: The template string, known to be well formed.

  Returns:
    True when a path variable of the watch stands first in the string.
  """
  # text before the first placeholder makes the element a path of the routine's own repository
  literal, _, _, _ = next(iter(Formatter().parse(template)))
  return not literal and _find_placeholders(template)[0] in _WATCHED_PATH_VARIABLES


def _to_repo_path(repo: Path, path: str, *, base: Path | None) -> str:
  """
  Count a rendered path from the root of the repository.

  Args:
    repo: Resolved root of the repository.
    path: The rendered path or mask.
    base: Directory a relative path is counted from when that is not the repository root.

  Returns:
    The path from the root, with `/`; a path already relative to the root comes back as it is.

  Raises:
    ValueError: When an absolute path, or a path counted from `base`, lies outside the repository.
  """
  # a watched path is taken as the watch names it; any other absolute path goes by the place it really leads to
  if base is not None:
    absolute = Path(os.path.normpath(base / path))
  elif Path(path).is_absolute():
    absolute = Path(path).resolve()
  else:
    return path

  # guard: what lies outside the repository has no path from its root
  if not absolute.is_relative_to(repo):
    raise ValueError(f"{RoutineKey.PARALLEL}.{ParallelKey.PATHS}: {str(absolute)!r} is outside the repository, "
                     f"name it in '{ParallelKey.KEYS}'")
  return absolute.relative_to(repo).as_posix()


def _is_retryable_transient(done_job: dict) -> bool:
  """
  Decide whether a finished inbox bundle is a spawn fault worth re-dispatching.

  True for a failed bundle whose error category marks a spawn-level fault and
  that finished longer than `TRANSIENT_RETRY_AGE_SEC` ago; false for a success,
  for any other error category, and for a fault too recent to have outlived the
  outage that caused it.

  Args:
    done_job: One finished-bundle descriptor as returned by `completed_dedup_jobs`.

  Returns:
    `True` when the bundle should be retired so its input re-dispatches.
  """
  # limit: unbounded retry, one per TRANSIENT_RETRY_AGE_SEC; add a bundle attempt counter if the churn costs
  return (
    done_job[JobCollectKey.STATUS] != JobStatus.DONE
    and done_job.get(JobCollectKey.CATEGORY) == JobErrorCategory.TRANSIENT
    and done_job.get(JobCollectKey.AGE_SEC, 0.0) >= TRANSIENT_RETRY_AGE_SEC
  )


def _remove_harness_artifacts(inbox_dir: Path) -> None:
  """
  Remove empty harness bookkeeping directories from an inbox folder.

  The inbox is an operator-facing folder, often synced or shared outside the harness, so leftover
  bookkeeping directories must not accumulate there. A directory still holding real content is left
  untouched.

  Notes:
    - Failures are ignored; the cleanup is best-effort and never raises.

  Args:
    inbox_dir: Path-like reference to the routine's configured inbox directory.
  """
  # innermost first, so the parent becomes removable in the same pass; a directory that still
  # holds anything real fails rmdir and survives, which is the wanted behaviour
  for rel in (".claude/.cc-writes", ".claude"):
    try:
      (inbox_dir / rel).rmdir()
    except OSError:
      pass


def _is_returnable_deferral(done_job: dict, *, window_sec: float) -> bool:
  """
  Decide whether a deferred inbox bundle has waited long enough to be re-dispatched.

  A deferral parks its input untouched and waits on something outside the runtime —
  typically an operator creating the record the work needs. Retiring the bundle at
  once would re-spawn against the same unchanged world every tick, so the input is
  returned to the queue only after the configured window has elapsed.

  Args:
    done_job: One finished-bundle descriptor as returned by `completed_dedup_jobs`.
    window_sec: Seconds a deferred bundle stays parked before its input returns.

  Returns:
    `True` when the bundle is deferred and older than the window.
  """
  return (
    done_job[JobCollectKey.STATUS] == JobStatus.DEFERRED
    and done_job.get(JobCollectKey.AGE_SEC, 0.0) >= window_sec
  )


def _file_fingerprint(path: Path) -> str | None:
  """
  Build the identity token of an inbox file as it stands right now.

  Lets a later pass tell this exact file apart from a different file that later
  occupies the same path, even when the replacement is byte-identical and shares
  the same modification time.

  Args:
    path: Path-like reference to the file to fingerprint.

  Returns:
    An opaque token comparable with `_is_same_file`, or `None` when the file cannot
    be read.
  """
  try:
    stat_result = path.stat()
  except OSError:
    return None
  return (
    f"{stat_result.st_dev}:{stat_result.st_ino}"
    f":{stat_result.st_size}:{stat_result.st_mtime_ns}"
  )


def _item_fingerprint(path: Path) -> str | None:
  """
  Build the identity token of an inbox item, a file or a folder asset.

  Args:
    path: Path-like reference to the item.

  Returns:
    An opaque token comparable with `_is_same_file`, or `None` when the item cannot be read.
  """
  # a folder is identified by its directory and its manifest, a file by its own metadata
  if path.is_dir() and not path.is_symlink():
    return inbox_items.FolderManifest.query_fingerprint(path)
  return _file_fingerprint(path)


def _is_same_file(path: Path, fingerprint: str | None) -> bool:
  """
  Decide whether a path still holds the inbox item, a file or a folder, a recorded fingerprint was taken from.

  A caller about to destroy or quarantine an input asks this first, so a fresh item that landed
  under a name already processed is left alone instead of being treated as if the
  work on it were done.

  Notes:
    - A `None` fingerprint means the recorded bundle predates the fingerprint field; the
      answer is then the historical one, `True`, so an in-flight queue keeps draining.

  Args:
    path: Path-like reference to the item about to be acted on.
    fingerprint: Token previously taken from the item, or `None`.

  Returns:
    `True` when the item is the recorded one or when no record exists.
  """
  # guard: bundle carries no fingerprint (dispatched before the field existed)
  if fingerprint is None:
    return True
  return _item_fingerprint(path) == fingerprint


def dispatch_inbox(repo: Path, name: str, cfg: dict, *, is_held: bool = False) -> dict:
  """
  Scan the routine's inbox directory and hand each ready item to the routine's expert or command.

  An item is a visible file, or a folder matching the routine's `folder_glob` that is complete per its manifest,
  and passes the routine's `filter`. A routine with an expert submits one job per item and settles finished jobs
  against the item they ran on; a routine with a command runs it once per item. An item that fails for good is
  moved into the errors subfolder of the inbox's quarantine, an item the expert reports as a duplicate of
  the domain data is set aside into the duplicates subfolder with no incident, and a failed item never ends
  the tick for the items after it.
  The per-case rules are in the Guarantees below and in `lazy-core.routine-types-schema.md`, section `inbox`.

  Guarantees:
    - An item is a visible regular file in the inbox root or, when the routine declares `folder_glob`, a
      matching folder in the inbox root that is complete per its manifest. An incomplete folder waits in
      place and is never handed to the consumer; dot-named entries, symlinks, and the quarantine folder
      together with everything under it are never items.
    - The inbox item is never copied into a dispatched job; the item at its original path is the
      single source of truth for that unit of work.
    - In the `expert + request` shape, an item is removed, a file unlinked or a folder removed whole, only after
      a job finished successfully whose bundle still names the identical item. An item whose identity changed
      since the job was dispatched is never removed or moved on the strength of that job, and an item whose
      identity cannot be read is never dispatched.
    - In the `expert + request` shape, a failed job never destroys its item: the item either stays in the
      inbox, after a fresh transient failure or a deferral, or is moved whole into the errors subfolder of the
      inbox's quarantine, at once after a non-transient failure and after the fifth consecutive stale transient
      failure.
    - In the `expert + request` shape, a finished job whose outcome carries the token `duplicate` never opens an
      incident and never drains or retries its item: the item is moved whole into the duplicates subfolder of
      the inbox's quarantine and the tick stays clean. Only when the item is still in place and cannot be moved
      does the tick fail, as for any failed item, and the item stays for a later tick.
    - In the `command` shape, the routine never removes the input item itself.
    - In the `command` shape, a consumer that exits non-zero has its item moved to the errors subfolder of the
      quarantine and does not fail the tick, unless the item is already gone or cannot be moved. A consumer that
      cannot be spawned fails the tick and counts against its item; the fifth such failure in a row moves the
      item to the errors subfolder.
    - An item is dispatched only when it passes the routine's composite `filter`: an absent or empty
      filter accepts every item, declared sub-conditions must all pass, under `any_of` passing any one
      alternative suffices, and a folder is judged by an empty frontmatter.
    - An item that fails — a consumer command that cannot be spawned, a consumer that exits non-zero while its
      item cannot be quarantined, a job dispatch that raises, or a quarantine or duplicate move that fails —
      never stops the items after it in the same tick. The tick result then carries a non-zero `exit` and a
      fixed-text `error` field with only the number of failed items, so the daemon records a `routine_error`; a
      tick with a failed item is never reported as clean. Item names never appear in `error`; they are listed
      under `errors` (path, exit code and reason per item, capped), with the total under `errors_count`.
    - A tick that cannot write the routine's state file never reports as clean: `exit` is `-1`, the failed write
      is listed under `errors` beside any failed item and counted in `errors_count`. A tick that already failed
      for an item keeps its own fixed `error` text; otherwise `error` is the fixed text
      `inbox: state write failed`. No item name appears in `error`.

  Notes:
    - On every tick over an existing inbox directory, removes empty harness bookkeeping
      directories left inside that folder; a directory still holding real content is left
      untouched. This removal targets only those bookkeeping directories, never an input item.
    - Records its bookkeeping in `.runtime/lazy-core.inbox.<routine>.json` and opens and closes error
      incidents in the error ledger for hung folders and for items quarantined as failed; a duplicate opens
      none.
    - On every tick, moves entries of the old quarantine layout, lying directly in the quarantine, into its
      errors subfolder, and deletes duplicates set aside 30 or more days ago; a failed item is never deleted.
    - An item whose finished job reports the outcome `duplicate` is neither drained nor retried and does not
      count as a failure; it is moved whole into the duplicates subfolder of the quarantine.
    - An item that left the inbox loses its spawn-failure count, so a later item under the same name starts
      from zero.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.
    cfg: Routine configuration dict.
    is_held: When True, no item is handed over; the tick still settles the jobs queued before.

  Returns:
    The standard tick result dict — `exit = 0` and `dispatched_count = N` on
    success, `exit = -1` and a fixed-text `error` field with the number of failed files on failure; the failed
    files are listed under `errors` (path, exit code and reason, capped), with the total under `errors_count`.
    When the state file cannot be written, the tick has `exit = -1` and the write failure is listed under
    `errors` beside any failed item. The `error` text stays the item failure's when one exists; otherwise it is
    the fixed text `inbox: state write failed`.
  """

  # Contract:
  # An inbox item is a visible regular file in the inbox root or, when the routine declares
  # `folder_glob`, a folder in the inbox root whose name matches one of its masks and that is
  # complete per its manifest. An incomplete folder waits in place and is never handed to the
  # consumer; dot-named entries, symlinks, and the quarantine folder together with everything under it
  # are never items.

  # Contract:
  # The inbox item is never copied into a dispatched job — the item at its original path is the
  # single source of truth for that unit of work.

  # Contract:
  # In the `expert + request` shape, an item is removed — a file unlinked, a folder removed whole —
  # only after a job finished successfully whose bundle still names the identical item (matched by
  # fingerprint). An item whose identity changed since the job was dispatched is never removed or
  # moved on the strength of that job, and an item whose identity cannot be read is never dispatched.

  # Contract:
  # In the `expert + request` shape, a failed job NEVER destroys its item: the item either stays in
  # the inbox — after a fresh transient failure or a deferral — or is moved whole into
  # the errors subfolder of the inbox's quarantine, at once after a non-transient failure and after
  # the fifth consecutive stale transient failure.

  # Contract:
  # In the `expert + request` shape, a finished job whose outcome carries the token `duplicate` never
  # opens an incident and never drains or retries its item: the item is moved whole into the
  # duplicates subfolder of the inbox's quarantine and the tick stays clean. Only when the item is
  # still in place and cannot be moved does the tick fail, as for any failed item, and the item stays
  # for a later tick.

  # Contract:
  # In the `command` shape, the routine NEVER removes the input item itself — the spawned command
  # owns moving or deleting it.

  # Contract:
  # In the `command` shape, a consumer that exits non-zero has its item moved to the errors subfolder
  # of the quarantine and does not fail the tick, unless the item is already gone or cannot be moved.
  # A consumer that cannot be spawned fails the tick and counts against its item; the fifth such
  # failure in a row moves the item to the errors subfolder.

  # Contract:
  # An item is dispatched only when it passes the routine's composite `filter`. An absent or empty
  # filter accepts every item; every declared sub-condition (`frontmatter`, `folder_note`,
  # `basename`) must pass; under `any_of`, passing any one alternative composite suffices. A folder
  # is judged by an empty frontmatter.

  # Contract:
  # One item that fails — a consumer command that cannot be spawned, a consumer that exits non-zero
  # while its item cannot be quarantined, a job dispatch that raises, or a quarantine or duplicate
  # move that fails — never stops the items after it in the same tick. The tick result then carries a non-zero
  # `exit` and a fixed-text `error` field with only the number of failed items, so the daemon records
  # a `routine_error`; a tick with a failed item is never reported as clean. Item names NEVER appear
  # in `error`, because the daemon classifies that text by substring and a name in it could be read
  # as a cause that halts the daemon; they are listed under `errors`, one entry per failed item with
  # its path, exit code and reason, capped, with the total under `errors_count`.

  # Contract:
  # A tick that cannot write the routine's state file NEVER reports as clean: `exit` is `-1`. The
  # failed write is listed under `errors` beside any failed item and counted in `errors_count`. When
  # the tick already failed for an item, its own fixed `error` text stays; otherwise `error` is the
  # fixed text `inbox: state write failed`. No item name appears in `error`.

  started = time.time()
  repo = Path(repo)
  inbox_rel = cfg[RoutineKey.INBOX_DIR]
  inbox_dir = repo / inbox_rel

  # guard: configured inbox dir does not exist — nothing to scan
  if not inbox_dir.exists():

    # guard: a declared external dir that is absent or dangling is a real failure, not an idle tick —
    # the daemon opens one folded `routine:<name>` incident from the non-zero exit
    if external_dirs.is_declared(repo, inbox_rel):
      return {
        TickResultKey.NAME: name, TickResultKey.EXIT: -1,
        TickResultKey.DURATION_SEC: time.time() - started,
        "dispatched_count": 0,
        # waiver: daemon error/trigger token, not an internal key
        TickResultKey.ERROR: f"external_dir_broken: {inbox_rel}",
      }
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: 0,
      TickResultKey.DURATION_SEC: time.time() - started,
      "dispatched_count": 0,
      TickResultKey.NOTE: "inbox_dir does not exist",
    }

  # the inbox is an operator-facing folder (often Dropbox-synced) — harness bookkeeping dirs
  # left behind by an agent that touched it must not accumulate there
  _remove_harness_artifacts(inbox_dir)

  # the routine's bookkeeping: waiting folders, spawn-failure counters, quarantine incidents, duplicate times
  book = inbox_items.InboxBook(repo = repo, routine = name, inbox_dir = inbox_dir)

  # failed items of the old quarantine layout join the errors subfolder, and duplicates past retention go
  book.relocate_legacy()
  book.purge_duplicates()
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  folder_globs = list(cfg.get("folder_glob") or [])

  # sorted for deterministic dispatch order
  candidates: list[Path] = []
  folders: list[Path] = []
  for entry in sorted(inbox_dir.iterdir()):
    # only visible entries are collected, and the quarantine folder never is
    if entry.name.startswith(".") or entry.name == inbox_items.QUARANTINE_DIR:
      continue

    # a symlink is operator state and is never collected or moved
    if entry.is_symlink():
      continue

    # a folder is an item only when its name matches a declared mask
    if entry.is_dir():
      if any(fnmatch.fnmatchcase(entry.name, pattern) for pattern in folder_globs):
        folders.append(entry)
      continue

    # only regular files are collected besides the masked folders
    if not entry.is_file():
      continue
    candidates.append(entry)

  # Optional composite filter — same matcher md-scan / git use. A non-markdown or
  # unreadable item parses to {}, so a `None`-accepting frontmatter predicate keeps
  # it; a value-requiring predicate naturally drops non-frontmatter items. A folder
  # carries no frontmatter of its own and is judged with an empty one.
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  flt = cfg.get("filter", {})
  if flt:
    kept = []
    for entry in candidates:
      try:
        # waiver: stdlib idiom, not a domain constant
        text = entry.read_text(errors = "replace", encoding = "utf-8")
      except OSError:
        text = ""

      # only items passing the composite filter are kept
      if not _match_filter(flt, frontmatter_parser.parse_frontmatter(text), entry):
        continue
      kept.append(entry)
    candidates = kept
    folders = [ folder for folder in folders if _match_filter(flt, {}, folder) ]

  # a folder becomes an item only once its manifest says it is complete; until then it waits
  unready: set[str] = set()
  for folder in folders:
    reason = inbox_items.FolderManifest.query_unready(folder)
    if reason is not None:
      unready.add(str(folder))
      book.note_unready(folder, reason)
      continue
    candidates.append(folder)
  candidates.sort()

  # folders that stopped waiting and items that left the quarantine folder close their incidents;
  # an item that left the inbox no longer carries a failure count
  book.settle(unready)
  book.forget_departed()

  # a routine whose conditions do not hold queues nothing new, yet the jobs it queued before are still settled
  if is_held:
    candidates = []

  # a command routine runs a subprocess, an expert routine dispatches a job per item
  if RoutineKey.COMMAND in cfg:
    result = _run_inbox_commands(repo, name = name, cfg = cfg, candidates = candidates, book = book,
                                 started = started)
  else:
    result = _dispatch_inbox_jobs(repo, name = name, cfg = cfg, candidates = candidates, book = book,
                                  started = started)
  failure = book.save()

  # guard: a tick that saved its bookkeeping reports as it stands
  if failure is None:
    return result

  # the bookkeeping could not be written: it is listed beside any failed item, and a tick that was clean
  # fails with a fixed text naming no item
  # waiver: tick-result field the daemon reads, written as a literal by every inbox tick result
  faults: list[dict] = list(result.get("errors") or [])
  _add_fault(faults, item = book.path, code = -1, reason = failure)
  return {
    **result, TickResultKey.EXIT: -1,
    # waiver: tick-result field the daemon reads, written as a literal by every inbox tick result
    "errors_count": int(result.get("errors_count") or 0) + 1,
    "errors": faults[:_ERRORS_REPORTED_MAX],
    TickResultKey.ERROR: result.get(TickResultKey.ERROR) or _INBOX_STATE_FAILED,
  }


def _add_fault(faults: list[dict], *, item: Path, code: int, reason: str) -> None:
  """
  Add one failed inbox item to the tick's fault list.

  Args:
    faults: The tick's fault list.
    item: The inbox item that failed.
    code: The exit code reported for it.
    reason: Why it failed.
  """
  faults.append({ "file": str(item), TickResultKey.EXIT: code, "stderr_tail": reason })


def _build_inbox_tick_result(name: str, *, started: float, dispatched: int, faults: list[dict], what: str) -> dict:
  """
  Build an inbox tick result.

  Args:
    name: Routine name.
    started: Unix time the tick started.
    dispatched: Items handed to the consumer on this tick.
    faults: Items that failed on this tick.
    what: What failed, named in the fixed error text.

  Returns:
    The tick result: clean when nothing failed, `exit = -1` with the failed items listed otherwise.
  """
  # a tick without faults is clean and reports only how many items went out
  if not faults:
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: 0,
      TickResultKey.DURATION_SEC: time.time() - started,
      "dispatched_count": dispatched,
    }

  # the count alone goes into `error`: the daemon classifies that text by substring, and a file
  # name or a consumer's own output in it could be read as a cause — both stay under `errors`
  return {
    TickResultKey.NAME: name, TickResultKey.EXIT: -1,
    TickResultKey.DURATION_SEC: time.time() - started,
    "dispatched_count": dispatched,
    "errors_count": len(faults),
    "errors": faults[:_ERRORS_REPORTED_MAX],
    TickResultKey.ERROR: f"inbox: {what} failed for {len(faults)} file(s)",
  }


def _run_inbox_commands(repo: Path, *, name: str, cfg: dict, candidates: list[Path], book: inbox_items.InboxBook,
                        started: float) -> dict:
  """
  Run the routine's command once per inbox item.

  Args:
    repo: Repository root.
    name: Routine name.
    cfg: Routine configuration dict.
    candidates: The items of this tick, files and ready folders.
    book: The routine's inbox bookkeeping.
    started: Unix time the tick started.

  Returns:
    The tick result.
  """
  timeout_sec = cfg.get(RoutineKey.TIMEOUT_SEC, DEFAULT_TIMEOUT_SEC)
  try:
    resolved_cmd = list(routine_commands.resolve_command(list(cfg[RoutineKey.COMMAND]), repo))
  except Exception as error:
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: -1,
      TickResultKey.DURATION_SEC: time.time() - started,
      TickResultKey.ERROR: f"inbox command resolution failed: {error}",
    }
  subprocess_env = { **os.environ, **build_routine_subprocess_env(cfg, name) }
  dispatched = 0

  # the items whose consumer could not be run — candidates are sorted, so stopping at the first
  # would retry that same item first on every tick and never reach the items behind it
  faults: list[dict] = []
  for candidate in candidates:
    try:
      # blocking — one process at a time, no parallel spawns
      proc = subprocess.run(
        [ *resolved_cmd, str(candidate.resolve()) ],
        cwd = str(repo),
        timeout = timeout_sec,
        capture_output = True,
        text = True,
        env = subprocess_env,
        check = False, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace"
      )
    except Exception as error:
      # a consumer that could not start is retried, up to the limit, then the item is quarantined
      attempts = book.add_transient_failure(candidate)
      reason = f"spawn failed: {error}"
      if attempts >= inbox_items.TRANSIENT_LIMIT and book.quarantine(candidate, attempts = attempts,
                                                                       reason = reason):
        continue
      _add_fault(faults, item = candidate, code = -1, reason = reason)
      continue

    # a consumer that ran and reported failure through its exit code sends the item to quarantine
    if proc.returncode != 0:
      tail = (proc.stderr or "")[-_STDERR_TAIL_CHARS:].strip()
      reason = f"exit {proc.returncode}: {tail}" if tail else f"exit {proc.returncode}"

      # an item the consumer already moved away, or one the move fails on, fails the tick instead
      if not book.quarantine(candidate, attempts = book.transient.get(str(candidate), 0) + 1, reason = reason):
        _add_fault(faults, item = candidate, code = proc.returncode, reason = tail)
      continue
    book.reset(candidate)
    dispatched += 1

  # some consumer run faulted — the tick is a failure, reported after every item had its turn
  return _build_inbox_tick_result(name, started = started, dispatched = dispatched, faults = faults,
                                  what = _INBOX_CONSUMER_STEP)


def _dispatch_inbox_jobs(repo: Path, *, name: str, cfg: dict, candidates: list[Path], book: inbox_items.InboxBook,
                         started: float) -> dict:
  """
  Reconcile finished inbox jobs, then dispatch one job per remaining inbox item.

  Args:
    repo: Repository root.
    name: Routine name.
    cfg: Routine configuration dict.
    candidates: The items of this tick, files and ready folders.
    book: The routine's inbox bookkeeping.
    started: Unix time the tick started.

  Returns:
    The tick result.
  """
  # the expert branch renders one request per candidate item
  expert = cfg[RoutineKey.EXPERT]
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  request_template = cfg["request"]
  protocols = routine_protocols(cfg)
  folder_protocols = protocols if inbox_items.INBOX_PROTOCOL in protocols else [ *protocols,
                                                                                 inbox_items.INBOX_PROTOCOL ]

  # the dispatch surface takes a real path; symlinks are resolved so a daemon started through a
  # symlinked checkout writes the same bundle paths as one started through the canonical one
  target_repo = Path(repo).resolve()

  # how long a deferred bundle waits before its input is offered to the queue again
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  deferred_window = float(cfg.get("deferred_retry_sec", DEFERRED_RETRY_AGE_SEC))

  # the items whose quarantine move failed, reported with the dispatch faults
  faults: list[dict] = []
  for done_job in expert_runtime.completed_dedup_jobs(target_repo, expert):
    fault = _reconcile_inbox_job(target_repo, expert = expert, done_job = done_job, book = book,
                                 deferred_window = deferred_window)
    if fault is not None:
      faults.append(fault)

  # every surviving candidate becomes one dispatched job
  dispatched = 0
  for candidate in candidates:
    # guard: reconcile (or an external actor) drained or quarantined this item — nothing to send
    if not candidate.exists():
      continue
    fingerprint = _item_fingerprint(candidate)

    # guard: the item's identity cannot be read, so the retire pass would have nothing to
    # check the path against before deleting it — leave it for a later tick rather than
    # dispatch work whose input can be swapped out underneath it unnoticed
    if fingerprint is None:
      continue
    request = _render_template(request_template, { "file": str(candidate) })
    try:
      result = expert_runtime.dispatch_job(
        target_repo, expert, request,
        protocols = folder_protocols if candidate.is_dir() else protocols,
        dedup_key = str(candidate), dispatched_by = name,
        dedup_fingerprint = fingerprint,
        parallel = _render_parallel(target_repo, cfg, { "file": str(candidate) }),
      )
    except Exception as error:
      _add_fault(faults, item = candidate, code = -1, reason = f"dispatch raised: {error}")
      continue

    # an in-flight or parked bundle already owns this item
    if result.get(JobCollectKey.STATUS) == JobStatus.ALREADY_QUEUED:
      continue
    dispatched += 1

  # some dispatch or quarantine failed — the tick is a failure, reported after every item had its turn
  return _build_inbox_tick_result(name, started = started, dispatched = dispatched, faults = faults,
                                  what = _INBOX_DISPATCH_STEP)


def _reconcile_inbox_job(repo: Path, *, expert: str, done_job: dict, book: inbox_items.InboxBook,
                         deferred_window: float) -> dict | None:
  """
  Settle one finished inbox job against the item it ran on.

  A success drains the item, a failure of the work quarantines it into the errors subfolder, and a duplicate
  outcome sets it aside into the duplicates subfolder without a failure or a report. A spawn-level fault is
  retried and a deferral waits.

  Args:
    repo: Resolved repository root that hosts the job queue.
    expert: Expert name.
    done_job: One finished-bundle descriptor as returned by `completed_dedup_jobs`.
    book: The routine's inbox bookkeeping.
    deferred_window: Seconds a deferred bundle stays parked before its item returns.

  Returns:
    A fault entry when the item had to be quarantined or set aside as a duplicate and could not be moved,
    `None` otherwise.
  """

  # Domain(runtime.routines):
  # # Inbox failure handling and retry aging
  # A failed inbox item is not left in the inbox as a dead letter waiting for triage: what happens to it depends
  # on the kind of outcome. A failure of the work itself moves the item at once into the errors folder of the
  # inbox's quarantine and reports it, so the operator hears of it and the inbox is not clogged by input that
  # cannot be processed. An item the work reports as a duplicate, already present in the domain data with
  # nothing left to import, is not a failure: it is neither drained nor retried but set aside into the
  # duplicates folder of the quarantine, with no report and no effect on the failure count. A spawn-level
  # fault, where the work never actually ran, is retried: once its result is about an hour old the item is
  # dispatched again, on the assumption that whatever broke the spawn has likely cleared by then. Such faults
  # are counted per item, in a row; the fifth consecutive one quarantines the item, since a
  # cause that survives five attempts will not clear on its own, and a success clears the count. A deferral,
  # where the work ran but found the input not actionable yet, waits on something outside the system, typically
  # an operator creating a record the work depends on. Its window defaults to a full day and can be widened per
  # routine; retiring it sooner would only re-observe the same unchanged world on every tick. A deferral
  # neither counts toward the quarantine limit nor resets the count.

  item = Path(done_job[JobCollectKey.DEDUP_KEY])
  status = done_job[JobCollectKey.STATUS]
  job_id = done_job[JobCollectKey.JOB_ID]

  # the deferral has waited out its window — offer the item to the queue again, its counter as it was
  if _is_returnable_deferral(done_job, window_sec = deferred_window):
    expert_runtime.consume_job(repo, expert, job_id)
    return None

  # a still-waiting deferral and a fresh spawn fault stay parked behind their bundle
  transient = done_job.get(JobCollectKey.CATEGORY) == JobErrorCategory.TRANSIENT
  if status == JobStatus.DEFERRED or (status != JobStatus.DONE and transient
                                      and not _is_retryable_transient(done_job)):
    return None

  # Domain(runtime.routines):
  # # Same-path item identity in a destructive inbox queue
  # An item arriving at a location an inbox routine has already seen is not necessarily the same unit of work
  # as before: an external producer can drop an unrelated file or folder under a name it has reused. An item's
  # identity is taken at dispatch time. A file is identified by its own metadata. A folder asset is identified
  # by the directory itself together with the content of its manifest, which lists the size and digest of every
  # file in it, so a replaced directory and a changed manifest both read as a different folder. Before a
  # finished job is allowed to act on the input it was dispatched against, whether to remove it after success
  # or to quarantine it after failure, the item's identity at that path is checked against the recorded one. A
  # mismatch means a different item has since taken that name, so the finished result is discarded without
  # touching the item, its failure count starts from scratch, and the fresh arrival is picked up as its own
  # unit of work on a later tick. A job dispatched before identities were recorded has nothing to compare
  # against, so its input is taken to be the same item and is handled as before. An item whose identity cannot
  # be read is not dispatched at all.

  # the path now holds a different item than the one the job processed — an operator dropped a
  # fresh one under a name the inbox has seen before (bank exports reuse names), and draining or
  # quarantining it here would act on work never done; the stale bundle retires and the fresh
  # item counts from scratch
  if not _is_same_file(item, done_job.get(JobCollectKey.DEDUP_FINGERPRINT)):
    expert_runtime.consume_job(repo, expert, job_id)
    book.reset(item)
    return None

  # a duplicate of what the domain data already holds is set aside, never reported as a failure
  if status == JobStatus.DONE and inbox_items.DUPLICATE_OUTCOME in done_job.get(JobCollectKey.OUTCOME, []):
    if not book.set_aside_duplicate(item) and (item.exists() or item.is_symlink()):
      return { "file": str(item), TickResultKey.EXIT: -1, "stderr_tail": _DUPLICATE_MOVE_FAILED }
    expert_runtime.consume_job(repo, expert, job_id)
    return None

  # success drains the item: a file is unlinked, a folder removed whole
  if status == JobStatus.DONE:
    _remove_inbox_item(item)
    book.reset(item)
    expert_runtime.consume_job(repo, expert, job_id)
    return None

  # a stale spawn fault re-dispatches the item until the limit, then the item is quarantined
  if transient:
    attempts = book.add_transient_failure(item)
    if attempts < inbox_items.TRANSIENT_LIMIT:
      expert_runtime.consume_job(repo, expert, job_id)
      return None
  else:
    attempts = book.transient.get(str(item), 0) + 1

  # a failure of the work itself, or the last spawn fault, sends the item to quarantine; an item still in
  # place that could not be moved stays parked behind its bundle with its count, and fails the tick
  reason = done_job.get(JobCollectKey.MESSAGE) or f"job {job_id} failed"
  if not book.quarantine(item, attempts = attempts, reason = reason) and (item.exists() or item.is_symlink()):
    return { "file": str(item), TickResultKey.EXIT: -1, "stderr_tail": _QUARANTINE_MOVE_FAILED }
  expert_runtime.consume_job(repo, expert, job_id)
  return None


def _remove_inbox_item(item: Path) -> None:
  """
  Remove an inbox item whose work is done.

  Notes:
    - Failures are ignored; the expert may have filed the item away itself.

  Args:
    item: The inbox item, a file or a folder.
  """
  try:
    # a folder goes whole, a file is unlinked; a missing item is the expected post-success state
    if item.is_dir() and not item.is_symlink():
      shutil.rmtree(item)
    else:
      item.unlink()
  except OSError:
    pass


def dispatch_schedule(repo: Path, name: str, cfg: dict) -> dict:
  """
  Dispatch the routine's work once on every invocation, without checking any schedule.

  The daemon-level `due_routines` decides when this handler runs; the handler
  itself just dispatches. Two sub-shapes (validator enforces exactly-one):

    - `command`: spawn subprocess (delegates to `dispatch_subprocess`).
    - `expert + request`: dispatch a single job to the named expert.

  Notes:
    - A `command` run that exits 0 closes the incidents an earlier run of the routine reported and this one did
      not.
    - A queued job records the routine's name.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.
    cfg: Routine configuration dict.

  Returns:
    The standard tick result dict — `exit = 0` and `dispatched_count = 1` on
    success; `exit = -1` with an `error`, and no job queued, when the routine's `parallel` object is refused.
  """
  started = time.time()

  # a command routine delegates straight to the subprocess dispatcher
  if RoutineKey.COMMAND in cfg:
    sub_cfg = { RoutineKey.COMMAND: cfg[RoutineKey.COMMAND] }
    if RoutineKey.TIMEOUT_SEC in cfg:
      sub_cfg[RoutineKey.TIMEOUT_SEC] = cfg[RoutineKey.TIMEOUT_SEC]

    # the delegate builds the subprocess environment from the config it is handed, so every field
    # that reaches that environment has to survive the prune
    for carried in ( "protocol", RoutineKey.PROTOCOLS, RoutineKey.HOOKS_ENABLED, RoutineKey.GIT_AUTHOR ):
      if carried in cfg:
        sub_cfg[carried] = cfg[carried]

    # a clean run is the evidence that what an earlier run reported and this one did not is over
    run = error_ledger.new_id()
    result = dispatch_subprocess(Path(repo), name, sub_cfg, run = run)
    if result.get(TickResultKey.EXIT) == 0:
      incident_closers.close_unrepeated(Path(repo), name, run)
    return result

  # the expert branch renders the request template against the current time
  expert = cfg[RoutineKey.EXPERT]
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  request_template = cfg["request"]
  now = datetime.now(UTC)
  fire = {
    "cron_fire_ts": now.isoformat(),
    "cron_fire_unix": str(int(now.timestamp())),
  }
  request = _render_template(request_template, fire)

  # the dispatch surface takes a real path; symlinks are resolved so a daemon started through a
  # symlinked checkout writes the same bundle paths as one started through the canonical one
  target_repo = Path(repo).resolve()

  # guard: a refused declaration of what the job changes queues no job, and the tick says why
  try:
    parallel = _render_parallel(target_repo, cfg, fire)
  except (KeyError, ValueError) as error:
    return {
      TickResultKey.NAME: name, TickResultKey.EXIT: -1,
      TickResultKey.DURATION_SEC: time.time() - started,
      TickResultKey.ERROR: f"{RoutineKey.PARALLEL} refused: {error}",
    }

  # one job per fire
  expert_runtime.dispatch_job(
    target_repo, expert, request,
    protocols = routine_protocols(cfg), routine = name, dispatched_by = name,
    parallel = parallel,
  )
  return {
    TickResultKey.NAME: name, TickResultKey.EXIT: 0,
    TickResultKey.DURATION_SEC: time.time() - started,
    "dispatched_count": 1,
  }


def is_schedule_due(name: str, cfg: dict, now_unix: float, last_run_unix: float) -> bool:
  # waiver: `name` kept for symmetry with other routine helpers (see docstring); unused here
  # pylint: disable=unused-argument
  """
  Return whether a `schedule` routine has crossed a fire boundary since last_run.

  Wraps `cron.due_since` with unix-time arguments so the daemon-level scheduler
  can mix interval-based and cron-based routines uniformly.

  Args:
    name: Routine name (unused; kept for symmetry with other routine helpers).
    cfg: Routine configuration dict containing the `cron` expression.
    now_unix: Current time as a unix timestamp.
    last_run_unix: Timestamp of the previous run, or `0` if the routine has
      never run.

  Returns:
    True if the cron expression has fired at least once since `last_run_unix`;
    False otherwise.
  """
  spec = cron.parse(cfg["cron"])
  # waiver: inline numeric/default literal, not a domain constant
  epoch = datetime(1970, 1, 1, tzinfo = UTC)
  last_run_dt = (
    datetime.fromtimestamp(last_run_unix, tz = UTC)
    if last_run_unix > 0 else epoch
  )
  now_dt = datetime.fromtimestamp(now_unix, tz = UTC)
  return cron.due_since(spec, last_run_dt, now_dt)


def dispatch_git(repo: Path, name: str, cfg: dict) -> dict:
  """
  Watch local HEAD and fire one dispatch per matching item, owed retry items first.

  Two sub-shapes (validator enforces exactly-one):

    - `expert + request`: render `request` with the item dict's templating vars
      and dispatch a job to `expert`.
    - `command`: spawn `command + [<item-as-json>]` as a blocking subprocess,
      one item at a time, no parallel spawns. The item-json is a one-line JSON
      encoding of the per-watch item dict (e.g. `{"sha":"...","subject":"...",...}`).
      An item whose worker exits non-zero is recorded in `failed_items` and
      retried, ahead of any fresh item, on a later tick; the cursor still
      advances past it so one broken item never stalls the rest. A spawn that
      raises (a timeout, an OS error) does not end the tick before the state
      write: that item and every item not yet attempted are recorded in
      `failed_items` too, the faulted item last, behind the items the fault
      left unattempted, and the tick then returns the failure. The failure
      detail names the exception class and its own text; for a timeout it
      names the seconds the worker ran past and the tail of its stderr.
      A worker that outlives its timeout is first sent SIGTERM and given a
      grace period to exit on its own before it is killed.

  `last_seen_sha` is tracked in `state.json`'s `git_watch.<name>` block. First
  run records the current ref, also as `first_seen_sha`, and dispatches nothing (no history backfill).
  Non-ancestor (force-push / rebase) resets baseline and computes no fresh
  items over the discarded range; any `failed_items` still reachable from the
  new ref are dispatched regardless (an unreachable one is dropped instead, and
  so is one the current request template can no longer render).

  `remote` is read from config but ignored by the watch — remote sync is the
  daemon's responsibility (`daemon.git.remote_sync`). The field is kept for
  schema back-compat (vestigial; not rejected).

  Guarantees:
    - `last_seen_sha` always advances to the tick's HEAD by the time the tick returns, on every tick
      after the first that got as far as dispatching — including a tick whose range was discarded by a
      force-push or rebase and a tick that ends in a worker spawn failure. A tick that fails earlier
      (not a git repo, HEAD unreadable, command unresolvable, a fresh item the request template
      cannot render) leaves it where it was.
    - Owed retry items are dispatched before any fresh item, and the state recording that they are no longer owed
      is written even when a fresh item then fails the tick, so an owed item is never dispatched twice because a
      later fresh item failed.
    - When a command worker's spawn fails, `error` of the tick result is fixed text; the exception's own text, which
      can carry the whole argv, never appears in `error`, and the detail travels under `errors`. That detail
      names the exception class and its own text; for a timeout it names the seconds the worker ran past and the
      tail of its stderr instead, and it never contains the worker's argv.
    - A command worker that outlives its timeout is first sent SIGTERM and given a grace period to finish and
      exit on its own; only a worker still alive after the grace period is killed.
    - When spawning a command worker raises, the tick loses no finished work: items that already
      succeeded are not replayed, items that exited non-zero earlier stay owed, and the item whose
      spawn failed together with every item not yet attempted is owed to the next tick. The failure
      is reported only after that state is stored.
    - The first tick after a watch is configured never backfills prior history; it records the
      current HEAD as the baseline and dispatches nothing.
    - A commit whose message carries the `Lazy-Watch: skip` trailer contributes no item to any
      watch; a path it changed is judged by the newest ordinary commit of the range that changed the
      path the same way, or not at all. A path whose history cannot be read is never dropped for it.
    - An item a worker subprocess failed on is retried on a later tick, ahead of any fresh item, for
      as long as its commit stays reachable from HEAD; once history rewrites it away it is dropped
      rather than redelivered.
    - A stored retry item that the routine's current request template can no longer render is dropped,
      not kept: the tick goes on, the cursor advances, and that one tick reports the drop with a
      non-zero `exit` and an `error` of fixed text and a count, never naming the item. Only a fresh
      item that cannot be rendered fails the tick as a defect of the routine's configuration, with
      the cursor left where it was.
    - When a worker reports the members of a multi-path unit it did not handle, the retry carries
      only those members, in the order the worker reported them, also when the worker was stopped at
      its timeout; without such a report the unit is retried whole. A narrowed rename unit
      keeps `old_paths` aligned index by index with `paths`.
    - A fresh item is dispatched only when it passes the routine's composite `filter`: an absent or
      empty filter accepts every item, declared sub-conditions must all pass, and under `any_of`
      passing any one alternative suffices.
    - A command worker that exits non-zero on one item never stops the items after it in the same tick.
      A tick that leaves any item failing, whether the worker exited non-zero or its spawn faulted, is
      never reported as clean: the result carries a non-zero `exit` and an `error` field, so the daemon
      records a `routine_error`. The failed item is retried on the next tick.
    - The first run records the commit it starts from also as `first_seen_sha`; no later tick adds, moves or removes
      it.

  Notes:
    - Owed retry items are dispatched before fresh items are rendered, so a fresh item that cannot be rendered
      never keeps an owed item waiting.
    - Blocks while each command worker runs, up to its timeout plus the grace period.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.
    cfg: Routine configuration dict.

  Returns:
    The standard tick result dict — `exit = 0` with `dispatched_count` on
    success, `exit = -1` and an `error` field on failure; for a failed spawn `error` is fixed text and the
    detail sits under `errors`. A tick that leaves an item failing
    returns a non-zero `exit` and an `error` as well, with the cursor advanced and the other
    items run as before. A stored retry item the current request template can no longer render is dropped and
    the tick goes on, but that tick too returns a non-zero `exit` and an `error`.
  """

  # Contract:
  # The first run MUST record the commit it starts from also as `first_seen_sha`, and no later tick adds, moves or
  # removes it: a state migration and the cleanup of removed routines read it to tell a watch that has read nothing
  # before that commit from one that took its place over.

  # Contract:
  # `last_seen_sha` always advances to the tick's HEAD by the time the tick returns, on every tick
  # after the first that got as far as dispatching — including a tick whose range was discarded by a
  # force-push or rebase and a tick that ends in a worker spawn failure. A tick that fails earlier
  # (not a git repo, HEAD unreadable, command unresolvable, a fresh item the request template cannot
  # render) leaves it where it was. The very first tick after a watch is configured records the current HEAD as the
  # baseline and dispatches nothing; no prior history is ever backfilled. An item a worker subprocess failed
  # on is retried on a later tick, ahead of any fresh item, for as long as its commit stays reachable
  # from HEAD; once history rewrites it away it is dropped rather than redelivered.

  # Contract:
  # A stored retry item that the routine's current request template can no longer render is dropped,
  # not kept: the tick goes on, the cursor advances, and that one tick reports the drop with a
  # non-zero `exit` and an `error` of fixed text and a count, never naming the item. Only a fresh
  # item that cannot be rendered is a defect of the routine's configuration: it fails the tick and
  # leaves the cursor where it was.

  # Contract:
  # Owed retry items are dispatched before any fresh item, and the state recording that they are no longer
  # owed is written even when a fresh item then fails the tick, so an owed item is NEVER dispatched twice
  # because a later fresh item failed.

  # Contract:
  # When spawning a command worker raises (a timeout, an OS error), the tick loses no finished work:
  # items that already succeeded in the tick are not replayed, items that exited non-zero earlier in
  # the tick stay owed, and the item whose spawn failed together with every item of the tick not yet
  # attempted, retry and fresh alike, is owed to the next tick. Only after that state is stored does
  # the tick report the failure (`exit = -1`, error `command_dispatch_failed`).

  # Contract:
  # When a command worker's spawn fails, `error` of the tick result is fixed text; the exception's own text,
  # which can carry the whole argv, NEVER appears in `error`, and the detail travels under `errors`.
  # That detail names the exception class and its own text; for a timeout it names the seconds the worker
  # ran past and the tail of its stderr instead. The worker's argv NEVER appears in it.

  # Contract:
  # A command worker that outlives its timeout is first sent SIGTERM and given a grace period to finish
  # and exit on its own; only a worker still alive after the grace period is killed.

  # Contract:
  # A commit whose message carries the `Lazy-Watch: skip` trailer contributes no item to any watch.
  # A path it changed is judged by the newest ordinary commit of the range that changed the path
  # the same way, or not at all when there is none. A path whose history cannot be read is never
  # dropped on account of the trailer.

  # Contract:
  # When a command worker fails on a multi-path unit and reports the members it did not handle
  # under `failed_paths` in a JSON object on the last non-blank line of its stdout, only those
  # members are retried, in the order the worker reported them. The same holds for a worker that
  # was stopped at its timeout and reported before it ended. With no such report, or a report
  # naming none of the unit's members, the unit is retried whole. A narrowed rename unit keeps
  # `old_paths` aligned index by index with `paths`.

  # Contract:
  # A fresh item is dispatched only when it passes the routine's composite `filter`. An absent or
  # empty filter accepts every item; every declared sub-condition (`frontmatter`, `folder_note`,
  # `basename`) must pass; under `any_of`, passing any one alternative composite suffices.

  # Contract:
  # A command worker that exits non-zero on one item never stops the items after it in the same
  # tick. A tick that leaves any item failing, whether the worker exited non-zero or its spawn
  # faulted, is never reported as clean: the result carries a non-zero `exit` and an `error`
  # field, so the daemon records a `routine_error`. The failed item is retried on the next tick.

  started = time.time()
  repo = Path(repo)

  # the watched git dir may sit below the repo root the routine is registered in
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  work_dir = (repo / cfg.get("repo_dir", ".")).resolve()

  # the branch key is required by the schema; the subscript fails loudly on a config that lacks it
  # waiver: the read is the point — the subscript validates the field's presence, and its value is unused here
  _branch = cfg[RoutineKey.BRANCH]  # noqa: F841
  watch = cfg["watch"]
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  path_filter = cfg.get("path_filter")

  # guard: work_dir is not a git repo (worktree-aware probe)
  # waiver: filesystem path idiom, not a domain constant
  if not (work_dir / ".git").exists() and not (work_dir.is_dir() and _is_git_dir(work_dir)):
    # waiver: one-off routine-outcome note/reason token, not an internal key
    return _err(name, started, "not_a_git_repo", f"{work_dir} is not a git repo")

  # current HEAD is the upper bound of the range this tick scans
  try:
    head_sha = subprocess.check_output(
      [ "git", "rev-parse", "HEAD" ],
      cwd = str(work_dir), text = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).strip()
  except subprocess.CalledProcessError as error:
    # waiver: one-off routine-outcome note/reason token, not an internal key
    return _err(name, started, "rev_parse_failed", str(error))

  # the last-seen sha, and any items a previous tick's worker failed on, are per-routine
  # state carried across ticks
  state = runtime_state.load(repo)
  git_state = state.setdefault(StateKey.GIT_WATCH, {}).setdefault(name, {})
  last_seen = git_state.get(StateKey.LAST_SEEN_SHA)

  # Domain(runtime.routines):
  # # Git-watch baseline and force-push detection
  # A git watch remembers, per watch, the commit it last scanned up to — its baseline. The very first
  # tick after a watch is configured has no baseline yet: it records the current commit as the
  # starting point and dispatches nothing, so a watch never floods on the whole prior history the
  # moment it is turned on. That starting commit stays on record as such, so that a rename that
  # arrives later can tell a watch that has read nothing from one that has its own place. On every
  # later tick, the baseline commit is checked for reachability from the current commit; when it is
  # still reachable, the range between the two is ordinary forward history and every matching item in
  # it is fresh work. When the baseline is no longer reachable — a force-push or a rebase discarded it
  # — the watch treats the discarded range as having produced no fresh items rather than guessing at
  # what might have been rewritten, and simply resets its baseline to the current commit. A previously
  # failed item is retried independently of this reset, but only while its own commit is still
  # reachable from the current commit; one that history has rewritten away is dropped instead of being
  # replayed against a commit it no longer descends from.

  # guard: first run — record baseline, dispatch nothing (nothing could have failed yet)
  if last_seen is None:
    runtime_state.update(
      repo,
      lambda stored: stored.setdefault(StateKey.GIT_WATCH, {}).setdefault(name, {}).update(
        { StateKey.LAST_SEEN_SHA: head_sha, StateKey.FIRST_SEEN_SHA: head_sha }
      )
    )
    # waiver: one-off routine-outcome note/reason token, not an internal key
    return _ok(name, started, dispatched_count = 0, note = "first_run_baseline_recorded")

  # Items a previous tick's worker subprocess exited non-zero on are retried before any fresh
  # work — the whole point of tracking them is that a broken item must not strand the wake
  # behind it until an unrelated commit happens to wake this routine again. An entry whose sha
  # history no longer knows (force-push / rebase rewrote it away) degrades gracefully: dropped
  # rather than replayed, using the same ancestry discipline the force-push guard below uses.
  stored_failed = git_state.get(StateKey.FAILED_ITEMS, [])
  retry_items = [
    entry for entry in stored_failed
    # waiver: `_compute_git_items`'s per-watch item-shape key, not a reusable domain key
    if entry.get("sha") and _is_ancestor(work_dir, entry["sha"], head_sha)
  ]
  dropped_count = len(stored_failed) - len(retry_items)

  # guard: ref hasn't moved and nothing is pending retry — a plain no-op tick
  if last_seen == head_sha and not retry_items and not dropped_count:
    return _ok(name, started, dispatched_count = 0)

  # decide what fresh work (if any) this tick's range contributes; retry items that survived
  # the ancestry check above are unaffected either way and still get dispatched below
  fresh_items: list[dict] = []
  force_pushed = last_seen != head_sha and not _is_ancestor(work_dir, last_seen, head_sha)

  # an ordinary forward range is scanned for fresh items; a force-pushed range was discarded
  # and contributes none
  if not force_pushed and last_seen != head_sha:
    # the watch mode decides what a single item is (a commit, a path, a rename pair)
    fresh_items = _compute_git_items(
      work_dir, last_seen, head_sha, watch, path_filter,
      watch_runtime_trees = bool(cfg.get(WATCH_RUNTIME_TREES_KEY, False)),
      pair_renames = bool(cfg.get(PAIR_RENAMES_KEY, False)),
    )

    # a commit the author marked with the skip trailer is invisible to the watch: its own items
    # go, and a path it was the last to touch is re-keyed to the newest unmarked commit instead
    if fresh_items:
      fresh_items = _drop_skipped_commits(work_dir, fresh_items, f"{last_seen}..{head_sha}")

    # Optional composite filter — same matcher md-scan / inbox use. Items carrying a
    # file `path` are evaluated against their parsed frontmatter; an unreadable or
    # frontmatter-less file (a deletion, or code with no frontmatter) parses to {}, so
    # a `None`-accepting filter keeps it. Path-less items (e.g. new_commits watch) run
    # through the matcher too, with empty frontmatter and no path, so the folder_note
    # (and any) predicate is honoured — folder_note: true excludes them.
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    flt = cfg.get("filter", {})
    if flt:
      kept = []
      for item in fresh_items:
        # waiver: small internal subkey, not a reusable domain key
        rel = item.get("path")

        # an item with no file path is matched against {} / path=None so the
        # folder_note (and any) predicate decides; not-a-folder-note by definition.
        if rel is None:
          if _match_filter(flt, {}, None):
            kept.append(item)
          continue
        try:
          # waiver: stdlib idiom, not a domain constant
          text = (work_dir / rel).read_text(errors = "replace", encoding = "utf-8")
        except OSError:
          text = ""

        # only items passing the composite filter are kept
        if not _match_filter(flt, frontmatter_parser.parse_frontmatter(text), rel):
          continue
        kept.append(item)
      fresh_items = kept

    # an expert never wakes on the commit it authored itself — dropped before grouping, so a
    # batch is never assembled out of the expert's own paths
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    if fresh_items and RoutineKey.EXPERT in cfg:
      fresh_items = _drop_self_authored(repo, cfg[RoutineKey.EXPERT], fresh_items)

    # the unit of work — the `group` mode folds the surviving file-level items AFTER the filter
    # and the self-author drop, so a worker is invoked once per unit over its members. The
    # default is the whole tick as one unit, the one shape that cannot fan out; a consumer that
    # wants a unit per file, per directory, or per declared directory glob says so.
    # waiver: git watch-mode token, single-source set in VALID_GIT_WATCH, not a reusable cross-module key
    mode = cfg.get(GROUP_KEY, GROUP_ALL)
    # waiver: git watch-mode token, single-source set in VALID_GIT_WATCH, not a reusable cross-module key
    if fresh_items and watch != "new_commits" and mode != GROUP_FILE:
      fresh_items = _group_git_items(work_dir, fresh_items, mode, f"{last_seen}..{head_sha}")

  # a command routine receives the items as a subprocess payload, not as jobs; retries go
  # first, so a broken item gets its next attempt before any fresh item is even tried
  # limit: retried items skip the composite filter re-match; re-run it over `retry_items` if filter drift matters
  next_failed_items = retry_items
  spawn_fault: str | None = None
  stale_count = 0
  if RoutineKey.COMMAND in cfg:
    timeout_sec = cfg.get(RoutineKey.TIMEOUT_SEC, DEFAULT_TIMEOUT_SEC)
    try:
      resolved_cmd = list(routine_commands.resolve_command(list(cfg[RoutineKey.COMMAND]), repo))
    except Exception as error:
      # waiver: one-off routine-outcome note/reason token, not an internal key
      return _err(name, started, "command_resolution_failed", str(error))
    subprocess_env = { **os.environ, **build_routine_subprocess_env(cfg, name) }
    still_failing = []

    # the item whose spawn faulted is owed last, behind every item the fault left unattempted —
    # retries run first, so an item that faults on every tick would otherwise be tried ahead of
    # the items behind it forever and they would never run
    faulted_entry: dict | None = None
    for item in retry_items + fresh_items:
      # a retried item carries its own `reason` from a prior failure — strip it before
      # resending the item-json payload; the worker only ever expects the raw item shape
      # waiver: this module's own FAILED_ITEMS entry key, not a reusable domain key
      clean_item = { key: value for key, value in item.items() if key != "reason" }

      # an earlier spawn of this tick faulted — nothing more is attempted, and the item is owed
      # to the next tick exactly like the one that faulted
      if spawn_fault is not None:
        # waiver: this module's own FAILED_ITEMS entry key, not a reusable domain key
        still_failing.append({ **clean_item, "reason": "not attempted: an earlier spawn of the tick failed" })
        continue
      payload = json.dumps(clean_item, sort_keys = True)
      try:
        # blocking — one process at a time, no parallel spawns
        proc = _run_command_worker([ *resolved_cmd, payload ], cwd = repo, timeout_sec = timeout_sec,
                                   env = subprocess_env)
      except Exception as error:
        # the spawn itself faulted (e.g. TimeoutExpired) rather than the worker reporting a
        # clean non-zero exit — the item and everything after it are owed to the next tick, and
        # the state write below still closes the range, so the work the earlier items of this
        # tick finished is not replayed and the range does not grow tick after tick
        spawn_fault = _describe_spawn_fault(error)

        # a worker stopped at its timeout may have named the members it did not handle before it ended
        stdout = getattr(error, "stdout", None)
        owed_item = _narrow_failed_item(clean_item, stdout) if isinstance(stdout, str) else clean_item
        # waiver: this module's own FAILED_ITEMS entry key, not a reusable domain key
        faulted_entry = { **owed_item, "reason": f"spawn failed: {spawn_fault}"[:_REASON_MAX_CHARS] }
        continue

      # worker failed on this item — keep it for the next tick's retry pass; the cursor
      # still advances below so one broken item never stalls the whole conveyor
      if proc.returncode != 0:
        # the stored reason is bounded so a chatty worker can't grow state.json without limit
        stderr_tail = proc.stderr[-_REASON_MAX_CHARS:].strip() if proc.stderr else ""
        still_failing.append({
          **_narrow_failed_item(clean_item, proc.stdout),
          "reason": f"exit {proc.returncode}: {stderr_tail}",
        })

    # the faulted item joins the owed list behind the unattempted ones
    if faulted_entry is not None:
      still_failing.append(faulted_entry)
    next_failed_items = still_failing
  else:
    expert = cfg[RoutineKey.EXPERT]
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    request_template = cfg["request"]
    protocols = routine_protocols(cfg)

    # the dispatch surface takes a real path; symlinks are resolved so a daemon started through a
    # symlinked checkout writes the same bundle paths as one started through the canonical one
    target_repo = Path(repo).resolve()

    # the watched repository may be another one than the routine's, and then its paths are counted from elsewhere
    watched: Path | None = None
    parallel_template = cfg.get(RoutineKey.PARALLEL)
    if parallel_template is not None and (toplevel := query_checkout_toplevel(work_dir)) != target_repo:
      watched = toplevel

    # a dedup key stays held until the asker says it is done with the answer, and a git watch
    # has no result to collect — so release this routine's own finished bundles first, or the
    # first change to a place would be the last one that ever dispatched for it
    for done_job in expert_runtime.completed_dedup_jobs(target_repo, expert):
      done_key = done_job.get(JobCollectKey.DEDUP_KEY)
      if isinstance(done_key, str) and done_key.startswith(f"{name}:"):
        expert_runtime.consume_job(target_repo, expert, done_job[JobCollectKey.JOB_ID])

    # the owed pass: an item an earlier tick could not dispatch is rendered and dispatched before
    # any fresh item is even rendered, so nothing a fresh item does can make it be dispatched twice
    undispatched: list[dict] = []
    sent: list[dict] = []
    batch: list[tuple[dict, dict]] = []
    for queued_item in retry_items:
      # a retried item carries the `reason` of its earlier failure — the request is rendered
      # from the raw item shape alone
      # waiver: this module's own FAILED_ITEMS entry key, not a reusable domain key
      item = { key: value for key, value in queued_item.items() if key != "reason" }
      try:
        # a variable the item lacks is the same defect in what the job declares it changes as in its request
        _render_template(parallel_template, item)
        batch.append((item, _render_template(request_template, item)))
      except KeyError:
        # a stored item the current template cannot render was stored before the operator changed
        # the routine's grouping or template; no later tick could render it either, so it is
        # dropped instead of owed, and the tick goes on and reports the drop once
        stale_count += 1

    # two passes share one dispatch loop: the owed batch rendered above goes out first, and only
    # then is the fresh batch rendered, whole, before the first fresh item is dispatched
    template_fault: str | None = None
    for is_fresh_pass in ( False, True ):
      # the fresh pass renders every fresh item before any of them is dispatched, so a fresh item
      # that cannot be rendered fails the tick with no fresh item of the range already sent
      if is_fresh_pass:
        batch = []
        for fresh_item in fresh_items:
          try:
            _render_template(parallel_template, fresh_item)
            batch.append((fresh_item, _render_template(request_template, fresh_item)))
          except KeyError as error:
            # a template naming a field a fresh item does not carry (a `{path}` kept from before
            # the routine moved to a grouped `group` mode, whose items carry `paths`) is a config
            # defect of this routine
            template_fault = f"placeholder {{{error.args[0]}}} not among item keys {sorted(fresh_item)}"
            break

      # guard: a fresh item cannot be rendered — nothing fresh is dispatched this tick
      if template_fault is not None:
        break

      # every item of the pass becomes one dispatched job, folded into any live job for its place
      for item, rendered in batch:
        # one item whose dispatch raises is kept for the next tick's retry and stepped over; the
        # cursor still advances below, so it never stalls the items behind it or the ticks after it
        try:
          expert_runtime.dispatch_job(
            target_repo, expert, rendered, protocols = protocols,
            dedup_key = _git_dedup_key(name, item), dispatched_by = name,
            parallel = _render_parallel(target_repo, cfg, item, watched = watched),
          )
        # waiver: the broad catch is the per-item isolation boundary — whatever one item makes the
        # dispatch raise, the item is owed to the next tick and the rest of the range still runs
        except Exception as error:  # pylint: disable=broad-exception-caught
          # waiver: this module's own FAILED_ITEMS entry key, not a reusable domain key
          undispatched.append({ **item, "reason": f"dispatch failed: {error}"[:_REASON_MAX_CHARS] })
        else:
          sent.append(item)

    # guard: an unrenderable fresh item fails the tick as a defect of the routine's configuration,
    # with the cursor left where it was so the range is scanned again once the template is fixed
    if template_fault is not None:
      # the owed pass is over all the same: an item it dispatched is no longer owed, and the state
      # says so now, or a later tick would dispatch it again; every other stored entry stays as it
      # was, for the tick that closes the range to retry, drop and report
      if sent:
        # waiver: this module's own FAILED_ITEMS entry key, not a reusable domain key
        still_owed = [
          entry for entry in stored_failed
          if { key: value for key, value in entry.items() if key != "reason" } not in sent
        ]
        runtime_state.update(
          repo,
          lambda stored: stored.setdefault(StateKey.GIT_WATCH, {}).setdefault(name, {}).update({
            StateKey.FAILED_ITEMS: still_owed,
          })
        )
      # waiver: one-off routine-outcome note/reason token, not an internal key
      return _err(name, started, "request_template_invalid", template_fault)
    next_failed_items = undispatched

  # the scanned range is closed by advancing the last-seen sha to HEAD; failed items persist
  # (or clear) alongside it so the next tick knows what to retry
  runtime_state.update(
    repo,
    lambda stored: stored.setdefault(StateKey.GIT_WATCH, {}).setdefault(name, {}).update({
      StateKey.LAST_SEEN_SHA: head_sha,
      StateKey.FAILED_ITEMS: next_failed_items,
    })
  )

  # guard: a spawn faulted — the tick is a failure the daemon records, now that the state holds
  # what is owed
  if spawn_fault is not None:
    # `error` is fixed text: the daemon classifies it by substring, and the text of the exception
    # (a timeout carries the whole argv, file paths included) could be read as a cause — it stays
    # under `errors`
    # waiver: one-off routine-outcome note/reason token, not an internal key
    fault_result = _err(name, started, "command_dispatch_failed", _SPAWN_FAULT_ERROR_TEXT)
    # waiver: small internal subkeys, not reusable domain keys
    fault_result["errors"] = [
      { TickResultKey.EXIT: -1, "stderr_tail": f"spawn failed: {spawn_fault}"[:_STDERR_TAIL_CHARS] },
    ]
    return fault_result

  # fold every status worth a daemon-log line into one note — a persistent per-item failure
  # stays a visible line on every tick until it clears or its sha is dropped, per design
  notes = []
  if force_pushed:
    # waiver: one-off routine-outcome note/reason token, not an internal key
    notes.append("force_push_baseline_reset")
  if dropped_count:
    notes.append(f"dropped {dropped_count} unreachable failed item(s) after history rewrite")
  if next_failed_items:
    notes.append(f"{len(next_failed_items)} item(s) still failing — retried next tick")
  result = _ok(
    name, started, dispatched_count = len(retry_items) + len(fresh_items) - stale_count,
    **({ TickResultKey.NOTE: "; ".join(notes) } if notes else {}),
  )

  # a tick that left an item failing is a failed tick for the daemon's error ledger, even though
  # the cursor moved and every other item ran — an exit of 0 would hide the failure for as long
  # as the item keeps failing
  failures = []
  if next_failed_items:
    failures.append(f"{len(next_failed_items)} item(s) failed — retried next tick")

  # a dropped stored item is reported by the one tick that dropped it: fixed text and a count, never
  # the item's own paths or the template's placeholder names, which the daemon could read as a cause
  if stale_count:
    failures.append(STALE_ITEMS_DROPPED_TEMPLATE.format(count = stale_count))
    sys.stderr.write(STALE_ITEMS_WARNING_TEMPLATE.format(name = name, count = stale_count))

  # any failure of the tick turns its result into a failed one
  if failures:
    result[TickResultKey.EXIT] = 1
    result[TickResultKey.ERROR] = "; ".join(failures)
  return result


def _ok(name: str, started: float, **extra: object) -> dict:
  """
  Build a success tick result dict.

  Args:
    name: Routine name.
    started: Start time as a unix timestamp (used to compute duration).
    **extra: Additional fields merged into the result dict.

  Returns:
    A tick result dict with `exit = 0`, `duration_sec`, and any extra fields.
  """
  return {
    TickResultKey.NAME: name, TickResultKey.EXIT: 0,
    TickResultKey.DURATION_SEC: time.time() - started,
    **extra,
  }


def _stop_worker(proc: subprocess.Popen[str]) -> tuple[str, str]:
  """
  Stop a worker that outlived its timeout, asking it first and killing it only when it does not exit.

  The worker gets SIGTERM and `_WORKER_TERM_GRACE_SEC` seconds to exit on its own. The wait ends with the worker's
  own exit, whether or not another process still holds its output open.

  Args:
    proc: The running worker, its output captured as UTF-8 text.

  Returns:
    What the worker wrote to its standard output and to its standard error, as far as it arrived.
  """

  # Domain(runtime.job-execution):
  # # A routine that outlives its time is asked to stop before it is killed
  # A routine may be caught between writing a tracked file and committing it. Killed there, it leaves the working
  # copy changed with nobody to finish or undo the change, and the runtime halts every routine of the repository.
  # So a routine past its time limit is first asked to stop and given a grace period to finish or undo what it
  # began. Only a routine still running at the end of that period is killed. One that has nothing to finish ends at
  # once, so the grace period delays the other routines only when it is needed.

  # the output is drained while the worker finishes, so a full pipe never keeps it from exiting
  proc.terminate()
  deadline = time.monotonic() + _WORKER_TERM_GRACE_SEC
  partial: subprocess.TimeoutExpired | None = None
  while True:
    has_exited = proc.poll() is not None
    try:
      return proc.communicate(timeout = _WORKER_STOP_POLL_SEC)
    except subprocess.TimeoutExpired as error:
      partial = error

    # guard: the worker is gone and only another process holds its pipes, which must not hold the daemon
    if has_exited:
      break

    # a worker that ignored the request is killed; the next round collects what it wrote
    if time.monotonic() >= deadline:
      proc.kill()
      proc.wait()

  # a drain cut short hands over the bytes read so far
  return _decode_partial(partial.stdout), _decode_partial(partial.stderr)


def _decode_partial(output: bytes | str | None) -> str:
  """
  Read the output an unfinished drain of a worker collected as text.

  Args:
    output: The output collected so far, or `None` when there was none.

  Returns:
    The output as text, undecodable bytes replaced.
  """
  # an unfinished drain reports raw bytes even for a worker captured as text
  if isinstance(output, bytes):
    # waiver: stdlib codec and decode-error mode names, not domain constants
    return output.decode("utf-8", "replace")
  return output or ""


def _run_command_worker(argv: list[str], *, cwd: Path, timeout_sec: float,
                        env: dict[str, str]) -> subprocess.CompletedProcess[str]:
  """
  Run one command worker to completion, asking it to stop before killing it once it outlives its timeout.

  A worker still running at `timeout_sec` gets SIGTERM and `_WORKER_TERM_GRACE_SEC` seconds to exit on its own;
  only a worker still alive after that grace is killed.

  Args:
    argv: The worker's command line.
    cwd: The directory the worker runs in.
    timeout_sec: Seconds the worker may run before it is asked to stop.
    env: The worker's environment.

  Returns:
    The finished worker's exit code and captured output.

  Raises:
    subprocess.TimeoutExpired: When the worker outlived `timeout_sec`; it carries what the worker wrote to its
      standard output and error before it ended.
    OSError: When the worker cannot be started.
  """

  # waiver: stdlib decode-error mode, not a domain constant
  with subprocess.Popen(argv, cwd = str(cwd), env = env, stdout = subprocess.PIPE, stderr = subprocess.PIPE,
                        text = True, encoding = "utf-8", errors = "replace") as proc:
    try:
      stdout, stderr = proc.communicate(timeout = timeout_sec)
    except subprocess.TimeoutExpired:
      # the worker is asked to stop first, so a write it is in the middle of is committed or put back
      stdout, stderr = _stop_worker(proc)
      raise subprocess.TimeoutExpired(argv, timeout_sec, output = stdout, stderr = stderr) from None

  # the worker ended within its timeout
  return subprocess.CompletedProcess(argv, proc.returncode, stdout, stderr)


def _describe_spawn_fault(error: Exception) -> str:
  """
  Describe why a command worker's spawn failed, without its command line.

  Args:
    error: The exception the spawn raised.

  Returns:
    The exception's class name and its own text; for a timeout, the timeout in seconds and the tail of what the
    worker wrote to its standard error before it was stopped.
  """
  # guard: a timeout's own text is the whole argv, so the detail is built from its parts
  if isinstance(error, subprocess.TimeoutExpired):
    tail = (error.stderr if isinstance(error.stderr, str) else "")[-_FAULT_STDERR_TAIL_CHARS:].strip()
    return f"{type(error).__name__}: worker ran past {error.timeout:g} s; stderr: {tail or '(empty)'}"

  # guard: an OS error's own text names the file it failed on, the worker's argv[0], so only its reason is kept
  if isinstance(error, OSError) and error.strerror:
    return f"{type(error).__name__}: [Errno {error.errno}] {error.strerror}"

  # any other fault carries its own text after its class name
  return f"{type(error).__name__}: {error}"


def _err(name: str, started: float, error_kind: str, detail: str) -> dict:
  """
  Build a failure tick result dict.

  Args:
    name: Routine name.
    started: Start time as a unix timestamp (used to compute duration).
    error_kind: Short error category tag.
    detail: Human-readable detail string appended after the error kind.

  Returns:
    A tick result dict with `exit = -1`, `duration_sec`, and a combined
    `error` field.
  """
  return {
    TickResultKey.NAME: name, TickResultKey.EXIT: -1,
    TickResultKey.DURATION_SEC: time.time() - started,
    TickResultKey.ERROR: f"{error_kind}: {detail}",
  }


def _is_git_dir(path: Path) -> bool:
  """
  Check whether the given path is inside a git repository, working tree or bare.

  Uses `git rev-parse --git-dir` rather than just `.git` existence so worktrees
  and bare repos are recognised correctly.

  Args:
    path: Path-like reference to the candidate directory.

  Returns:
    True when `git rev-parse --git-dir` succeeds at `path`; False otherwise.
  """
  rc = subprocess.run(
    [ "git", "rev-parse", "--git-dir" ],
    cwd = str(path), capture_output = True, check = False,
  )
  return rc.returncode == 0


def _is_ancestor(work_dir: Path, ancestor: str, descendant: str) -> bool:
  """
  Check whether `ancestor` is reachable from `descendant` via git history.

  Args:
    work_dir: Path-like reference to the git working tree.
    ancestor: Candidate ancestor SHA.
    descendant: Candidate descendant SHA.

  Returns:
    True when `ancestor` is an ancestor of `descendant`; False otherwise (also
    False when either SHA is unknown to git).
  """
  rc = subprocess.run(
    [ "git", "merge-base", "--is-ancestor", ancestor, descendant ],
    cwd = str(work_dir), capture_output = True, check = False,
  )
  return rc.returncode == 0


def _compute_git_items(work_dir: Path,
                       last_seen: str,
                       head_sha: str,
                       watch: str,
                       path_filter: str | list[str] | None,
                       *,
                       watch_runtime_trees: bool = False,
                       pair_renames: bool = False) -> list[dict]:
  """
  Enumerate per-watch items between two SHAs.

  Returns a list of dicts whose keys are the templating variables documented in
  `references/lazy-core.routine-types-schema.md` for the corresponding `watch`
  value.

  Args:
    work_dir: Path-like reference to the git working tree.
    last_seen: Baseline SHA (exclusive lower bound of the range).
    head_sha: Current SHA (inclusive upper bound of the range).
    watch: Watch mode — one of the values in `VALID_GIT_WATCH`.
    path_filter: Optional pathspec restricting the enumeration — one pattern or a
      list of them, passed to git verbatim so exclude magic (`:(exclude)<glob>`)
      works; None means no filter.
    watch_runtime_trees: True lets the watch see the runtime's own tracked trees,
      which are subtracted by default; only a routine whose work really is that
      bookkeeping passes it.
    pair_renames: True makes the added, changed and deleted file watches drop renamed files, so neither path reaches
      them, for a routine family that handles renames through its own rename watch; a copy still arrives as an
      addition. False splits a rename into a deletion of the old path plus an addition of the new one. It has no
      effect on the commit and rename watches.

  Returns:
    A list of item dicts; empty when no items match the watch mode in the range.

  Raises:
    RoutineConfigError: When `watch` is not a recognised watch mode.
  """
  # the commit range every watch mode enumerates
  rng = f"{last_seen}..{head_sha}"

  # a list narrows the watch by several patterns at once; git reads them as one pathspec, so
  # a set of `:(exclude)<glob>` entries subtracts every one of them from the whole tree
  if not path_filter:
    patterns = []
  elif isinstance(path_filter, str):
    patterns = [ path_filter ]
  else:
    patterns = list(path_filter)

  # Domain(runtime.routines):
  # # The runtime's own tracked output is never watched
  # Parts of the runtime keep tracked, committed state inside the repository they operate on: the
  # experts' memory notes and the skills' cross-machine checkpoints. Those files are written by the
  # system, committed by the system, and describe the system's own bookkeeping rather than the
  # project. A watch that sees them turns the runtime into its own workload — an expert writes a
  # note, the note is committed, the commit wakes the watch, and the watch dispatches the expert
  # again. The subtraction therefore belongs to the watch itself rather than to any consumer's
  # configuration: a repository whose exclusion list was written carelessly, or written before these
  # trees existed, still cannot feed the runtime with its own output. A routine that genuinely needs
  # to observe them says so once, in its own config, and takes the loop it asked for.

  # the runtime's own tracked trees are subtracted unless the routine asked for them; a lone
  # exclude pathspec still means "everything else", so this works with no configured filter too
  if not watch_runtime_trees:
    patterns += [ f":(exclude){tree}/**" for tree in RUNTIME_WRITTEN_TREES ]
  pathspec = [ "--", *patterns ] if patterns else []

  # commit-level watches read the range straight from the log
  # waiver: git CLI/output vocabulary, not a domain constant
  if watch == "new_commits":
    out = subprocess.check_output(
      [ "git", "log",
        "--format=%H%x09%h%x09%an%x09%ae%x09%ct%x09%s",
        rng, *pathspec ],
      cwd = str(work_dir), text = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).strip()
    items: list[dict[str, object]] = []
    if out:
      for line in out.splitlines():
        # the subject comes last and keeps every tab it holds
        parts = line.split("\t", 5)
        # waiver: inline numeric/default literal, not a domain constant
        if len(parts) >= 6:
          sha, short_sha, commit_author, commit_email, commit_time, subj = parts
          items.append({
            "sha": sha,
            "short_sha": short_sha,
            "subject": subj,
            "author_name": commit_author,
            "author_email": commit_email,
            "commit_ts": commit_time,
          })
    return items

  # Domain(runtime.routines):
  # # A rename is seen as a deletion plus an addition, unless the routine pairs renames
  # By default the watches for added, changed and deleted files see the range with rename detection
  # switched off, whatever the repository's own rename-detection setting is. A renamed file, edited or
  # not, is therefore its old path deleted plus its new path added, and a copied file is an addition of
  # its new path.
  # A routine that belongs to a family handling renames through its own rename watch can declare that it
  # pairs renames. Its added, changed and deleted watches then see the range with rename detection on,
  # again whatever the repository's setting is, and ignore every rename: neither the old nor the new
  # path reaches them. In that mode a copy is not detected and still arrives as an addition.
  # The commit and author an item reports are found with detection off either way.

  # file-level watches read a name-status diff instead of the log
  if watch in ("new_files", "changed_files", "deleted_files"):

    # Decision: rename detection off by default, not git's default pairing — a routine watching changed or
    # added files must learn about a document renamed with an edit; the paired record reached none of these
    # watches and depended on each machine's git config. The opt-in pairing exists because a family with
    # its own rename watch would otherwise get one rename three times, and an addition handled before the
    # rename loses what the rename carries over.

    # added/modified/deleted classification, NUL-separated so paths come as written; rename detection
    # is fixed whatever `diff.renames` says — on when the routine pairs renames (the rename records
    # are then dropped below), off otherwise, so a rename is a deletion plus an addition
    # waiver: git CLI flag vocabulary, not a domain constant
    out = subprocess.check_output(
      [ "git", "diff", "--name-status", "--find-renames" if pair_renames else "--no-renames", "-z", rng,
        *pathspec ],
      cwd = str(work_dir),
    ).decode(
      "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "surrogateescape",
    )
    wanted = {
      "new_files": { "A" },
      "changed_files": { "A", "M" },
      "deleted_files": { "D" },
    }[watch]
    items = []
    for score, paths in _name_status_records(out):
      # the status letter without the similarity score a rename or copy carries
      status = score[:1]

      # only the requested statuses are collected
      if status not in wanted:
        continue
      path = paths[0]
      sha = _query_last_change_sha(work_dir, path, rng, status)
      author_name, author_email = _query_last_change_author(work_dir, path, rng, status)
      items.append({
        "path": path, "status": status, "sha": sha,
        # the one-member list shape a grouped watch also emits, so a request template
        # written against `paths` serves a grouped and an ungrouped item alike
        "paths": [ path ],
        "author_name": author_name, "author_email": author_email,
      })
    return items

  # renames need the rename-detection pass to pair the old and new path
  # waiver: git CLI/output vocabulary, not a domain constant
  if watch == "renamed_files":
    out = subprocess.check_output(
      [ "git", "diff", "--name-status", "--find-renames", "-z", rng, *pathspec ],
      cwd = str(work_dir),
    ).decode(
      "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "surrogateescape",
    )
    items = []
    for score, paths in _name_status_records(out):
      # only a rename record pairs an old and a new path
      # waiver: git CLI/output vocabulary, not a domain constant
      if not score.startswith("R"):
        continue
      old_path, new_path = paths
      # waiver: git CLI/output vocabulary, not a domain constant
      sha = _query_last_change_sha(work_dir, new_path, rng, "R")
      # waiver: git CLI/output vocabulary, not a domain constant
      author_name, author_email = _query_last_change_author(work_dir, new_path, rng, "R")
      items.append({
        "old_path": old_path,
        "new_path": new_path,
        # the one-member list shape a grouped watch also emits, both sides aligned
        "paths": [ new_path ],
        "old_paths": [ old_path ],
        "sha": sha,
        "author_name": author_name,
        "author_email": author_email,
      })
    return items

  # every watch value is handled above, so reaching here means the config is invalid
  raise RoutineConfigError(f"unknown git watch value: {watch!r}")


def _name_status_records(listing: str) -> list[tuple[str, list[str]]]:
  """
  Split the output of `git diff --name-status -z` into one record per changed file.

  Args:
    listing: The NUL-separated output of `git diff --name-status -z`.

  Returns:
    One `(status, paths)` pair per record, in git's order. The status keeps its similarity score. The paths are
    exactly as on disk, never quoted: the old and the new path of a rename or copy, or the single path of any
    other record. A record cut short at the end of the listing is dropped.
  """
  fields = [ field for field in listing.split(_NUL) if field ]
  records: list[tuple[str, list[str]]] = []
  index = 0

  # each record is its status followed by one path, or two for a rename or copy
  while index < len(fields):
    status = fields[index]
    count = 2 if status.startswith(_TWO_PATH_STATUSES) else 1
    paths = fields[index + 1:index + 1 + count]
    index += 1 + count

    # guard: a record cut short at the end of the listing names no complete change
    if len(paths) < count:
      break
    records.append(( status, paths ))
  return records


def _git_dedup_key(routine: str, item: dict) -> str | None:
  """
  Return the key that identifies one git-watch item's unit of work, for dispatch dedup.

  Args:
    routine: Name of the dispatching routine, so two routines watching the same path
      never collapse into each other's queued job.
    item: One watch item, grouped or file-level.

  Returns:
    A stable key naming the unit directory (`"."` for a whole-tick unit) or the changed path,
    or None for a watch whose items carry no path at all.
  """

  # Domain(runtime.routines):
  # # One queued job per unit of work
  # A watch can see the same place change several times before the expert it dispatches has
  # finished answering the first change. Queueing a job per observation spends the whole series
  # to produce one answer, because the expert reads the current state of the repository when it
  # finally runs and the earlier observations have been overtaken by then. Naming the unit of
  # work each observation belongs to lets a second observation of the same place fold into the
  # job already waiting for it. The name has to carry the watching routine as well as the place,
  # so two routines watching the same place keep their own queues.

  # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
  unit = item.get("dir") or item.get("path") or item.get("new_path")

  # guard: a path-less item (a commit watch) names no place to fold into
  if not isinstance(unit, str) or not unit:
    return None
  return f"{routine}:{unit}"


def _drop_self_authored(repo: Path, expert: str, items: list[dict]) -> list[dict]:
  """
  Return the watch items an expert did not commit itself.

  Args:
    repo: Repository root whose settings carry the expert registry.
    expert: Name of the expert this routine dispatches.
    items: Watch items already filtered, each carrying the committing `author_email`.

  Returns:
    Every item whose author is not the expert's registered identity; the list unchanged when
    the expert has no registered email or the settings cannot be read.
  """

  # Domain(runtime.routines):
  # # An expert is never woken by its own commit
  # Several experts keep a generated file current by watching the repository for changes and
  # reconciling the file against what they find. The reconciliation itself is a commit, so the
  # watch that woke the expert sees that commit too and wakes it again — the expert becomes its
  # own source of work, and the cycle ends only when a quota runs out. Whether the watch should
  # have been looking at the changed path at all is a separate, configurable question; that an
  # expert must not answer for its own output is not configurable, because no configuration can
  # make it useful. An expert that has a recorded identity of its own commits under it, which is
  # what lets its own work be told apart from everyone else's and left alone. An expert with no
  # recorded author address, or whose registry cannot be read, has nothing to be told apart by:
  # everything is kept, and its own commit wakes it again.

  # guard: nothing to judge
  if not items:
    return items

  # the registry is read fresh each tick, so an identity corrected mid-run takes effect at once
  try:
    # waiver: the settings section name, owned by the lazy.settings contract, not a reusable domain key
    experts = settings_cli.load_settings_section("experts", cwd = repo)
  except Exception:
    return items
  entry = experts.get(expert) if isinstance(experts, dict) else None

  # guard: expert not registered, or registered without an identity of its own
  if not isinstance(entry, dict):
    return items
  # waiver: the expert-entry identity keys, owned by the lazy.settings contract, not reusable domain keys
  author = entry.get("git_author")
  # waiver: the expert-entry identity keys, owned by the lazy.settings contract, not reusable domain keys
  email = author.get("email") if isinstance(author, dict) else None

  # guard: no registered email — nothing can be attributed, so nothing is skipped
  if not isinstance(email, str) or not email.strip():
    return items
  # waiver: `_compute_git_items`'s per-watch item-shape key, not a reusable domain key
  return [ item for item in items if item.get("author_email") != email ]


def _group_dir_for(path: str, mode: str | list) -> str | None:
  """
  Resolve the unit directory a file path collapses into under one `group` mode, if any.

  The whole-tick mode claims every path for the repository root. The directory mode claims
  a path for its own parent directory, so a root-level file has no unit directory. With a
  glob list, the deepest matching glob wins; two globs of equal depth name the same directory
  prefix, so list order carries nothing. A glob matches segment-by-segment (`*` never crosses
  `/`), and the file must sit strictly below the glob's depth, so a note lying AT that depth
  (a folder-note beside the group dirs) never becomes its own group.

  Args:
    path: Repo-relative file path from a git-watch item.
    mode: The routine's `group` value — `"all"`, `"dir"`, or a list of directory globs; the
      per-file mode never reaches here.

  Returns:
    The unit directory as a repo-relative path (`"."` for the whole-tick mode), or None when
    no glob matches and for a root-level file in the directory mode.
  """

  # Domain(runtime.routines):
  # # The unit of work of a file-level watch
  # A git watch sees one changed file at a time, but the work it wakes is rarely about one file.
  # The unit it dispatches is therefore a declared choice with four shapes: the whole tick as one
  # unit, one unit per changed file, one unit per directory a changed file sits in, or one unit per
  # directory a declared glob names. The deepest glob that matches wins — two globs of equal depth
  # name the same directory prefix, so the declaration is a set and its order carries nothing —
  # matching is done segment by segment so a wildcard never crosses a path separator, and a file
  # must sit strictly below the matched glob's own depth — a file that sits exactly at that depth,
  # such as a note describing the group itself, never becomes a group of one. A watch whose items
  # carry no path at all has nothing to fold and always dispatches one unit per item.
  #
  # Declaring nothing means the whole tick is one unit, because that is the one shape that cannot
  # multiply work: a consumer that omitted the choice receives one call or one job per tick and
  # decides for itself how much work that is, and a tree-wide change reaches it as a single batch
  # rather than as one unit per directory. What a consumer omitted from its configuration must
  # never decide how much the work costs.

  # the whole-tick mode: every path belongs to the root unit
  if mode == GROUP_ALL:
    return GROUP_ROOT_DIR

  # the directory mode: the file's own directory is the unit; a root-level file has none
  if mode == GROUP_DIR:
    # waiver: filesystem path idiom, not a domain constant
    return path.rsplit("/", 1)[0] if "/" in path else None

  # with a glob set declared, the deepest one that matches claims the file
  parts = path.split("/")
  best: str | None = None
  best_depth = -1
  for pattern in mode:
    pat = pattern.split("/")

    # the file must sit strictly below the glob's depth — a path at or above it has no group dir
    if len(parts) <= len(pat):
      continue

    # a non-matching glob claims no group dir for this file
    if not all(fnmatch.fnmatch(seg, pattern_seg) for seg, pattern_seg in zip(parts[: len(pat)], pat, strict = True)):
      continue

    # the deepest matching glob claims the file; equal-depth globs name the same prefix anyway
    if len(pat) > best_depth:
      best, best_depth = "/".join(parts[: len(pat)]), len(pat)
  return best


def _group_git_items(work_dir: Path, items: list[dict], mode: str | list, rng: str) -> list[dict]:
  """
  Collapse file-level items into one item per unit directory of the `group` mode.

  A worker whose real unit of work is a directory (an asset folder, a bundle) or the whole
  tick is invoked once per unit with every member path, instead of once per file. Items whose
  path resolves to no unit directory pass through unchanged, so grouping is an overlay on the
  file-level watch, not a replacement.

  A group item carries the same `paths` list every file-level item already carries, so one
  request template serves a grouped and an ungrouped item alike; a rename group also carries
  `old_paths` aligned index by index with `paths`, and a status-bearing watch carries the
  members' `status` when every member shares it.

  Args:
    work_dir: Path-like reference to the git working tree.
    items: File-level items from `_compute_git_items`, already filtered.
    mode: The routine's `group` value — `"all"`, `"dir"`, or a list of directory globs.
    rng: The `<last_seen>..<head>` range this tick scans, for the group's attribution.

  Returns:
    Ungrouped items followed by one dict per unit directory, each carrying `dir`, sorted
    member `paths`, and the `sha` / `author_name` / `author_email` of the last commit
    touching the unit in range (the range's last commit for the whole-tick unit).
  """

  # split the stream: path-less or unmatched items pass through, the rest bucket by unit dir
  singles: list[dict] = []
  groups: dict[str, list[dict]] = {}
  for item in items:
    # a renamed_files item carries the pair; the new path is the member's identity
    # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
    path = item.get("path") or item.get("new_path")
    gdir = _group_dir_for(path, mode) if path else None
    if gdir is None:
      singles.append(item)
      continue
    groups.setdefault(gdir, []).append(item)

  # emit one item per unit dir, appended after the pass-through singles
  for gdir in sorted(groups):
    members = groups[gdir]

    # attribute the unit to the last commit touching it in range — one log call per unit; the
    # root unit is the whole range, so no pathspec narrows the log for it; a unit directory is read off a
    # changed path, so git takes it as written, never as a pattern
    pathspec = [] if gdir == GROUP_ROOT_DIR else [ "--", f"{_LITERAL_MAGIC}{gdir}" ]
    try:
      line = subprocess.check_output(
        [ "git", "log", "-1", "--format=%H%x09%an%x09%ae", rng, *pathspec ],
        cwd = str(work_dir), text = True, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace",
      ).strip()
    except subprocess.CalledProcessError:
      line = ""

    # unpack the log line, padding short splits; an empty line degrades to the first
    # member's own attribution rather than dropping the group
    # waiver: inline numeric/default literal, not a domain constant
    sha, author_name, author_email = [ *line.split("\t"), "", "", "" ][:3] if line else (
      # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
      members[0].get("sha", ""), members[0].get("author_name", ""), members[0].get("author_email", ""),
    )

    # the group item — dir identity plus sorted member paths
    # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
    ordered = sorted(members, key = lambda grouped: str(grouped.get("path") or grouped.get("new_path")))
    group_item = {
      "dir": gdir,
      # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
      "paths": [ str(member.get("path") or member.get("new_path")) for member in ordered ],
      "sha": sha,
      "author_name": author_name,
      "author_email": author_email,
    }

    # a rename group carries both sides, aligned index by index with `paths`
    # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
    if any(member.get("old_path") for member in ordered):
      # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
      group_item["old_paths"] = [ str(member.get("old_path", "")) for member in ordered ]

    # a status is carried only when every member shares it — the whole-tick unit of a
    # changed_files watch may mix additions and modifications, and a wrong status is worse than none
    # waiver: `_compute_git_items`'s per-watch item-shape key, not a reusable domain key
    if len({ member.get("status") for member in ordered }) == 1 and ordered[0].get("status"):
      # waiver: `_compute_git_items`'s per-watch item-shape key, not a reusable domain key
      group_item["status"] = ordered[0]["status"]
    singles.append(group_item)
  return singles


def _narrow_failed_item(item: dict, stdout: str) -> dict:
  """
  Narrow a failed multi-path unit to the paths its worker reported as unhandled.

  A worker that handled part of a unit names the rest under `failed_paths` in a JSON object
  on the last line of its stdout; the retry entry then carries only those members, so the
  paths that succeeded are not replayed.

  Args:
    item: The unit item the worker was spawned with, as sent.
    stdout: The worker's captured stdout.

  Returns:
    The item narrowed to the reported paths, in the reported order (with `old_paths` narrowed
    index-aligned), or the item unchanged.
  """

  # the last non-blank stdout line is where the protocol puts the object; anything else is noise
  lines = [ line for line in (stdout or "").splitlines() if line.strip() ]

  # guard: no output at all — nothing to narrow by
  if not lines:
    return item

  # the protocol object is whatever the last line parses to; a non-JSON line is not the protocol
  try:
    reported = json.loads(lines[-1])
  except ValueError:
    # guard: the last line is not JSON — the worker did not speak the protocol
    return item

  # guard: not the protocol's object shape — retry the unit whole
  if not isinstance(reported, dict) or not isinstance(reported.get(FAILED_PATHS_KEY), list):
    return item

  # the unit's members are what the report is matched against
  # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
  members = item.get("paths")

  # guard: a single-path item has no members to narrow
  if not isinstance(members, list):
    return item

  # keep the members the worker named, once each and in the order it named them, so a worker can put a member that
  # keeps failing behind the ones it has not reached yet
  positions = { member: index for index, member in enumerate(members) }
  named = [ path for path in reported[FAILED_PATHS_KEY] if isinstance(path, str) and path in positions ]
  keep = [ positions[path] for path in dict.fromkeys(named) ]

  # a report naming none of the unit's members leaves the whole unit failed as far as we know
  if not keep:
    return item

  # the narrowed unit carries only the unhandled members
  narrowed = { **item, "paths": [ members[index] for index in keep ] }

  # a rename unit keeps both sides aligned
  # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
  old_paths = item.get("old_paths")
  if isinstance(old_paths, list) and len(old_paths) == len(members):
    # waiver: `_compute_git_items`'s per-watch item-shape key, not a reusable domain key
    narrowed["old_paths"] = [ old_paths[index] for index in keep ]
  return narrowed


def _query_skipped_shas(work_dir: Path, rng: str) -> set[str]:
  """
  Return the commits in `rng` whose message carries the `Lazy-Watch: skip` trailer.

  Notes:
    - Spawns one `git log` subprocess over the range.
    - When the git in use prints the trailer placeholder unexpanded (older than 2.22), the commits' whole
      messages are read with one more `git log` and their trailer blocks are parsed instead.

  Args:
    work_dir: Path-like reference to the git working tree.
    rng: The `<last_seen>..<head>` range this tick scans.

  Returns:
    The full shas of the marked commits, read from git's own trailer output or, on a git older than 2.22, from the
    parsed trailer blocks of the whole messages; empty when none is marked or the log fails.
  """
  # one log call reads every commit's trailer value; git resolves the trailer block itself
  try:
    out = subprocess.check_output(
      [ "git", "log", f"--format=%H%x09%(trailers:key={SKIP_TRAILER_KEY},valueonly,separator=%x2C)", rng ],
      cwd = str(work_dir), text = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  except subprocess.CalledProcessError:
    # guard: an unreadable range hides nothing — the items stay as computed
    return set()

  # guard: a git older than the trailer placeholder printed it as written, so the messages are read instead
  if _TRAILER_PLACEHOLDER in out:
    return _query_skipped_from_messages(work_dir, rng)

  # a commit is marked when any occurrence of the trailer spells the skip value
  marked: set[str] = set()
  for line in out.splitlines():
    sha, _tab, values = line.partition("\t")
    if any(value.strip().lower() == SKIP_TRAILER_VALUE for value in values.split(",")):
      marked.add(sha)
  return marked


def _query_skipped_from_messages(work_dir: Path, rng: str) -> set[str]:
  """
  Return the commits in `rng` whose trailer block carries the `Lazy-Watch: skip` trailer, read from whole messages.

  Notes:
    - Spawns one `git log` subprocess over the range.

  Args:
    work_dir: Path-like reference to the git working tree.
    rng: The `<last_seen>..<head>` range this tick scans.

  Returns:
    The full shas of the marked commits; empty when none is marked or the log fails.
  """
  # one log call reads every commit's whole message, whose trailer block is parsed here
  try:
    out = subprocess.check_output(
      [ "git", "log", _MESSAGE_LOG_FORMAT, rng ], cwd = str(work_dir), text = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )
  except subprocess.CalledProcessError:
    # guard: an unreadable range hides nothing — the items stay as computed
    return set()

  # a commit is marked when any value of its trailer spells the skip value
  marked: set[str] = set()
  for record in out.split(_RECORD_SEP):
    sha, _sep, message = record.strip().partition(_FIELD_SEP)
    if sha and any(
      value.lower() == SKIP_TRAILER_VALUE for value in _parse_trailer_values(message, SKIP_TRAILER_KEY)
    ):
      marked.add(sha)
  return marked


def _parse_trailer_values(message: str, key: str) -> list[str]:
  """
  Return the values a commit message's trailer block gives to one trailer key.

  Args:
    message: The whole commit message.
    key: The trailer key to read, compared without letter case.

  Returns:
    The stripped values in the order written; empty when the message has no trailer block, when its closing
    paragraph is prose, or when the key does not occur.
  """
  # the closing paragraph is the trailer block, never the subject paragraph alone
  paragraphs = [ part for part in _PARAGRAPH_BREAK_RE.split(message.strip()) if part.strip() ]

  # guard: a message of one paragraph carries no trailer block
  if len(paragraphs) < 2:
    return []

  # each line of the closing paragraph, read as a trailer where it is one
  lines = paragraphs[-1].splitlines()
  matches = [ _TRAILER_LINE_RE.match(line) for line in lines ]

  # guard: a closing paragraph with a line that is neither a trailer nor its continuation is prose
  if not all(
    match is not None or line.startswith(_CONTINUATION) for match, line in zip(matches, lines, strict = True)
  ):
    return []

  # every value of the key, compared without letter case as git compares trailer keys
  return [
    match.group(2).strip() for match in matches if match is not None and match.group(1).lower() == key.lower()
  ]


def _drop_skipped_commits(work_dir: Path, items: list[dict], rng: str) -> list[dict]:
  """
  Remove the work a skip-marked commit contributed to a tick's items.

  Notes:
    - Spawns one `git log` subprocess over the range, plus one per path item a marked commit
      owns.

  Args:
    work_dir: Path-like reference to the git working tree.
    items: The tick's items from `_compute_git_items`, each carrying its commit as `sha`.
    rng: The `<last_seen>..<head>` range this tick scans.

  Returns:
    The items minus those a marked commit owns, the re-keyed survivors in their original
    positions.
  """

  # Domain(runtime.routines):
  # # A commit the author declared invisible to the watches
  # Some commits change many files without changing what any watcher cares about: a comment
  # template applied across a catalogue, a mechanical rename, a formatting sweep. Their author
  # knows that at commit time, and says so with a trailer on the commit message. Every git watch
  # treats such a commit as if it had never happened: the commit itself wakes nothing, and a file
  # it touched is judged only by the ordinary commits of the same range that changed the file the
  # same way — a file only the marked commit added, deleted or edited wakes nothing, a file an
  # ordinary commit also changed is attributed to that commit. The cursor still moves past the
  # marked commit, so the declaration is a skip, never a deferral.

  # the marked set is read once per tick; nothing marked means nothing to drop
  marked = _query_skipped_shas(work_dir, rng)

  # guard: nothing marked in the range — the items stand as computed
  if not marked:
    return items

  # limit: one `git log` per marked path item; one range-wide `git log --name-status` if sweeps grow
  kept: list[dict] = []
  for item in items:
    # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
    if item.get("sha") not in marked:
      kept.append(item)
      continue

    # a marked commit's own item survives only through a path an ordinary commit also changed
    # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
    path = item.get("path") or item.get("new_path")

    # a commit item of a marked commit has no path to fall back on — it is gone
    if not path:
      continue

    # the newest unmarked commit that changed the path the same way, walking the range's log
    # waiver: `_compute_git_items`'s per-watch item-shape key, not a reusable domain key
    flag = _DIFF_FILTER_FLAGS.get(str(item.get("status")), _DIFF_FILTER_FLAGS["R"])
    try:
      log = subprocess.check_output(
        # the path comes from a diff listing, so git takes it as written, never as a pattern
        [ "git", "--literal-pathspecs", "log", "--format=%H%x09%an%x09%ae", "--no-renames",
          f"--diff-filter={flag}", rng, "--", str(path) ],
        cwd = str(work_dir), text = True, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace",
      )
    except subprocess.CalledProcessError:
      # guard: an unreadable log never drops work silently — the item stands as computed
      kept.append(item)
      continue
    fallback = next((line for line in log.splitlines() if line.split("\t", 1)[0] not in marked), None)

    # only marked commits changed the path that way in range — the item is gone
    if fallback is None:
      continue

    # the log line is sha, name, email; padding covers a commit with an empty identity field
    sha, author_name, author_email = [ *fallback.split("\t"), "", "" ][:3]
    # waiver: `_compute_git_items`'s per-watch item-shape keys, not reusable domain keys
    kept.append({ **item, "sha": sha, "author_name": author_name, "author_email": author_email })
  return kept


def _query_last_change_sha(work_dir: Path, path: str, rng: str, status: str) -> str:
  """
  Return the most recent commit SHA in `rng` matching the status filter for `path`.

  Args:
    work_dir: Path-like reference to the git working tree.
    path: Path of the file to look up.
    rng: Commit range expression (e.g. `<base>..<head>`).
    status: Single-letter diff status (A/M/D) — `R` maps to the union `AMD`; rename detection is off for the lookup.

  Returns:
    The matching commit SHA, or the literal string `unknown` when no such
    commit can be located.
  """

  # resolve the diff-filter flag and query the most recent matching commit's sha
  # waiver: "R" here is the same rename status letter documented on the `status` param above, not a domain constant
  flag = _DIFF_FILTER_FLAGS.get(status, _DIFF_FILTER_FLAGS["R"])
  try:
    out = subprocess.check_output(
      # the path comes from a diff listing, so git takes it as written, never as a pattern
      [ "git", "--literal-pathspecs", "log", "--no-renames", f"--diff-filter={flag}",
        "--format=%H", "-1", rng, "--", path ],
      cwd = str(work_dir), text = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).strip()
    return out or "unknown"
  except subprocess.CalledProcessError:
    # guard: git log failed for this range/path — best-effort, "unknown" not a raise
    # waiver: documented sentinel per this function's own Returns: contract, not a domain constant
    return "unknown"


def _query_last_change_author(work_dir: Path, path: str, rng: str, status: str) -> tuple[str, str]:
  """
  Return the author name and email of the most recent commit in `rng` matching the status filter for `path`.

  Args:
    work_dir: Path-like reference to the git working tree.
    path: Path of the file to look up.
    rng: Commit range expression (e.g. `<base>..<head>`).
    status: Single-letter diff status (A/M/D) — `R` maps to the union `AMD`; rename detection is off for the lookup.

  Returns:
    A tuple `(author_name, author_email)` from the matching commit, or a pair of empty
    strings when no such commit can be located.
  """

  # resolve the diff-filter flag and query the author of the matching commit in range
  # waiver: "R" here is the same rename status letter documented on the `status` param above, not a domain constant
  flag = _DIFF_FILTER_FLAGS.get(status, _DIFF_FILTER_FLAGS["R"])
  try:
    out = subprocess.check_output(
      # the path comes from a diff listing, so git takes it as written, never as a pattern
      [ "git", "--literal-pathspecs", "log", "--no-renames", f"--diff-filter={flag}",
        "--format=%an%x09%ae", "-1", rng, "--", path ],
      cwd = str(work_dir), text = True, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    ).strip()
  except subprocess.CalledProcessError:
    # guard: git log failed for this range/path — best-effort, empty strings not a raise
    return "", ""

  # guard: no matching commit in range — best-effort, empty strings not a raise
  if not out:
    return "", ""

  # split the tab-separated "name<TAB>email" line into its two fields
  parts = out.split("\t")

  # guard: malformed output — treat as empty rather than raising
  if len(parts) < 2:
    return "", ""

  # name and email, in the order %an%x09%ae wrote them
  return parts[0], parts[1]


def _compile_recursive_glob(pat: str) -> re.Pattern[str]:
  """
  Compile a `**`-bearing glob into an anchored regex matcher.

  `**` as a whole segment matches any number of path segments, including
  zero; a trailing bare `**` matches any descendant. Within a segment `*`
  matches any run of non-`/` characters and `?` exactly one. The result is
  anchored at both ends — unlike `PurePath.match`, which is right-anchored.

  Args:
    pat: Glob pattern containing at least one `**` segment.

  Returns:
    The compiled pattern; use `.match(rel_posix_path)`.
  """
  segs = pat.split("/")
  parts = [ "^" ]
  for index, seg in enumerate(segs):
    last = index == len(segs) - 1
    if seg == "**":
      parts.append(".*" if last else "(?:[^/]+/)*")
      continue
    piece = "".join(
      "[^/]*" if char == "*" else "[^/]" if char == "?" else re.escape(char)
      for char in seg
    )
    parts.append(piece if last else piece + "/")
  return re.compile("".join(parts) + r"\Z")


def _walk_repo_files(repo: Path, now: float) -> list[Path]:
  """
  Return the repo's non-ignored file list, shared across md-scan routines.

  Args:
    repo: Path-like reference to the repository.
    now: Tick start timestamp used for cache freshness.

  Returns:
    Absolute file paths from `RepoWalk`, possibly served from the per-repo
    cache when a walk younger than the TTL exists.
  """
  key = str(repo.resolve())
  cached = _WALK_CACHE.get(key)

  # a fresh-enough walk already cached for this repo is shared
  if cached is not None and now - cached[0] < _WALK_CACHE_TTL_SEC:
    return cached[1]
  files = list(repo_walk.RepoWalk(repo).iter_files())
  _WALK_CACHE[key] = ( now, files )
  return files


def _dir_signature(directory: Path, walk_files: list[Path], memo: dict[str, str]) -> str:
  """
  Fingerprint a directory subtree by file paths, mtimes, and sizes.

  The candidate's whole parent directory is hashed — not the candidate file
  alone — because md-scan consumers (e.g. the spec gate-tick worker) read
  sibling documents to decide whether work exists. Only files present in the
  ignore-filtered walk list participate, so ever-churning gitignored state
  (runtime journals, job bundles) can never invalidate a signature.

  Args:
    directory: Directory to fingerprint.
    walk_files: The tick's ignore-filtered absolute file list.
    memo: Per-tick cache mapping directory path to its computed signature.

  Returns:
    Hex digest stable while no walked file under `directory` changes.
  """

  # Domain(runtime.routines):
  # # Change detection by directory signature
  # A scan that spawns an external command for every matching file would repeat the same no-op work
  # every tick once nothing has changed, so a change is detected instead by fingerprinting the whole
  # directory the candidate lives in — not just the candidate file — because the work often reads
  # sibling files to decide whether anything is actually due. The fingerprint folds in only the files
  # the tick's own scan already considers relevant (paths, modification times, sizes); anything the
  # scan ignores, such as ever-churning runtime bookkeeping, can never by itself invalidate a
  # previously clean signature. The recorded fingerprint of a clean run also covers which program
  # answers the command and which version of the plugin providing it is installed, plus the
  # routine's whole configuration, so upgrading the consumer or editing the routine invalidates
  # every candidate and re-runs each of them. The fingerprint is taken before the run, so a run
  # that itself changes files in its candidate's directory is run once more on the next tick,
  # which then settles on a no-op. A routine whose work depends on state
  # living outside the candidate's own directory — which no directory fingerprint can ever see —
  # opts out of the skip entirely and runs its command against every matching candidate on every
  # tick. A candidate whose directory signature matches the one recorded after its last clean run
  # is skipped entirely; a failed run is never recorded as clean, so it is retried on the very
  # next tick rather than silently going stale.

  key = str(directory)

  # opt: no walked file under `directory` changes within one tick; a consumer spawned earlier in the tick
  # that edits a sibling is seen on the next tick, when the memo is rebuilt.
  # a directory already fingerprinted during this tick answers from the memo
  if key in memo:
    return memo[key]
  prefix = key.rstrip(os.sep) + os.sep
  entries = []
  for path in walk_files:
    path_text = str(path)

    # only files inside the fingerprinted directory feed its signature
    if not path_text.startswith(prefix):
      continue

    # guard: a walked file that vanished or cannot be stat-ed contributes nothing
    try:
      stat_result = os.stat(path_text)
    except OSError:
      continue
    entries.append(( path_text, stat_result.st_mtime_ns, stat_result.st_size ))

  # an order-independent digest of the entries, memoised for the rest of the tick
  entries.sort()
  sig = hashlib.sha256(repr(entries).encode()).hexdigest()
  memo[key] = sig
  return sig


def _hash_gate_identity(resolved_cmd: list[str], cfg: dict) -> str:
  """
  Fingerprint what a clean md-scan run depended on besides the candidate's directory.

  Args:
    resolved_cmd: The routine's command resolved to a runnable argument vector.
    cfg: The routine's configuration.

  Returns:
    Hex digest that changes when the resolved command, the resolved plugin's version, or the
    routine configuration changes.
  """

  # a resolved script sits in `<plugin>/bin/`; its plugin's manifest names the version it runs
  versions: list[object] = []
  for arg in resolved_cmd:
    # waiver: plugin-manifest location fixed by the Claude Code plugin layout
    manifest = Path(arg).parent.parent / ".claude-plugin" / "plugin.json"
    try:
      # waiver: plugin-manifest field name fixed by the Claude Code plugin layout
      versions.append(json.loads(manifest.read_text(encoding = "utf-8")).get("version"))
    # an argument that is no plugin script (the interpreter, a subcommand) has no manifest to read
    except (OSError, ValueError, AttributeError):
      continue

  # one digest over the command, its versions, and the whole routine configuration
  payload = json.dumps([ resolved_cmd, versions, cfg ], sort_keys = True, default = str)
  return hashlib.sha256(payload.encode()).hexdigest()


def _scan_state_path(repo: Path, name: str) -> Path:
  """
  Compute the dispatch-state file path for one command-shape md-scan routine.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.

  Returns:
    Path under the gitignored runtime log tree.
  """
  return Path(repo) / _MD_SCAN_STATE_DIR / f"{name}.json"


def _load_scan_state(repo: Path, name: str) -> dict:
  """
  Read the routine's persisted candidate-signature map, empty on any failure.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.

  Returns:
    Mapping of absolute candidate path to its last clean-run signature.
  """
  try:
    loaded = json.loads(_scan_state_path(repo, name).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return {}
  return loaded if isinstance(loaded, dict) else {}


def _save_scan_state(repo: Path, name: str, state: dict) -> None:
  """
  Persist the routine's candidate-signature map, best-effort.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.
    state: Mapping of absolute candidate path to signature.
  """
  path = _scan_state_path(repo, name)
  try:
    path.parent.mkdir(parents = True, exist_ok = True)
    path.write_text(json.dumps(state, indent = 1, sort_keys = True), encoding = "utf-8")
  except OSError:
    # state persistence is an optimization — never fail the tick over it
    pass


def dispatch_md_scan(repo: Path, name: str, cfg: dict) -> dict:
  """
  Dispatch one job per file matching the routine's configured path globs and filter.

  For each candidate that passes `cfg["filter"]` (absent = match-all):

    - `expert + request` shape: dispatch a job to the named expert via
      `expert_runtime.dispatch_job` with `dedup_key = str(f)`. The expert
      receives the absolute path under the `file` key (with any extra keys
      from `request` templated in).
    - `command` shape: spawn `command + [str(f)]` as a blocking subprocess.
      A change-detection gate skips the spawn when the candidate's parent-dir
      signature (file paths + mtimes + sizes), combined with the resolved
      command, the providing plugin's version, and the routine's own
      configuration, matches the one recorded after the last clean run; the
      signature map persists under
      `.logs/lazy-core/runtime/md-scan-state/<routine-name>.json`. Setting
      `change_gate: false` on the routine disables the skip, so the command
      runs against every matching candidate on every tick. Failed runs are
      never recorded, so they retry on the next tick.

  In-place semantics: never moves the source file; the consumer reads and edits
  the file where it lies. Per-file errors accumulate; one bad file does NOT
  abort the scan tick for the remaining files. A command resolution failure is
  a shared-state error and DOES abort early — it is not a per-file condition
  and retrying it per file is wasteful noise.

  Guarantees:
    - Never moves or deletes a candidate file; the dispatched expert or command reads and edits
      it in place at its original path.
    - A single candidate's failure never aborts the tick for the remaining candidates; only a
      shared-state setup failure aborts the tick before any candidate is attempted.
    - A candidate is dispatched only when it passes the routine's composite `filter`: an absent or
      empty filter accepts every candidate, declared sub-conditions must all pass, and under
      `any_of` passing any one alternative suffices.
    - A tick in which any candidate failed — it could not be read, its consumer command exited non-zero,
      or its dispatch raised — is never reported as clean: the result carries a non-zero `exit` and an
      `error` field, so the daemon records a `routine_error`. When every candidate failed the exit is
      `-1`; the failed candidates are listed under `errors` (total under `errors_count`) and are NEVER
      named in `error`, which carries fixed text and a count.

  Args:
    repo: Path-like reference to the repository.
    name: Routine name.
    cfg: Routine configuration dict. Each entry in `cfg["paths"]` containing `**`
      is matched full-path-anchored, with `**` spanning any number of segments
      (including zero); an entry without `**` keeps `PurePath.match` semantics —
      right-anchored, shell-glob, `*` never crosses `/`.

  Returns:
    The standard tick result dict — `exit = 0` on a pass with no failed candidate,
    `exit = -1` and an `error` field when every candidate failed, the failed candidates then being listed
    under `errors`, or when a shared-state setup failed. A mixed pass, where some candidates failed and some were
    processed, carries the failures under `errors` and returns a non-zero `exit`
    and an `error` naming the number of failed candidates.
  """

  # Contract:
  # The routine NEVER moves or deletes a candidate file — the file stays exactly where it was
  # found so the dispatched expert or command reads and edits it in place.

  # Contract:
  # A single candidate's failure never aborts the tick for the remaining candidates; every
  # candidate is still attempted and its error recorded. Only a shared-state setup failure (a
  # failed command resolution) aborts the tick before any candidate is attempted.

  # Contract:
  # A candidate is dispatched only when it passes the routine's composite `filter`. An absent or
  # empty filter accepts every candidate; every declared sub-condition (`frontmatter`,
  # `folder_note`, `basename`) must pass; under `any_of`, passing any one alternative composite
  # suffices.

  # Contract:
  # A tick in which any candidate failed — it could not be read, its consumer command exited
  # non-zero, or its dispatch raised — is never reported as clean: the result carries a non-zero
  # `exit` and an `error` field, so the daemon records a `routine_error`. When every candidate
  # failed, the exit is `-1`. The failed candidates are listed under `errors`, with the total
  # under `errors_count`, and are NEVER named in `error`, which carries fixed text and a count.

  started = time.time()
  repo = Path(repo)

  # the scan is bounded by the declared globs and the optional frontmatter filter
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  paths_globs = cfg["paths"]
  # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
  flt = cfg.get("filter", {})

  # Dual matching semantics, compiled once per tick:
  #   - patterns containing `**` → anchored regex where `**` spans any number
  #     of segments (incl. zero) — enables coarse scope-root sieves
  #     (`<root>/**/*.md`); precision lives in the consumer's routing config
  #     and the frontmatter filter, not here.
  #   - plain patterns → PurePath.match, unchanged: right-anchored shell-glob
  #     semantics where `*` does NOT cross `/` (so `requests/*.md` matches
  #     only direct children).
  # RepoWalk (not stdlib glob — `**` semantics shifted across 3.12/3.13/3.14)
  # excludes `.git`, every `.gitignore`-ignored path, and `.lazyignore`
  # extra-excludes via git's own ignore engine. Dedupe by resolved abs path.
  compiled = [
    ( pat, _compile_recursive_glob(pat) if "**" in pat else None )
    for pat in paths_globs
  ]
  seen_abs = set()
  candidates = []
  walk_files = _walk_repo_files(repo, started)
  for full in walk_files:
    rel = full.relative_to(repo).as_posix()
    for pat, regex in compiled:
      matched = regex.match(rel) is not None if regex is not None else PurePath(rel).match(pat)

      # only files the pattern matches are collected
      if not matched:
        continue
      abs_path = full.resolve()

      # a path already collected under a different glob is not collected twice
      if abs_path in seen_abs:
        break
      seen_abs.add(abs_path)
      if abs_path.is_file():
        candidates.append(abs_path)
      break

  # candidates dispatch in path order, so the tally and the dedup keys are stable from tick to tick
  candidates.sort()

  # per-outcome tallies the tick reports back to the daemon
  dispatched = 0
  skipped = 0
  unchanged = 0

  # Per-file errors accumulate; one bad file does NOT abort the scan tick
  # for the remaining files (Bug 59). A shared-state error (command resolution
  # failure) DOES abort early — it is not a per-file condition and retrying it
  # per file is wasteful noise.
  errors: list[dict] = []

  # the two dispatch paths need different setup — an expert job, or a resolved consumer command
  use_command = RoutineKey.COMMAND in cfg
  if not use_command:
    protocols = routine_protocols(cfg)
    expert = cfg[RoutineKey.EXPERT]

    # the dispatch surface takes a real path; symlinks are resolved so a daemon started through a
    # symlinked checkout writes the same bundle paths as one started through the canonical one
    target_repo = Path(repo).resolve()
    # waiver: routine-config schema field name, single-source set in SCHEMAS, not a reusable cross-module key
    request_template = cfg["request"]
  else:
    timeout_sec = cfg.get(RoutineKey.TIMEOUT_SEC, DEFAULT_TIMEOUT_SEC)

    # Resolve `command[0]` (plugin name) to the actual bin path once per
    # tick — same resolver `dispatch_subprocess` (subprocess routine type)
    # uses. Without this, `subprocess.run` tries to find the plugin name
    # on `$PATH` and fails with `No such file or directory`.
    try:
      resolved_cmd = list(routine_commands.resolve_command(list(cfg[RoutineKey.COMMAND]), repo))
    except Exception as error:
      return {
        TickResultKey.NAME: name, TickResultKey.EXIT: -1,
        TickResultKey.DURATION_SEC: time.time() - started,
        TickResultKey.ERROR: f"md-scan command resolution failed: {error}",
      }
    subprocess_env = { **os.environ, **build_routine_subprocess_env(cfg, name) }

    # Change-detection state: a candidate whose parent-dir signature is unchanged
    # since the last clean run is skipped instead of re-spawning the consumer
    # every tick. Failed runs are never recorded, so they retry next tick.
    # opt: the consumer's work depends only on files under the candidate's folder, the resolved
    # command, its plugin version and the routine config — a routine that reads state elsewhere
    # turns the gate off with the change-gate key.
    scan_state = _load_scan_state(repo, name)
    next_state: dict = {}
    sig_memo: dict[str, str] = {}

    # the gate keys on what the run depended on beyond the folder; a routine that polls state
    # living outside the candidate's folder opts out and runs on every tick
    gate_on = cfg.get(CHANGE_GATE_KEY, True)
    gate_identity = _hash_gate_identity(resolved_cmd, cfg)

  # each candidate is re-read and re-filtered here — the glob only narrowed the field
  for candidate in candidates:
    try:
      # waiver: stdlib idiom, not a domain constant
      text = candidate.read_text(errors = "replace", encoding = "utf-8")
    except OSError as error:
      errors.append({
        "file": str(candidate),
        TickResultKey.EXIT: -1,
        "stderr_tail": f"read failed: {error}",
      })
      continue
    frontmatter = frontmatter_parser.parse_frontmatter(text)

    # only candidates passing the composite filter are scanned
    if not _match_filter(flt, frontmatter, candidate):
      continue
    try:
      if use_command:
        # waiver: resolved_cmd/timeout_sec/subprocess_env/scan_state/next_state/sig_memo/gate_on/gate_identity are
        # set in the use_command else-branch, used under the same guard
        # pylint: disable=possibly-used-before-assignment
        sig = _dir_signature(candidate.parent, walk_files, sig_memo) + gate_identity

        # nothing under this candidate's directory, the resolved command, or the routine
        # config changed since the last clean run — the consumer would re-derive the same no-op
        if gate_on and scan_state.get(str(candidate)) == sig:
          next_state[str(candidate)] = sig
          unchanged += 1
          continue

        # Blocking — one process at a time per tick. The daemon's main loop is
        # intentionally serial: parallel spawns are a strict no-no across the
        # runtime.
        proc = subprocess.run(
          [ *resolved_cmd, str(candidate) ],
          cwd = str(repo),
          timeout = timeout_sec,
          capture_output = True,
          text = True,
          env = subprocess_env,
          check = False, encoding = "utf-8",
          # waiver: stdlib decode-error mode, not a domain constant
          errors = "replace"
        )
        if proc.returncode != 0:
          tail = (proc.stderr or "")[-_STDERR_TAIL_CHARS:].strip()
          errors.append({
            "file": str(candidate),
            TickResultKey.EXIT: proc.returncode,
            "stderr_tail": tail,
          })
          continue

        # Record the pre-run signature: the consumer's own edits shift the dir
        # signature, so the next tick re-runs once more and settles on a no-op.
        next_state[str(candidate)] = sig
        dispatched += 1
        # the suppression above covers the command branch only; the expert branch below stays checked
        # pylint: enable=possibly-used-before-assignment
      else:
        request = _render_template(
          request_template, { "file": str(candidate) },
        )

        # Domain(runtime.routines):
        # # Markdown-scan retry through re-matching, not a read result
        # A markdown-scan routine never inspects what its dispatched work actually did — it drives
        # an external state transition purely by whether a candidate still matches the scan's
        # declared filter. A prior attempt that already finished, whether it succeeded or failed, is
        # therefore never treated as proof the transition took effect: the routine releases that
        # attempt's claim on the file before dispatching again, so a candidate still matching the
        # filter on a later tick is retried rather than left stuck behind an old attempt's slot.
        # The one exception is an attempt that ended blocked because the confinement refused one of
        # its checks. That attempt waits for the operator, who grants the path and releases it, and
        # is never retried automatically: a file that still matches the filter stays behind it.

        # retire this key's finished bundle first: md-scan never reads a
        # response back, so a prior attempt that completed (success or error)
        # would otherwise hold the dedup slot forever and block re-dispatch.
        # The candidate still matches the filter here, so the transition the
        # prior job was meant to drive did not take → retry. In-flight bundles
        # are left intact so a live job is never duplicated, and a bundle
        # blocked by a sandbox denial is kept, so the file waits for the operator.
        expert_runtime.retire_completed_jobs(
          target_repo, expert, str(candidate),
        )
        result = expert_runtime.dispatch_job(
          target_repo, expert, request,
          protocols = protocols,
          dedup_key = str(candidate), dispatched_by = name,
          # md-scan is in-place by contract (the consumer edits the file
          # where it lies) → the dispatched expert may write + commit in
          # place (Bug 87). Default True; a routine opts out of in-place
          # writes with `can_commit_in_repo: false` in its config.
          can_commit_in_repo = cfg.get(JobConfigKey.CAN_COMMIT_IN_REPO, True),
          parallel = _render_parallel(target_repo, cfg, { "file": str(candidate) }),
        )
        # waiver: small internal subkey, not a reusable domain key
        if result.get("status") == "already-queued":
          skipped += 1
        else:
          dispatched += 1
    except Exception as error:
      errors.append({
        "file": str(candidate),
        TickResultKey.EXIT: -1,
        "stderr_tail": f"dispatch raised: {error}",
      })
      continue

  # persist the change-detection state on the command path, and only when it actually moved
  # waiver: scan_state/next_state are set in the use_command else-branch, used under the same guard
  # pylint: disable-next=possibly-used-before-assignment
  if use_command and next_state != scan_state:
    _save_scan_state(repo, name, next_state)

  # Surface aggregated per-file errors in the routine result. A tick in which every candidate
  # failed (= the whole tick was lost) says so in its `error`, so operators can distinguish "one
  # fixture broken" from "the routine is down"; a mixed pass reports its failed candidates too,
  # further down — either way the exit is non-zero, so the failure reaches the error ledger.
  # the count alone goes into `error`: the daemon classifies that text by substring, and a file
  # name or a consumer's own output in it could be read as a cause — both stay under `errors`
  if errors and dispatched + skipped + unchanged == 0:
    return {
      TickResultKey.NAME: name,
      TickResultKey.EXIT: -1,
      TickResultKey.DURATION_SEC: time.time() - started,
      "dispatched_count": dispatched,
      "skipped_count": skipped,
      "errors_count": len(errors),
      "errors": errors[:_ERRORS_REPORTED_MAX],
      TickResultKey.ERROR: f"md-scan: all {len(errors)} candidate(s) failed — retried next tick",
    }
  result = {
    TickResultKey.NAME: name, TickResultKey.EXIT: 0,
    TickResultKey.DURATION_SEC: time.time() - started,
    "dispatched_count": dispatched,
    "skipped_count": skipped,
    # waiver: small internal subkey, not a reusable domain key
    "unchanged_count": unchanged,
  }
  if errors:
    # waiver: small internal subkey, not a reusable domain key
    result["errors_count"] = len(errors)
    # waiver: small internal subkey, not a reusable domain key
    result["errors"] = errors[:_ERRORS_REPORTED_MAX]

    # a mixed pass is still a failed tick for the error ledger: the candidates that failed are
    # retried every tick, and an exit of 0 would hide them for as long as they keep failing
    # the count alone goes into `error`: the daemon classifies that text by substring, and a
    # file name in it could be read as a cause — the names stay under `errors`
    result[TickResultKey.EXIT] = 1
    result[TickResultKey.ERROR] = f"md-scan: {len(errors)} candidate(s) failed — retried next tick"
  return result


# Which keys of a built-in routine this plugin corrects on every bootstrap, and which it only
# ever fills in when absent (`reconcile_routine`'s ownership split).
#
# The interval routines declared above declare nothing owned. Every key their defaults carry —
# `interval_sec`, `timeout_sec`, `priority`, `hooks_enabled`, `ignore_halt` — is a cadence or a
# posture the operator is expected to retune; correcting any of them would overwrite an answer
# rather than a stale shape. The `command` is not corrected either: a wrapper of the operator's own
# is written in the local overlay, which the reconciliation never touches. The autocheckup and the
# memory cleanup own only `type`: the typed dispatch shape is what the daemon reads to decide how
# to run the entry at all, and an entry that predates the typed shape is unrunnable without it.
# The `cron` is the operator's cadence, and every other key stays theirs too.
_BUILTIN_MANAGED: tuple[str, ...] = ()
_TYPED_MANAGED = ( "type", )


def register_routine(repo: Path, name: str, cfg: dict | None = None, *,
                     command: list[str] | None = None,
                     interval_sec: int | None = None,
                     timeout_sec: int | None = None,
                     priority: int | None = None,
                     ignore_halt: bool | None = None,
                     hooks_enabled: list[str] | None = None) -> None:
  """
  Persist a routine entry under the `routines` section.

  Two call shapes are supported. The typed shape passes a fully-formed
  `cfg` dict (with `type`, type-specific keys, and an optional shared
  block) and is the form used by every modern caller. The legacy shape
  passes `command` + `interval_sec` keyword arguments and is treated as
  equivalent to `type = "subprocess"`.

  An entry that fails schema validation is rejected and nothing is written. The entry lands in the tracked
  `lazy.settings.json`, and local-overlay routine entries are never leaked into the shared file.

  Args:
    repo: Absolute path to the repository whose settings file is updated.
    name: Routine name to register.
    cfg: Fully-formed routine config dict for the typed call shape.
    command: Subprocess command argv for the legacy call shape.
    interval_sec: Tick interval in seconds for the legacy call shape.
    timeout_sec: Optional per-tick timeout passed through to the cfg.
    priority: Ascending per-tick execution order; lower runs earlier;
      defaults to 100 when unset.
    ignore_halt: When true the routine runs even when the daemon is
      halted or the working tree is dirty — intended for recovery
      routines such as `lazy-runtime.doctor`.
    hooks_enabled: Short names of the lazycortex hooks allowed to run inside
      anything this routine spawns; absent leaves every hook silent.

  Raises:
    TypeError: When neither a typed `cfg` nor the legacy
      `command` + `interval_sec` pair is supplied.
    RoutineConfigError: When the resulting entry fails schema validation.
  """
  if cfg is None:
    # guard: legacy shape requires both command and interval_sec
    if command is None or interval_sec is None:
      raise TypeError(
        "register_routine: pass `cfg` (typed shape), "
        "or pass `command` + `interval_sec` (legacy subprocess shape)"
      )
    cfg = { RoutineKey.COMMAND: list(command), RoutineKey.INTERVAL_SEC: interval_sec }
    if timeout_sec is not None:
      cfg[RoutineKey.TIMEOUT_SEC] = timeout_sec
  if priority is not None:
    cfg[RoutineKey.PRIORITY] = priority
  if ignore_halt is not None:
    cfg[RoutineKey.IGNORE_HALT] = ignore_halt
  if hooks_enabled is not None:
    cfg[RoutineKey.HOOKS_ENABLED] = list(hooks_enabled)
  validate_routine_entry(name, cfg, repo = Path(repo))

  # load_tracked_section keeps local-overlay routine entries out of the
  # tracked file on save_section
  settings = Path(repo) / SettingsFile.REL
  routines = load_tracked_section(settings, SettingsKey.ROUTINES)
  routines[name] = cfg
  save_section(settings, SettingsKey.ROUTINES, routines)


def reconcile_routine(repo: Path,
                      name: str,
                      cfg: dict,
                      managed_fields: Sequence[str],
                      *,
                      dry_run: bool = False) -> str:
  """
  Register a routine, or bring an already registered one back to the shipped shape.

  Args:
    repo: Absolute path to the repository whose settings file is updated.
    name: Routine name, as it appears in the `routines` section.
    cfg: The shipped reference config the plugin would register today.
    managed_fields: The config keys this plugin owns, corrected on every call.
    dry_run: When True, report the status the call would return and write nothing.

  Returns:
    `registered` when the entry was absent, `refreshed` when an owned key or a missing key
    was written, or `unchanged` when the entry already matched.

  Raises:
    RoutineConfigError: When the resulting entry fails schema validation.
  """

  # Contract:
  # A key outside `managed_fields` that the registered entry already carries is NEVER
  # rewritten, whatever its value. A key inside `managed_fields` is ALWAYS set to the
  # shipped value, whatever the registered entry says.

  # Domain(runtime.routines):
  # # Who owns which value inside a registered routine
  # A routine's registration lives in the consumer's own configuration file, but not every value
  # in it is the consumer's. Some describe a choice only the operator can make — how often the
  # routine runs, which hooks it may wake. Others are the plugin's own knowledge, written there
  # because that is where the runtime reads them: the shape of the request it sends its expert,
  # the mask of paths it watches, the predicates it filters by. When a plugin changes its own
  # knowledge, a registration made before that change keeps describing the old shape forever,
  # because registration only ever skipped an entry that already existed. Declaring which keys
  # are the plugin's is what lets an update correct exactly those and leave the operator's
  # answers alone; anything the operator could reasonably have decided stays outside the list.

  # the tracked registration is the only safe basis for a write-back
  existing = load_tracked_section(Path(repo) / SettingsFile.REL, SettingsKey.ROUTINES).get(name)

  # nothing on record — the shipped entry is written whole
  if not isinstance(existing, dict):
    if not dry_run:
      register_routine(repo, name, dict(cfg))
    # waiver: this function's own documented return vocabulary, not a reusable cross-module key
    return "registered"

  # an owned key is corrected to the shipped value; every other shipped key is only filled in
  # when the entry never carried it, so an operator's own answer survives the update
  merged = dict(existing)
  for key, value in cfg.items():
    if key in managed_fields or key not in merged:
      merged[key] = value

  # a registration that already matches needs no write, so the settings file never churns
  if merged == existing:
    # waiver: this function's own documented return vocabulary, not a reusable cross-module key
    return "unchanged"
  if not dry_run:
    register_routine(repo, name, merged)
  # waiver: this function's own documented return vocabulary, not a reusable cross-module key
  return "refreshed"


def unregister_routine(repo: Path, name: str) -> None:
  """
  Remove a routine entry from the `routines` section.

  Built-in routines required by the expert runtime cannot be removed
  through this entry point — uninstall the plugin instead.

  Args:
    repo: Absolute path to the repository whose settings file is updated.
    name: Routine name to remove.

  Raises:
    ValueError: When `name` matches a protected built-in routine.
  """

  # Domain(runtime.daemon-loop):
  # # Built-in routines outlive per-repository configuration
  # A small set of routines are load-bearing for the runtime itself — without them nothing ever
  # dispatches work or recovers from a stuck state — so removing one through ordinary
  # configuration editing is not offered. Retiring a built-in routine is only possible by
  # retiring the plugin that ships it, never by editing one repository's settings.

  # guard: protected routines may only be removed by uninstalling the plugin
  if name in expert_runtime.PROTECTED_ROUTINES:
    raise ValueError(
      f"cannot unregister built-in routine: {name}. "
      f"It is required by the expert runtime; uninstall the plugin instead."
    )

  # load_tracked_section: same reasoning as register_routine — only the
  # tracked layer participates in the load → modify → save round-trip
  settings = Path(repo) / SettingsFile.REL
  routines = load_tracked_section(settings, SettingsKey.ROUTINES)
  routines.pop(name, None)
  save_section(settings, SettingsKey.ROUTINES, routines)


def bootstrap_default_routines(repo: Path) -> str:
  """
  Register the built-in routines when absent.

  A key the defaults gained after the routine was first registered is filled in, since a
  repository installed before that key existed would otherwise never receive it. Intended to
  be called from the plugin install skill so the built-in routines exist and stay current
  after every fresh install or update.

  Guarantees:
    - Idempotent: never overwrites a value an existing routine already carries, including a
      value the operator explicitly set to empty or falsy, unless the key is one the built-in
      declares as its own.

  Args:
    repo: Absolute path to the repository whose settings file is updated.

  Returns:
    The strongest per-routine outcome: `registered` when any built-in was absent, else
    `refreshed` when any gained a key or had an owned key corrected, else `unchanged`.
  """

  # Contract:
  # A key already present on a registered built-in routine and NOT named in that routine's
  # managed-field list MUST NEVER be overwritten by this call, whatever its value — an explicit
  # empty or falsy value is the operator's decision, not a gap to backfill.

  # Domain(runtime.daemon-loop):
  # # Built-in routine default backfill guarantee
  # A built-in routine's own default configuration is allowed to grow new fields over time as
  # the runtime evolves, and every repository that registered the routine before a field existed
  # must still receive it — otherwise that repository is stuck on the shape it had at first
  # install forever. The backfill only ever adds a field the registered routine does not carry
  # at all; a field the operator already set, even to an empty or falsy value, is never touched,
  # because an explicit empty answer is a decision, not a gap. The one exception is a field the
  # built-in declares as its own knowledge rather than the operator's, which is corrected to the
  # shipped value on every call.

  # the repository's settings file both views below are read from
  settings = Path(repo) / SettingsFile.REL

  # two views, two questions: the merged one answers "is this routine configured at all",
  # the tracked one is the only safe basis for a write-back — reconciling an overlay-only
  # entry would copy the operator's private values into the shared file
  merged = load_section(settings, SettingsKey.ROUTINES)
  tracked = load_tracked_section(settings, SettingsKey.ROUTINES)
  outcomes: list[str] = []
  for entry in (
    expert_runtime.DEFAULT_EXPERT_PUMP, expert_runtime.DEFAULT_DOCTOR_TICK, expert_runtime.DEFAULT_INDEX_GUARD,
    expert_runtime.DEFAULT_RUNTIME_GC,
  ):
    # waiver: TypedDict access requires string-literal keys; constants break mypy literal-required
    name = str(entry["name"])

    # guard: configured only in the local overlay — writing the tracked layer would leave the
    # repository carrying the routine twice, so the operator's own copy is left to them
    if name in merged and name not in tracked:
      continue

    # the registry key lives outside the config body it keys, so it never reaches the entry
    # waiver: TypedDict iteration yields its own string-literal keys
    cfg = { key: value for key, value in entry.items() if key != "name" }
    outcomes.append(reconcile_routine(repo, name, cfg, _BUILTIN_MANAGED))

  # the weekly autocheckup rides the same reconcile discipline as the loop above, in the typed
  # (`schedule` + `expert`) shape the legacy `_RoutineDefaults` block cannot carry
  # unless configured only in the local overlay — writing the tracked layer would then leave the
  # repository carrying the routine twice, so the operator's own copy is left to them
  autocheckup = expert_runtime.DEFAULT_AUTOCHECKUP_NAME
  if not (autocheckup in merged and autocheckup not in tracked):
    outcomes.append(reconcile_routine(
      repo, autocheckup, dict(expert_runtime.DEFAULT_AUTOCHECKUP_CFG), _TYPED_MANAGED))

  # the weekly memory cleanup has the same typed shape and follows the same rule
  cleanup = expert_runtime.DEFAULT_MEMORY_CLEANUP_NAME
  if not (cleanup in merged and cleanup not in tracked):
    outcomes.append(reconcile_routine(
      repo, cleanup, dict(expert_runtime.DEFAULT_MEMORY_CLEANUP_CFG), _TYPED_MANAGED))

  # the install skill reads one word for the whole set, so the strongest per-routine outcome wins
  # waiver: reconcile_routine's own documented return vocabulary, not a reusable cross-module key
  for word in ("registered", "refreshed"):
    if word in outcomes:
      return word
  # waiver: reconcile_routine's own documented return vocabulary, not a reusable cross-module key
  return "unchanged"
