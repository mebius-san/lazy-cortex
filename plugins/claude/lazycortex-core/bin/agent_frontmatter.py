"""
Reader of an agent definition file's frontmatter, shared by the expert pump and the memory verbs.
"""
from __future__ import annotations

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The fence line that opens and closes an agent's frontmatter.
_FRONTMATTER_FENCE = "---"
# The frontmatter key by which an agent declares that it takes no aspects, and the one value that declares it.
_ASPECTS_FLAG_KEY = "aspects:"
_ASPECTS_FLAG_OFF = "false"
_ENCODING = "utf-8"


def read_agent_frontmatter(agent_path: Path) -> list[str] | None:
  """
  Read the frontmatter lines of an agent definition file.

  Args:
    agent_path: Path of the agent definition file.

  Returns:
    The trimmed non-blank lines between the opening fence at the very start of the file and its
    closing fence, in file order; an empty list when the two fences are adjacent; `None` when the
    file cannot be read, does not open with a fence, or the fence never closes.
  """
  # a definition that cannot be read has no frontmatter to offer
  try:
    text = agent_path.read_text(encoding = _ENCODING)
  except OSError:
    return None

  # guard: file does not start with a frontmatter fence
  if not text.startswith(_FRONTMATTER_FENCE):
    return None
  end = text.find(f"\n{_FRONTMATTER_FENCE}", len(_FRONTMATTER_FENCE))

  # guard: opening fence has no matching closing fence
  if end == -1:
    return None
  return [ raw.strip() for raw in text[len(_FRONTMATTER_FENCE):end].splitlines() if raw.strip() ]


def agent_takes_aspects(agent_path: Path) -> bool:
  """
  Report whether an agent definition accepts the aspects of the expert that runs it.

  The expert pump and the memory verbs both read this verdict, so a job's aspects and an expert's
  persona status always agree.

  Guarantees:
    - False only when the frontmatter carries the key `aspects` with the literal unquoted
      lowercase value `false`.
    - Every other case reads as taking aspects: key absent, any other value, an unreadable file,
      no closed frontmatter, or a flag line in the body.
    - Every caller gets the same verdict for the same file; the key is read nowhere else.

  Args:
    agent_path: Path of the agent definition file.

  Returns:
    False when the agent declares `aspects: false`, True in every other case.
  """

  # Contract:
  # The verdict is False only when the frontmatter carries the key `aspects` with the literal
  # unquoted lowercase value `false`. Every other case MUST read as True: key absent, any other
  # value, an unreadable file, no closed frontmatter, a flag line in the body.
  # Every caller gets this verdict from this function alone; the key is NEVER read by another
  # parser or with a looser value, so the callers cannot disagree.

  lines = read_agent_frontmatter(agent_path)

  # guard: without a readable frontmatter nothing declares the flag
  if lines is None:
    return True

  # only the literal value switches aspects off; any other value reads as no key
  return not any(
    line.startswith(_ASPECTS_FLAG_KEY) and line[len(_ASPECTS_FLAG_KEY):].strip() == _ASPECTS_FLAG_OFF
    for line in lines
  )
