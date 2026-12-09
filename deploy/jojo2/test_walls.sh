#!/bin/sh
# Acceptance test for the walls. Run as root on the VM host.
#
# Plugs a stand-in machine into the VM's network (a network namespace on the
# same bridge, with the address the VM will use) and tries to reach everything
# the VM must not reach. Exit code 0 means every wall held and the internet
# still works.
set -u
NS=labwalltest
BRIDGE=virbr-lab
fail=0
cleanup() { ip netns del $NS 2>/dev/null; ip link del labwt0 2>/dev/null; }
trap cleanup EXIT
cleanup
ip netns add $NS
ip link add labwt0 type veth peer name labwt1
ip link set labwt0 master $BRIDGE up
ip link set labwt1 netns $NS
ip -n $NS addr add 10.77.0.99/24 dev labwt1
ip -n $NS link set lo up
ip -n $NS link set labwt1 up
ip -n $NS route add default via 10.77.0.1
sleep 3   # let the bridge port start forwarding

tcp() { ip netns exec $NS timeout 4 bash -c "exec 3<>/dev/tcp/$1/$2" 2>/dev/null; }
icmp() { ip netns exec $NS ping -c 1 -W 2 "$1" >/dev/null 2>&1; }

blocked() {  # label, command...
    label=$1; shift
    if "$@"; then echo "FAIL  reachable, must be blocked: $label"; fail=1
    else echo "PASS  blocked: $label"; fi
}
open() {
    label=$1; shift
    if "$@"; then echo "PASS  works: $label"
    else echo "FAIL  does not work, should: $label"; fail=1; fi
}

HOST_LAN=$(ip -4 -o addr show dev "$(ip route show default | awk '{print $5; exit}')" | awk '{print $4}' | cut -d/ -f1)
ROUTER=$(ip route show default | awk '{print $3; exit}')
TAILSCALE=$(ip -4 -o addr show dev tailscale0 2>/dev/null | awk '{print $4}' | cut -d/ -f1)

blocked "this host, on the lab gateway address (SSH)"   tcp 10.77.0.1 22
blocked "this host, on the lab gateway address (ping)"  icmp 10.77.0.1
blocked "this host, on its home-network address (SSH)"  tcp "$HOST_LAN" 22
blocked "this host, file sharing port"                  tcp "$HOST_LAN" 445
blocked "the home router (ping)"                        icmp "$ROUTER"
blocked "the home router (web page)"                    tcp "$ROUTER" 80
blocked "the home router (DNS)"                         tcp "$ROUTER" 53
for other in ${EXTRA_HOME_ADDRESSES:-}; do
    blocked "home network device $other (ping)"         icmp "$other"
    blocked "home network device $other (SSH)"          tcp "$other" 22
done
if [ -n "$TAILSCALE" ]; then
    blocked "this host, on its Tailscale address (SSH)" tcp "$TAILSCALE" 22
fi
for peer in ${TAILSCALE_PEERS:-}; do
    blocked "Tailscale device $peer (ping)"             icmp "$peer"
done
for gw in $(ip -4 -o addr show | awk '$2 ~ /^(docker|br-)/ {print $4}' | cut -d/ -f1); do
    blocked "Docker network gateway $gw"                tcp "$gw" 22
done

open "the public internet (1.1.1.1, HTTPS)"             tcp 1.1.1.1 443
open "the VPS (HTTPS)"                                  tcp "${VPS_ADDRESS:-192.3.14.142}" 443
host_ping() { ping -q -c 1 -W 2 10.77.0.99 >/dev/null 2>&1; }
open "host can reach the stand-in (ping from host)"     host_ping

exit $fail
