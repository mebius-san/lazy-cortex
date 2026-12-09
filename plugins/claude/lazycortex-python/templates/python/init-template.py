"""
<PACKAGE_SUMMARY_ONE_SENTENCE>

<PACKAGE_EXTENDED_DESCRIPTION_OPTIONAL_1_TO_3_SENTENCES_ON_ROLE_AND_MEMBER_PATTERN>

This template encodes lazy-python.coding-guidelines.md § __init__.py File Patterns.
Replace placeholders, omit empty sections entirely, and remove this
authoring block. Never enumerate the package's submodules, subpackages,
or classes by name — the import chain is the inventory. Module
docstrings are required in __init__.py and optional elsewhere — a
regular source file that defines classes scaffolds from
python-template.py without one.

A package exports names in one of two layouts. The wildcard layout
below is one; the other imports each name explicitly and lists the
public names in `__all__`, two blank lines under the imports:

  from .submodule import (
    PublicName,
  )


  __all__ = [
    "PublicName",
  ]

Use the layout the project's `init_export_style` setting names; with
no such setting, keep the layout the package's neighbours use.
"""
from __future__ import annotations

from .submodule import *
