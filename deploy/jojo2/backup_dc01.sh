#!/bin/sh
# Backup of the domain controller VM. Run as root on the VM host by cron.
#
#   backup_dc01.sh image     a full copy of the VM's disk while it runs (weekly)
#   backup_dc01.sh export    the directory's own content as text: OUs, groups, users,
#                            memberships, group policies (nightly, small)
#
# The image lets the whole server be put back after a bad change. It lies on the
# same machine as the VM, so it does not protect against that machine's disk
# failing; for that the nightly export is collected off this machine, and the
# server can be rebuilt from the scripts in deploy/jojo2/windows.
# Each run ends by writing one line to $STATUS, which the collecting job reads.
set -eu
VM=companylab-dc01
DIR=/var/lib/libvirt/backup/$VM
STATUS=$DIR/status
SECRETS=/etc/companylab
KEYS="-i $SECRETS/dc01_ed25519 -o BatchMode=yes -o UserKnownHostsFile=$SECRETS/dc01_known_hosts"
SSH="ssh $KEYS -o ConnectTimeout=20 Administrator@10.77.0.10"
IMAGES=$DIR/images
# The VM's own process writes the image, so it needs a folder it may write in.
mkdir -p "$IMAGES"; chmod 711 "$DIR"; chown libvirt-qemu:kvm "$IMAGES"; chmod 700 "$IMAGES"
say() { echo "$(date -Is) $1 $2" >> "$STATUS"; echo "$(date -Is) $1 $2"; }

case "${1:-}" in
image)
    target="$IMAGES/$VM-$(date +%Y%m%d).qcow2"
    rm -f "$target"
    disk=$(virsh domblklist "$VM" --details | awk '$2 == "disk" {print $3; exit}')
    cat > "$DIR/backup.xml" <<XML
<domainbackup mode="push"><disks>
  <disk name="$disk" type="file"><driver type="qcow2"/><target file="$target"/></disk>
</disks></domainbackup>
XML
    # Every other drive (the installer disc) is left out.
    for other in $(virsh domblklist "$VM" --details | awk -v d="$disk" '$3 != d && NR > 2 && $3 != "" {print $3}'); do
        sed -i "s|</disks>|  <disk name=\"$other\" backup=\"no\"/>\n</disks>|" "$DIR/backup.xml"
    done
    if ! virsh backup-begin "$VM" "$DIR/backup.xml" >/dev/null; then say image "FAILED could not start"; exit 1; fi
    while virsh domjobinfo "$VM" 2>/dev/null | grep -q "Job type: *Unbounded\|Job type: *Bounded"; do sleep 20; done
    if virsh domjobinfo "$VM" --completed 2>/dev/null | grep -q "Job type: *Completed" && qemu-img check -q "$target"; then
        ls -t "$IMAGES"/$VM-*.qcow2 | tail -n +3 | xargs -r rm -f      # keep the two newest
        say image "OK $(basename "$target") $(du -m "$target" | cut -f1)MB"
    else
        rm -f "$target"; say image "FAILED copy did not complete or did not check out"; exit 1
    fi
    ;;
export)
    out="$DIR/directory-$(date +%Y%m%d).zip"
    # The script travels with this file. Windows PowerShell needs the UTF-8 mark in front.
    { printf '\357\273\277'; cat "$(dirname "$(readlink -f "$0")")/05-export.ps1"; } > "$DIR/05-export.ps1"
    scp -q $KEYS "$DIR/05-export.ps1" Administrator@10.77.0.10:C:/lab/05-export.ps1
    $SSH 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\lab\05-export.ps1' | grep -q 'export written'
    scp -q $KEYS Administrator@10.77.0.10:C:/lab/export.zip "$out"
    if [ "$(stat -c %s "$out" 2>/dev/null || echo 0)" -gt 2000 ] && unzip -l "$out" | grep -q directory.ldf; then
        ls -t "$DIR"/directory-*.zip | tail -n +15 | xargs -r rm -f  # keep two weeks
        ln -sf "$(basename "$out")" "$DIR/directory-latest.zip"
        say export "OK $(basename "$out") $(du -k "$out" | cut -f1)KB"
    else
        rm -f "$out"; say export "FAILED"; exit 1
    fi
    ;;
*) sed -n '2,12p' "$0"; exit 2 ;;
esac
