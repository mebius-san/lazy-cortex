---
description: Start every new file from the authoring template its path is registered for.
always_loaded: fires at create-time; path-scoped contracts don't trigger on Write
---
# Scaffold

- **New file**: before composing it, run `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> scaffold lookup <path>` (`<core-cli>`: the installed core plugin's `bin/lazycortex-core` file).
- **It prints a path**: `Read` that template and start from it, never compose from memory.
- **It prints nothing**: no template applies, write the file freely.
- **New file under `.experts/`, `.runtime/` or `.logs/`**: no lookup, these are the runtime's service directories.
- **Without `Bash`**: read `.claude/scaffold.registry.json` and `~/.claude/scaffold.registry.json` (key → template → globs) and take the template of the most specific glob that matches: more wildcard-free path segments, then more literal characters, then `_local` over a plugin key.
