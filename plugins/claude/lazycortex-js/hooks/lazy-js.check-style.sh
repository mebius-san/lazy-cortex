#!/usr/bin/env bash
# PostToolUse hook for lazy-js.
#
# Auto-registered by the plugin manifest (hooks/hooks.json) under matcher Edit|Write —
# the Claude Code engine wires it up when the plugin is enabled; no consumer settings.json
# write is involved.
#
# Fires on:
# - Edit / Write tool calls — narrowed in the body script to .js / .mjs / .cjs files.
#
# Behavior:
# - A thin shim: the payload goes on stdin to ${CLAUDE_PLUGIN_ROOT}/bin/js_check_style_hook.py,
#   run under the plugin interpreter, so the hook needs no JSON tool (`jq` is absent from
#   Git Bash on Windows). The body is stdlib-only and needs no node_modules.
# - When all filters pass (Edit/Write + a JavaScript file that still exists), the body runs
#   `node ${CLAUDE_PLUGIN_ROOT}/bin/jscf.cjs --honor-excludes <file>` from the project root and
#   emits any `: note:` violation as a PostToolUse additionalContext JSON payload to stdout.
# - File exclusion (`node_modules`, the project's `"lazy-js"."jscf"."exclude` paths) is delegated
#   to jscf: `--honor-excludes` is what keeps an edit under an excluded path a no-op here.
# - `node` missing or older than Node 24, or `bin/jscf.cjs` missing: one additionalContext line
#   saying the style check did not run and why — nothing else, and still exit 0.
# - A file that does not parse (an edit in progress), a file that is gone, a checker that
#   fails to start or runs out of time: a deterministic no-op exit 0.
# - Every other path is a deterministic no-op exit 0. The hook never blocks an edit.
#
# - Under the daemon gate nothing runs at all: when LAZYCORTEX_HOOKS_ALLOW_LIST is set and does
#   not name `lazy-js.check-style`, the shim exits 0 before the body starts — no git call, no
#   node call, no output. With the variable unset the hook runs as described above.
#
# Contract (lazy-core.hook-writing § 1–3, 8, 9):
#   § 1 script discipline · § 2 trigger gating · § 3 branch determinism · § 8 logging ·
#   § 9 the daemon gate — the body asks git for the root of the checkout the session works in
#   when CLAUDE_PROJECT_DIR is unset, so the allow-list is checked first
# Sections 4–7 (no-dirty-tree, no-foreign-staged, auto-commit loop guard,
# transactional skip) are vacuous here: this hook never writes to the working tree and never
# touches the git index.

# § 9: the variable's presence is the signal; only the hooks it names run
case ",${LAZYCORTEX_HOOKS_ALLOW_LIST-__unset__}," in
  *,__unset__,*) ;;
  *,lazy-js.check-style,*) ;;
  *) exit 0 ;;
esac

exec "${LAZYCORTEX_PYTHON:-python3}" "$CLAUDE_PLUGIN_ROOT/bin/js_check_style_hook.py"
