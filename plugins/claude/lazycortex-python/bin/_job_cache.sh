#!/usr/bin/env bash
# _job_cache.sh — tool caches of a daemon expert job, for chk / tst / prf.
#
# A daemon expert job runs confined: it may write its checkout and the daemon's write root, and
# nothing else. The expert pump names the write root's cache directory in LAZYCORTEX_JOB_CACHE_DIR
# on every job (and points TMPDIR at the job's own temporary directory itself). When that variable
# is set and non-empty, this file sends every cache the wrapped tools write into subdirectories of it:
#
#   PYTHONPYCACHEPREFIX   $D/python-bytecode   (bytecode of every interpreter run, py_compile too)
#   MYPY_CACHE_DIR        $D/mypy              (beats `cache_dir` in the project's mypy config)
#   RUFF_CACHE_DIR        $D/ruff              (loses to `cache-dir` in the project's ruff config,
#                                               so `_job_ruff_args` carries `--cache-dir` as well)
#   PYLINTHOME            $D/pylint
#   UV_CACHE_DIR          $D/uv
#
# and fills two argument arrays the wrappers splice into their commands:
#
#   _job_ruff_args     --cache-dir $D/ruff
#   _job_pytest_args   -o cache_dir=$D/pytest   (pytest has no variable; the option beats the
#                                                project's `cache_dir`)
#
# With the variable unset or empty, nothing is exported and both arrays stay empty: a manual run
# uses the project's own cache settings exactly as before. Splice the arrays with the guarded
# expansion `${arr[@]+"${arr[@]}"}` — bash 3.2 under `set -u` rejects a bare empty one.
#
# Sourced (not executed) by chk, tst and prf before the venv resolver, so a venv `uv` configures uses the
# job's cache too.

_job_ruff_args=()
_job_pytest_args=()
if [ -n "${LAZYCORTEX_JOB_CACHE_DIR:-}" ]; then
  export PYTHONPYCACHEPREFIX="${LAZYCORTEX_JOB_CACHE_DIR}/python-bytecode"
  export MYPY_CACHE_DIR="${LAZYCORTEX_JOB_CACHE_DIR}/mypy"
  export RUFF_CACHE_DIR="${LAZYCORTEX_JOB_CACHE_DIR}/ruff"
  export PYLINTHOME="${LAZYCORTEX_JOB_CACHE_DIR}/pylint"
  export UV_CACHE_DIR="${LAZYCORTEX_JOB_CACHE_DIR}/uv"
  _job_ruff_args=(--cache-dir "${LAZYCORTEX_JOB_CACHE_DIR}/ruff")
  _job_pytest_args=(-o "cache_dir=${LAZYCORTEX_JOB_CACHE_DIR}/pytest")
fi
