#!/usr/bin/env bash
# PostToolUse hook: fast feedback after an edit.
#  - ruff on any edited Python file
#  - the core import-boundary test after any edit under backend/app/core/
# Exit 2 feeds stderr back to the agent so it fixes the problem before moving on.
set -uo pipefail

input="$(cat)"
path="$(python3 -c 'import json,sys; t=json.load(sys.stdin).get("tool_input",{}); print(t.get("file_path") or "")' <<<"$input")"
[[ -z "$path" || "$path" != *.py ]] && exit 0

root="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
venv="$root/backend/.venv/bin"
[[ -x "$venv/python" ]] || exit 0   # not set up yet; nothing to check with

problems=""

if [[ -x "$venv/ruff" ]]; then
  if ! out="$("$venv/ruff" check --quiet "$path" 2>&1)"; then
    problems+="ruff found problems in $path:\n$out\n"
  fi
fi

if [[ "$path" == *backend/app/core/* ]]; then
  if ! out="$(cd "$root/backend" && "$venv/python" -m pytest -q tests/architecture 2>&1)"; then
    problems+="Core import-boundary test failed after editing $path:\n$out\n"
  fi
fi

if [[ -n "$problems" ]]; then
  printf "%b" "$problems" >&2
  exit 2
fi
exit 0
