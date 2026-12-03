#!/usr/bin/env bash
# Starts the whole lab inside WSL (run as root). Safe to re-run: it stops what is running first.
set -eu
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ETC=/etc/nexus-lab
UER=/opt/UERANSIM/build
LOG=/var/log/nexus-lab

command -v open5gs-amfd >/dev/null && [ -x "$UER/nr-ue" ] || { echo "Lab software missing: run scripts/lab/install.sh first"; exit 1; }

bash "$HERE/down.sh" >/dev/null 2>&1 || true
mkdir -p "$LOG" "$ETC"
rm -f /tmp/UERANSIM.proc-table/* 2>/dev/null || true
# UERANSIM registers its routing table here; newer iproute2 only ships it under /usr/share
if [ ! -f /etc/iproute2/rt_tables ]; then
  mkdir -p /etc/iproute2
  cp /usr/share/iproute2/rt_tables /etc/iproute2/rt_tables
fi

echo "[1/6] database and configuration"
systemctl start mongod prometheus-node-exporter prometheus-process-exporter
for i in $(seq 1 30); do mongosh --quiet --eval 'db.runCommand({ping:1})' >/dev/null 2>&1 && break; sleep 1; done
python3 "$HERE/configure.py"

echo "[2/6] network namespaces and links"
bash "$HERE/net.sh" up

echo "[3/6] cgroups (one per node)"
for n in 1 2 3; do
  for spec in gnb:100:256M router:25:128M upf:50:512M app:50:256M; do
    IFS=: read -r kind quota mem <<<"$spec"
    printf '[Slice]\nCPUAccounting=yes\nMemoryAccounting=yes\nCPUQuota=%s%%\nMemoryMax=%s\n' "$quota" "$mem" \
      >"/run/systemd/system/nexus-${kind}_$n.slice"
  done
done
systemctl daemon-reload
for n in 1 2 3; do for kind in gnb router upf app; do systemctl start "nexus-${kind}_$n.slice"; done; done

# svc UNIT SLICE NAMESPACE|- command...
svc() {
  local unit=$1 slice=$2 ns=$3; shift 3
  local extra=()
  [ "$ns" != "-" ] && extra=(-p "NetworkNamespacePath=/var/run/netns/$ns")
  systemctl reset-failed "$unit.service" >/dev/null 2>&1 || true
  systemd-run --quiet --collect --unit="$unit" --slice="$slice" "${extra[@]}" \
    -p Restart=on-failure -p RestartSec=2 -p StandardOutput="append:$LOG/$unit.log" -p StandardError="append:$LOG/$unit.log" "$@"
}

echo "[4/6] 5G core"
: >"$LOG/upf1.log"
for nf in nrf scp; do svc nexus-$nf nexus-core.slice - /usr/bin/open5gs-${nf}d -c /etc/open5gs/$nf.yaml; done
sleep 2
for n in 1 2 3; do
  svc nexus-upf$n "nexus-upf_$n.slice" "upf_$n" /usr/bin/open5gs-upfd -c $ETC/upf$n.yaml
done
for nf in ausf udm udr pcf bsf; do svc nexus-$nf nexus-core.slice - /usr/bin/open5gs-${nf}d -c /etc/open5gs/$nf.yaml; done
svc nexus-nssf nexus-core.slice - /usr/bin/open5gs-nssfd -c $ETC/nssf.yaml
svc nexus-smf nexus-core.slice - /usr/bin/open5gs-smfd -c $ETC/smf.yaml
svc nexus-amf nexus-core.slice - /usr/bin/open5gs-amfd -c $ETC/amf.yaml
sleep 4

echo "[5/6] node programs, gNBs, UEs, Prometheus, lab agent"
for n in 1 2 3; do
  svc nexus-echo-gnb_$n "nexus-gnb_$n.slice" "gnb_$n" /usr/bin/python3 "$HERE/lab_node.py" echo
  svc nexus-echo-router_$n "nexus-router_$n.slice" "router_$n" /usr/bin/python3 "$HERE/lab_node.py" echo
  svc nexus-echo-upf_$n "nexus-upf_$n.slice" "upf_$n" /usr/bin/python3 "$HERE/lab_node.py" echo
  svc nexus-app$n "nexus-app_$n.slice" "app_$n" /usr/bin/python3 "$HERE/lab_node.py" app
  svc nexus-iperf$n "nexus-app_$n.slice" "app_$n" /usr/bin/iperf3 -s
  svc nexus-gnb$n "nexus-gnb_$n.slice" "gnb_$n" $UER/nr-gnb -c $ETC/gnb$n.yaml
done
sleep 4
for n in 1 2 3; do svc nexus-ue$n nexus-ue.slice "ue_$n" $UER/nr-ue -c $ETC/ue$n.yaml; done
svc nexus-prometheus nexus-core.slice - /usr/bin/prometheus --config.file=$ETC/prometheus.yml \
  --storage.tsdb.path=/var/lib/nexus-prometheus --storage.tsdb.retention.time=2d --web.listen-address=127.0.0.1:9090
svc nexus-agent nexus-core.slice - /usr/bin/python3 -u "$HERE/agent.py"

echo "[6/6] waiting for registration and PDU sessions"
ok=0
for i in $(seq 1 45); do
  ok=0
  for n in 1 2 3; do ip -n "ue_$n" -4 addr show uesimtun0 2>/dev/null | grep -q inet && ok=$((ok + 1)); done
  [ "$ok" = 3 ] && break
  sleep 1
done
for n in 1 2 3; do
  ip -n "ue_$n" route replace "10.1$n.4.0/24" dev uesimtun0 2>/dev/null || true
  svc nexus-traffic$n nexus-ue.slice "ue_$n" /usr/bin/python3 "$HERE/lab_node.py" ue "$n" "10.1$n.4.2"
done
bash "$HERE/status.sh"
[ "$ok" = 3 ] || { echo "Only $ok of 3 UEs have a PDU session; see $LOG/nexus-ue*.log and amf.log"; exit 1; }
echo "Lab is up. Prometheus http://localhost:9090  agent http://localhost:9200/status"
