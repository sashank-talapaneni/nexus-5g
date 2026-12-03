#!/usr/bin/env bash
# Same as faults.ps1, from inside WSL: faults.sh inject TYPE NODE [SEVERITY] [DURATION] | faults.sh clear
set -eu
AGENT=http://127.0.0.1:9200
case "${1:-}" in
  inject)
    curl -sS -X POST "$AGENT/faults" -H 'X-Nexus-Lab: 1' -H 'Content-Type: application/json' \
      -d "{\"fault_type\": \"$2\", \"node_id\": \"$3\", \"severity\": ${4:-0.7}, \"duration_s\": ${5:-60}}"
    ;;
  clear) curl -sS -X POST "$AGENT/faults/clear" -H 'X-Nexus-Lab: 1' ;;
  *) echo "usage: faults.sh inject TYPE NODE [SEVERITY] [DURATION] | faults.sh clear" >&2; exit 2 ;;
esac
echo
