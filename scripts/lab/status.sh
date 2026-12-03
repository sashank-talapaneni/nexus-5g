#!/usr/bin/env bash
# Proof of UE registration and PDU session establishment per slice, from the real lab.
set -u
CLI=/opt/UERANSIM/build/nr-cli
LOG=/var/log/nexus-lab
for u in mongod nexus-amf nexus-smf nexus-upf1 nexus-upf2 nexus-upf3 nexus-gnb1 nexus-gnb2 nexus-gnb3 \
  nexus-ue1 nexus-ue2 nexus-ue3 nexus-prometheus nexus-agent; do
  printf '%-18s %s\n' "$u" "$(systemctl is-active "$u")"
done
for n in 1 2 3; do
  echo "--- slice $n (S-NSSAI $n/00000$n)"
  ip netns exec "ue_$n" "$CLI" "imsi-99970000000000$n" -e status 2>&1 | grep -E 'rm-state|cm-state|current-cell' || echo "  UE not answering"
  ip netns exec "ue_$n" "$CLI" "imsi-99970000000000$n" -e ps-list 2>&1 | grep -E 'state|apn|address|sst|sd' || true
  ip -n "ue_$n" -4 -o addr show uesimtun0 2>/dev/null | awk '{print "  tunnel", $2, $4}'
  grep -E 'Registration is successful|PDU Session establishment is successful|TUN interface' "$LOG/nexus-ue$n.log" 2>/dev/null | tail -3
done
echo "--- core metrics"
curl -s http://127.0.0.5:9090/metrics | grep -E '^fivegs_amffunction_rm_registeredsubnbr' || true
curl -s http://127.0.0.4:9090/metrics | grep -E '^fivegs_smffunction_sm_sessionnbr' || true
for n in 1 2 3; do curl -s "http://10.200.0.3$n:9090/metrics" | grep -E '^fivegs_upffunction_upf_sessionnbr' | sed "s/^/upf$n /"; done
