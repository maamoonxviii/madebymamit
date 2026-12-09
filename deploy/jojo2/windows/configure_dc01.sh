#!/bin/sh
# Turns the freshly installed DC01 into the lab's domain controller.
# Run as root on the VM host after install_dc01.sh. Safe to run again:
# each step is skipped if it is already done.
#
#   configure_dc01.sh domain      promote, then OUs, groups, staff, policies, share, service accounts
#   configure_dc01.sh ldaps       encrypted LDAP; prints where the certificate to trust is
#   configure_dc01.sh tunnel-key  install WireGuard on DC01 and print its public key
#   configure_dc01.sh tunnel-up VPS_PUBLIC_KEY
#   configure_dc01.sh verify      read-only check, prints JSON
set -eu
cd "$(dirname "$0")"
SECRETS=/etc/companylab
SSH="ssh -i $SECRETS/dc01_ed25519 -o BatchMode=yes -o ConnectTimeout=8 -o UserKnownHostsFile=$SECRETS/dc01_known_hosts Administrator@10.77.0.10"
SCP="scp -q -i $SECRETS/dc01_ed25519 -o BatchMode=yes -o UserKnownHostsFile=$SECRETS/dc01_known_hosts"
umask 077

copy_scripts() {
    $SSH 'New-Item -ItemType Directory -Path C:\lab -Force | Out-Null'
    # Windows PowerShell reads a script without a byte-order mark as the old
    # Western code page, which turns å, ä and ö into stray quote characters.
    # So each script is sent with the UTF-8 mark in front.
    stage=$(mktemp -d)
    for script in 01-promote.ps1 02-structure.ps1 03-ldaps.ps1 04-tunnel.ps1 verify.ps1; do
        { printf '\357\273\277'; cat "$script"; } > "$stage/$script"
    done
    cp staff.json "$stage/"
    $SCP "$stage"/* Administrator@10.77.0.10:C:/lab/
    rm -rf "$stage"
}
run() { $SSH "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\lab\\$1"; }
is_dc() { $SSH '(Get-ADDomain -ErrorAction Stop).DNSRoot' 2>/dev/null | grep -q 'corp.madebymam.com'; }
wait_for() {  # wait until the given check passes, at most $1 times ten seconds
    limit=$1; shift; n=0
    until "$@"; do n=$((n + 1)); [ "$n" -lt "$limit" ] || return 1; sleep 10; done
}

case "${1:-}" in
domain)
    copy_scripts
    if ! is_dc; then
        echo "$(date -Is) promoting DC01 to a domain controller (the server restarts)"
        run 01-promote.ps1 < "$SECRETS/dc01-dsrm-password" >/dev/null 2>&1 || true
        sleep 60
        wait_for 180 is_dc || { echo "the domain did not come up within 30 minutes"; exit 1; }
        sleep 45   # let the directory services settle after the first start as a DC
    fi
    echo "$(date -Is) the domain corp.madebymam.com is up"
    for name in svc-keycloak-password svc-itagent-password; do
        [ -f "$SECRETS/$name" ] || printf 'Svc-%s-Mbm1' "$(openssl rand -hex 16)" > "$SECRETS/$name"
    done
    # Two lines on standard input: one password per line, never on a command line.
    { cat "$SECRETS/svc-keycloak-password"; echo; cat "$SECRETS/svc-itagent-password"; echo; } \
        | run 02-structure.ps1
    ;;
ldaps)
    copy_scripts
    run 03-ldaps.ps1
    $SCP Administrator@10.77.0.10:C:/lab/ldaps-ca.pem "$SECRETS/dc01-ldaps-ca.pem"
    chmod 644 "$SECRETS/dc01-ldaps-ca.pem"
    echo "certificate to trust: $SECRETS/dc01-ldaps-ca.pem"
    ;;
tunnel-key)
    copy_scripts
    run "04-tunnel.ps1 -Stage keys" | tr -d '\r' | tail -1
    ;;
tunnel-up)
    run "04-tunnel.ps1 -Stage connect -VpsPublicKey ${2:?VPS public key missing}"
    ;;
verify)
    copy_scripts
    run verify.ps1
    ;;
*)
    sed -n '2,11p' "$0"; exit 2 ;;
esac
