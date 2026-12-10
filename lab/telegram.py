"""Telegram: how the owner hears from the lab and answers approvals.

Only messages and button presses from the owner's own chat are acted on.
Anyone else who finds the bot is ignored, and the attempt is recorded.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from . import approvals


def both(english: str, swedish: str) -> str:
    """One message in both languages: English first, then Swedish."""
    return f"EN\n{english}\n\nSV\n{swedish}"


class Bot:
    def __init__(self, token: str | None = None, owner_chat_id: str | None = None, send=None, start_flow=None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.owner = str(owner_chat_id or os.environ.get("TELEGRAM_OWNER_CHAT_ID", ""))
        self._send = send or self._http
        # start_flow(store, kind, username, approved_by) -> (worked, message); set by the approver service.
        self._start_flow = start_flow

    @property
    def configured(self) -> bool:
        return bool(self.token and self.owner)

    def _http(self, method: str, payload: dict, timeout: int = 20) -> dict:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as reply:
                return json.load(reply)
        except (urllib.error.URLError, OSError) as error:
            # Never let the token (it is part of the URL) reach a log line.
            raise ConnectionError(f"Telegram {method} failed: {getattr(error, 'reason', type(error).__name__)}") from None

    def say(self, text: str, buttons: list[tuple[str, str]] | None = None) -> None:
        if not self.configured:
            return
        payload = {"chat_id": self.owner, "text": text[:3900]}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in buttons]]}
        self._send("sendMessage", payload)

    # -- what the agent calls -------------------------------------------------
    def notify_owner(self, *, kind: str, ticket, audit_id: int, summary: str, proposed: str,
                     summary_en: str = "", proposed_en: str = "", title_en: str = "") -> None:
        """Tell the owner about a ticket, in English and then in Swedish."""
        english, swedish = {"approval": ("Approval needed", "Godkännande krävs"),
                            "escalation": ("A ticket for you", "Ärende till dig"),
                            "refused": ("Action refused by the rules", "Åtgärd nekad av reglerna"),
                            "failed": ("Action failed", "Åtgärd misslyckades")}.get(kind, (kind, kind))
        text = both(
            f"{english} — ticket #{ticket.ref}\n"
            f"From: {ticket.requester}\nSubject: {title_en or ticket.title}\n\n"
            f"Summary: {summary_en or summary or '-'}\nProposal: {proposed_en or proposed or '-'}",
            f"{swedish} — ärende #{ticket.ref}\n"
            f"Från: {ticket.requester}\nRubrik: {ticket.title}\n\n"
            f"Sammanfattning: {summary or '-'}\nFörslag: {proposed or '-'}")
        buttons = ([("Approve / Godkänn", f"ok:{audit_id}"), ("Deny / Avslå", f"no:{audit_id}")]
                   if kind == "approval" else None)
        self.say(text, buttons)

    def _acknowledge(self, press: dict, answer: str) -> None:
        """Stop the button's spinner. Telegram refuses this once the press is some seconds
        old, which it is after a flow has run, and that must not swallow the real answer."""
        try:
            self._send("answerCallbackQuery", {"callback_query_id": press.get("id"), "text": answer[:190]})
        except ConnectionError:
            pass

    # -- what the owner sends back ---------------------------------------------
    def handle_update(self, update: dict, *, store, cfg, directory, tickets) -> str:
        """Act on one update from Telegram. Returns what was done, for the log and the tests."""
        press = update.get("callback_query")
        message = update.get("message")
        sender = str(((press or message or {}).get("from") or {}).get("id", ""))
        if not self.owner or sender != self.owner:
            store.audit(requested_by=f"telegram:{sender or 'unknown'}", actor="approver", tool="approval",
                        decision="refused", result="not_run", detail="not the owner")
            return "ignored: not the owner"

        if press:
            action, _, number = str(press.get("data", "")).partition(":")
            if action in ("hire", "leave") and self._start_flow is not None:
                kind = {"hire": "onboarding", "leave": "offboarding"}[action]
                worked, message = self._start_flow(store, kind, number, "owner")
                answer = ("Done / Klart: " if worked else "Did not work / Gick inte: ") + message
                if self.configured:
                    self._acknowledge(press, answer)
                    self.say(answer)
                return answer
            if action not in ("ok", "no") or not number.isdigit():
                return "ignored: unknown button"
            try:
                if action == "ok":
                    result = approvals.approve(store, cfg, directory, tickets, int(number))
                    answer = f"Approved and done / Godkänt och utfört: {result}"
                else:
                    approvals.deny(store, tickets, int(number))
                    answer = "Denied. / Avslaget."
            except approvals.NotPending as problem:
                answer = f"Nothing was done / Inget gjordes: {problem}"
            if self.configured:
                self._acknowledge(press, answer)
                self.say(f"Action / Åtgärd {number}: {answer}")
            return answer

        text = str((message or {}).get("text", "")).strip().lower()
        if text == "/pause":
            store.run("""INSERT INTO lab.settings (key, value) VALUES ('paused', 'true')
                         ON CONFLICT (key) DO UPDATE SET value = 'true'""")
            store.event("lab.paused", "owner")
            self.say(both("The staff are paused. /resume starts them again.",
                          "Personalen är pausad. /resume startar igen."))
            return "paused"
        if text == "/resume":
            store.run("""INSERT INTO lab.settings (key, value) VALUES ('paused', 'false')
                         ON CONFLICT (key) DO UPDATE SET value = 'false'""")
            store.event("lab.resumed", "owner")
            self.say(both("The staff are working again.", "Personalen är igång igen."))
            return "resumed"
        if text == "/status":
            waiting = len(approvals.pending(store))
            today, month = store.spent_today(), store.spent_this_month()
            self.say(both(f"Waiting for approval: {waiting}\n"
                          f"Cost today: {today:.4f} USD\nCost this month: {month:.4f} USD",
                          f"Väntar på godkännande: {waiting}\n"
                          f"Kostnad i dag: {today:.4f} USD\nKostnad denna månad: {month:.4f} USD"))
            return "status"
        return "ignored: unknown message"

    def offer_staff_changes(self, store) -> int:
        """Ask the owner about each announced hire or departure, once."""
        if not self.configured:
            return 0
        waiting = store.rows(
            """SELECT e.id, e.kind, e.subject, e.public_data FROM lab.events e
               WHERE e.kind IN ('staff.hire_announced', 'staff.departure_announced')
                 AND NOT EXISTS (SELECT 1 FROM lab.events o
                                 WHERE o.kind = 'flow.offered' AND o.subject = e.id::text)
               ORDER BY e.id""")
        for event in waiting:
            hire = event["kind"] == "staff.hire_announced"
            details = event["public_data"]
            who = f"{details.get('name')} ({event['subject']})"
            text = both(f"New hire announced: {who}, {details.get('role', '')}, {details.get('department')}.\n"
                        "Start onboarding?",
                        f"Ny medarbetare anmäld: {who}, {details.get('role', '')}, {details.get('department')}.\n"
                        "Starta onboarding?") if hire else both(
                f"Departure announced: {who}, {details.get('department')}.\nStart offboarding?",
                f"Avslut anmält: {who}, {details.get('department')}.\nStarta offboarding?")
            self.say(text, [("Start / Starta", f"{'hire' if hire else 'leave'}:{event['subject']}")])
            store.event("flow.offered", "approver", str(event["id"]))
        return len(waiting)

    def poll_once(self, *, store, cfg, directory, tickets, wait_seconds: int = 50) -> int:
        offset = store.value("SELECT (value #>> '{}')::bigint FROM lab.settings WHERE key = 'telegram_offset'") or 0
        # Telegram holds this request open for up to wait_seconds, so the connection
        # must be allowed to stay open a little longer than that.
        reply = self._send("getUpdates", {"offset": offset, "timeout": wait_seconds,
                                          "allowed_updates": ["message", "callback_query"]},
                           timeout=wait_seconds + 15)
        handled = 0
        for update in reply.get("result", []):
            self.handle_update(update, store=store, cfg=cfg, directory=directory, tickets=tickets)
            store.run("""INSERT INTO lab.settings (key, value) VALUES ('telegram_offset', to_jsonb(%s::bigint))
                         ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value""", (update["update_id"] + 1,))
            handled += 1
        return handled
