#!/bin/sh
# Creates .env from .env.example on the machine where it is run, filling every
# empty password with a random value. Values you must supply yourself
# (API key, Telegram) stay empty. Never prints a secret. Safe to run again:
# existing values are kept.
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || { cp .env.example .env; chmod 600 .env; }
# Never generated: values you supply, and the Active Directory settings, which
# come from the domain controller (a made-up AD_HOST would break the services).
manual="ANTHROPIC_API_KEY TELEGRAM_BOT_TOKEN TELEGRAM_OWNER_CHAT_ID AD_HOST AD_READONLY_PASSWORD AD_SERVICE_ACCOUNT_PASSWORD N8N_OWNER_EMAIL N8N_OWNER_PASSWORD FEED_HOST_DIR"
grep -E '^[A-Z0-9_]+=' .env.example | cut -d= -f1 | while read -r name; do
    grep -q "^$name=" .env || echo "$name=" >> .env
    case " $manual " in *" $name "*) continue ;; esac
    if grep -q "^$name=$" .env; then
        value=$(openssl rand -hex 24)
        sed -i "s|^$name=$|$name=$value|" .env
        echo "generated $name"
    fi
done
chmod 600 .env
