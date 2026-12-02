#!/usr/bin/env bash
# ~/.local/bin/chk-js — managed by /lazy-js.install (Phase 2b); edit the template, not this copy.
# Finds the nearest <repo>/cli/chk-js above the current directory and runs it through bash,
# so the repo copy never needs the exec bit and the command name stays the same everywhere.
set -eu
_dir=$PWD
while :; do
  if [ -f "$_dir/cli/chk-js" ]; then
    exec bash "$_dir/cli/chk-js" "$@"
  fi
  if [ "$_dir" = "/" ]; then
    break
  fi
  _dir=$(dirname "$_dir")
done
echo "chk-js: no cli/chk-js found between $PWD and /" >&2
exit 1
