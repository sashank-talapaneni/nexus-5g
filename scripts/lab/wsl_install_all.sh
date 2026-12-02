#!/usr/bin/env bash
# Steps 2-9 of docs/LAB_SETUP.md in one go (WSL Ubuntu 22.04). Review before running; it uses sudo.
set -eu
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
sudo apt update
sudo apt install -y gnupg curl software-properties-common python3-pip
if ! command -v mongod >/dev/null; then
  curl -fsSL https://pgp.mongodb.com/server-6.0.asc | sudo gpg -o /usr/share/keyrings/mongodb-server-6.0.gpg --dearmor
  echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-6.0.gpg ] https://repo.mongodb.org/apt/ubuntu jammy/mongodb-org/6.0 multiverse" | sudo tee /etc/apt/sources.list.d/mongodb-org-6.0.list
  sudo apt update
  sudo apt install -y mongodb-org
fi
if ! command -v open5gs-amfd >/dev/null; then
  sudo add-apt-repository -y ppa:open5gs/latest
  sudo apt update
  sudo apt install -y open5gs
fi
bash "$HERE/wsl_start_core.sh"
pip3 install --user pymongo
python3 "$HERE/add_subscriber.py"
bash "$HERE/wsl_ueransim.sh"
sudo apt install -y prometheus prometheus-node-exporter prometheus-blackbox-exporter iperf3
sudo cp "$HERE/prometheus.yml" /etc/prometheus/prometheus.yml
sudo systemctl restart prometheus prometheus-node-exporter prometheus-blackbox-exporter || true
echo "Done. Still manual: metrics blocks in amf/smf/upf yaml (step 4), start gNB and UE (step 6), then run scripts/lab/check_lab.ps1 from Windows."
