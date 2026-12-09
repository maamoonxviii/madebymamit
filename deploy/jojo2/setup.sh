#!/bin/sh
# One-time setup of the VM host: virtual machine software, the VM's own
# network, and the walls. Run as root. Safe to run again.
set -eu
cd "$(dirname "$0")"
UPLINK=$(ip route show default | awk '{print $5; exit}')
echo "uplink interface: $UPLINK"

export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq --no-install-recommends \
    qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst ovmf swtpm >/dev/null

# Walls first, network second: the VM network never exists without its walls.
install -d -m 755 /etc/companylab
sed "s/UPLINK/$UPLINK/g" firewall.nft > /etc/companylab/firewall.nft
cat > /etc/systemd/system/companylab-firewall.service <<UNIT
[Unit]
Description=Company Lab: walls around the Windows VM network
Before=libvirtd.service libvirtd.socket virtqemud.service network-pre.target
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/companylab/firewall.nft
ExecReload=/usr/sbin/nft -f /etc/companylab/firewall.nft
ExecStop=/usr/sbin/nft delete table inet companylab

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q companylab-firewall.service
systemctl restart companylab-firewall.service

if ! virsh net-info companylab >/dev/null 2>&1; then
    sed "s/UPLINK/$UPLINK/g" lab-network.xml > /tmp/companylab-net.$$.xml
    virsh net-define /tmp/companylab-net.$$.xml >/dev/null
    rm -f /tmp/companylab-net.$$.xml
fi
virsh net-autostart companylab >/dev/null
virsh net-info companylab | grep -q 'Active: *yes' || virsh net-start companylab >/dev/null

# The host's own firewall (ufw) drops forwarded traffic by default. Let the VM
# network out through the uplink only. The walls above still apply first.
ufw route allow in on virbr-lab out on "$UPLINK" comment 'companylab VM to internet' >/dev/null

echo "setup done"
