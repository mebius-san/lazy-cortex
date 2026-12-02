#!/usr/bin/env bash
# ~/.local/bin/cfg-js — managed by /lazy-js.install (Phase 2b); edit the template, not this copy.
# Finds the nearest <repo>/cli/cfg-js above the current directory and runs it through bash,
# so the repo copy never needs the exec bit and the command name stays the same everywhere.
set -eu
_dir=$PWD
while :; do
  if [ -f "$_dir/cli/cfg-js" ]; then
    exec bash "$_dir/cli/cfg-js" "$@"
  fi
  if [ "$_dir" = "/" ]; then
    break
  fi
  _dir=$(dirname "$_dir")
done
echo "cfg-js: no cli/cfg-js found between $PWD and /" >&2
exit 1
