#!/usr/bin/env bash
# PostToolUse hook for lazy-html.
#
# Auto-registered by the plugin manifest (hooks/hooks.json) under matcher Edit|Write —
# the Claude Code engine wires it up when the plugin is enabled; no consumer settings.json
# write is involved.
#
# Fires on:
# - Edit / Write tool calls — narrowed in the body script to a file whose name ends with one of
#   the extensions the plugin manifest declares under `provides_languages`.
#
# Behavior:
# - A thin shim: the payload goes on stdin to ${CLAUDE_PLUGIN_ROOT}/bin/html_check_style_hook.py,
#   run under the plugin interpreter, so the hook needs no JSON tool (`jq` is absent from
#   Git Bash on Windows). The body is stdlib-only and needs no virtual environment.
# - When all filters pass (Edit/Write + a markup or style file that still exists and that no
#   `html.exclude` glob of the project's `.claude/lazy.settings.json` matches), the body runs
#   ${CLAUDE_PLUGIN_ROOT}/bin/hcf.py on the edited file and emits any `: note:` finding as a
#   PostToolUse additionalContext JSON payload to stdout.
# - A clean file: nothing is printed.
# - A file under an excluded path, a file that is gone, settings that cannot be read, a checker
#   that fails to start or runs out of time: a deterministic no-op exit 0.
# - Every other path is a deterministic no-op exit 0. The hook never blocks an edit.
#
# - Under the daemon gate nothing runs at all: when LAZYCORTEX_HOOKS_ALLOW_LIST is set and does
#   not name `lazy-html.check-style`, the shim exits 0 before the body starts — no git call, no
#   checker call, no output. With the variable unset the hook runs as described above.
#
# Contract (lazy-core.hook-writing § 1–3, 8, 9):
#   § 1 script discipline · § 2 trigger gating · § 3 branch determinism · § 8 logging ·
#   § 9 the daemon gate — the body asks git for the repository root and the settings root of
#   the project, so the allow-list is checked first
# Sections 4–7 (no-dirty-tree, no-foreign-staged, auto-commit loop guard,
# transactional skip) are vacuous here: this hook never writes to the working tree
# and never touches the git index.

# § 9: the variable's presence is the signal; only the hooks it names run
case ",${LAZYCORTEX_HOOKS_ALLOW_LIST-__unset__}," in
  *,__unset__,*) ;;
  *,lazy-html.check-style,*) ;;
  *) exit 0 ;;
esac

exec "${LAZYCORTEX_PYTHON:-python3}" "$CLAUDE_PLUGIN_ROOT/bin/html_check_style_hook.py"
