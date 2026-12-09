#!/bin/sh
# Daily backup of the lab, run as root on the VPS by cron.
#
# What is saved: every database (lab, Keycloak, Odoo, n8n as PostgreSQL dumps;
# GLPI as a MariaDB dump), the uploaded files of GLPI, Odoo and n8n, the
# configuration, and a manifest with row counts and the newest audit-log hash.
# The manifest is what the restore test compares against.
#
# Where: an encrypted restic repository on this server. Known gap: it is on the
# same disk as the lab. A second copy somewhere else is still to be arranged.
set -eu
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
export RESTIC_REPOSITORY=${RESTIC_REPOSITORY:-/opt/backups/company-lab-restic}
export RESTIC_PASSWORD
WORK=$(mktemp -d /opt/company-lab/.backup.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
chmod 700 "$WORK"

restic cat config >/dev/null 2>&1 || restic init -q

pg() { docker compose exec -T postgres "$@"; }
for database in lab keycloak n8n madebymam; do
    pg pg_dump -U postgres -Fc "$database" > "$WORK/$database.dump"
done
docker compose exec -T glpi-db sh -c \
    'exec mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" --single-transaction --quick glpi' > "$WORK/glpi.sql"

pg psql -U postgres -d lab -tA > "$WORK/manifest.json" <<'SQL'
SELECT json_build_object(
    'taken_at', now(),
    'events', (SELECT count(*) FROM lab.events),
    'audit_log', (SELECT count(*) FROM lab.audit_log),
    'model_calls', (SELECT count(*) FROM lab.model_calls),
    'tickets', (SELECT count(*) FROM lab.tickets),
    'staff', (SELECT count(*) FROM lab.staff),
    'audit_head_id', (SELECT max(id) FROM lab.audit_log),
    'audit_head_hash', (SELECT row_hash FROM lab.audit_log ORDER BY id DESC LIMIT 1));
SQL
docker compose exec -T glpi-db sh -c \
    'exec mariadb -N -uroot -p"$MARIADB_ROOT_PASSWORD" glpi -e "SELECT count(*) FROM glpi_users; SELECT count(*) FROM glpi_tickets"' \
    | tr '\n' ' ' > "$WORK/glpi_counts.txt"

VOLUMES=/var/lib/docker/volumes
restic backup -q --tag company-lab --host company-lab \
    "$WORK" "$VOLUMES/company-lab_glpi/_data" "$VOLUMES/company-lab_odoo/_data" "$VOLUMES/company-lab_n8n/_data" \
    /opt/company-lab/config /opt/company-lab/compose.yaml
restic forget -q --tag company-lab --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
SNAPSHOT=$(restic snapshots --tag company-lab --latest 1 --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[-1]["short_id"])')

pg psql -q -U postgres -d lab -v snapshot="$SNAPSHOT" <<'SQL'
INSERT INTO lab.backups (snapshot) VALUES (:'snapshot');
INSERT INTO lab.events (kind, actor, subject, public_data)
VALUES ('backup.completed', 'system', :'snapshot', json_build_object('snapshot', :'snapshot')::jsonb);
SQL
echo "$(date -Is) backup done: snapshot $SNAPSHOT"
