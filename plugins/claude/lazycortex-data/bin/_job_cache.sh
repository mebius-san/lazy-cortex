#!/usr/bin/env bash
# _job_cache.sh — tool caches of a daemon expert job, for chk.
#
# A daemon expert job runs confined: it may write its checkout and the daemon's write root, and
# nothing else. The expert pump names the write root's cache directory in LAZYCORTEX_JOB_CACHE_DIR
# on every job (and points TMPDIR at the job's own temporary directory itself). When that variable
# is set and non-empty, this file sends every cache the wrapped tools write into subdirectories of it:
#
#   PYTHONPYCACHEPREFIX   $D/python-bytecode   (bytecode of the phases and of yamllint)
#   UV_CACHE_DIR          $D/uv                (the cache `uvx` fetches the pinned yamllint into; uvx
#                                               reads no project setting, so no flag is needed)
#
# With the variable unset or empty, nothing is exported: a manual run is exactly as before.
#
# Sourced (not executed) by chk before any phase runs, so every phase and the tools it starts
# inherit the exports.

if [ -n "${LAZYCORTEX_JOB_CACHE_DIR:-}" ]; then
  export PYTHONPYCACHEPREFIX="${LAZYCORTEX_JOB_CACHE_DIR}/python-bytecode"
  export UV_CACHE_DIR="${LAZYCORTEX_JOB_CACHE_DIR}/uv"
fi
