#!/bin/sh
# Runs on the VPS. Stores one secret in .env, reading the value from standard
# input so it never appears on a command line or in the output.
#   printf '%s' "$VALUE" | sh tools/set_env.sh NAME
set -eu
cd "$(dirname "$0")/.."
name=${1:?usage: set_env.sh NAME}
case "$name" in
    ANTHROPIC_API_KEY|TELEGRAM_BOT_TOKEN|TELEGRAM_OWNER_CHAT_ID) ;;
    *) echo "refusing: $name is not one of the values you supply yourself"; exit 1 ;;
esac
value=$(cat)
value=$(printf '%s' "$value" | tr -d '\r\n ')
[ -n "$value" ] || { echo "nothing was entered; .env is unchanged"; exit 1; }
umask 077
tmp=$(mktemp .env.XXXXXX)
grep -v "^$name=" .env > "$tmp" || true
printf '%s=%s\n' "$name" "$value" >> "$tmp"
mv "$tmp" .env
chmod 600 .env
echo "$name saved (${#value} characters). Restarting the lab services that use it."
docker compose up -d lab-staff lab-agent lab-approver lab-monitor >/dev/null 2>&1
echo "done"
