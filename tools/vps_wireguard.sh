#!/bin/sh
# VPS side of the private tunnel to the Windows domain controller.
# Run as root on the VPS:   sh tools/vps_wireguard.sh <public key of the DC>
#
# What it sets up:
#   - an interface wg-lab with address 10.88.0.1; the DC is 10.88.0.2
#   - one UDP port open to the internet (51820). WireGuard does not answer
#     anyone who does not hold the DC's key, so the port looks closed to scans.
#   - the lab containers may reach the DC through the tunnel
#   - the DC may reach NOTHING on the VPS: if the Windows machine were ever
#     taken over, the tunnel gives it no way in.
# NOT YET RUN: it can only be tested once the domain controller exists.
set -eu
PEER_KEY=${1:?usage: vps_wireguard.sh <public key of the DC>}
umask 077
apt-get install -y -qq wireguard-tools >/dev/null
[ -f /etc/wireguard/wg-lab.key ] || wg genkey > /etc/wireguard/wg-lab.key
LAB_NET=$(docker network inspect company-lab_default --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}')

cat > /etc/wireguard/wg-lab.conf <<CONF
[Interface]
Address = 10.88.0.1/30
ListenPort = 51820
PostUp = wg set %i private-key /etc/wireguard/wg-lab.key
# Containers reach the DC with the VPS's tunnel address as their source.
PostUp = iptables -t nat -A POSTROUTING -s $LAB_NET -o %i -j MASQUERADE
PostUp = iptables -I DOCKER-USER -s $LAB_NET -o %i -d 10.88.0.2 -j ACCEPT
PostUp = iptables -I DOCKER-USER -i %i -m conntrack ! --ctstate ESTABLISHED,RELATED -j DROP
# First rule of all for the VPS itself: nothing arriving through the tunnel may start a
# connection to the VPS, whatever other firewall rules allow (SSH, web) for the internet.
PostUp = iptables -I INPUT 1 -i %i -m conntrack ! --ctstate ESTABLISHED,RELATED -j DROP
PostDown = iptables -t nat -D POSTROUTING -s $LAB_NET -o %i -j MASQUERADE
PostDown = iptables -D DOCKER-USER -s $LAB_NET -o %i -d 10.88.0.2 -j ACCEPT
PostDown = iptables -D DOCKER-USER -i %i -m conntrack ! --ctstate ESTABLISHED,RELATED -j DROP
PostDown = iptables -D INPUT -i %i -m conntrack ! --ctstate ESTABLISHED,RELATED -j DROP

[Peer]
# The Windows domain controller
PublicKey = $PEER_KEY
AllowedIPs = 10.88.0.2/32
CONF

# The deny goes in as rule 1, ahead of the existing allows for SSH and the web sites.
ufw insert 1 deny in on wg-lab comment 'DC may not reach the VPS' >/dev/null
ufw allow 51820/udp comment 'company-lab tunnel' >/dev/null
ufw route allow out on wg-lab to 10.88.0.2 comment 'lab containers to DC' >/dev/null
systemctl enable -q --now wg-quick@wg-lab
echo "VPS public key (enter this in WireGuard on the DC):"
wg show wg-lab public-key
