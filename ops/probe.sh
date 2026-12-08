#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
for path in /api/health / /app.js /api/interns /api/admin/interns; do
  code=$(curl -sS --connect-timeout 5 --max-time 12 -o "$tmp" -w '%{http_code}' "$1$path")
  echo "$path $code"
  case "$path" in
    /api/admin/interns) [[ $code == 401 ]] ;;
    /api/health) [[ $code == 200 ]] && jq -e '.status=="healthy"' "$tmp" >/dev/null || exit 1 ;;
    /api/interns) [[ $code == 200 ]] && jq -e 'type=="array"' "$tmp" >/dev/null || exit 1 ;;
    /app.js) [[ $code == 200 ]] && grep -q 'function render' "$tmp" || exit 1 ;;
    /) [[ $code == 200 ]] && grep -q 'Weekbook' "$tmp" || exit 1 ;;
  esac
done
