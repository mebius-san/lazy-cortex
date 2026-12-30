"""
Reusable phases extracted from `lazy-core.install` for testability.

Each function takes a repo path and is idempotent — repeated calls on an
already-bootstrapped repository complete without side effects beyond the
initial materialisation.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

# waiver: flat sibling import inside the plugin's bin/ dir — resolved at runtime via PYTHONPATH, not by pylint
from constants import (  # pylint: disable=import-error
  DaemonKey,
  GitConfigKey,
  LiveSessionFile,
  SettingsFile,
  SettingsKey,
)
# waiver: flat sibling import inside the plugin's bin/ dir — resolved at runtime via PYTHONPATH, not by pylint
from link_trust import is_job_writable, query_stable_path  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_tracked_section, save_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from permission_cli import render_like  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from json_canon import write_canonical_json  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import sandbox_scope  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import read_eligible_records  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# waiver: external Claude Code filesystem location, not a reusable domain key
_SETTINGS_JSON_REL = ".claude/settings.json"
# waiver: the interpreter command every plugin call site falls back to when the override is unset
_DEFAULT_PYTHON_COMMAND = "python3"
# The source of the live session launcher in this folder
_LAUNCHER_SOURCE = "lazy_live_session.py"
# waiver: external env-var name every plugin call site expands, not an internal key
_PYTHON_ENV_VAR = "LAZYCORTEX_PYTHON"
# The attribute line that makes git store and check out every text file with LF.
_GITATTRIBUTES_LF_RULE = "* text=auto eol=lf"
# A hook command path under the retired `lazycortex-log` plugin, which the log-hook migration strips.
_STALE_LOG_HOOK_PATTERN = re.compile(
  r"\$\{CLAUDE_PLUGIN_ROOT\}/lazycortex-log/hooks/"
)
# waiver: external Claude Code filesystem location, not a reusable domain key
SETTINGS_LOCAL_JSON_REL = ".claude/settings.local.json"
# The external Claude Code settings field that holds the permission scope.
_PERMISSIONS_KEY = "permissions"
# The allow-rule list inside the permission scope.
_ALLOW_KEY = "allow"
# The extra-directory grant list, read inside the permission scope only.
_ADDITIONAL_DIRECTORIES_KEY = "additionalDirectories"
# The top-level sandbox block an earlier install left in the local settings.
_SANDBOX_KEY = "sandbox"

# The permission scope every expert spawn and the operator's interactive session need in a checkout's
# `.claude/settings.local.json`: the tools a `dontAsk` spawn may use, the interpreter-run core CLI, and read
# access to the marketplace's plugin cache root.
EXPERT_PERMISSION_BLOCK: dict[str, dict[str, list[str]]] = {
  _PERMISSIONS_KEY: {
    _ADDITIONAL_DIRECTORIES_KEY: [ "~/.claude/plugins/cache/lazycortex" ],
    _ALLOW_KEY: [
      "Read", "Write", "Edit", "Glob", "Grep", "Bash", "Skill", "WebSearch", "WebFetch",
      'Bash("${LAZYCORTEX_PYTHON:-python3}" *)',
    ],
  },
}



# ----------------------------------------------------------------------------------------
class PermissionOutcome:
  """
  Outcome words of the permission-block phase.

  Attributes:
    CREATED: The file was missing or unparseable and now holds the permission block as shipped.
    MERGED: Missing entries were added, a legacy key was moved or removed, or both.
    UNCHANGED: Nothing was missing and no legacy key was present; the file was not written.
    MIGRATED_SANDBOX: A legacy top-level sandbox key was removed.
    NO_LEGACY_SANDBOX: No legacy top-level sandbox key was present.
    FAILED: The settings file could not be read or written.
  """

  # The file was missing or unparseable and now holds the permission block as shipped.
  CREATED = "perms-created"
  # Missing entries were added, a legacy key was moved or removed, or both.
  MERGED = "perms-merged"
  # Nothing was missing and no legacy key was present; the file was not written.
  UNCHANGED = "perms-unchanged"
  # A legacy top-level sandbox key was removed.
  MIGRATED_SANDBOX = "migrated-local-sandbox"
  # No legacy top-level sandbox key was present.
  NO_LEGACY_SANDBOX = "no-legacy-sandbox"
  # The settings file could not be read or written.
  FAILED = "perms-failed"



# ----------------------------------------------------------------------------------------
class PermissionReportKey:
  """
  Field names of the report the permission-block phase returns and the install skill parses.

  Attributes:
    OUTCOME: The outcome word.
    MIGRATION: The sandbox-migration word.
    ALLOW_ADDED: The allow entries the call added.
    DIRECTORIES_ADDED: The additional directories the call added.
    PATH: The settings file the call concerns.
    MESSAGE: The reason a failed call gives.
  """

  # The outcome word.
  OUTCOME = "outcome"
  # The sandbox-migration word.
  MIGRATION = "migration"
  # The allow entries the call added.
  ALLOW_ADDED = "allow_added"
  # The additional directories the call added.
  DIRECTORIES_ADDED = "directories_added"
  # The settings file the call concerns.
  PATH = "path"
  # The reason a failed call gives.
  MESSAGE = "message"



# ----------------------------------------------------------------------------------------
# ---------- .gitignore primitives ----------

def ensure_gitignore_lines(repo: Path | str, lines: list[str]) -> str:
  """
  Ensure each entry in `lines` is present in the repository's `.gitignore`.

  Accepts both the trailing-slash and no-slash form of an entry as already-present, so
  passing `.logs/` is a no-op when `.logs` is already listed. Missing entries are appended
  in the order given. Creates `.gitignore` when it is absent. Idempotent.

  Guarantees:
    - The file's existing line-ending style is preserved: a CRLF `.gitignore` is written back
      CRLF throughout, an LF one LF, including any line this call appends.

  Args:
    repo: Path to the repository root.
    lines: Entries to ensure are present in `.gitignore`.

  Returns:
    `"updated"` when at least one line was appended, `"already-present"` when every
    requested line was already present.
  """

  # Domain(install.reconciliation):
  # # Slash-variant equivalence for an ignore entry
  # A directory entry in an ignore file means the same thing whether it is written with or
  # without its trailing slash, so an idempotent write must recognise both spellings as the same
  # entry — otherwise a repeated install run would keep appending an equivalent line in a
  # different notation forever. Removing an entry asks the opposite question and is answered
  # exactly, with no tolerance: a caller that names a precise line to strip is trusted to have
  # named the form that is actually there, and only that exact form is taken out.

  repo = Path(repo)
  # waiver: filesystem filename idiom, not a domain constant
  gi = repo / ".gitignore"
  # read untranslated so a CRLF file is written back CRLF
  # waiver: stdlib encoding idiom
  existing = gi.read_bytes().decode("utf-8") if gi.exists() else ""
  newline = "\r\n" if "\r\n" in existing else "\n"
  existing_set = { line.strip() for line in existing.splitlines() }

  # collect entries that are neither present as-is nor as their slash-variant
  to_append = []
  for line in lines:
    stripped = line.strip()
    variants = { stripped, stripped.rstrip("/"), stripped + "/" }

    # an entry absent in every variant form is the only one that still needs writing
    if not existing_set & variants:
      to_append.append(stripped)

  # guard: no work to do — every requested entry is already present
  if not to_append:
    # waiver: install-phase outcome token, not a reusable domain key
    return "already-present"

  # Contract:
  # The file's existing line-ending style is preserved: a CRLF `.gitignore` is written back
  # CRLF throughout, an LF one LF, including any line this call appends.

  # append the missing entries, keeping the file newline-terminated on both sides of the seam
  suffix = "" if existing.endswith("\n") or not existing else newline
  appended = "".join(f"{ln}{newline}" for ln in to_append)
  runtime_state.atomic_write_text(gi, f"{existing}{suffix}{appended}")
  # waiver: install-phase outcome token, not a reusable domain key
  return "updated"


def remove_gitignore_lines(repo: Path | str, lines: list[str]) -> str:
  """
  Remove every line matching any entry in `lines` from the repository's `.gitignore`.

  Matches by exact stripped equality — the caller passes the exact form they want gone,
  with no slash-variant tolerance (unlike `ensure_gitignore_lines`). No-op when
  `.gitignore` is absent. Idempotent.

  Guarantees:
    - The file's existing line-ending style is preserved: a CRLF `.gitignore` is written back
      CRLF throughout, an LF one LF.

  Args:
    repo: Path to the repository root.
    lines: Exact entries to strip from `.gitignore`.

  Returns:
    `"removed"` when at least one line was stripped, `"already-absent"` when no matching
    line was present or the file did not exist.
  """
  repo = Path(repo)
  # waiver: filesystem filename idiom, not a domain constant
  gi = repo / ".gitignore"

  # guard: nothing to scrub when the file does not exist
  if not gi.exists():
    # waiver: install-phase outcome token, not a reusable domain key
    return "already-absent"

  # filter the file down to the lines the caller did not ask to remove
  targets = { ln.strip() for ln in lines }
  # read untranslated so a CRLF file is written back CRLF
  # waiver: stdlib encoding idiom
  source = gi.read_bytes().decode("utf-8")
  newline = "\r\n" if "\r\n" in source else "\n"
  src_lines = source.splitlines()
  kept = [ ln for ln in src_lines if ln.strip() not in targets ]

  # guard: every source line survived the filter — nothing matched
  if len(kept) == len(src_lines):
    # waiver: install-phase outcome token, not a reusable domain key
    return "already-absent"

  # Contract:
  # The file's existing line-ending style is preserved: a CRLF `.gitignore` is written back
  # CRLF throughout, an LF one LF.

  # write the survivors back, newline-terminated unless the filter emptied the file out
  body = newline.join(kept)
  runtime_state.atomic_write_text(gi, body + (newline if body else ""))
  # waiver: install-phase outcome token, not a reusable domain key
  return "removed"


def ensure_gitattributes_lf(repo: Path | str) -> str:
  """
  Ensure the repository's `.gitattributes` carries `* text=auto eol=lf`, inserted as its first line (after any BOM).

  Makes git on every machine — any OS, any `core.autocrlf` — store and check out text files with
  LF, underneath every more specific rule the file already carries. Creates `.gitattributes`
  when it is absent. A line already present anywhere in the file counts.

  Guarantees:
    - A leading UTF-8 byte-order mark stays the file's first bytes, and the rule line is
      inserted immediately after it; every other operator byte already in the file follows
      the inserted rule line unchanged, in order, and no existing line is ever removed or
      reordered.
    - A file that already carries the rule line, compared after stripping, is left
      byte-identical; a re-run performs no write.
    - The file's existing line-ending style is preserved: a CRLF file receives a
      CRLF-terminated rule line, an LF file an LF-terminated one.

  Args:
    repo: Path to the repository root.

  Returns:
    `"created"` when the file was absent, `"updated"` when the line was inserted into an existing
    file, `"already-present"` when the file already carried the line.

  Raises:
    FileNotFoundError: If `repo` is not an existing directory.
    UnicodeDecodeError: If an existing `.gitattributes` is not valid UTF-8.
  """

  # Domain(install.reconciliation):
  # # A repository-wide default goes underneath the operator's own rules
  # In an attributes file a later matching rule overrides an earlier one, so a catch-all default
  # placed first sets the baseline for every text file while each more specific rule the operator
  # wrote after it still wins for the files it names. Seeding therefore inserts the default at the
  # top and never touches, drops, or reorders what is already there.

  repo = Path(repo)

  # guard: never materialise a repository root the caller did not already have
  if not repo.is_dir():
    raise FileNotFoundError(f"repository root not found: {repo}")

  # read untranslated so a CRLF file is written back CRLF
  # waiver: filesystem filename idiom, not a domain constant
  ga = repo / ".gitattributes"
  existed = ga.exists()
  # waiver: stdlib encoding idiom
  existing = ga.read_bytes().decode("utf-8") if existed else ""

  # Contract:
  # A file that already carries the rule line, compared after stripping, is left
  # byte-identical; a re-run performs no write.

  # guard: the rule is already on record — the file stays byte-identical
  if any(line.strip() == _GITATTRIBUTES_LF_RULE for line in existing.splitlines()):
    # waiver: install-phase outcome token, not a reusable domain key
    return "already-present"

  # Contract:
  # A leading UTF-8 byte-order mark stays the file's first bytes, and the rule line is
  # inserted immediately after it. Every other operator byte already in the file follows
  # the inserted rule line unchanged, in order; no existing line is ever removed or
  # reordered.

  # Contract:
  # The file's existing line-ending style is preserved: a CRLF file receives a
  # CRLF-terminated rule line, an LF file an LF-terminated one.

  # prepend the rule in the file's own line-ending style, leaving every operator byte after it; a
  # leading BOM stays first, or git would read it as part of the operator's first pattern
  newline = "\r\n" if "\r\n" in existing else "\n"
  bom = "﻿" if existing.startswith("﻿") else ""
  runtime_state.atomic_write_text(ga, f"{bom}{_GITATTRIBUTES_LF_RULE}{newline}{existing[len(bom):]}")
  # waiver: install-phase outcome tokens, not reusable domain keys
  return "updated" if existed else "created"


def has_index_crlf(repo: Path | str) -> bool:
  """
  Report whether git's index holds a text file with CRLF line endings.

  Such content is not rewritten by an `eol=lf` attribute on its own; the operator renormalizes it
  once with `git add --renormalize .`.

  Args:
    repo: Path to the repository root.

  Returns:
    True when `git ls-files --eol` reports at least one `i/crlf` entry; False otherwise, including
    when `repo` is not a git repository.
  """
  # one NUL-ended row per tracked file, names unquoted; only the row's first column is read, so the listing
  # is tested, never handed on
  listing = _git_capture(
    Path(repo), [ "-c", "core.quotePath=false", "ls-files", "--eol", "-z" ],
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "surrogateescape",
  )

  # the first column of each row is the index-side line-ending verdict; rows are split on NUL alone, so a
  # carriage return or a line feed inside a name never starts a phantom row
  # waiver: git's own `ls-files --eol` tokens, not domain keys
  return any(row.split()[:1] == [ "i/crlf" ] for row in (listing or "").split("\0"))


def ensure_self_ignoring_dir(directory: Path | str) -> str:
  """
  Create `directory` if absent and drop a self-ignoring `.gitignore` into it.

  Marks an auto-created service directory (`.logs/`, `.runtime/`, `.experts/`, a worktree
  root) as ignored by git without adding any entry to the consumer's tracked root
  `.gitignore`.

  Guarantees:
    - An existing `.gitignore` inside `directory`, whatever it contains, is left byte-for-byte
      untouched.
    - Idempotent: repeated calls after the first materialisation make no further changes.

  Args:
    directory: Path to the service directory the `.gitignore` protects.

  Returns:
    `"created"` when the directory and/or a new `.gitignore` were materialised,
    `"already-present"` when both already existed.
  """

  # Contract:
  # An existing `.gitignore` inside `directory`, whatever it contains, is left
  # byte-for-byte untouched; only a missing file is written.

  directory = Path(directory)
  dir_existed = directory.is_dir()
  directory.mkdir(parents = True, exist_ok = True)
  # waiver: filesystem filename idiom, not a domain constant
  gi = directory / ".gitignore"

  # guard: an existing file — operator content or a prior run — is never touched
  if gi.exists():
    # waiver: install-phase outcome token, not a reusable domain key
    return "already-present" if dir_existed else "created"
  gi.write_text("*\n", encoding = "utf-8")
  # waiver: install-phase outcome token, not a reusable domain key
  return "created"


# ---------- bootstrap phases ----------

def bootstrap_logs_dir(repo: Path | str) -> str:
  """
  Create `.logs/` and `.runtime/` at the repository root, each self-ignoring.

  `.logs/` holds the runtime journal (daemon output and run logs).
  `.runtime/` holds non-log daemon state — currently `state.json`, carrying the `last_run`,
  `git_watch`, and `daemon_halted` blocks.

  Guarantees:
    - Each directory gains its own self-ignoring `.gitignore` unless one already exists there.
    - Any root-`.gitignore` lines appended by an earlier version of this phase are left in
      place, unchanged.
    - Idempotent.

  Args:
    repo: Path to the repository root.

  Returns:
    `"bootstrapped"` when at least one directory or `.gitignore` was materialised,
    `"already-present"` when both directories and both local `.gitignore` files already
    existed.
  """
  repo = Path(repo)

  # create each runtime directory and its own self-ignoring .gitignore, tracking
  # whether the call materialised anything new
  materialised_any = False
  for name in (".logs", ".runtime"):
    # waiver: install-phase outcome token, not a reusable domain key
    if ensure_self_ignoring_dir(repo / name) == "created":
      materialised_any = True

  # Contract:
  # A root-`.gitignore` line left over from an earlier version of this phase is never
  # removed; only missing entries are appended.

  # legacy root-.gitignore lines from earlier versions of this phase stay as they are —
  # the operator's call, never removed
  gi_outcome = ensure_gitignore_lines(repo, [ ".logs/", ".runtime/" ])

  # any materialisation at all — a fresh directory, a fresh local .gitignore, or a fresh
  # root-.gitignore line — counts as a bootstrap
  if materialised_any or gi_outcome == "updated":
    # waiver: install-phase outcome token, not a reusable domain key
    return "bootstrapped"
  # waiver: install-phase outcome token, not a reusable domain key
  return "already-present"


def migrate_log_hooks(settings_path: Path | str) -> str:
  """
  Strip hook commands referencing the retired `lazycortex-log/hooks/` path from settings.

  Removes any hook command whose `command` string contains the
  `${CLAUDE_PLUGIN_ROOT}/lazycortex-log/hooks/` prefix from the given Claude Code
  settings file. Empty matcher blocks left behind by the removal are dropped; empty event
  lists are dropped. Unrelated hooks are preserved. Idempotent: a second run on
  already-clean settings is a no-op.

  Guarantees:
    - A hook command that does not reference the retired path is left in the settings
      file exactly as it was.

  Args:
    settings_path: Path to the Claude Code settings file to migrate.

  Returns:
    `"migrated"` when one or more stale entries were stripped (possibly emptying matcher
    blocks or event lists that were dropped), `"no-stale-entries"` when the file was
    absent or contained no stale entries.
  """
  settings_path = Path(settings_path)

  # guard: nothing to migrate when the settings file does not exist
  if not settings_path.exists():
    # waiver: install-phase outcome token, not a reusable domain key
    return "no-stale-entries"

  # Contract:
  # A hook command that does not reference the retired `lazycortex-log/hooks/` path is
  # left in the settings file exactly as it was.

  # pull in the hook table this migration rewrites
  # waiver: stdlib encoding idiom
  settings = json.loads(settings_path.read_text(encoding = "utf-8"))
  # waiver: external Claude Code settings field name, not an internal key
  hooks = settings.get("hooks", {})
  changed = False

  # walk each event group, dropping stale hook commands and any matcher block that empties out
  for event in list(hooks.keys()):
    event_entries = hooks.get(event) or []
    new_event_entries = []
    for entry in event_entries:
      kept_hooks = [
        # waiver: external Claude Code settings field name, not an internal key
        h for h in entry.get("hooks", [])
        if not (isinstance(h, dict)
                # waiver: external Claude Code settings field name, not an internal key
                and isinstance(h.get("command"), str)
                # waiver: external Claude Code settings field name, not an internal key
                and _STALE_LOG_HOOK_PATTERN.search(h["command"]))
      ]
      # waiver: external Claude Code settings field name, not an internal key
      if len(kept_hooks) != len(entry.get("hooks", [])):
        changed = True
      if kept_hooks:
        new_event_entries.append({ **entry, "hooks": kept_hooks })
      else:
        # matcher block now empty — drop it entirely
        changed = True
    if new_event_entries:
      hooks[event] = new_event_entries
    else:
      del hooks[event]
      changed = True

  # rewrite the file only when the walk actually stripped something
  if changed:
    # waiver: external Claude Code settings field name, not an internal key
    settings["hooks"] = hooks
    write_canonical_json(settings_path, settings)
    # waiver: install-phase outcome token, not a reusable domain key
    return "migrated"
  # waiver: install-phase outcome token, not a reusable domain key
  return "no-stale-entries"


def bootstrap_lazy_settings_local_gitignore(repo: Path | str) -> str:
  """
  Ensure `.claude/lazy.settings.local.json` is listed in the repository's `.gitignore`.

  The local-overlay companion to the tracked `lazy.settings.json` lives at
  `.claude/lazy.settings.local.json` and carries per-machine or personal configuration
  that must not be committed. This mirrors the convention Claude Code follows for its own
  `.claude/settings.local.json`. No directory or file is created — the local-overlay file
  is opt-in and materialises only when the consumer or a skill writes a local override;
  this step only reserves a slot in `.gitignore` so accidental commits are impossible.
  Idempotent.

  Args:
    repo: Path to the repository root.

  Returns:
    `"bootstrapped"` when the `.gitignore` line was appended, `"already-present"` when
    the line was already there.
  """
  outcome = ensure_gitignore_lines(repo, [ ".claude/lazy.settings.local.json" ])
  # waiver: install-phase outcome token, not a reusable domain key
  return "bootstrapped" if outcome == "updated" else "already-present"


def bootstrap_lazyignore(repo: Path | str, template: Path | str) -> str:
  """
  Seed the repository root `.lazyignore` from the shipped template when absent.

  `.lazyignore` is a git excludes file carrying the *extra* excludes (on top of
  `.gitignore`) that every tree-walking routine honours via git's ignore engine —
  venvs, `node_modules`, `__pycache__`, and in-tree worktrees. The consumer's own
  edits are authoritative: an existing `.lazyignore` is never overwritten, so the
  seed only ever creates a missing file. Only the seeding is skipped when the
  template source is absent. Idempotent.

  Guarantees:
    - An existing `.lazyignore` is never overwritten; the consumer's own content is
      always left exactly as it was.

  Notes:
    - Every call ensures the configured worktree root directory is listed in the repository's `.gitignore`,
      whether or not `.lazyignore` already exists and even when the template source is absent.

  Args:
    repo: Path to the repository root.
    template: Path to the shipped `.lazyignore` template to copy from.

  Returns:
    `"seeded"` when the template was copied into a previously-absent
    `.lazyignore`, `"already-present"` when the consumer already has one,
    `"template-missing"` when the shipped template source could not be read.
  """
  repo = Path(repo)
  template = Path(template)
  # waiver: filesystem filename idiom, not a domain constant
  target = repo / ".lazyignore"

  # Domain(install.reconciliation):
  # # A standing precondition, not a one-time seed
  # Most of what an install phase writes is seeded once and then left alone, but an ignore entry
  # a daemon's own job execution actually depends on cannot wait for a first-time seed: an
  # untracked workspace directory left behind by an in-flight job makes the checkout's working
  # tree look dirty to every later check, and a daemon halts rather than run against a dirty
  # tree. So this one entry is ensured on every single run, even on a checkout that was
  # bootstrapped long before this precondition existed.

  # The worktree-root gitignore entry is a precondition of every `workspace: branch` job, not a
  # first-seed nicety: an untracked `<worktree_root>/job-<id>/` makes the primary checkout's
  # `git status --porcelain` non-empty and the daemon halts on `uncommitted_changes`. So it runs
  # on EVERY invocation, idempotently, before the seed-only guard below — repos installed before
  # this line shipped get the entry on their next install/setup. The root is the configured one,
  # not a hardcoded name.
  git_cfg = load_tracked_section(repo / SettingsFile.REL, SettingsKey.DAEMON).get(DaemonKey.GIT) or {}
  # waiver: filesystem path idiom, not a domain constant
  worktree_root = str(git_cfg.get(GitConfigKey.WORKTREE_ROOT, ".worktrees")).strip("/")
  ensure_gitignore_lines(repo, [ f"{worktree_root}/" ])

  # Contract:
  # An existing `.lazyignore` is never overwritten; the consumer's own content is
  # always left exactly as it was.

  # guard: consumer already has a .lazyignore — their copy is authoritative
  if target.exists():
    # waiver: install-phase outcome token, not a reusable domain key
    return "already-present"

  # guard: shipped template absent — nothing to seed from
  if not template.is_file():
    # waiver: install-phase outcome token, not a reusable domain key
    return "template-missing"

  # seed the consumer's copy from the shipped template
  # waiver: stdlib encoding idiom
  target.write_text(template.read_text(encoding = "utf-8"), encoding = "utf-8")

  # the install chain distinguishes a phase that planted the file from one that found it
  # already there, so a re-run reads as quiet rather than as work redone
  # waiver: install-phase outcome token, not a reusable domain key
  return "seeded"


def record_python_env(repo: Path | str, command: str, executable: str) -> str:
  """
  Record the interpreter command an install probe resolved, for call sites to reuse later.

  Skips recording when the resolved command is the default `python3`, since every call site
  already falls back to it. Otherwise persists `LAZYCORTEX_PYTHON` into the repository's
  `.claude/settings.local.json` `env` block, preserving any other content already there.

  Guarantees:
    - An existing `LAZYCORTEX_PYTHON` value is never overwritten.
    - Other settings already in `.claude/settings.local.json` are never discarded.

  Args:
    repo: Path to the repository root.
    command: Interpreter command the probe resolved (`python3`, `python`, or `py -3`).
    executable: Absolute path to the interpreter, recorded when `command` has more than one word.

  Returns:
    `"not-needed"` when `command` is the default `python3` and nothing was written,
    `"recorded"` when the value was newly written, `"unchanged"` when the same value was
    already on record, `"kept-local"` when a different value was already on record and the
    file was left untouched.

  Raises:
    json.JSONDecodeError: If the local settings file exists but is not valid JSON.
    RightsWriteError: If a routine's process records the command in the local settings file.
  """

  # Contract:
  # An interpreter override the operator already has on record is never overwritten;
  # the operator's own value always wins over the one the probe resolved.

  # Contract:
  # Recording never discards other settings already in the local settings file;
  # the interpreter override is the only thing added.

  # guard: the fallback every call site already uses needs no record
  if command == _DEFAULT_PYTHON_COMMAND:
    # waiver: install-phase outcome token, not a reusable domain key
    return "not-needed"

  # call sites expand the variable quoted, as one word — a multi-word command (`py -3`) is replaced by its
  # interpreter's path
  value = command if len(command.split()) == 1 else Path(executable).as_posix()

  # merge into the local settings' env block, creating the file when absent
  path = Path(repo) / SETTINGS_LOCAL_JSON_REL
  # waiver: stdlib encoding idiom
  settings = json.loads(path.read_text(encoding = "utf-8")) if path.exists() else {}
  # waiver: external Claude Code settings field name, not an internal key
  env = settings.setdefault("env", {})

  # guard: a value already on record is the operator's and is never overwritten
  if _PYTHON_ENV_VAR in env:
    # waiver: install-phase outcome tokens, not reusable domain keys
    return "unchanged" if env[_PYTHON_ENV_VAR] == value else "kept-local"

  # absent — record the resolved command and write the merged settings back
  env[_PYTHON_ENV_VAR] = value
  path.parent.mkdir(parents = True, exist_ok = True)
  write_canonical_json(path, settings)
  # waiver: install-phase outcome token, not a reusable domain key
  return "recorded"


def resolve_unit_interpreter(repo: Path | str) -> str:
  """
  Return the interpreter path a supervisor unit should record for the runtime daemon.

  Args:
    repo: Path to the repository root.

  Returns:
    The operator's `LAZYCORTEX_PYTHON` pin from `.claude/settings.local.json` when it names an existing
    file, or the absolute location of the command when it names a command found on `PATH`; else the
    `python3` found on `PATH` when it is the running interpreter and no virtual environment is
    active; else the running interpreter's own path.

  Raises:
    json.JSONDecodeError: If the local settings file exists but is not valid JSON.
  """

  # Domain(install.reconciliation):
  # # Which interpreter a supervised daemon is pinned to
  # A supervised daemon outlives the session that installed it, and the interpreter path in its
  # unit must outlive a routine upgrade of the language too. A path naming one minor version
  # disappears when the package manager retires that version, and the daemon then cannot start at
  # all. So an interpreter the operator pinned on purpose is honoured first, but only while the
  # pin still resolves: it either names an existing file, or it is a command name found on the
  # search path. A command name is recorded as that command's absolute location, because a
  # supervised unit runs with a minimal search path and could not find a bare name. A pin that
  # resolves neither way is stale and is ignored. Otherwise the unit
  # takes the version-neutral launcher on the search path, which the package manager moves to the
  # new version itself, provided it is the very interpreter running the install. An interpreter
  # inside a virtual environment is never swapped for the global one, because the environment's
  # own packages would be lost with it.

  # the operator's deliberate pin, honoured only while it still names a file
  path = Path(repo) / SETTINGS_LOCAL_JSON_REL
  # waiver: stdlib encoding idiom
  settings = json.loads(path.read_text(encoding = "utf-8")) if path.exists() else {}
  # waiver: external Claude Code settings field name, not an internal key
  pinned = (settings.get("env") or {}).get(_PYTHON_ENV_VAR)

  # a pin names the interpreter by path or by a command on the search path; the unit needs the absolute path
  pin_path = None
  if isinstance(pinned, str) and pinned:
    pin_path = pinned if Path(pinned).is_file() else shutil.which(pinned)

  # a pin that still resolves is the operator's choice, so nothing else is consulted
  if pin_path:
    return pin_path

  # the version-neutral launcher on the search path, a candidate only when it is this very interpreter
  launcher = shutil.which(_DEFAULT_PYTHON_COMMAND)

  # no launcher, an active virtual environment, or a launcher that is another interpreter keeps the running one
  if not launcher or sys.prefix != sys.base_prefix or os.path.realpath(launcher) != os.path.realpath(sys.executable):
    return sys.executable
  return launcher


def _query_launcher_interpreter(repo: Path) -> str:
  """
  Choose the interpreter the live session launcher starts under.

  The interpreter lies outside every place a job of the checkout can write, the checkout itself included.

  Notes:
    - Reads the settings of the checkout, the environment and the search path.

  Args:
    repo: Root of the checkout install runs for.

  Returns:
    Absolute path of the interpreter.

  Raises:
    OSError: If a settings file cannot be read.
    ValueError: If a job can write the only interpreter found, its path cannot stand on a script's first line, or
      a settings file is not valid JSON or does not hold a JSON object where one is required.
  """
  open_places = [ str(repo.resolve()), *sandbox_scope.query_write_scope(repo) ]

  # a link in a virtual environment there is open to jobs, so the interpreter it was made from is taken instead
  found = query_stable_path(os.path.abspath(resolve_unit_interpreter(repo)), open_places)

  # guard: an interpreter a job can replace must never run outside its sandbox
  if is_job_writable(found, open_places):
    raise ValueError(f"a job can write the interpreter {found}")

  # guard: a space ends the interpreter's path on a script's first line
  if " " in found:
    raise ValueError(f"the interpreter path {found} holds a space")
  return found


def install_live_session_launcher(repo: Path | str, home: Path | str) -> str:
  """
  Put the live session launcher and the plugin locator it needs into the user's data folder.

  Guarantees:
    - The launcher starts under an interpreter outside every place a job of the checkout can write, the checkout
      included, and isolated from the caller's Python settings.
    - A run that returns `unchanged` leaves the installed files untouched.

  Notes:
    - Writes into the data folder under the home folder, and creates that folder when it is missing.

  Args:
    repo: Root of the checkout install runs for.
    home: The user's home folder.

  Returns:
    `installed`, `refreshed` or `unchanged`.

  Raises:
    ValueError: If no interpreter fit for the launcher is found, or a settings file is not valid JSON or does not
      hold a JSON object where one is required.
    OSError: If a file cannot be read or written.
  """

  # Contract:
  # The launcher runs outside the sandbox of the job that calls it, so its first line MUST name an interpreter no
  # job of the checkout can replace and MUST isolate it from the caller's Python settings.

  # Contract:
  # A run that returns `unchanged` MUST leave the installed files untouched.

  source = Path(__file__).resolve().parent
  folder = Path(home) / LiveSessionFile.LAUNCHER_DIR
  # waiver: stdlib encoding idiom
  text = ( source / _LAUNCHER_SOURCE ).read_text(encoding = "utf-8")
  wanted = {
    folder / LiveSessionFile.LAUNCHER: ( f"#!{_query_launcher_interpreter(Path(repo))} -I\n{text}", 0o755 ),
    # waiver: stdlib encoding idiom
    folder / LiveSessionFile.LOCATOR: ( ( source / LiveSessionFile.LOCATOR ).read_text(encoding = "utf-8"), 0o644 ),
  }

  # only a file whose text or mode differs is written, each replaced in one step
  existed = ( folder / LiveSessionFile.LAUNCHER ).exists()
  stale = {
    path: ( body, mode ) for path, ( body, mode ) in wanted.items()
    if not path.is_file() or path.read_bytes() != body.encode() or stat.S_IMODE(path.stat().st_mode) != mode
  }
  for path, ( body, mode ) in stale.items():
    folder.mkdir(parents = True, exist_ok = True)
    fresh = path.with_name(f"{path.name}.{os.getpid()}.new")
    fresh.write_bytes(body.encode())
    fresh.chmod(mode)
    fresh.replace(path)

  # the outcome word the install skill reports
  # waiver: install-phase outcome tokens, not reusable domain keys
  return "unchanged" if not stale else "refreshed" if existed else "installed"


def _read_settings_object(path: Path) -> tuple[str | None, dict | None]:
  """
  Read a settings file as text and as a JSON object.

  Args:
    path: Settings file to read.

  Returns:
    The file's text and its parsed object; `(None, None)` when the file is absent or not UTF-8 text, and
    the text with `None` when the text is not a JSON object.

  Raises:
    OSError: If the file exists but cannot be read.
  """
  # guard: an absent file holds neither text nor an object
  if not path.exists():
    return None, None

  # the text is kept for the spelling of non-ASCII text in a rewrite
  try:
    # waiver: stdlib encoding idiom
    original = path.read_text(encoding = "utf-8")
  # guard: bytes that are not UTF-8 text carry no settings to keep
  except UnicodeDecodeError:
    return None, None

  # only a JSON object counts as settings; the text comes back with it so a rewrite can keep its spelling
  try:
    data = json.loads(original)
  # guard: text that is not JSON carries no settings to keep
  except json.JSONDecodeError:
    return original, None
  return original, data if isinstance(data, dict) else None


def _add_missing(target: list, entries: list) -> list:
  """
  Append to a list each entry it does not hold yet.

  Args:
    target: List edited in place.
    entries: Entries to add, in order.

  Returns:
    The entries that were appended.
  """
  # an entry already held stays where it is; only new ones join the end, in the order given
  added = []
  for entry in entries:
    if entry not in target:
      target.append(entry)
      added.append(entry)
  return added


def ensure_expert_permissions(repo: Path | str) -> dict[str, str | list[str]]:
  """
  Bring the permission block of a checkout's `.claude/settings.local.json` up to the shipped one.

  The file is reconciled with the shipped permission scope by union, and the answer reports what the call
  changed.

  Guarantees:
    - The report is a dict with exactly the keys `outcome`, `migration`, `allow_added`, `directories_added`
      and `path`. `outcome` is one of the `PermissionOutcome` words `perms-created`, `perms-merged` or
      `perms-unchanged`; `migration` is `migrated-local-sandbox` or `no-legacy-sandbox`; `allow_added` and
      `directories_added` list exactly the entries this call added; `path` is the settings file.
    - An allow entry or additional directory already on record is never removed or reordered; missing
      ones are appended after it.
    - Every key the block does not concern survives the write.
    - A file with nothing missing and no legacy key is left byte-identical; no write happens.
    - A rewritten file is in the canonical JSON layout and keeps its key order; only the spelling of non-ASCII
      text follows the file (raw unless it holds only unicode escapes).

  Notes:
    - Creates the `.claude/` directory of the checkout when it is missing.
    - Writes `.claude/settings.local.json` on disk; a missing or unparseable file is replaced whole by the shipped
      permission block, so nothing in an unparseable file survives.

  Args:
    repo: Path to the checkout's root.

  Returns:
    A report with the outcome word, the sandbox-migration word, the allow entries and additional
    directories this call added, and the settings file path.

  Raises:
    OSError: If the settings file cannot be read, or it or its parent directory cannot be written.
    RightsWriteError: If a routine's process changes the local settings file.
  """

  # Domain(install.reconciliation):
  # # The expert permission scope is unioned in, never imposed
  # The permission file of a checkout is the operator's: it is loaded by every session there, and the
  # operator may add or tighten entries by hand afterwards. The install therefore contributes only the
  # entries the shipped scope names and the file lacks, leaves every entry on record where it stands, and
  # rewrites the file only when something was actually missing. Two shapes left by earlier installs are
  # corrected on the way: a directory grant recorded outside the permissions block, where it is not read,
  # is moved inside it, and a sandbox block, which would confine the operator's own session, is removed.
  # A file that cannot be read as a settings object at all — not text, not JSON, or JSON that is no object —
  # carries no entries to keep, so it is replaced whole by the shipped scope.

  # Contract:
  # The returned report is a dict with exactly the keys `outcome`, `migration`, `allow_added`,
  # `directories_added` and `path`. `outcome` is one of the `PermissionOutcome` words `perms-created`,
  # `perms-merged` or `perms-unchanged`; `migration` is `migrated-local-sandbox` or `no-legacy-sandbox`;
  # `allow_added` and `directories_added` are lists of exactly the entries this call added; `path` is the
  # settings file. The install skill parses this report.

  # the file is read once, as text for its spelling and as the settings object the merge works on
  path = Path(repo) / SETTINGS_LOCAL_JSON_REL
  original, data = _read_settings_object(path)
  shipped = EXPERT_PERMISSION_BLOCK[_PERMISSIONS_KEY]

  # a missing or unparseable file has nothing to keep, so it takes the shipped block as is
  if data is None:
    path.parent.mkdir(parents = True, exist_ok = True)
    write_canonical_json(path, EXPERT_PERMISSION_BLOCK)
    return {
      PermissionReportKey.OUTCOME: PermissionOutcome.CREATED,
      PermissionReportKey.MIGRATION: PermissionOutcome.NO_LEGACY_SANDBOX,
      PermissionReportKey.ALLOW_ADDED: list(shipped[_ALLOW_KEY]),
      PermissionReportKey.DIRECTORIES_ADDED: list(shipped[_ADDITIONAL_DIRECTORIES_KEY]),
      PermissionReportKey.PATH: str(path),
    }

  # Contract:
  # An allow entry or additional directory already on record is never removed or reordered; missing ones
  # are appended after it. Every key the block does not concern survives the write.

  # the permissions block and its two lists are taken as recorded; a malformed shape counts as empty
  perms = data.get(_PERMISSIONS_KEY)
  perms = perms if isinstance(perms, dict) else {}
  allow = perms.get(_ALLOW_KEY)
  allow = allow if isinstance(allow, list) else []
  directories = perms.get(_ADDITIONAL_DIRECTORIES_KEY)
  directories = directories if isinstance(directories, list) else []

  # a legacy top-level directory list joins the permissions block, then the shipped entries fill the gaps
  moved = _ADDITIONAL_DIRECTORIES_KEY in data
  legacy = data.pop(_ADDITIONAL_DIRECTORIES_KEY, None)
  legacy_entries = legacy if isinstance(legacy, list) else ([ legacy ] if isinstance(legacy, str) else [])
  directories_added = _add_missing(directories, [ *legacy_entries, *shipped[_ADDITIONAL_DIRECTORIES_KEY] ])
  allow_added = _add_missing(allow, shipped[_ALLOW_KEY])

  # a legacy sandbox block would confine the operator's own session, so it leaves the file
  sandbox_removed = _SANDBOX_KEY in data
  data.pop(_SANDBOX_KEY, None)
  migration = PermissionOutcome.MIGRATED_SANDBOX if sandbox_removed else PermissionOutcome.NO_LEGACY_SANDBOX

  # Contract:
  # A file with nothing missing and no legacy key is left byte-identical; no write happens.

  # nothing missing and nothing legacy leaves the file untouched
  if not (directories_added or allow_added or moved or sandbox_removed):
    return {
      PermissionReportKey.OUTCOME: PermissionOutcome.UNCHANGED, PermissionReportKey.MIGRATION: migration,
      PermissionReportKey.ALLOW_ADDED: [], PermissionReportKey.DIRECTORIES_ADDED: [],
      PermissionReportKey.PATH: str(path),
    }

  # Contract:
  # A rewritten file is in the canonical JSON layout and keeps its key order. Only the spelling of non-ASCII
  # text follows the file: raw, unless the file holds only unicode escapes.

  # the edited lists go back into the block, and the file is rewritten in the canonical layout
  perms[_ADDITIONAL_DIRECTORIES_KEY] = directories
  perms[_ALLOW_KEY] = allow
  data[_PERMISSIONS_KEY] = perms
  runtime_state.atomic_write_text(path, render_like(data, original))
  return {
    PermissionReportKey.OUTCOME: PermissionOutcome.MERGED, PermissionReportKey.MIGRATION: migration,
    PermissionReportKey.ALLOW_ADDED: allow_added, PermissionReportKey.DIRECTORIES_ADDED: directories_added,
    PermissionReportKey.PATH: str(path),
  }


def _is_plugin_enabled(plugin_key: str, *settings_paths: Path) -> bool:
  """
  Report whether a plugin key is activated across a precedence-ordered set of settings files.

  Used by install-phase callers to check plugin activation across the project and user
  settings scopes without parsing each file separately.

  Notes:
    - Settings files that are absent or contain invalid JSON are skipped without raising.

  Args:
    plugin_key: The `<plugin>@<marketplace>` key to test.
    settings_paths: Settings files in increasing-precedence order; a later file's entry
      overrides an earlier file's entry for the same key.

  Returns:
    `True` when the merged `enabledPlugins` view activates `plugin_key`, `False` otherwise.
  """
  merged: dict = {}
  for path in settings_paths:
    # guard: skip a settings file that is absent
    if not path.exists():
      continue
    try:
      # waiver: stdlib encoding idiom
      data = json.loads(path.read_text(encoding = "utf-8"))
    except json.JSONDecodeError:
      # guard: an unparseable settings file contributes no signal
      continue
    # waiver: external Claude Code settings field name, not an internal key
    merged.update(data.get("enabledPlugins") or {})
  return bool(merged.get(plugin_key))


def detect_install_scope(plugin_key: str, project_root: Path | str = ".") -> str:
  """
  Resolve which scope a plugin's config should target.

  Used by install-phase callers to route generated config into the project checkout or the
  user's global settings, following wherever the plugin is actually enabled rather than
  where it was originally installed.

  Args:
    plugin_key: The `<plugin>@<marketplace>` key to detect.
    project_root: Path whose `.claude/` holds the project settings and is the project scope; its main checkout is
      the one install records are matched against.

  Returns:
    `"project"` when the plugin is enabled at the project scope, `"user"` when it is enabled
    only at the user scope or the install record's own scope resolves there, and
    `"not-installed"` when no install record is made for this repo's main checkout or for the
    user, regardless of enablement.
  """

  # Domain(install.reconciliation):
  # # Install-scope resolution follows activation, not history
  # Where a plugin's generated configuration should land is decided by where the plugin is
  # actually switched on right now, never by where it happened to be installed originally — a
  # plugin installed once at the user scope but later enabled for one project must have its
  # config land in that project. Project-level activation is the strongest signal and wins
  # outright even when the original install record claims the user scope. Only when neither
  # settings scope shows the plugin active does the original install record's own scope decide,
  # preferring the project scope when the record lists both.

  home = Path.home()
  project_root = Path(project_root)

  # an install made for this repo or the user is the sole proof the plugin is installed here
  entries = read_eligible_records(project_root).get(plugin_key.split("@", 1)[0], [])

  # guard: no install record aborts regardless of any enablement flag — there are no sources to sync
  if not entries:
    # waiver: install-scope detection signal, not a reusable domain key
    return "not-installed"

  # project activation is the strongest signal — it wins even when the install record's own
  # scope says "user" (install-scope records where /plugin install ran, not where it is active)
  if _is_plugin_enabled(
      plugin_key,
      project_root / _SETTINGS_JSON_REL,
      project_root / SETTINGS_LOCAL_JSON_REL,
  ):
    # waiver: external Claude Code install scope value
    return "project"

  # enabled only in the global settings → target the user scope
  if _is_plugin_enabled(
      plugin_key,
      home / _SETTINGS_JSON_REL,
      home / SETTINGS_LOCAL_JSON_REL,
  ):
    # waiver: external Claude Code install scope value
    return "user"

  # neither settings file activates the plugin — fall back to the install record's own scope,
  # preferring project when both scopes appear in the array
  scopes = { entry.get("scope") for entry in entries }
  # waiver: external Claude Code install scope value
  return "project" if "project" in scopes else "user"


def bootstrap_daemon_git(repo: Path | str) -> str:
  """
  Seed the `daemon.git` block of the repository's tracked settings from the checkout itself.

  Both fields are derived, never asked: `base_branch` is the branch currently checked out,
  and `remote_sync` is `"pull_push"` when the checkout has an `origin` remote — a daemon
  that commits routine output into a checkout nobody else reads must publish it, and a
  checkout without a remote has nowhere to publish to. `post_push_hook` stays operator
  territory and is never seeded. Absent-only: a block already carrying content is left
  untouched, so an operator's hand-written configuration survives every re-run.

  Guarantees:
    - An operator-authored `daemon.git` block is never overwritten; once it carries any
      content, this phase leaves it untouched on every later run.

  Args:
    repo: Path to the repository root.

  Returns:
    `"seeded"` when the block was written, `"kept-local"` when a non-empty block was
    already on record, `"skipped-no-branch"` when the checkout has no branch to ride
    (not a repository, or a detached `HEAD`).
  """

  # Domain(install.reconciliation):
  # # Derived-only automation git block
  # The checkout's own git state is the sole source for the settings a daemon's git behaviour
  # reads — never a question asked of the operator — because the checkout already carries the
  # one true answer: which branch is checked out, and whether a remote named `origin` exists to
  # publish routine commits to. A checkout with no such remote has nowhere to publish generated
  # commits, so nothing is assumed there — this holds even for a checkout whose only remote goes by
  # another name, which receives the branch alone. Once an operator has written anything into this block by hand,
  # it is never touched again by this derivation, on any later run.

  repo = Path(repo)
  branch = _git_capture(repo, [ "rev-parse", "--abbrev-ref", "HEAD" ])

  # guard: no branch to ride — not a repo, or a detached HEAD the daemon must not check out
  if branch is None or branch == "HEAD":
    # waiver: install-phase outcome token, not a reusable domain key
    return "skipped-no-branch"

  # read the daemon section the seed would land in
  settings = repo / SettingsFile.REL
  section = load_tracked_section(settings, SettingsKey.DAEMON)

  # Contract:
  # An operator-authored `daemon.git` block is never overwritten; once any content is
  # recorded there, this phase leaves it untouched on every later run.

  # guard: an operator-written block is authoritative — never overwrite what is already there
  if section.get(DaemonKey.GIT):
    # waiver: install-phase outcome token, not a reusable domain key
    return "kept-local"

  # derive the block from the checkout itself — a remote means routine output has somewhere to go
  block = { GitConfigKey.BASE_BRANCH: branch }
  if _git_capture(repo, [ "remote", "get-url", "origin" ]) is not None:
    block[GitConfigKey.REMOTE_SYNC] = "pull_push"

  # persist the derived block into the tracked settings
  section[DaemonKey.GIT] = block
  save_section(settings, SettingsKey.DAEMON, section)
  # waiver: install-phase outcome token, not a reusable domain key
  return "seeded"


# waiver: stdlib decode-error mode, not a domain constant
def _git_capture(repo: Path, args: list[str], *, errors: str = "replace") -> str | None:
  """
  Run a read-only git command in `repo` and return its stripped stdout.

  Args:
    repo: Working directory the command runs in.
    args: Git arguments, without the leading `git`.
    errors: Decode-error mode for the captured output; a call that reads path names passes `surrogateescape`.

  Returns:
    The command's stripped stdout, or `None` when git is absent or exited non-zero.
  """
  # the output is taken as bytes and decoded below: text mode would turn a carriage return inside a listed
  # name into a line feed
  try:
    done = subprocess.run([ "git", *args ], cwd = repo, capture_output = True, check = False)
  except OSError:
    return None

  # guard: non-zero exit means the fact is unavailable, not empty
  if done.returncode != 0:
    return None
  return done.stdout.decode("utf-8", errors = errors).strip() or None


def bootstrap_memory_dir(repo: Path | str) -> str:
  """
  Create `.memory/` at the repository root and strip any legacy `!.memory/` gitignore line.

  `.memory/` is the version-tracked store for persona-marked experts' long-term notes and
  lives in git the normal way, with no negation rule. Earlier versions of this skill
  appended `!.memory/` defensively against sweeping consumer gitignores such as
  `.[a-z]*`; that line is now considered selective paranoia and is migrated away on
  upgrade. Idempotent.

  Args:
    repo: Path to the repository root.

  Returns:
    `"bootstrapped"` when the directory was created or a legacy `!.memory/` line was
    removed, `"already-present"` when the directory existed and no legacy line was
    present.
  """
  repo = Path(repo)
  # waiver: filesystem filename idiom, not a domain constant
  mem = repo / ".memory"
  mem_existed = mem.is_dir()
  if not mem_existed:
    mem.mkdir(parents = True, exist_ok = True)

  # migrate away the legacy negation line earlier versions appended
  gi_outcome = remove_gitignore_lines(repo, [ "!.memory/", "!.memory" ])

  # a fresh directory or a scrubbed legacy line each count as work done
  # waiver: install-phase outcome token, not a reusable domain key
  if not mem_existed or gi_outcome == "removed":
    # waiver: install-phase outcome token, not a reusable domain key
    return "bootstrapped"
  # waiver: install-phase outcome token, not a reusable domain key
  return "already-present"
