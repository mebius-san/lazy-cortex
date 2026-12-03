#!/usr/bin/env python3

from __future__ import annotations

import contextlib
import os
import shutil

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# ----------------------------------------------------------------------------------------
class AtomicWriter:
  """
  Writer of a file the plugin's install and migrations change, so the file holds either its old bytes or the new
  ones, never a part of them.
  """

  @staticmethod
  def write_verified(target: Path, body: bytes) -> bool:
    """
    Write bytes to a file and confirm the file holds them.

    Guarantees:
      - The target either ends up holding exactly the given bytes or stays as it was, never a part of them.
      - The answer is True only after the target was read back and found to hold the bytes.

    Notes:
      - A target that is a symbolic link is written through: the file it names is replaced, the link stays.
      - An existing file keeps its permission bits.

    Args:
      target: File to create or replace; its parent directories are created when missing.
      body: The bytes the file must hold afterwards.

    Returns:
      True when the file was read back and holds exactly `body`, False when any step failed.
    """

    # Contract:
    # The target either ends up holding exactly the given bytes or stays as it was, never a part of them. The
    # answer is True only after the target was read back and found to hold the bytes.

    # the file a link names is the one replaced, so the consumer's link survives
    real = target.resolve()
    scratch = real.with_name(f".{real.name}.{os.getpid()}.tmp")

    # the bytes land in a scratch file beside the target and replace it in one step; a step that fails leaves
    # the target as it was and removes the scratch file
    try:
      real.parent.mkdir(parents = True, exist_ok = True)
      scratch.write_bytes(body)
      if real.exists():
        shutil.copymode(real, scratch)
      os.replace(scratch, real)
      return real.read_bytes() == body
    except OSError:
      with contextlib.suppress(OSError):
        scratch.unlink(missing_ok = True)
      return False
