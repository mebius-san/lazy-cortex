"""
The language the review system's own fixed strings are written in.
"""
from __future__ import annotations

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
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import CoreCommand, LangId, Paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The vault settings file the language is looked up for, and the flag naming its directory to core.
_SETTINGS_REL = Path(Paths.CLAUDE_DIR) / Paths.SETTINGS_FILE
_ARG_CWD = "--cwd"


def resolve_language(file_path: Path) -> str:
  """
  Resolve the language the review system's own fixed strings are written in.

  Answers with the repo-wide language of the vault that holds the document, as resolved by the
  `lazycortex-core` language chain, or the shipped `en` floor. Review has no language key of its
  own — the prose it writes follows the document under review, and only its fixed operator-facing
  strings follow this value.

  Guarantees:
    - A document outside any vault resolves to `en` without raising.
    - A document inside a vault resolves only to the language the `lazycortex-core` language chain answers; when core
      cannot be reached or answers nothing, `RuntimeError` is raised and no language is substituted.

  Args:
    file_path: The document the language is resolved for.

  Returns:
    The repo-wide language tag; `en` when the document sits outside any vault.

  Raises:
    RuntimeError: If the `lazycortex-core` CLI cannot be resolved, exits non-zero, or answers nothing.
  """

  # Contract:
  # A document with no vault settings file above it MUST resolve to `en`, the shipped floor, without raising.

  # Contract:
  # A document inside a vault MUST resolve only to the language the `lazycortex-core` language chain answers.
  # When core cannot be reached or answers nothing, resolution raises `RuntimeError` and NEVER substitutes a
  # language.

  # the nearest settings root within the document's checkout; a doc outside any vault keeps the floor
  root = _review_locator.find_nearest_dir(file_path.resolve().parent, _SETTINGS_REL)

  # guard: no settings file above the document — English is the shipped floor
  if root is None:
    return LangId.EN

  # core owns the chain, and a missing core is a failure rather than a language; review names no section of its
  # own, so only the repo-wide key is read
  proc = subprocess.run(
      [ sys.executable, str(_git_ops.require_core_cli(root)), CoreCommand.RESOLVE_LANGUAGE, _ARG_CWD, str(root) ],
      capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
  )

  # guard: a non-zero exit or an empty answer — surface stdout+stderr instead of inventing a language
  if proc.returncode != 0 or not proc.stdout.strip():
    raise RuntimeError(
        f"lazycortex-core {CoreCommand.RESOLVE_LANGUAGE} exit={proc.returncode} "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
  return proc.stdout.removesuffix("\n")
