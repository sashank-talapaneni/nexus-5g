#!/usr/bin/env bash
# Stops every lab process and removes the lab network (run as root). Installed software stays.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
units="$(systemctl list-units --all --plain --no-legend 'nexus-*.service' | awk '{print $1}')"
for slice in /sys/fs/cgroup/nexus.slice/*/cgroup.freeze; do [ -w "$slice" ] && echo 0 >"$slice"; done
# shellcheck disable=SC2086
[ -n "$units" ] && systemctl stop $units
systemctl reset-failed 'nexus-*' >/dev/null 2>&1
bash "$HERE/net.sh" down
echo "Lab stopped."
