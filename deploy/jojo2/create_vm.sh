#!/bin/sh
# Creates the empty Windows Server virtual machine and starts the installer.
# Run as root on the VM host, after setup.sh, once the Windows Server ISO is
# in place. It refuses to run if the walls are not up.
#
# The VM uses a SATA disk and an Intel network card on purpose: Windows has
# drivers for both built in, so the installation needs no extra driver disk.
set -eu
NAME=companylab-dc01
ISO=${1:-/var/lib/libvirt/images/windows-server-2025-eval.iso}
DISK=/var/lib/libvirt/images/$NAME.qcow2

[ -f "$ISO" ] || { echo "Windows Server ISO not found at $ISO"; exit 1; }
systemctl is-active -q companylab-firewall || { echo "The walls are not up. Run setup.sh first."; exit 1; }
nft list table inet companylab >/dev/null 2>&1 || { echo "The wall rules are missing."; exit 1; }
virsh dominfo "$NAME" >/dev/null 2>&1 && { echo "$NAME already exists."; exit 1; }

install_vm() {  # $1 = operating system hint
    virt-install \
        --name "$NAME" \
        --memory 4096 --vcpus 2 --cpu host-passthrough \
        --osinfo "$1" \
        --boot uefi \
        --tpm backend.type=emulator,backend.version=2.0,model=tpm-crb \
        --disk "path=$DISK,size=60,format=qcow2,bus=sata" \
        --cdrom "$ISO" \
        --network network=companylab,model=e1000e \
        --graphics vnc,listen=127.0.0.1,port=5910 \
        --video qxl \
        --autostart \
        --noautoconsole
}
install_vm win2k22 2>/dev/null || install_vm detect=on,require=off

echo
echo "The VM is running the Windows installer."
echo "See its screen:  virt-viewer $NAME        (from the desktop on this machine)"
echo "or connect a VNC viewer to 127.0.0.1:5910 through an SSH tunnel."
echo "Press a key in the first seconds when it says 'Press any key to boot from CD'."
