#!/bin/sh
# Links the owner's Telegram chat to the lab's bot. Run on the VPS.
#   telegram_pair.sh start   prints a one-time code
#   telegram_pair.sh wait    waits up to 20 minutes for that code to be sent to the bot,
#                            then saves the sender's chat as the owner and restarts the services
# Only the chat that sends the exact code becomes the owner. No token is printed.
set -eu
cd "$(dirname "$0")/.."
CODE_FILE=.pairing-code
case "${1:-}" in
start)
    umask 077
    python3 -c 'import secrets; print(secrets.randbelow(900000) + 100000)' > "$CODE_FILE"
    echo "pairing code: $(cat "$CODE_FILE")"
    ;;
wait)
    set -a; . ./.env; set +a
    export TELEGRAM_BOT_TOKEN
    CODE=$(cat "$CODE_FILE") python3 - <<'PY'
import json, os, sys, time, urllib.request
token, code = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["CODE"]
def call(method, payload):
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                     data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=40) as reply:
            return json.load(reply)
    except Exception as error:
        return {"ok": False, "error": type(error).__name__}
offset, deadline = 0, time.time() + 20 * 60
while time.time() < deadline:
    reply = call("getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message"]})
    if not reply.get("ok"):
        time.sleep(5)
        continue
    for update in reply["result"]:
        offset = update["update_id"] + 1
        message = update.get("message") or {}
        if str(message.get("text", "")).strip() == code and message.get("chat", {}).get("type") == "private":
            chat = message["chat"]["id"]
            call("getUpdates", {"offset": offset, "timeout": 0})
            call("sendMessage", {"chat_id": chat, "text": "Kopplad. Det här är nu IT-ansvarigs chatt för Madebymam-labbet. /status visar läget."})
            open(".pairing-chat", "w").write(str(chat))
            print("paired with", message["chat"].get("first_name", "the owner"))
            sys.exit(0)
print("nobody sent the code within 20 minutes")
sys.exit(1)
PY
    printf '%s' "$(cat .pairing-chat)" | sh tools/set_env.sh TELEGRAM_OWNER_CHAT_ID
    rm -f .pairing-chat "$CODE_FILE"
    ;;
*) echo "usage: telegram_pair.sh start | wait"; exit 2 ;;
esac
