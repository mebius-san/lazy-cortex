#!/usr/bin/env bash
# Shared venv resolver for chk / tst / prf.
#
# Verifies the project venv and activates it; configures it (creates / updates) only
# when it is missing or unusable and installing is allowed. The configure logic, the
# usability test and the target-venv resolution live in `_cfg_venv.sh` (shared with
# `bin/cfg`, the `cfg-py` command) — see its header for what "usable" and "configured" mean.
#
# Probe order:
#   1. $VIRTUAL_ENV carrying the checker tools → used as is (the user's explicit choice;
#      no requirement check, nothing installed).
#   2. The target venv: [tool.lazy-python].venv when set, else <project>/.venv.
#      Usable (tools present AND every requirement the project declares met by what is
#      installed) → activated, in protected and normal mode alike, its stamp left as it is.
#      Missing or unusable →
#        - protected mode (LAZYCORTEX_PROTECTED set): fail, naming the cause and telling to
#          run `cfg-py` outside protected mode — nothing is installed;
#        - [tool.lazy-python] bootstrap-fallback = false: fail, pointing at `cfg-py`;
#        - otherwise: run cfg-py's logic (create / recreate / update + stamp), then activate.
#
# A venv keeps its executables in bin/ on macOS / Linux and in Scripts/ (with .exe names)
# on Windows; every probe resolves whichever layout the venv carries. Sourced by bash (chk,
# tst) and by zsh (the checker tests), so the syntax stays common to both.
set -euo pipefail

# Shared helpers live beside this file: BASH_SOURCE under bash, $0 under zsh.
source "$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)/_cfg_venv.sh"

# Activate a venv: prepend its executables dir to PATH and return successfully.
_activate() {
  local venv="$1"
  export PATH="$(_venv_bin_dir "${venv}"):${PATH}"
}

# ---- Probe 1: $VIRTUAL_ENV ----------------------------------------------------
# a set VIRTUAL_ENV that lacks a tool is passed over, saying which one, and the target venv is probed
if [ -n "${VIRTUAL_ENV:-}" ]; then
  if _venv_missing="$(_venv_missing_tool "${VIRTUAL_ENV}")"; then
    echo "[lazy-python] not using \$VIRTUAL_ENV (${VIRTUAL_ENV}): it lacks ${_venv_missing}" >&2
  else
    _activate "${VIRTUAL_ENV}"
    return 0 2>/dev/null || exit 0
  fi
fi

# ---- Probe 2: target venv, usable --------------------------------------------
_venv_dir="$(_target_venv)"
if _venv_is_usable "${_venv_dir}"; then
  _activate "${_venv_dir}"
  return 0 2>/dev/null || exit 0
fi

# ---- Missing or unusable: protected mode installs nothing --------------------
# the failure states the actual cause — no venv, a missing tool, each unmet requirement, an
# interpreter that does not match — then that the job stops and the operator acts
if _lazy_py_protected; then
  _venv_missing=""
  _venv_missing_tool "${_venv_dir}" >/dev/null && _venv_missing="$(_venv_missing_tool "${_venv_dir}")"
  _venv_diag_args=()
  if [ -n "${_venv_missing}" ] && [ "${_venv_missing}" != "python" ]; then
    _venv_diag_args+=(--missing-tool "${_venv_missing}")
  fi
  # only uv can judge the interpreter; without uv, or when it fails, the other causes still stand
  if [ "${_venv_missing}" != "python" ] && command -v uv >/dev/null 2>&1; then
    _venv_verdict=0
    _venv_interpreter_ok "${_venv_dir}" || _venv_verdict=$?
    if [ "${_venv_verdict}" -eq 1 ]; then
      _venv_diag_args+=(--interpreter-mismatch)
    fi
  fi
  # the venv's own report of the requirements it does not meet; a venv that cannot check itself gives none
  _venv_report=""
  if [ "${_venv_missing}" != "python" ]; then
    _venv_report="$(_venv_check "${_venv_dir}" 2>/dev/null)" || true
  fi
  if [ -n "${_venv_report}" ]; then
    _venv_diag_args+=(--usability "${_venv_report}")
  fi
  # the guarded expansion passes no argument for an empty list: bash 3.2 under `set -u` rejects a bare empty one;
  # `-I` drops PYTHONPYCACHEPREFIX, so a set prefix is passed as an option to keep bytecode out of bin/
  "${LAZYCORTEX_PYTHON:-python3}" -I ${PYTHONPYCACHEPREFIX:+-Xpycache_prefix="${PYTHONPYCACHEPREFIX}"} "${_lazy_py_bin}/venv_spec.py" diagnose "${_project_dir}" "${_venv_dir}" \
    ${_venv_diag_args[@]+"${_venv_diag_args[@]}"} >&2 \
    || echo "[lazy-python] the project venv at ${_venv_dir} cannot be used, and the job stops;" \
      "ask the operator to run /lazy-python.install or cfg-py, then continue or rebuild the job" >&2
  return 1 2>/dev/null || exit 1
fi

# ---- Missing or unusable: automatic configure opted out ----------------------
if [ "$(_read_pyproject_key bootstrap-fallback)" = "false" ]; then
  echo "[lazy-python] the project venv at ${_venv_dir} is missing or does not meet the project's requirements" \
    "and bootstrap-fallback = false" >&2
  echo "[lazy-python] options:" >&2
  echo "  - run cfg-py to create / update it from pyproject.toml" >&2
  echo "  - activate a venv with mypy/pylint/pytest/ruff + pytest-clarity/pytest-sugar/pytest-xdist (sets \$VIRTUAL_ENV)" >&2
  return 1 2>/dev/null || exit 1
fi

# ---- Missing or unusable: configure it (cfg-py's logic) ----------------------
_cfg_venv "${_venv_dir}" || { return 1 2>/dev/null || exit 1; }
_activate "${_venv_dir}"
