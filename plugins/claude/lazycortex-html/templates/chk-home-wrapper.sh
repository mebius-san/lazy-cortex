#!/usr/bin/env bash
# ~/.local/bin/chk-html — managed by /lazy-html.install; edit the template, not this copy.
# Finds the nearest <repo>/cli/chk-html above the current directory and runs it through bash,
# so the repo copy never needs the exec bit and the command name stays the same everywhere.
set -eu
_dir=$PWD
while :; do
  if [ -f "$_dir/cli/chk-html" ]; then
    exec bash "$_dir/cli/chk-html" "$@"
  fi
  if [ "$_dir" = "/" ]; then
    break
  fi
  _dir=$(dirname "$_dir")
done
echo "chk-html: no cli/chk-html found between $PWD and /" >&2
exit 2
