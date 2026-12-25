#!/usr/bin/env bash
# _job_cache.sh — tool caches of a daemon expert job, for cfg / chk / tst / prf.
#
# A daemon expert job runs confined: it may write its checkout and the daemon's write root, and
# nothing else. The expert pump names the write root's cache directory in LAZYCORTEX_JOB_CACHE_DIR
# on every job (and points TMPDIR at the job's own temporary directory itself). When that variable
# is set and non-empty, this file sends every cache the wrapped tools write into subdirectories of it:
#
#   NODE_COMPILE_CACHE    $D/node              (the V8 code cache eslint switches on, otherwise kept
#                                               under the temporary directory; set, it covers every
#                                               node the wrappers start)
#   PYTHONPYCACHEPREFIX   $D/python-bytecode   (bytecode of the Python helpers the wrappers run)
#
# Neither tool reads a project setting for its cache, so no command-line flag is needed. With the
# variable unset or empty, nothing is exported: a manual run is exactly as before.
#
# Sourced (not executed) by cfg, chk, tst and prf before anything else runs, so every helper they start
# inherits the exports.

if [ -n "${LAZYCORTEX_JOB_CACHE_DIR:-}" ]; then
  export NODE_COMPILE_CACHE="${LAZYCORTEX_JOB_CACHE_DIR}/node"
  export PYTHONPYCACHEPREFIX="${LAZYCORTEX_JOB_CACHE_DIR}/python-bytecode"
fi
