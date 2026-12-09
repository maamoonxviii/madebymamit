#!/bin/bash
# Run this yourself in a terminal on the home server. It asks for the value
# without showing it, and sends it straight to the VPS's .env. The value is
# not shown, not put in your shell history and not passed through any AI chat.
#   bash tools/set_secret.sh ANTHROPIC_API_KEY
set -eu
name=${1:?usage: set_secret.sh ANTHROPIC_API_KEY | TELEGRAM_BOT_TOKEN}
read -rs -p "Paste the value for $name and press Enter (nothing will be shown): " value
echo
printf '%s' "$value" | ssh vps "sh /opt/company-lab/tools/set_env.sh $name"
unset value
