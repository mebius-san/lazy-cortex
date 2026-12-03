#!/usr/bin/env bash
# ~/.local/bin/chk-data — managed by /lazy-data.install; edit the template, not this copy.
# Finds the nearest <repo>/cli/chk-data above the current directory and runs it through bash,
# so the repo copy never needs the exec bit and the command name stays the same everywhere.
set -eu
_dir=$PWD
while :; do
  if [ -f "$_dir/cli/chk-data" ]; then
    exec bash "$_dir/cli/chk-data" "$@"
  fi
  if [ "$_dir" = "/" ]; then
    break
  fi
  _dir=$(dirname "$_dir")
done
echo "chk-data: no cli/chk-data found between $PWD and /" >&2
exit 1
