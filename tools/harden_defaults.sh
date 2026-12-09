#!/bin/sh
# Replaces the well-known default logins that Odoo and GLPI ship with.
# Run on the VPS after the first start. Safe to run again. Prints no secret.
set -eu
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

# Odoo: the administrator starts as admin/admin.
# exec skips the image's start script, so the database address is handed over
# as PG* variables inside the container. No password is put on a command line,
# where other users of the machine could read it from the process list.
NEW_PW="$ODOO_ADMIN_PASSWORD"; export NEW_PW
docker compose exec -T -e NEW_PW odoo sh -c \
    'PGHOST="$HOST" PGUSER="$USER" PGPASSWORD="$PASSWORD" \
     exec odoo shell -d madebymam --no-http --log-level=warn' <<'PY'
import os
env.ref("base.user_admin").password = os.environ["NEW_PW"]
env.cr.commit()
print("odoo: administrator password replaced")
PY

# GLPI: ships with glpi/glpi, tech/tech, normal/normal, post-only/postonly.
# Keep "glpi" as the administrator with a new password; switch the others off.
NEW_PW="$GLPI_ADMIN_PASSWORD"; export NEW_PW
docker compose exec -T -e NEW_PW glpi php <<'PHP'
<?php
$db = new mysqli(getenv('GLPI_DB_HOST'), getenv('GLPI_DB_USER'), getenv('GLPI_DB_PASSWORD'),
                 getenv('GLPI_DB_NAME'), (int) getenv('GLPI_DB_PORT'));
$hash = password_hash(getenv('NEW_PW'), PASSWORD_BCRYPT);
$set = $db->prepare("UPDATE glpi_users SET password = ? WHERE name = 'glpi'");
$set->bind_param('s', $hash);
$set->execute();
$db->query("UPDATE glpi_users SET is_active = 0 WHERE name IN ('tech', 'normal', 'post-only')");
echo "glpi: administrator password replaced, " . $db->affected_rows . " default accounts switched off\n";
PHP
