#!/bin/sh
# Live integration test on the VPS: real GLPI, scratch database, scripted model.
# Costs nothing and leaves nothing behind. Exit code 0 means every check passed.
set -eu
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
psql() { docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres "$@"; }
cleanup() { psql -c 'DROP DATABASE IF EXISTS lab_itest WITH (FORCE)' >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
psql -c 'CREATE DATABASE lab_itest'
for file in db/*.sql; do psql -d lab_itest < "$file"; done
psql -d lab_itest -c 'GRANT CONNECT ON DATABASE lab_itest TO lab_writer'
export GLPI_ADMIN_PASSWORD GLPI_SIM_PASSWORD GLPI_AGENT_PASSWORD
docker compose run --rm -T --no-deps --entrypoint python \
    -e LAB_DB_NAME=lab_itest \
    -e GLPI_ADMIN_USER=glpi -e GLPI_ADMIN_PASSWORD \
    -e GLPI_SIM_USER=lab-sim -e GLPI_SIM_PASSWORD \
    -e GLPI_AGENT_USER=lab-agent -e GLPI_AGENT_PASSWORD \
    lab-agent -m lab.itest
