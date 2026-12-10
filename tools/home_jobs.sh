#!/bin/sh
# The collecting job. Runs every night on a machine at home that can reach
# both the VPS and the VM host. Neither of them can reach it: every connection
# here goes outwards, so the home network stays closed.
#
#   1. Copies the lab's encrypted backup repository off the VPS.
#   2. Collects the nightly export of the directory from the VM host.
#   3. Tells the lab what it found, so monitoring can alert when a copy is missing.
#
# How to reach the two machines is set in ~/.config/company-lab/home.env:
#   VPS_SSH="ssh myvps"   VMHOST_SSH="ssh root@vmhost"   DEST=/path/for/the/copies
set -eu
. "${HOME}/.config/company-lab/home.env"
mkdir -p "$DEST/restic" "$DEST/dc01"; chmod 700 "$DEST"
VPS_REPO=/opt/backups/company-lab-restic
DC_DIR=/var/lib/libvirt/backup/companylab-dc01
record() {  # kind, moment, detail
    printf "INSERT INTO lab.offsite_copies (kind, made_at, detail) VALUES ('%s', '%s', '%s');\n" "$1" "$2" "$3" \
        | $VPS_SSH "cd /opt/company-lab && docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres -d lab"
}

# 1. Nothing is ever deleted from the copy: if the server's repository is
#    damaged or emptied, the copy keeps what it had.
rsync -a -e "$VPS_SSH" ":$VPS_REPO/" "$DEST/restic/"
if [ -z "$(rsync -an --checksum --itemize-changes -e "$VPS_SSH" ":$VPS_REPO/" "$DEST/restic/")" ]; then
    record lab-backup "$(date -Is)" "$(find "$DEST/restic" -type f | wc -l) files, $(du -sk "$DEST/restic" | cut -f1) KB, compared by checksum"
    echo "$(date -Is) backup repository copied and compared"
else
    echo "$(date -Is) the copy differs from the server's repository"; exit 1
fi

# 2. The directory export, and the state of the VM image (which stays on the VM host).
rsync -aL -e "$VMHOST_SSH" ":$DC_DIR/directory-latest.zip" ":$DC_DIR/status" "$DEST/dc01/"
ok() { grep " $1 OK " "$DEST/dc01/status" | tail -1; }
line=$(ok export); [ -n "$line" ] && unzip -tq "$DEST/dc01/directory-latest.zip" >/dev/null \
    && record dc-directory "${line%% *}" "$(echo "$line" | cut -d' ' -f4-), copied off the VM host"
line=$(ok image); [ -n "$line" ] && record dc-image "${line%% *}" "$(echo "$line" | cut -d' ' -f4-), on the VM host"
echo "$(date -Is) domain controller backups recorded"
