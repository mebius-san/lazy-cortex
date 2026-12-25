#!/usr/bin/env bash
# ~/.local/bin/prf-py — managed by /lazy-python.install (Phase 2b); edit the template, not this copy.
# Finds the nearest <repo>/cli/prf-py above the current directory and runs it through bash,
# so the repo copy never needs the exec bit and the command name stays the same everywhere.
set -eu
_dir=$PWD
while :; do
  if [ -f "$_dir/cli/prf-py" ]; then
    exec bash "$_dir/cli/prf-py" "$@"
  fi
  if [ "$_dir" = "/" ]; then
    break
  fi
  _dir=$(dirname "$_dir")
done
echo "prf-py: no cli/prf-py found between $PWD and /" >&2
exit 1
