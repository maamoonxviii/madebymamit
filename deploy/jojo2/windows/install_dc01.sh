#!/bin/sh
# Unattended installation of the Windows Server VM "companylab-dc01".
# Run as root on the VM host, after setup.sh, once the evaluation ISO is in place.
#
# It generates the Administrator and DSRM passwords and a management key,
# builds a small disc with the answer file, starts the VM and waits until the
# server answers on SSH. The passwords are kept in /etc/companylab, readable by
# root only, and are never printed.
set -eu
cd "$(dirname "$0")"
NAME=companylab-dc01
ISO=/var/lib/libvirt/images/windows-server-2025-eval.iso
ANSWER=/var/lib/libvirt/images/$NAME-answer.iso
DISK=/var/lib/libvirt/images/$NAME.qcow2
SECRETS=/etc/companylab

[ -f "$ISO" ] || { echo "Windows Server ISO not found at $ISO"; exit 1; }
systemctl is-active -q companylab-firewall || { echo "The walls are not up. Run setup.sh first."; exit 1; }
nft list table inet companylab >/dev/null 2>&1 || { echo "The wall rules are missing."; exit 1; }
virsh dominfo "$NAME" >/dev/null 2>&1 && { echo "$NAME already exists."; exit 1; }

umask 077
mkdir -p "$SECRETS"
for name in dc01-admin-password dc01-dsrm-password; do
    [ -f "$SECRETS/$name" ] || printf 'Mbm-%s-Dc1' "$(openssl rand -hex 12)" > "$SECRETS/$name"
done
[ -f "$SECRETS/dc01_ed25519" ] || ssh-keygen -q -t ed25519 -N '' -C 'vm-host to dc01' -f "$SECRETS/dc01_ed25519"

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
ADMIN=$(cat "$SECRETS/dc01-admin-password")
sed "s|@@ADMIN_PASSWORD@@|$ADMIN|g" autounattend.xml.template > "$WORK/autounattend.xml"
sed "s|@@HOST_PUBLIC_KEY@@|$(cat "$SECRETS/dc01_ed25519.pub")|" firstboot.ps1.template > "$WORK/firstboot.ps1"
unset ADMIN
xorriso -as mkisofs -quiet -o "$ANSWER" -V UNATTEND -J -r "$WORK" 2>/dev/null
chmod 600 "$ANSWER"

install_vm() {  # $1 = operating system hint
    virt-install \
        --name "$NAME" \
        --memory 4096 --vcpus 2 --cpu host-passthrough \
        --osinfo "$1" \
        --boot uefi \
        --disk "path=$DISK,format=qcow2,bus=sata" \
        --disk "path=$ISO,device=cdrom,bus=sata" \
        --disk "path=$ANSWER,device=cdrom,bus=sata" \
        --network network=companylab,model=e1000e \
        --graphics vnc,listen=127.0.0.1,port=5910 \
        --video vga \
        --autostart \
        --noautoconsole >/dev/null
}
# A thin disk: it takes space only as Windows fills it.
[ -f "$DISK" ] || qemu-img create -q -f qcow2 "$DISK" 60G
install_vm win2k25 2>/dev/null || install_vm win2k22 2>/dev/null || install_vm win11 2>/dev/null \
    || install_vm detect=on,require=off

# The Windows disc asks "Press any key to boot from CD or DVD" for a few
# seconds. Nobody is at the keyboard, so press Enter for it.
for second in $(seq 1 25); do
    virsh send-key "$NAME" KEY_ENTER >/dev/null 2>&1 || true
    sleep 1
done
echo "$(date -Is) installation started; waiting for the server to answer on SSH (this takes a while)"

SSH="ssh -i $SECRETS/dc01_ed25519 -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$SECRETS/dc01_known_hosts Administrator@10.77.0.10"
tries=0
until $SSH 'if (Test-Path C:\firstboot.done) { "ready" }' 2>/dev/null | grep -q ready; do
    tries=$((tries + 1))
    [ "$tries" -lt 720 ] || { echo "$(date -Is) gave up after two hours"; exit 1; }
    # A VM that switched itself off during installation is started again.
    [ "$(virsh domstate "$NAME" 2>/dev/null)" = "running" ] || virsh start "$NAME" >/dev/null 2>&1 || true
    sleep 10
done
# The answer disc holds the Administrator password: take it out and delete it.
virsh change-media "$NAME" "$ANSWER" --eject --config --live >/dev/null 2>&1 || true
rm -f "$ANSWER"
echo "$(date -Is) Windows is installed and DC01 answers on SSH from the VM host"
