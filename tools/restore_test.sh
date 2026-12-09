#!/bin/sh
# Restore test, run as root on the VPS every month by cron.
#
# Takes the newest backup, restores it into scratch databases (never over the
# real ones), and checks it against the manifest saved at backup time:
#   - row counts of the lab's tables match
#   - the audit log's hash chain is intact and ends on the same hash
#   - GLPI's database loads and has the same number of users and tickets
# The result is recorded in lab.restore_tests and as an event.
#
#   SELFTEST=1  removes one staff row and one audit row from the restored copy first. The test
#               must then FAIL. This proves the test can tell a bad backup from
#               a good one. Nothing is recorded in that mode.
set -eu
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
export RESTIC_REPOSITORY=${RESTIC_REPOSITORY:-/opt/backups/company-lab-restic}
export RESTIC_PASSWORD
OUT=$(mktemp -d /opt/company-lab/.restore.XXXXXX)
pg() { docker compose exec -T postgres "$@"; }
maria() { docker compose exec -T glpi-db sh -c 'exec mariadb -N -uroot -p"$MARIADB_ROOT_PASSWORD" "$@"' maria "$@"; }
cleanup() {
    rm -rf "$OUT"
    pg psql -q -U postgres -c 'DROP DATABASE IF EXISTS lab_restore_test WITH (FORCE)' >/dev/null 2>&1 || true
    maria -e 'DROP DATABASE IF EXISTS glpi_restore_test' >/dev/null 2>&1 || true
}
trap cleanup EXIT
cleanup; mkdir -p "$OUT"

SNAPSHOT=$(restic snapshots --tag company-lab --latest 1 --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[-1]["short_id"])')
restic restore -q "$SNAPSHOT" --target "$OUT"
DUMPS=$(dirname "$(find "$OUT" -name manifest.json | head -1)")

pg psql -q -U postgres -c 'CREATE DATABASE lab_restore_test'
pg pg_restore -U postgres -d lab_restore_test --no-owner --exit-on-error < "$DUMPS/lab.dump"
if [ "${SELFTEST:-0}" = 1 ]; then
    pg psql -q -U postgres -d lab_restore_test <<'SQL'
ALTER TABLE lab.audit_log DISABLE TRIGGER no_change;
DELETE FROM lab.audit_log WHERE id = (SELECT min(id) FROM lab.audit_log);
ALTER TABLE lab.audit_log ENABLE TRIGGER no_change;
DELETE FROM lab.staff WHERE username = (
    SELECT s.username FROM lab.staff s
    WHERE NOT EXISTS (SELECT 1 FROM lab.staff m WHERE m.manager = s.username) LIMIT 1);
SQL
fi
RESTORED=$(pg psql -U postgres -d lab_restore_test -tA <<'SQL'
SELECT json_build_object(
    'events', (SELECT count(*) FROM lab.events),
    'audit_log', (SELECT count(*) FROM lab.audit_log),
    'model_calls', (SELECT count(*) FROM lab.model_calls),
    'tickets', (SELECT count(*) FROM lab.tickets),
    'staff', (SELECT count(*) FROM lab.staff),
    'audit_head_hash', (SELECT row_hash FROM lab.audit_log ORDER BY id DESC LIMIT 1),
    'audit_first_broken_row', (SELECT lab.audit_first_broken_row()));
SQL
)
maria -e 'CREATE DATABASE glpi_restore_test'
docker compose exec -T glpi-db sh -c 'exec mariadb -uroot -p"$MARIADB_ROOT_PASSWORD" glpi_restore_test' < "$DUMPS/glpi.sql"
GLPI_RESTORED=$(maria glpi_restore_test -e 'SELECT count(*) FROM glpi_users; SELECT count(*) FROM glpi_tickets' | tr '\n' ' ')

DETAIL=$(RESTORED="$RESTORED" GLPI_RESTORED="$GLPI_RESTORED" python3 - "$DUMPS" "$SNAPSHOT" <<'PY'
import json, os, sys
dumps, snapshot = sys.argv[1], sys.argv[2]
saved = json.load(open(f"{dumps}/manifest.json"))
restored = json.loads(os.environ["RESTORED"])
checks = {}
for table in ("events", "audit_log", "model_calls", "tickets", "staff"):
    checks[f"rows in {table}"] = {"saved": saved[table], "restored": restored[table],
                                  "ok": saved[table] == restored[table]}
checks["audit chain intact"] = {"first_broken_row": restored["audit_first_broken_row"],
                                "ok": restored["audit_first_broken_row"] is None}
checks["audit chain ends on the saved hash"] = {"ok": saved["audit_head_hash"] == restored["audit_head_hash"]}
glpi_saved = open(f"{dumps}/glpi_counts.txt").read().split()
glpi_restored = os.environ["GLPI_RESTORED"].split()
checks["GLPI users and tickets"] = {"saved": glpi_saved, "restored": glpi_restored, "ok": glpi_saved == glpi_restored}
for name in ("keycloak", "n8n", "madebymam"):
    size = os.path.getsize(f"{dumps}/{name}.dump")
    checks[f"{name} dump present"] = {"bytes": size, "ok": size > 1000}
print(json.dumps({"snapshot": snapshot, "backup_taken_at": saved["taken_at"],
                  "passed": all(c["ok"] for c in checks.values()), "checks": checks}))
PY
)
PASSED=$(printf '%s' "$DETAIL" | python3 -c 'import json,sys; print("true" if json.load(sys.stdin)["passed"] else "false")')
printf '%s' "$DETAIL" | python3 -c '
import json, sys
detail = json.load(sys.stdin)
for name, check in detail["checks"].items():
    print(("PASS  " if check["ok"] else "FAIL  ") + name)
print("RESTORE TEST " + ("PASSED" if detail["passed"] else "FAILED") + " for snapshot " + detail["snapshot"])'

if [ "${SELFTEST:-0}" != 1 ]; then
    pg psql -q -U postgres -d lab -v ON_ERROR_STOP=1 \
        -v snapshot="$SNAPSHOT" -v passed="$PASSED" -v detail="$DETAIL" <<'SQL'
INSERT INTO lab.restore_tests (snapshot, passed, detail)
VALUES (:'snapshot', :'passed'::boolean, :'detail'::jsonb);
INSERT INTO lab.events (kind, actor, subject, public_data)
VALUES ('restore.tested', 'system', :'snapshot',
        json_build_object('snapshot', :'snapshot', 'passed', :'passed'::boolean)::jsonb);
SQL
fi
[ "$PASSED" = true ]
