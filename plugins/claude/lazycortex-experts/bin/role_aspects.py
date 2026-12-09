#!/usr/bin/env python3

"""
Role table of the lazycortex-experts plugin: which aspects each expert role composes.

Backs the `list-roles` verb, which answers with the aspects, the agent and the kind of every expert role, and gives
the aspect reassignment of an older install the same table.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The plugin root this module ships in, the default root the table is read from.
_OWN_ROOT = Path(__file__).resolve().parent.parent

# The data file holding the table, relative to a plugin root.
TABLE_REL = Path("references") / "lazy-experts.role-aspects.json"

# The table's keys.
COMMON_DOMAIN_KEY = "common_domain"
DOMAINS_KEY = "domains"
FICTION_CLASSES_KEY = "fiction_classes"
ROLES_KEY = "roles"
KIND_KEY = "kind"
AGENT_KEY = "agent"
PRODUCT_KEY = "product_aspect"
ASPECTS_KEY = "aspects"

# The kinds of a role: one entry per project, one per technical class, one per fiction class.
KIND_COMMON = "common"
KIND_TECHNICAL = "technical"
KIND_FICTION = "fiction"
_KINDS = ( KIND_COMMON, KIND_TECHNICAL, KIND_FICTION )

# The ref of the product aspect of one class.
_PRODUCT_REF = "lazycortex-experts:lazy-experts.{name}-aspect"

# The separator between the domain and the role of an expert key.
_KEY_SEP = "."

# The answer's outcome key and values, and the key of a failure's message.
_OUTCOME_KEY = "outcome"
_MESSAGE_KEY = "message"
_OUTCOME_OK = "ok"
_OUTCOME_UNREADABLE = "table-unreadable"

# The exit code of a table that cannot be read.
_EXIT_UNREADABLE = 1


# waiver: parsed table JSON, validated here
def _validate_role(name: str, role: object) -> None:
  """
  Check the shape of one role of the table.

  Args:
    name: The role's name.
    role: The value the table holds for it.

  Raises:
    ValueError: When the role is not an object of the expected shape.
  """
  # guard: a role that is not an object is refused
  if not isinstance(role, dict):
    raise ValueError(f"role {name!r} is not an object")

  # guard: a kind outside the three known ones is refused
  if role.get(KIND_KEY) not in _KINDS:
    raise ValueError(f"role {name!r} has kind {role.get(KIND_KEY)!r}, expected one of {list(_KINDS)}")

  # guard: a missing or empty agent is refused
  if not isinstance(role.get(AGENT_KEY), str) or not role[AGENT_KEY]:
    raise ValueError(f"role {name!r} names no agent")

  # guard: a product flag that is not a boolean is refused
  if not isinstance(role.get(PRODUCT_KEY), bool):
    raise ValueError(f"role {name!r} has no boolean {PRODUCT_KEY!r}")

  # guard: aspects that are not a list of strings are refused
  if not isinstance(aspects := role.get(ASPECTS_KEY), list) or not all(isinstance(ref, str) for ref in aspects):
    raise ValueError(f"role {name!r} has no list of aspect refs")


# waiver: parsed table JSON, validated here
def read_table(root: Path) -> dict:
  """
  Read the role table one plugin root ships.

  Args:
    root: The plugin root.

  Returns:
    The table: the common domain, the class to domain map, the fiction classes and the roles.

  Raises:
    ValueError: When the file is absent, does not parse as JSON, or does not hold a table of the expected shape.
  """
  path = root / TABLE_REL

  # an absent or unparseable file is an unreadable table
  try:
    table = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, ValueError) as error:
    raise ValueError(f"{path} cannot be read as JSON: {error}") from error

  # guard: a table that is not an object, or names no common domain, is refused
  if not isinstance(table, dict) or not isinstance(table.get(COMMON_DOMAIN_KEY), str):
    raise ValueError(f"{path} holds no {COMMON_DOMAIN_KEY!r}")

  # guard: a class to domain map that is not an object of strings is refused
  if not isinstance(domains := table.get(DOMAINS_KEY), dict) or not all(
      isinstance(value, str) for value in domains.values()):
    raise ValueError(f"{path} holds no {DOMAINS_KEY!r} map")

  # guard: a fiction class the map does not list is refused
  if not isinstance(fiction := table.get(FICTION_CLASSES_KEY), list) or not all(name in domains for name in fiction):
    raise ValueError(f"{path} holds no {FICTION_CLASSES_KEY!r} list of known classes")

  # guard: missing or empty roles are refused
  if not isinstance(roles := table.get(ROLES_KEY), dict) or not roles:
    raise ValueError(f"{path} holds no {ROLES_KEY!r}")

  # every role is of the expected shape
  for name, role in roles.items():
    _validate_role(name, role)
  return table


# waiver: parsed table JSON, validated by read_table
def find_role(table: dict, expert_key: str) -> str | None:
  """
  Find the role an expert key names.

  Args:
    table: The role table.
    expert_key: The expert key, `<domain>.<role>`.

  Returns:
    The role, the key's part after its first dot, when the table lists it; None otherwise.
  """
  # guard: a key without a dot names no role
  if _KEY_SEP not in expert_key:
    return None

  # the role is everything after the first dot
  role = expert_key.split(_KEY_SEP, 1)[1]
  return role if role in table[ROLES_KEY] else None


# waiver: parsed table JSON, validated by read_table
def build_product_refs(table: dict) -> list[str]:
  """
  List the product aspect refs of every class the table knows.

  Args:
    table: The role table.

  Returns:
    One ref per class, in the table's order.
  """
  return [ _PRODUCT_REF.format(name = name) for name in table[DOMAINS_KEY] ]


def main(argv: list[str]) -> int:
  """
  Run the `list-roles` verb and print its answer as JSON.

  Args:
    argv: Arguments after the subcommand: an optional `--root <dir>`.

  Returns:
    0 for the `ok` answer, 1 for `table-unreadable`.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-experts list-roles")
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--root", type = Path, default = _OWN_ROOT)
  args = parser.parse_args(argv)

  # an unreadable table is answered as such, with the reason
  try:
    table = read_table(args.root.resolve())
  except ValueError as error:
    print(json.dumps({ _OUTCOME_KEY: _OUTCOME_UNREADABLE, _MESSAGE_KEY: str(error) }))
    return _EXIT_UNREADABLE

  # the table goes to stdout as read, under the `ok` outcome
  print(json.dumps({ _OUTCOME_KEY: _OUTCOME_OK, **table }))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
