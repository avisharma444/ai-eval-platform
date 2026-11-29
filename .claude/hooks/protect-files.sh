#!/usr/bin/env bash
# PreToolUse hook: refuse edits to files that must not change without a human.
# Exit 2 blocks the tool call and shows stderr to the agent.
set -euo pipefail

input="$(cat)"

field() {
  python3 -c 'import json,sys; d=json.load(sys.stdin); t=d.get("tool_input",{}); print(t.get(sys.argv[1]) or "")' "$1" <<<"$input"
}

tool="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_name",""))' <<<"$input")"

is_protected() {
  case "$1" in
    *.env.example) return 1 ;;
    *.env|*.env.*|*/.env|*/.env.*) return 0 ;;
    *data/testsets/rag-policy-v1.jsonl) return 0 ;;
    *docs/REQUIREMENTS.md) return 0 ;;
  esac
  return 1
}

if [[ "$tool" == "Bash" ]]; then
  cmd="$(field command)"
  # Rough guard against writing to protected paths from the shell.
  if grep -Eq '(data/testsets/rag-policy-v1\.jsonl|docs/REQUIREMENTS\.md|(^|[ /])\.env([. ]|$))' <<<"$cmd" \
     && grep -Eq '(>|sed -i|rm |mv |cp |tee |truncate)' <<<"$cmd"; then
    echo "Blocked: this command appears to write to a protected path (.env, published datasets, docs/REQUIREMENTS.md). Ask the human." >&2
    exit 2
  fi
  exit 0
fi

path="$(field file_path)"
[[ -z "$path" ]] && path="$(field notebook_path)"
[[ -z "$path" ]] && exit 0

if is_protected "$path"; then
  echo "Blocked: $path is protected. Published datasets are immutable (create a new version instead), .env files hold secrets, and docs/REQUIREMENTS.md is the transcribed brief. Ask the human." >&2
  exit 2
fi
exit 0
