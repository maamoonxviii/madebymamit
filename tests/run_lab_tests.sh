#!/bin/sh
# Runs the lab's Python tests against a real, throwaway PostgreSQL.
# Usage: sh tests/run_lab_tests.sh [test name pattern]
set -eu
cd "$(dirname "$0")/.."
ID=labtest-$$
cleanup() { docker rm -f "$ID-db" >/dev/null 2>&1 || true; docker network rm "$ID" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker build -q -t company-lab-lab:test -f lab/Dockerfile . >/dev/null
docker network create "$ID" >/dev/null
docker run -d --rm --name "$ID-db" --network "$ID" --network-alias db \
    -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=lab postgres:16-alpine >/dev/null
until docker exec "$ID-db" psql -U postgres -d lab -tAc 'select 1' >/dev/null 2>&1; do sleep 0.5; done
sleep 1
until docker exec "$ID-db" psql -U postgres -d lab -tAc 'select 1' >/dev/null 2>&1; do sleep 0.5; done
for file in db/*.sql; do
    docker exec -i "$ID-db" psql -q -v ON_ERROR_STOP=1 -U postgres -d lab < "$file"
done
docker exec -i "$ID-db" psql -q -v ON_ERROR_STOP=1 -U postgres -d lab <<'SQL'
CREATE ROLE lab_writer LOGIN PASSWORD 'test-only' IN ROLE lab_app;  -- secret-scan: allow
CREATE ROLE lab_reader LOGIN PASSWORD 'test-only' IN ROLE lab_feed;  -- secret-scan: allow
SQL
docker run --rm --network "$ID" -v "$PWD:/app:ro" -w /app --entrypoint python \
    -e LAB_DB_HOST=db -e LAB_DB_PASSWORD=test-only -e LAB_ROOT=/app \
    company-lab-lab:test -m unittest discover -s tests/lab -t . ${1:+-k "$1"}
