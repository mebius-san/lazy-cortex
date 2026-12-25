#!/usr/bin/env bash
# Shared project-modules logic for cfg / chk / tst / prf — sourced, never executed.
#
# Defines the helpers that locate, verify and configure the project's `node_modules`; sourcing
# it runs nothing but the project-root resolution below. `bin/cfg` calls `_cfg_modules` to
# install on request; `_ensure_modules.sh` (sourced by chk / tst) checks `_modules_is_usable`
# and calls `_cfg_modules` only when it may install.
#
# The environment: `<project>/node_modules`, always at the project root (the checkout
# toplevel) — npm has no relocatable environment and nothing configures another place.
# The checker tools are run from `<project>/node_modules/.bin`.
#
# Everything `node_modules` must carry comes from `<project>/package.json`: its
# `dependencies` and `devDependencies`, which include the checker tools (eslint,
# @stylistic/eslint-plugin, globals, typescript, @types/node) once /lazy-js.install has
# added them. `_cfg_modules` runs `npm ci --no-audit --no-fund` when `package-lock.json`
# exists and agrees with `package.json`, else `npm install --no-audit --no-fund`
# (`modules_spec.py install-command` decides), then verifies the tools are there and records
# a digest of the requirement inputs in `node_modules/.lazy-js-cfg` (`modules_spec.py stamp`).
# `node_modules` is fresh iff it carries the tools AND that stamp matches the current digest
# — editing an unrelated package.json key (scripts, the `lazy-js` settings) keeps it fresh;
# no stamp means stale. Freshness is cfg-js's test for whether to reinstall (`cfg --if-stale`).
#
# chk / tst ask a different question: is `node_modules` usable? It is iff it carries the
# tools AND meets every requirement the project declares — `modules_check.py` compares the
# declared ranges with the installed packages' versions and `engines.node` / `.nvmrc` /
# `.node-version` with the running node (no install, no network). Modules installed for a
# superset of the project's requirements are usable, and are never restamped.
#
# Failure branches of `_cfg_modules`, each one line on stderr naming the cause and a non-zero
# return, nothing installed and nothing stamped:
#   - protected mode (`LAZYCORTEX_PROTECTED` set to anything but empty or `0`)
#   - `node` not on PATH, or older than Node 24
#   - the running node is not the one the project asks for (`engines.node` of package.json,
#     `.nvmrc`, `.node-version`): the line names the running version and what is required —
#     installing modules cannot change the node, so nothing is installed in any mode
#   - `.nvmrc` or `.node-version` cannot be read, so the node cannot be judged
#   - `npm` not on PATH
#   - no `package.json` at the project root, or one that is not valid JSON
#   - the project directory (or an existing `node_modules`) is not writable
#   - npm exits non-zero (its own output is passed through on stderr)
#   - npm succeeded but a checker tool is still absent (package.json does not declare it)
#   - the stamp cannot be written, or `package-lock.json`, `.nvmrc` or `.node-version` exists
#     and cannot be read (a pin file that is not UTF-8 is stamped by its bytes like any other)
#
# `LAZYCORTEX_TOOL_NODE` names the node executable to use instead of the one on PATH: its
# directory goes first on PATH and the Node 24 floor is not checked — the caller has chosen
# its node. A path that names no file is refused.
#
# The Python scripts run under `"${LAZYCORTEX_PYTHON:-python3}"` (stdlib only). Sourced by
# bash (cfg, chk, tst) and by zsh (the checker tests), so the syntax stays common to both.

# Directory holding this file (and modules_spec.py): BASH_SOURCE under bash, $0 under zsh.
_lazy_js_bin="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

# The lowest Node major version the plugin supports.
_lazy_js_node_floor=24

# Resolve the project root: the toplevel of the checkout CLAUDE_PROJECT_DIR names when set
# (Claude Code points it at the session's project), else of the checkout the shell runs in
# ($LAZY_REPO_ROOT first, then PWD), as the plugin locator's `toplevel` verb prints it;
# outside git the start directory itself. Keying it on the checkout root (not bare PWD) stops
# a stray `node_modules` from being created in a subdirectory when chk/tst is run from
# somewhere below the repo root. A locator that cannot run (no interpreter, a broken copy)
# leaves the start directory in charge.
if [ -n "${CLAUDE_PROJECT_DIR:-}" ]; then
  _project_dir="$("${LAZYCORTEX_PYTHON:-python3}" "${_lazy_js_bin}/js_locator.py" toplevel \
    --start "${CLAUDE_PROJECT_DIR}" 2>/dev/null || printf '%s' "${CLAUDE_PROJECT_DIR}")"
else
  _project_dir="$("${LAZYCORTEX_PYTHON:-python3}" "${_lazy_js_bin}/js_locator.py" toplevel 2>/dev/null \
    || printf '%s' "${PWD}")"
fi

# The project's installed modules: always at the project root.
_modules_dir="${_project_dir}/node_modules"

# The node executable every helper runs; `_require_node` settles it.
_lazy_js_node_bin="node"

# Succeed when protected mode is on: LAZYCORTEX_PROTECTED set to anything but empty or `0`.
_lazy_js_protected() {
  [ -n "${LAZYCORTEX_PROTECTED:-}" ] && [ "${LAZYCORTEX_PROTECTED}" != "0" ]
}

# Settle the node executable and fail, saying why in one line, when there is none to use:
# the one LAZYCORTEX_TOOL_NODE names (must be a file; its directory goes first on PATH, no
# floor check), else `node` on PATH, which must be Node 24 or newer.
_require_node() {
  local major
  if [ -n "${LAZYCORTEX_TOOL_NODE:-}" ]; then
    if [ ! -f "${LAZYCORTEX_TOOL_NODE}" ]; then
      echo "[lazy-js] LAZYCORTEX_TOOL_NODE names no file: ${LAZYCORTEX_TOOL_NODE}" >&2
      return 1
    fi
    _lazy_js_node_bin="${LAZYCORTEX_TOOL_NODE}"
    export PATH="$(cd "$(dirname "${_lazy_js_node_bin}")" && pwd):${PATH}"
    return 0
  fi
  _lazy_js_node_bin="node"
  if ! command -v node >/dev/null 2>&1; then
    echo "[lazy-js] node not on PATH — install Node.js >= ${_lazy_js_node_floor}" >&2
    return 1
  fi
  major="$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null)" || major=""
  if ! [ "${major:-0}" -ge "${_lazy_js_node_floor}" ] 2>/dev/null; then
    echo "[lazy-js] node $(node --version 2>/dev/null) is older than Node ${_lazy_js_node_floor};" \
      "lazy-js needs Node >= ${_lazy_js_node_floor}" >&2
    return 1
  fi
}

# Fail when the running node is not the node the project asks for — `engines.node` of
# package.json, `.nvmrc`, `.node-version` — or when a pin file cannot be read, so the node
# cannot be judged. modules_check.py answers the Node-only question: exit 5 for a refused
# node, 4 for an unreadable pin file, each with its one line on stderr, which names the
# running version and what is required. Every other answer lets the caller go on: a node that
# cannot tell its version is not judged, and an unreadable package.json is reported by the
# step that needs it. `_require_node` settles the executable first.
_require_project_node() {
  # `status` is a read-only name under zsh, hence the longer one
  local version verdict=0
  version="$("${_lazy_js_node_bin}" -p 'process.versions.node' 2>/dev/null)" || version=""
  [ -n "${version}" ] || return 0
  # `-I` drops PYTHONPYCACHEPREFIX, so a set prefix is passed as an option to keep bytecode out of bin/
  "${LAZYCORTEX_PYTHON:-python3}" -I ${PYTHONPYCACHEPREFIX:+-Xpycache_prefix="${PYTHONPYCACHEPREFIX}"} "${_lazy_js_bin}/modules_check.py" "${_project_dir}" \
    --node-version "${version}" --node-only || verdict=$?
  if [ "${verdict}" -eq 5 ] || [ "${verdict}" -eq 4 ]; then
    return 1
  fi
  return 0
}

# Name the first piece the project's node_modules lacks: one of the two tool bins (eslint,
# tsc — a `.cmd` shim counts, as npm writes on Windows) or one of the five tool packages.
# Prints the name and succeeds when something is missing; prints nothing and fails when
# node_modules is complete.
_modules_missing_tool() {
  local tool
  for tool in eslint tsc; do
    if [ ! -e "${_modules_dir}/.bin/${tool}" ] && [ ! -e "${_modules_dir}/.bin/${tool}.cmd" ]; then
      printf '%s' "${tool}"
      return 0
    fi
  done
  for tool in eslint @stylistic/eslint-plugin globals typescript @types/node; do
    if [ ! -f "${_modules_dir}/${tool}/package.json" ]; then
      printf '%s' "${tool}"
      return 0
    fi
  done
  return 1
}

# Check whether node_modules is complete: every piece `_modules_missing_tool` checks is there.
_modules_has_tools() {
  ! _modules_missing_tool >/dev/null
}

# Run modules_spec.py <command> [option ...] against the project.
_modules_spec() {
  local command="$1"
  shift
  # `-I` drops PYTHONPYCACHEPREFIX, so a set prefix is passed as an option to keep bytecode out of bin/
  "${LAZYCORTEX_PYTHON:-python3}" -I ${PYTHONPYCACHEPREFIX:+-Xpycache_prefix="${PYTHONPYCACHEPREFIX}"} "${_lazy_js_bin}/modules_spec.py" "${command}" "${_project_dir}" "$@"
}

# Succeed when node_modules carries the checker tools AND was set up against the current
# requirement inputs.
_modules_is_fresh() {
  local verdict
  _modules_has_tools || return 1
  verdict="$(_modules_spec fresh 2>/dev/null)" || return 1
  [ "${verdict}" = "fresh" ]
}

# Check the installed packages against the project's requirements with modules_check.py,
# printing its JSON report on stdout. Returns 0 when node_modules meets them all, 3 when it
# does not, 4 when `.nvmrc` or `.node-version` cannot be read (one line on stderr names the
# file and the cause), 1 on any other failure. The running node's version is handed over when
# node can tell it; without it the node itself is not judged and the pin files are not read.
_modules_check() {
  local version
  version="$("${_lazy_js_node_bin}" -p 'process.versions.node' 2>/dev/null)" || version=""
  # `-I` drops PYTHONPYCACHEPREFIX, so a set prefix is passed as an option to keep bytecode out of bin/
  if [ -n "${version}" ]; then
    "${LAZYCORTEX_PYTHON:-python3}" -I ${PYTHONPYCACHEPREFIX:+-Xpycache_prefix="${PYTHONPYCACHEPREFIX}"} "${_lazy_js_bin}/modules_check.py" "${_project_dir}" \
      --node-version "${version}"
  else
    "${LAZYCORTEX_PYTHON:-python3}" -I ${PYTHONPYCACHEPREFIX:+-Xpycache_prefix="${PYTHONPYCACHEPREFIX}"} "${_lazy_js_bin}/modules_check.py" "${_project_dir}"
  fi
}

# Succeed when the checks can run: node_modules carries the checker tools AND meets every
# requirement the project declares.
_modules_is_usable() {
  _modules_has_tools || return 1
  _modules_check >/dev/null 2>&1
}

# Install the project's requirements into <project>/node_modules, verify the checker tools
# and record the requirement stamp. Every failure branch is listed in the file header.
_cfg_modules() {
  local command missing

  # guard: protected mode installs nothing, whoever asks
  if _lazy_js_protected; then
    echo "[lazy-js] refusing to configure ${_modules_dir}: LAZYCORTEX_PROTECTED is set (protected mode installs nothing)" >&2
    echo "[lazy-js] run cfg-js from an interactive session or console, not in protected mode" >&2
    return 1
  fi
  # guard: node itself, at the supported version
  _require_node || return 1
  # guard: the node the project asks for — no install turns the running node into another one
  _require_project_node || return 1
  # guard: every install step goes through npm
  if ! command -v npm >/dev/null 2>&1; then
    echo "[lazy-js] npm not on PATH — cannot configure ${_modules_dir}; install npm (it ships with Node.js)" >&2
    return 1
  fi
  # guard: nothing declares what to install
  if [ ! -f "${_project_dir}/package.json" ]; then
    echo "[lazy-js] no package.json at ${_project_dir} — cannot configure ${_modules_dir}; run /lazy-js.install to create it" >&2
    return 1
  fi
  # guard: npm writes node_modules and the lockfile into the project directory
  if [ ! -w "${_project_dir}" ] || { [ -e "${_modules_dir}" ] && [ ! -w "${_modules_dir}" ]; }; then
    echo "[lazy-js] ${_project_dir} is read-only — cannot configure ${_modules_dir}; run cfg-js where the project can be written" >&2
    return 1
  fi

  # the reproducible install when the lockfile agrees with package.json, else the resolving one;
  # an unreadable package.json stops here with modules_spec.py's own message
  command="$(_modules_spec install-command)" || return 1
  echo "[lazy-js] installing project requirements into ${_modules_dir} (npm ${command})..." >&2
  if ! ( cd "${_project_dir}" && npm "${command}" --no-audit --no-fund ) >&2; then
    echo "[lazy-js] npm ${command} failed (its output is above); ${_modules_dir} is not configured" >&2
    return 1
  fi

  # the checker tools come from package.json; an install that leaves one out is not a configured environment
  if missing="$(_modules_missing_tool)"; then
    echo "[lazy-js] ${_modules_dir} lacks ${missing} after npm ${command}: package.json does not declare it;" \
      "run /lazy-js.install to add the checker tools to devDependencies" >&2
    return 1
  fi

  # stamp: only fully configured modules record the inputs they were configured against
  if ! _modules_spec stamp; then
    echo "[lazy-js] ${_modules_dir} is installed but its setup could not be recorded" >&2
    return 1
  fi
}
