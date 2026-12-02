#!/usr/bin/env bash
# Shared modules resolver for chk / tst.
#
# Verifies the project's `node_modules` and puts its tools on PATH; configures it (npm ci /
# npm install) only when it is missing or unusable and installing is allowed. The configure
# logic and the usability test live in `_cfg_modules.sh` (shared with `bin/cfg`, the `cfg-js`
# command) — see its header for what "usable" and "configured" mean.
#
# There is no activated-environment probe: npm has no analogue of $VIRTUAL_ENV, and the
# modules always sit at <project>/node_modules.
#
# Probe order:
#   0. node: the one LAZYCORTEX_TOOL_NODE names, else `node` on PATH at Node 24 or newer.
#      None → fail in one line naming the cause.
#   1. <project>/node_modules usable (tools present AND every requirement the project
#      declares met by what is installed) → <project>/node_modules/.bin goes first on PATH,
#      in protected and normal mode alike, its stamp left as it is.
#      Missing or unusable →
#        1a. the running node is not the one the project asks for (`engines.node`,
#            `.nvmrc`, `.node-version`), or a pin file cannot be read: fail in one line —
#            naming the running version and what is required, or the file and the cause —
#            in protected and normal mode alike: no install changes the node or repairs a
#            pin file, so nothing is installed;
#        2. protected mode (LAZYCORTEX_PROTECTED set): fail, naming the cause
#           (`modules_spec.py diagnose`) and telling to run `cfg-js` outside protected mode —
#           nothing is installed;
#        3. package.json `"lazy-js": { "bootstrap-fallback": false }`: fail, pointing at `cfg-js`;
#        4. otherwise: run cfg-js's logic (npm ci / npm install + stamp), then put the tools
#           on PATH. Every failure of that step is one line on stderr and a non-zero status.
#
# Sourced by bash (chk, tst) and by zsh (the checker tests), so the syntax stays common to both.
set -euo pipefail

# Shared helpers live beside this file: BASH_SOURCE under bash, $0 under zsh.
source "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/_cfg_modules.sh"

# Activate the modules: prepend their executables dir to PATH.
_activate_modules() {
  export PATH="${_modules_dir}/.bin:${PATH}"
}

# ---- Probe 0: node ------------------------------------------------------------
_require_node || { return 1 2>/dev/null || exit 1; }

# ---- Probe 1: node_modules, usable --------------------------------------------
if _modules_is_usable; then
  _activate_modules
  return 0 2>/dev/null || exit 0
fi

# ---- Missing or unusable: a node the project does not ask for ------------------
# the one line on stderr names the running version and what is required, or the pin file that
# cannot be read; installing modules would change neither, so no mode goes on from here
_require_project_node || { return 1 2>/dev/null || exit 1; }

# ---- Missing or unusable: protected mode installs nothing ---------------------
# the failure states the actual cause — no package.json, no node_modules, a missing tool, each
# unmet requirement, a node that does not match — then that the job stops and the operator acts
if _lazy_js_protected; then
  _modules_diag_args=()
  if _modules_missing="$(_modules_missing_tool)"; then
    _modules_diag_args+=(--missing-tool "${_modules_missing}")
  fi
  # the report of the requirements the modules do not meet; an unreadable package.json gives none
  _modules_report="$(_modules_check 2>/dev/null)" || true
  if [ -n "${_modules_report}" ]; then
    _modules_diag_args+=(--usability "${_modules_report}")
  fi
  # the guarded expansion passes no argument for an empty list: bash 3.2 under `set -u` rejects a bare empty one
  _modules_spec diagnose ${_modules_diag_args[@]+"${_modules_diag_args[@]}"} >&2 \
    || echo "[lazy-js] the project's node_modules at ${_modules_dir} cannot be used, and the job stops;" \
      "ask the operator to run /lazy-js.install or cfg-js, then continue or rebuild the job" >&2
  return 1 2>/dev/null || exit 1
fi

# ---- Missing or unusable: automatic configure opted out -----------------------
if [ "$(_modules_spec setting --key bootstrap-fallback 2>/dev/null || true)" = "false" ]; then
  echo "[lazy-js] the project's node_modules at ${_modules_dir} is missing or does not meet the project's requirements" \
    "and \"bootstrap-fallback\" is false" >&2
  echo "[lazy-js] run cfg-js to install it from package.json" >&2
  return 1 2>/dev/null || exit 1
fi

# ---- Missing or unusable: configure it (cfg-js's logic) -----------------------
_cfg_modules || { return 1 2>/dev/null || exit 1; }
_activate_modules
