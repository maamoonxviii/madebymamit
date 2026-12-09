#!/bin/sh
# Runs once, when the PostgreSQL data volume is first created.
# Creates one database and one user per system, then loads the lab schema.
set -eu

make_db() {  # name, password
    psql -v ON_ERROR_STOP=1 -U postgres -v name="$1" -v pw="$2" <<'SQL'
CREATE ROLE :"name" LOGIN PASSWORD :'pw';
CREATE DATABASE :"name" OWNER :"name";
REVOKE ALL ON DATABASE :"name" FROM PUBLIC;
SQL
}

make_db keycloak "$KEYCLOAK_DB_PASSWORD"
make_db n8n "$N8N_DB_PASSWORD"

# Odoo creates its own database, so its user may create databases.
psql -v ON_ERROR_STOP=1 -U postgres -v pw="$ODOO_DB_PASSWORD" <<'SQL'
CREATE ROLE odoo LOGIN CREATEDB PASSWORD :'pw';
SQL

# The lab database is owned by postgres. The services log in as lab_writer or
# lab_reader, which only carry the narrow lab_app and lab_feed rights.
psql -v ON_ERROR_STOP=1 -U postgres <<'SQL'
CREATE DATABASE lab;
REVOKE ALL ON DATABASE lab FROM PUBLIC;
SQL
for file in /lab-schema/*.sql; do
    psql -v ON_ERROR_STOP=1 -U postgres -d lab -f "$file"
done
psql -v ON_ERROR_STOP=1 -U postgres -d lab \
     -v app_pw="$LAB_DB_PASSWORD" -v feed_pw="$LAB_FEED_DB_PASSWORD" <<'SQL'
CREATE ROLE lab_writer LOGIN PASSWORD :'app_pw' IN ROLE lab_app;
CREATE ROLE lab_reader LOGIN PASSWORD :'feed_pw' IN ROLE lab_feed;
GRANT CONNECT ON DATABASE lab TO lab_writer, lab_reader;
SQL
