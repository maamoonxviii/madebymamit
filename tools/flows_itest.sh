#!/bin/sh
# Live test of onboarding and offboarding on the VPS: the real n8n workflows,
# the real Odoo and GLPI, a scratch lab database and a throwaway fictional hire.
# The real gateway is swapped for a temporary one for about a minute.
set -eu
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
psql() { docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres "$@"; }
cleanup() {
    docker rm -f company-lab-gw-itest >/dev/null 2>&1 || true
    docker compose up -d lab-gateway >/dev/null 2>&1 || true
    psql -c 'DROP DATABASE IF EXISTS lab_itest WITH (FORCE)' >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker rm -f company-lab-gw-itest >/dev/null 2>&1 || true
psql -c 'DROP DATABASE IF EXISTS lab_itest WITH (FORCE)'
psql -c 'CREATE DATABASE lab_itest'
for file in db/*.sql; do psql -d lab_itest < "$file"; done
psql -d lab_itest -c 'GRANT CONNECT ON DATABASE lab_itest TO lab_writer'

docker compose stop lab-gateway >/dev/null 2>&1
docker compose run -d --no-deps --use-aliases --name company-lab-gw-itest \
    -e LAB_DB_NAME=lab_itest lab-gateway gateway >/dev/null
sleep 5
export GLPI_ADMIN_PASSWORD ODOO_ADMIN_PASSWORD FLOW_APPROVAL_KEY AD_SERVICE_ACCOUNT_PASSWORD
docker compose run --rm -T --no-deps --entrypoint python \
    -e LAB_DB_NAME=lab_itest -e GLPI_ADMIN_USER=glpi -e GLPI_ADMIN_PASSWORD \
    -e ODOO_ADMIN_PASSWORD -e FLOW_APPROVAL_KEY \
    -e AD_USER=svc-itagent@corp.madebymam.com -e AD_SERVICE_ACCOUNT_PASSWORD \
    lab-approver -m lab.itest_flows
