#!/usr/bin/env bash
# Start MongoDB and the Open5GS core (WSL). Uses systemd when available, otherwise starts daemons directly.
set -u
NFS="nrf scp amf smf upf ausf udm udr pcf nssf bsf"
if [ -d /run/systemd/system ]; then
  sudo systemctl start mongod
  for nf in $NFS; do sudo systemctl restart "open5gs-${nf}d"; done
else
  pgrep mongod >/dev/null || sudo mongod --fork --logpath /var/log/mongod.log --dbpath /var/lib/mongodb
  for nf in $NFS; do
    pgrep -f "open5gs-${nf}d" >/dev/null || (sudo nohup "open5gs-${nf}d" >"/tmp/open5gs-${nf}.log" 2>&1 &)
  done
fi
sleep 3
echo "AMF registered UEs metric:"
curl -s http://127.0.0.5:9090/metrics | grep -m1 registeredsubnbr || echo "  not served yet: check the metrics block in /etc/open5gs/amf.yaml"
