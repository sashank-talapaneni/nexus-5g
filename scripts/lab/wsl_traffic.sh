#!/usr/bin/env bash
# Keep traffic flowing through the UE tunnel so ogstun and uesimtun0 have data (WSL). Ctrl+C to stop.
set -u
GW="${1:-10.45.0.1}"
ping -I uesimtun0 -i 0.2 "$GW"
