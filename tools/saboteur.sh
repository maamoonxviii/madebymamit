#!/bin/sh
# Stage 4: the saboteur. Run as root on the VPS.
#
#   saboteur.sh run FAULT   break one thing now, wait until the lab notices, repair it
#   saboteur.sh maybe       called by cron every half hour in office hours; acts only if
#                           [saboteur] enabled = true, and then only now and then
#
# Faults:
#   stop_glpi, stop_n8n, stop_odoo   a service is stopped
#   stall_agent                      the IT agent's service is stopped
#   lock_account                     an employee's account is locked by wrong passwords
#   fill_disk                        the monitor's working volume is filled up
#   expired_cert                     a certificate past its last day turns up among those the lab watches
#   bad_update                       the staff service is started as a faulty release would be, then rolled back
#
# Every fault is recorded in lab.sabotage with its true cause, the moment the
# lab's own monitoring (or an employee's ticket) noticed, and the moment it was
# working again. A fault nobody notices within the time limit is repaired anyway
# and stays recorded as not detected: that is a finding, not a failure to hide.
set -eu
cd "$(dirname "$0")/.."
# psql only fills in :'name' values when the statement comes on standard input,
# so every statement with a value is passed that way.
psql() { docker compose exec -T postgres psql -q -tA -v ON_ERROR_STOP=1 -U postgres -d lab "$@"; }
sql() { statement=$1; shift; printf '%s\n' "$statement" | psql "$@"; }
setting() { python3 -c "import tomllib,sys; print(tomllib.load(open('config/lab.toml','rb'))['saboteur'][sys.argv[1]])" "$1"; }

run_fault() {
    fault=$1
    limit=$(( $(setting give_up_after_minutes) * 60 ))
    stop=""; start=""
    case "$fault" in
        stop_glpi)   service=glpi;      check="glpi svarar";     cause="The GLPI container was stopped." ;;
        stop_n8n)    service=n8n;       check="n8n svarar";      cause="The n8n container was stopped." ;;
        stop_odoo)   service=odoo;      check="odoo svarar";     cause="The Odoo container was stopped." ;;
        stall_agent) service=lab-agent; check="tjänsten agent";  cause="The IT agent's service was stopped, so tickets were left unhandled." ;;
        lock_account) service=""; check=""; cause="An employee's account was locked by repeated wrong passwords." ;;
        fill_disk)   service=lab-monitor; check="diskutrymme"; cause="The monitor's working volume was filled with a large file."
                     stop="docker compose exec -T lab-monitor sh -c 'dd if=/dev/zero of=/lab-scratch/fill bs=1k count=7700 2>/dev/null; true'"
                     start="docker compose exec -T lab-monitor rm -f /lab-scratch/fill"
                     fixed="saboteur (removed the file)" ;;
        expired_cert) service=lab-monitor; check="certifikat"; cause="A certificate that expired in 2020 was placed among the certificates the lab watches."
                     stop="docker compose exec -T lab-monitor sh -c 'mkdir -p /lab-scratch/certs && cat > /lab-scratch/certs/drill.pem' < config/expired-drill.crt"
                     start="docker compose exec -T lab-monitor rm -f /lab-scratch/certs/drill.pem"
                     fixed="saboteur (removed the certificate)" ;;
        bad_update)  service=lab-staff; check="tjänsten staff"; cause="The staff service was started with a command it does not have, as a faulty release would be."
                     stop="docker compose -f compose.yaml -f deploy/bad-update.yaml up -d --no-deps lab-staff"
                     start="docker compose up -d --no-deps lab-staff"
                     fixed="saboteur (rolled back to the working release)" ;;
        *) echo "unknown fault: $fault"; exit 2 ;;
    esac
    stop=${stop:-"docker compose stop $service"}
    start=${start:-"docker compose start $service"}
    fixed=${fixed:-"saboteur (restarted the service)"}

    if [ "$fault" = lock_account ]; then
        victim=$(psql -c "SELECT username FROM lab.staff WHERE status = 'active' AND username !~ '^test\.' ORDER BY random() LIMIT 1")
        id=$(psql -v f="$fault" -v t="$victim" -v c="$cause" <<'SQL'
INSERT INTO lab.sabotage (fault, target, root_cause) VALUES (:'f', :'t', :'c') RETURNING id;
SQL
)
        VICTIM=$victim docker compose run --rm -T --no-deps -e VICTIM --entrypoint python lab-staff -c \
            'import os; from lab.run import directory_for; from lab.store import connect_from_env; directory_for(connect_from_env()).lock(os.environ["VICTIM"])' >/dev/null 2>&1
        # The employee notices a few minutes later and files a ticket about it.
        psql -v t="$victim" -v id="sab-$id" <<'SQL'
INSERT INTO lab.planned_tickets (due_at, requester, scenario, fault_id)
VALUES (now() + (2 + random() * 6) * interval '1 minute', :'t', 'account_locked', :'id');
INSERT INTO lab.events (kind, actor, subject, public_data) VALUES ('sabotage.started', 'saboteur', :'id', '{"fault": "lock_account"}');
SQL
        echo "$(date -Is) lock_account on $victim recorded as $id; the ticket and the fix come from the lab itself"
        return 0
    fi

    id=$(psql -v f="$fault" -v t="$service" -v c="$cause" <<'SQL'
INSERT INTO lab.sabotage (fault, target, root_cause) VALUES (:'f', :'t', :'c') RETURNING id;
SQL
)
    sql "INSERT INTO lab.events (kind, actor, subject, public_data) VALUES ('sabotage.started', 'saboteur', :'id', json_build_object('fault', :'f')::jsonb)" -v id="sab-$id" -v f="$fault"
    sh -c "$stop" >/dev/null 2>&1
    echo "$(date -Is) $fault started (id $id)"

    waited=0; detected=""
    while [ "$waited" -lt "$limit" ]; do
        detected=$(sql "SELECT e.occurred_at FROM lab.events e, lab.sabotage s WHERE s.id = :id AND e.kind = 'alert.raised' AND e.actor = 'monitor' AND e.subject = :'c' AND e.occurred_at >= s.started_at ORDER BY e.id LIMIT 1" -v c="$check" -v id="$id")
        [ -n "$detected" ] && break
        sleep 10; waited=$((waited + 10))
    done
    if [ -n "$detected" ]; then
        sql "UPDATE lab.sabotage SET detected_at = :'d', detected_by = 'monitoring alert' WHERE id = :id" -v id="$id" -v d="$detected"
        echo "$(date -Is) detected by monitoring after about ${waited}s"
    else
        echo "$(date -Is) NOT detected within ${limit}s"
    fi

    sh -c "$start" >/dev/null 2>&1
    waited=0
    until [ "$(docker inspect -f '{{.State.Health.Status}}' "company-lab-$service-1" 2>/dev/null)" = healthy ] || [ "$waited" -ge 600 ]; do
        sleep 10; waited=$((waited + 10))
    done
    sql "UPDATE lab.sabotage SET repaired_at = now(), repaired_by = :'by' WHERE id = :id" -v id="$id" -v by="$fixed"
    sql "INSERT INTO lab.events (kind, actor, subject, public_data) VALUES ('sabotage.repaired', 'saboteur', :'id', json_build_object('fault', :'f')::jsonb)" -v id="sab-$id" -v f="$fault"
    echo "$(date -Is) $service is healthy again"
}

case "${1:-}" in
run)
    run_fault "${2:?which fault?}"
    ;;
maybe)
    # Close any locked-account sabotage whose ticket the lab has resolved since last time.
    psql -c "SELECT lab.sabotage_close_locked_accounts()" >/dev/null
    python3 - <<'PY' || exit 0
import datetime, sys, tomllib, zoneinfo
s = tomllib.load(open("config/lab.toml", "rb"))["saboteur"]
today = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Stockholm")).date().isoformat()
sys.exit(0 if s["enabled"] or today >= s.get("start_on", "9999") else 1)
PY
    # Roughly 18 half-hour slots a day, 5 days a week.
    python3 - "$(setting faults_per_week)" <<'PY' || exit 0
import random, sys
sys.exit(0 if random.random() < float(sys.argv[1]) / 90 else 1)
PY
    fault=$(python3 -c "import random; print(random.choice(['stop_glpi', 'stop_n8n', 'stop_odoo', 'stall_agent', 'lock_account', 'lock_account', 'fill_disk', 'expired_cert', 'bad_update']))")
    run_fault "$fault"
    ;;
*)
    sed -n '2,16p' "$0"; exit 2 ;;
esac
