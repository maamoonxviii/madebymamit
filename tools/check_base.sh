#!/bin/sh
# Acceptance check 2b, run on the VPS: every service healthy, nothing public,
# and no default login still works. Exit code 0 means all passed.
set -u
cd "$(dirname "$0")/.."
fail=0
ok()  { echo "PASS  $1"; }
bad() { echo "FAIL  $1"; fail=1; }

for service in postgres keycloak glpi-db glpi odoo n8n lab-staff lab-agent lab-approver lab-gateway lab-monitor lab-feed lab-visitor lab-public; do
    state=$(docker inspect -f '{{.State.Health.Status}}' "company-lab-$service-1" 2>/dev/null)
    [ "$state" = healthy ] && ok "$service is healthy" || bad "$service is ${state:-missing}"
done

public=$(docker ps --filter label=com.docker.compose.project=company-lab --format '{{.Ports}}' \
         | tr ',' '\n' | grep -- '->' | grep -v '127\.0\.0\.1:' || true)
[ -z "$public" ] && ok "no lab port is published on a public address" || bad "public port: $public"

listeners=$(ss -tlnH | awk '{print $4}' | grep -E ':(19[0-9]{3})$' | grep -v '^127\.' || true)
[ -z "$listeners" ] && ok "lab ports listen on 127.0.0.1 only" || bad "listening publicly: $listeners"

# Default logins must be refused.
odoo=$(curl -s -m 15 -H 'Content-Type: application/json' http://127.0.0.1:19069/web/session/authenticate \
       -d '{"jsonrpc":"2.0","params":{"db":"madebymam","login":"admin","password":"admin"}}')
echo "$odoo" | grep -q '"uid": *[0-9]' && bad "odoo still accepts admin/admin" || ok "odoo refuses admin/admin"

# GLPI: read the accounts straight from its database. A default account passes
# only if its default password no longer matches, or the account is switched off.
glpi_accounts=$(docker compose exec -T glpi php <<'PHP' 2>&1
<?php
$db = new mysqli(getenv('GLPI_DB_HOST'), getenv('GLPI_DB_USER'), getenv('GLPI_DB_PASSWORD'),
                 getenv('GLPI_DB_NAME'), (int) getenv('GLPI_DB_PORT'));
$defaults = ['glpi' => 'glpi', 'tech' => 'tech', 'normal' => 'normal', 'post-only' => 'postonly'];
foreach ($defaults as $name => $password) {
    $row = $db->query("SELECT password, is_active FROM glpi_users WHERE name = '$name'")->fetch_assoc();
    $open = $row && $row['is_active'] && password_verify($password, (string) $row['password']);
    echo ($open ? 'OPEN ' : 'SHUT ') . $name . "\n";
}
PHP
)
for name in glpi tech normal post-only; do
    printf '%s\n' "$glpi_accounts" | grep -qx "SHUT $name" \
        && ok "glpi default login '$name' no longer works" \
        || bad "glpi default login '$name' still works (or could not be checked)"
done

installed=$(docker compose exec -T postgres psql -U postgres -d madebymam -tAc \
            "SELECT state FROM ir_module_module WHERE name = 'orderkoll_core'" 2>/dev/null)
[ "$installed" = installed ] && ok "Orderkoll is installed in Odoo" || bad "Orderkoll state: ${installed:-unknown}"

tables=$(docker compose exec -T postgres psql -U postgres -d lab -tAc \
         "SELECT string_agg(tablename, ',' ORDER BY tablename) FROM pg_tables WHERE schemaname = 'lab'")
case "$tables" in *audit_log*events*model_calls*tickets*) ok "lab tables exist" ;; *) bad "lab tables: $tables" ;; esac

chain=$(docker compose exec -T postgres psql -U postgres -d lab -tAc "SELECT coalesce(lab.audit_first_broken_row()::text, 'intact')")
[ "$chain" = intact ] && ok "audit log chain is intact" || bad "audit log chain broken at row $chain"

feed_dir=$(grep '^FEED_HOST_DIR=' .env | cut -d= -f2-); feed_dir=${feed_dir:-feed}
feed_age=$(( $(date +%s) - $(stat -c %Y "$feed_dir/meta.json" 2>/dev/null || echo 0) ))
[ "$feed_age" -lt 300 ] && ok "public data files are fresh" || bad "public data files are $feed_age seconds old"

flows=$(docker compose exec -T n8n n8n list:workflow 2>/dev/null | grep -c "Madebymam" || true)
[ "$flows" = 2 ] && ok "both n8n workflows are present" || bad "n8n workflows found: $flows"

exit $fail
