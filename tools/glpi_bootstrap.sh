#!/bin/sh
# Prepares GLPI for the lab services. Run on the VPS after first start.
# Safe to run again. Prints no secret.
#
#   - switches on GLPI's REST API, for the lab's own containers only
#   - creates two service accounts with only the profile each needs:
#       lab-sim    files tickets on behalf of the simulated staff  (Hotliner)
#       lab-agent  the IT agent: reads, answers and solves tickets  (Technician)
#   - creates a profile of its own, "Lab-Onboarding", that may only add people
#     and register or change computers, and the account lab-onboard that the
#     onboarding and offboarding flows use instead of the administrator
set -eu
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
: "${GLPI_SIM_PASSWORD:?run tools/make_env.sh first}" "${GLPI_AGENT_PASSWORD:?run tools/make_env.sh first}"
: "${GLPI_ONBOARD_PASSWORD:?run tools/make_env.sh first}"
SUBNET=$(docker network inspect company-lab_default --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}')
export SUBNET GLPI_SIM_PASSWORD GLPI_AGENT_PASSWORD GLPI_ONBOARD_PASSWORD

console() { docker compose exec -T glpi sh -c 'cd /var/www/glpi && bin/console "$@" --no-interaction' console "$@"; }

console config:set enable_api 1 >/dev/null
console config:set enable_api_login_credentials 1 >/dev/null
console config:set language sv_SE >/dev/null 2>&1 || true

# GLPI's built-in profile numbers: 5 = Hotliner, 6 = Technician.
for account in lab-sim:5 lab-agent:6 lab-onboard:1; do
    name=${account%%:*}; profile=${account##*:}
    # Created with a random throwaway password; the real one is set below as a
    # hash, so it never appears on a command line.
    docker compose exec -T glpi sh -c 'cd /var/www/glpi && bin/console user:create "$1" \
        --password "$(head -c 24 /dev/urandom | base64)" --no-interaction' create "$name" >/dev/null 2>&1 || true
    console user:grant "$name" --profile "$profile" --entity 0 --recursive >/dev/null
done

docker compose exec -T -e SUBNET -e GLPI_SIM_PASSWORD -e GLPI_AGENT_PASSWORD -e GLPI_ONBOARD_PASSWORD glpi php <<'PHP'
<?php
$db = new mysqli(getenv('GLPI_DB_HOST'), getenv('GLPI_DB_USER'), getenv('GLPI_DB_PASSWORD'),
                 getenv('GLPI_DB_NAME'), (int) getenv('GLPI_DB_PORT'));
foreach (['lab-sim' => 'GLPI_SIM_PASSWORD', 'lab-agent' => 'GLPI_AGENT_PASSWORD', 'lab-onboard' => 'GLPI_ONBOARD_PASSWORD'] as $name => $variable) {
    $hash = password_hash(getenv($variable), PASSWORD_BCRYPT);
    $set = $db->prepare("UPDATE glpi_users SET password = ?, is_active = 1 WHERE name = ?");
    $set->bind_param('ss', $hash, $name);
    $set->execute();
    echo "glpi: password set for $name\n";
}
// The onboarding flow's own profile: people may be read and added, computers
// read, added and changed. Nothing else: no tickets, no settings, no profiles.
// GLPI's right numbers: 1 = read, 2 = change, 4 = add.
$found = $db->query("SELECT id FROM glpi_profiles WHERE name = 'Lab-Onboarding'")->fetch_assoc();
if (!$found) {
    $db->query("INSERT INTO glpi_profiles (name, interface, is_default, comment, date_creation, date_mod)
                VALUES ('Lab-Onboarding', 'central', 0, 'Company lab: onboarding and offboarding flows only', NOW(), NOW())");
    $found = ['id' => $db->insert_id];
}
$onboarding = (int) $found['id'];
$db->query("DELETE FROM glpi_profilerights WHERE profiles_id = $onboarding");
foreach (['user' => 1 | 2 | 4, 'computer' => 1 | 2 | 4] as $right => $bits) {
    $db->query("INSERT INTO glpi_profilerights (profiles_id, name, rights) VALUES ($onboarding, '$right', $bits)");
}
echo "glpi: profile Lab-Onboarding is number $onboarding\n";
// Each service account keeps exactly one profile, and logs in with it.
foreach (['lab-sim' => 5, 'lab-agent' => 6, 'lab-onboard' => $onboarding] as $name => $profile) {
    $user = $db->query("SELECT id FROM glpi_users WHERE name = '$name'")->fetch_assoc();
    if ((int) $db->query("SELECT count(*) c FROM glpi_profiles_users WHERE users_id = " . (int) $user['id'] . " AND profiles_id = $profile")->fetch_assoc()['c'] === 0) {
        $db->query("INSERT INTO glpi_profiles_users (users_id, profiles_id, entities_id, is_recursive) VALUES (" . (int) $user['id'] . ", $profile, 0, 1)");
    }
    $id = (int) $user['id'];
    $db->query("DELETE FROM glpi_profiles_users WHERE users_id = $id AND profiles_id <> $profile");
    $db->query("UPDATE glpi_users SET profiles_id = $profile WHERE id = $id");
    $has = $db->query("SELECT count(*) c FROM glpi_profiles_users WHERE users_id = $id AND profiles_id = $profile")->fetch_assoc();
    echo "glpi: $name has profile $profile: " . ($has['c'] > 0 ? 'yes' : 'NO') . "\n";
}
// The API accepts calls from the lab's own container network and from nowhere else.
[$network, $bits] = explode('/', getenv('SUBNET'));
$start = ip2long($network);
$end = $start + (1 << (32 - (int) $bits)) - 1;
$db->query("UPDATE glpi_apiclients SET is_active = 0 WHERE name = 'full access from localhost'");
$exists = $db->query("SELECT id FROM glpi_apiclients WHERE name = 'company-lab services'")->fetch_assoc();
if ($exists) {
    $db->query("UPDATE glpi_apiclients SET is_active = 1, ipv4_range_start = $start, ipv4_range_end = $end
                WHERE id = " . (int) $exists['id']);
} else {
    $db->query("INSERT INTO glpi_apiclients (entities_id, is_recursive, name, is_active, ipv4_range_start, ipv4_range_end, dolog_method)
                VALUES (0, 1, 'company-lab services', 1, $start, $end, 1)");
}
echo "glpi: API open to " . getenv('SUBNET') . " only\n";
PHP
