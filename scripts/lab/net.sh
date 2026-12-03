#!/usr/bin/env bash
# Builds (net.sh up) or removes (net.sh down) the lab network inside WSL. Run as root. Idempotent.
# One namespace per topology node plus one per UE; veth links follow config/topology.json.
set -eu
SLICES="1 2 3"
NAMESPACES="$(for n in $SLICES; do echo ue_$n gnb_$n router_$n upf_$n app_$n; done)"

down() {
  for ns in $NAMESPACES; do ip netns del "$ns" 2>/dev/null || true; done
  ip link del br-mgmt 2>/dev/null || true
}

# link NS_A IF_A ADDR_A NS_B IF_B ADDR_B
link() {
  ip link add "$2" netns "$1" type veth peer name "$5" netns "$4"
  ip -n "$1" addr add "$3" dev "$2"
  ip -n "$4" addr add "$6" dev "$5"
  ip -n "$1" link set "$2" up
  ip -n "$4" link set "$5" up
}

# mgmt NS ADDR : a leg on the management bridge (N2, N4 and metric scrapes; never carries user data)
mgmt() {
  ip link add "m-$1" type veth peer name mgmt0 netns "$1"
  ip link set "m-$1" master br-mgmt up
  ip -n "$1" addr add "$2/24" dev mgmt0
  ip -n "$1" link set mgmt0 up
}

up() {
  down
  modprobe sctp sch_netem 2>/dev/null || true
  ip link add br-mgmt type bridge
  ip addr add 10.200.0.1/24 dev br-mgmt
  ip link set br-mgmt up
  for ns in $NAMESPACES; do
    ip netns add "$ns"
    ip -n "$ns" link set lo up
    ip netns exec "$ns" sysctl -qw net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.default.rp_filter=0
  done
  for n in $SLICES; do
    link ue_$n radio0 10.1$n.1.1/24 gnb_$n radio0 10.1$n.1.2/24
    link gnb_$n acc0 10.1$n.2.1/24 router_$n acc0 10.1$n.2.2/24
    link router_$n core0 10.1$n.3.1/24 upf_$n core0 10.1$n.3.2/24
    link upf_$n svc0 10.1$n.4.1/24 app_$n svc0 10.1$n.4.2/24
    mgmt gnb_$n 10.200.0.1$n
    mgmt upf_$n 10.200.0.3$n
    for ns in router_$n upf_$n; do ip netns exec $ns sysctl -qw net.ipv4.ip_forward=1; done
    ip -n gnb_$n route add 10.1$n.3.0/24 via 10.1$n.2.2
    ip -n upf_$n route add 10.1$n.2.0/24 via 10.1$n.3.1
    # N6: the UPF's tunnel device and the way back to the UE subnet
    ip -n upf_$n tuntap add name ogstun mode tun
    ip -n upf_$n addr add 10.4$((4 + n)).0.1/16 dev ogstun
    ip -n upf_$n link set ogstun up
    ip -n app_$n route add 10.4$((4 + n)).0.0/16 via 10.1$n.4.1
  done
  link router_1 fab2 10.100.12.1/30 router_2 fab1 10.100.12.2/30
  link router_2 fab3 10.100.23.1/30 router_3 fab2 10.100.23.2/30
  link router_1 fab3 10.100.13.1/30 router_3 fab1 10.100.13.2/30
}

case "${1:-up}" in
  up) up ;;
  down) down ;;
  *) echo "usage: net.sh up|down" >&2; exit 2 ;;
esac
