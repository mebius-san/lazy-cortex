"""
Reading of a settings value that is either the operator's bare number or an install seed.

An install seed records the value in effect beside the shipped default it was seeded from, so a later install can
tell an untouched seed from the operator's own choice.
"""
from __future__ import annotations

from typing import TypeVar

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SeedKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import TypeGuard

  from collections.abc import Callable


# The number a caller's check returns.
CheckedType = TypeVar("CheckedType")


# The exact key set of a seed object.
_SEED_KEYS = frozenset({ SeedKey.VALUE, SeedKey.SEEDED_FROM })


def is_seed(raw: object) -> TypeGuard[dict]:
  """
  Tell whether a settings value has the shape of an install seed.

  Args:
    raw: The value read from settings.

  Returns:
    True when `raw` is an object carrying exactly the keys `value` and `seeded_from`.
  """
  # only an object with exactly the two seed keys is a seed; anything else is the operator's own value
  return isinstance(raw, dict) and set(raw) == _SEED_KEYS


def unwrap(raw: object) -> object:
  """
  Return the value in effect of a settings value that may be an install seed.

  Guarantees:
    - A seed object yields its `value`, unchecked; any other value, a malformed seed object included, is returned
      as it is, so the caller's own check rejects it.

  Args:
    raw: The value read from settings.

  Returns:
    The seed's `value` for a seed object, `raw` itself otherwise.
  """

  # Contract:
  # A seed object, an object with exactly the keys `value` and `seeded_from`, MUST yield its `value` unchecked;
  # any other value, a malformed seed object included, MUST be returned as it is, so the caller's own check of the
  # number rejects it with the caller's key path.

  # a seed carries its value in effect; every other shape goes to the caller's check untouched
  return raw[SeedKey.VALUE] if is_seed(raw) else raw


def check_seeded(path: str, raw: object, check: Callable[[str, object], CheckedType]) -> CheckedType:
  """
  Check a settings value that may be an install seed and return the value in effect.

  Guarantees:
    - A seed is accepted only when both its `seeded_from` and its `value` pass `check`; `seeded_from` is checked
      under `<path>.seeded_from`, `value` under `path`.
    - Any other value, a malformed seed object included, is checked as it is under `path`.

  Args:
    path: Dotted key path of the value, named in the error.
    raw: The value read from settings.
    check: The caller's check of one number, taking the key path and the value and raising on a bad one.

  Returns:
    What `check` returns for the value in effect.
  """

  # Contract:
  # A seed MUST be accepted only when both its `seeded_from` and its `value` pass the caller's check, the
  # `seeded_from` under `<path>.seeded_from` first and the `value` under `path`; any other value, a malformed seed
  # object included, MUST be checked as it is under `path`, so every error names the key that is wrong.

  # guard: anything but a seed is checked as it is
  if not is_seed(raw):
    return check(path, raw)

  # the default a seed records must be a valid value too, named by its own key path
  check(f"{path}.{SeedKey.SEEDED_FROM}", raw[SeedKey.SEEDED_FROM])

  # the value in effect, checked under the key itself
  return check(path, raw[SeedKey.VALUE])
