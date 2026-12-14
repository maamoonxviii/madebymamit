#!/bin/sh
# Puts a prepared version of the lab live, unattended, and rolls it back if the
# base checks fail afterwards. Run as root on the VPS, usually from a timer.
#
#   1. The new version has been copied to /opt/company-lab-next beforehand.
#   2. The running version is saved to /root/company-lab-before-<time>.
#   3. The new version is copied over it (nothing is deleted), database
#      changes in db/ that have not been applied yet are applied, and the
#      lab services are rebuilt and restarted.
#   4. tools/check_base.sh must pass. If it does not, the saved version is put
#      back and restarted.
#   5. The owner is told on Telegram, in English and Swedish, what happened.
set -eu
NEXT=/opt/company-lab-next
LIVE=/opt/company-lab
[ -e "$NEXT/.deployed" ] && { echo "$(date -Is) already deployed"; exit 0; }
SAVED=/root/company-lab-before-$(date +%Y%m%d-%H%M)
copy() { rsync -a --exclude .env --exclude feed --exclude addons --exclude .deployed "$1/" "$2/"; }
tell() {
    cd "$LIVE" && docker compose exec -T -e EN="$1" -e SV="$2" lab-approver sh -c \
        'cd /app && python -c "import os; from lab.telegram import Bot, both; Bot().say(both(os.environ[\"EN\"], os.environ[\"SV\"]))"' \
        || echo "$(date -Is) could not reach Telegram"
}
restart() {
    cd "$LIVE"
    docker compose build -q lab-staff 2>&1 | grep -v Bake || true
    docker compose up -d >/dev/null 2>&1
    sleep 90
}

echo "$(date -Is) saving the running version to $SAVED"
copy "$LIVE" "$SAVED"
# Database changes: each file in db/ is applied once. The lab remembers which
# ones it has; the first time, everything already in the running version counts as done.
cd "$LIVE"
sql() { docker compose exec -T postgres psql -q -tA -v ON_ERROR_STOP=1 -U postgres -d lab "$@"; }
if [ "$(sql -c "SELECT to_regclass('lab.schema_changes') IS NULL")" = t ]; then
    sql -c "CREATE TABLE lab.schema_changes (file text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    for change in $(ls db/*.sql); do sql -c "INSERT INTO lab.schema_changes (file) VALUES ('$(basename "$change")')"; done
fi
copy "$NEXT" "$LIVE"
for change in $(ls db/*.sql | sort); do
    name=$(basename "$change")
    [ "$(sql -c "SELECT count(*) FROM lab.schema_changes WHERE file = '$name'")" = 0 ] || continue
    if sql < "$change" >/dev/null; then
        sql -c "INSERT INTO lab.schema_changes (file) VALUES ('$name')"
        echo "$(date -Is) applied $name"
    else
        echo "$(date -Is) FAILED to apply $name"
    fi
done
restart
if sh tools/check_base.sh > /tmp/deploy-check.log 2>&1; then
    touch "$NEXT/.deployed"
    echo "$(date -Is) new version live; base checks passed"
    tell "The prepared change is live: $(cat "$NEXT/.release" 2>/dev/null). All base checks passed." \
         "Den förberedda ändringen är i drift: $(cat "$NEXT/.release-sv" 2>/dev/null). Alla baskontroller godkända."
else
    echo "$(date -Is) base checks FAILED; putting the saved version back"
    grep '^FAIL' /tmp/deploy-check.log || true
    copy "$SAVED" "$LIVE"
    restart
    tell "The prepared change was NOT put live: a base check failed afterwards, so the previous version was put back. Details: /var/log/company-lab-deploy.log on the server." \
         "Den förberedda ändringen sattes INTE i drift: en baskontroll misslyckades, så den tidigare versionen lades tillbaka. Detaljer: /var/log/company-lab-deploy.log på servern."
fi
