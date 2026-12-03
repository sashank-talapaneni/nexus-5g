#!/usr/bin/env bash
# Installs everything the lab needs inside WSL Ubuntu (run as root). Idempotent: safe to re-run.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
UERANSIM_DIR=/opt/UERANSIM
UERANSIM_REF=v3.2.7

step() { echo; echo "=== $* ==="; }

step "base packages"
apt-get update -qq
apt-get install -y -qq gnupg curl software-properties-common iproute2 iputils-ping iptables \
  iperf3 stress-ng cmake make gcc g++ libsctp-dev lksctp-tools git python3 \
  prometheus prometheus-node-exporter prometheus-process-exporter >/dev/null

step "MongoDB"
if ! command -v mongod >/dev/null; then
  curl -fsSL https://pgp.mongodb.com/server-8.0.asc | gpg --dearmor --yes -o /usr/share/keyrings/mongodb-server-8.0.gpg
  # MongoDB publishes no repository for this Ubuntu release; the noble (24.04) packages run on it.
  echo "deb [ arch=amd64 signed-by=/usr/share/keyrings/mongodb-server-8.0.gpg ] https://repo.mongodb.org/apt/ubuntu noble/mongodb-org/8.0 multiverse" \
    >/etc/apt/sources.list.d/mongodb-org-8.0.list
  apt-get update -qq
  apt-get install -y -qq mongodb-org >/dev/null
fi
mongod --version | head -1

step "Open5GS"
if ! command -v open5gs-amfd >/dev/null; then
  add-apt-repository -y ppa:open5gs/latest >/dev/null
  apt-get update -qq
  apt-get install -y -qq open5gs >/dev/null
fi
dpkg-query -W -f='open5gs ${Version}\n' open5gs-common

step "UERANSIM ($UERANSIM_REF)"
if [ ! -x "$UERANSIM_DIR/build/nr-gnb" ] || [ ! -x "$UERANSIM_DIR/build/nr-ue" ]; then
  [ -d "$UERANSIM_DIR/.git" ] || git clone -q --depth 1 --branch "$UERANSIM_REF" https://github.com/aligungr/UERANSIM "$UERANSIM_DIR"
  cd "$UERANSIM_DIR"
  # newer compilers need <cstdint> included explicitly by these sources
  make -j8 CXXFLAGS="-include cstdint" >/tmp/ueransim-build.log 2>&1 || {
    tail -30 /tmp/ueransim-build.log
    exit 1
  }
fi
ls "$UERANSIM_DIR/build"

step "disable package services (the lab starts its own units)"
for unit in $(systemctl list-unit-files 'open5gs-*' --no-legend | awk '{print $1}') prometheus.service; do
  systemctl disable --now "$unit" >/dev/null 2>&1 || true
done
systemctl enable --now mongod prometheus-node-exporter >/dev/null 2>&1 || true
echo "install complete"
