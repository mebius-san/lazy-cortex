#!/usr/bin/env bash
# _ensure_env.sh — optional project-environment bootstrap for chk / tst / prf.
#
# Sources a repo-declared shell script named by `js.env_source` in
# <settings-root>/.claude/lazy.settings.json, so any environment that script sets up
# (secret-path exports, provider credentials, etc.) is visible to the node / checker
# process that runs next. Without this hook the plugin runners would silently run tests in a
# half-configured environment.
#
# Contract:
#   - key absent / null / empty   → no-op (behaviour byte-identical to no hook)
#   - key set + file exists        → source it in the current shell
#   - key set + file missing       → abort non-zero, naming the key + resolved path
#     (do NOT run tests / checkers in a half-configured environment)
#
# Path resolution: both `.claude/lazy.settings.json` and a relative `env_source`
# value are resolved against the settings root: the nearest directory holding
# `.claude/lazy.settings.json`, from where the shell runs (`$LAZY_REPO_ROOT`
# first, then the cwd) up to the root of its checkout, else that checkout root,
# as the plugin locator's `settings-root` verb prints it — a plain subdirectory
# reads its checkout's settings, a nested project with a settings file of its own
# reads that one, a linked worktree its own. Outside git, or when the locator
# cannot run, the cwd.
#
# Sourced (not executed) by chk / tst / prf AFTER the node / modules resolver, so the exports land
# in the shell that execs node / the checker.

# The settings root: the locator beside this file prints it; a locator that cannot
# run (no interpreter, a broken copy) leaves the cwd in charge.
_lazy_js_env_bin="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
_env_root="$("${LAZYCORTEX_PYTHON:-python3}" "${_lazy_js_env_bin}/js_locator.py" settings-root 2>/dev/null || true)"
if [ -z "${_env_root}" ]; then
  _env_root="$PWD"
fi

# Read `js.env_source` from <settings-root>/.claude/lazy.settings.json with a stdlib
# one-liner. No dependency on lazycortex-core: chk / tst run standalone from a
# bare terminal where $LAZYCORTEX_PLUGIN_DIRS is unset, so the core settings
# helper is unavailable here — a raw JSON read is the only portable option.
_env_source="$("${LAZYCORTEX_PYTHON:-python3}" - "$_env_root" <<'PY' 2>/dev/null || true
import json, os, sys
path = os.path.join(sys.argv[1], ".claude", "lazy.settings.json")
try:
    with open(path, encoding = "utf-8") as handle:
        data = json.load(handle)
except (OSError, ValueError):
    sys.exit(0)
section = data.get("js") if isinstance(data, dict) else None
if isinstance(section, dict):
    value = section.get("env_source")
    if isinstance(value, str) and value.strip():
        sys.stdout.write(value.strip())
PY
)"

# guard: no key on record → behave exactly as before (no env hook)
if [ -n "${_env_source:-}" ]; then
  case "$_env_source" in
    /*) _env_file="$_env_source" ;;
    *)  _env_file="$_env_root/$_env_source" ;;
  esac
  if [ -f "$_env_file" ]; then
    # shellcheck disable=SC1090
    . "$_env_file"
  else
    echo "[lazy-js] js.env_source is set to '$_env_source' but the resolved file does not exist:" >&2
    echo "[lazy-js]   $_env_file" >&2
    echo "[lazy-js] fix the path in .claude/lazy.settings.json or remove the key; refusing to run in a half-configured environment" >&2
    return 1 2>/dev/null || exit 1
  fi
fi
