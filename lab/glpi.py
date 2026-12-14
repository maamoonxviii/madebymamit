"""GLPI as the lab's ticket system, through its REST API.

Offers the same operations as tickets.MemoryTickets. Each lab service logs in
with its own GLPI account, so GLPI's own history shows who did what.
"""
from __future__ import annotations

import base64
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from .tickets import Ticket

NEW, ASSIGNED, PLANNED, WAITING, SOLVED, CLOSED = 1, 2, 3, 4, 5, 6
STATUS_NAMES = {NEW: "new", ASSIGNED: "waiting_owner", PLANNED: "waiting_owner",
                WAITING: "waiting_requester", SOLVED: "solved", CLOSED: "solved"}
REQUESTER, ASSIGNEE = 1, 2
TAGS = re.compile(r"<[^>]+>")


class GlpiError(Exception):
    pass


def to_html(text: str) -> str:
    return "<p>" + html.escape(text).replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>"


def to_text(content: str) -> str:
    content = html.unescape(content or "")
    content = re.sub(r"(?i)<br\s*/?>|</p>", "\n", content)
    return html.unescape(TAGS.sub("", content)).strip()


class GlpiTickets:
    def __init__(self, base_url: str, user: str, password: str, owner_login: str = "glpi",
                 timezone: str = "Europe/Stockholm", known_users=None):
        """known_users: a function returning {login: GLPI user id}. The service accounts are
        not allowed to list GLPI's users, so they are given the list that setup saved."""
        self._known_users = known_users
        self.base = base_url.rstrip("/") + "/apirest.php"
        self._basic = base64.b64encode(f"{user}:{password}".encode()).decode()
        self.owner_login = owner_login
        self.zone = ZoneInfo(timezone)
        self._session: str | None = None
        self._users: dict[str, int] = {}

    # -- transport -------------------------------------------------------------
    def _request(self, method: str, path: str, body=None, query: dict | None = None, retry: bool = True):
        if self._session is None and path != "/initSession":
            self._session = self._request("GET", "/initSession")["session_token"]
        url = self.base + path + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"Content-Type": "application/json"}
        if path == "/initSession":
            headers["Authorization"] = "Basic " + self._basic
        else:
            headers["Session-Token"] = self._session
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:
                raw = reply.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:300]
            if error.code == 401 and retry and path != "/initSession":
                self._session = None  # the session ran out: log in again, once
                return self._request(method, path, body, query, retry=False)
            raise GlpiError(f"GLPI {method} {path} answered {error.code}: {detail}") from None
        except urllib.error.URLError as error:
            raise GlpiError(f"GLPI is not reachable: {error.reason}") from None

    def _list(self, path: str, query: dict | None = None) -> list[dict]:
        try:
            return self._request("GET", path, query={"range": "0-199", **(query or {})}) or []
        except GlpiError as error:
            if "ERROR_RANGE_EXCEED_TOTAL" in str(error):
                return []
            raise

    # -- people ------------------------------------------------------------------
    def user_id(self, login: str) -> int | None:
        if login not in self._users:
            self._users = self.all_users()
        return self._users.get(login)

    def all_users(self) -> dict[str, int]:
        if self._known_users is not None:
            return {login: int(user_id) for login, user_id in self._known_users().items()}
        return {u["name"]: u["id"] for u in self._list("/User", {"is_deleted": 0})}

    def _login_of(self, user_id: int) -> str:
        self.user_id("")  # make sure the list is loaded
        for login, known in self._users.items():
            if known == user_id:
                return login
        self._users = {}
        self.user_id("")
        return next((login for login, known in self._users.items() if known == user_id), f"user-{user_id}")

    def ensure_user(self, login: str, full_name: str) -> int:
        """Create a self-service GLPI user for a simulated employee if missing (admin account only)."""
        existing = self.user_id(login)
        if existing:
            return existing
        first, _, last = full_name.partition(" ")
        created = self._request("POST", "/User", {"input": {
            "name": login, "firstname": first, "realname": last, "is_active": 1,
            "_profiles_id": 1, "_entities_id": 0, "_is_recursive": 1}})
        self._users[login] = created["id"]
        return created["id"]

    # -- assets (admin account only) -------------------------------------------------
    def ensure_computer(self, login: str) -> tuple[str, bool]:
        """Register a laptop for this person if they have none. Returns (asset name, created)."""
        user_id = self.user_id(login)
        mine = [c for c in self._list("/Computer", {"is_deleted": 0}) if c.get("users_id") == user_id]
        if mine:
            return mine[0]["name"], False
        name = "MBM-LT-" + login.replace(".", "-").upper()
        self._request("POST", "/Computer", {"input": {
            "name": name, "users_id": user_id, "entities_id": 0,
            "comment": "Bärbar dator. Fiktiv utrustning i labbmiljön."}})
        return name, True

    def return_computers(self, login: str) -> list[str]:
        """Mark this person's equipment as returned. Returns the asset names."""
        user_id = self.user_id(login)
        if user_id is None:
            return []
        names = []
        for computer in self._list("/Computer", {"is_deleted": 0}):
            if computer.get("users_id") == user_id:
                self._request("PUT", f"/Computer/{computer['id']}", {"input": {
                    "users_id": 0, "comment": f"Återlämnad av {login}. Fiktiv utrustning i labbmiljön."}})
                names.append(computer["name"])
        return names

    # -- tickets -------------------------------------------------------------------
    def _to_ticket(self, raw: dict) -> Ticket:
        actors = self._list(f"/Ticket/{raw['id']}/Ticket_User")
        requester = next((a["users_id"] for a in actors if a.get("type") == REQUESTER), None)
        created = datetime.strptime(raw["date"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=self.zone)
        return Ticket(ref=str(raw["id"]), requester=self._login_of(requester) if requester else "unknown",
                      title=to_text(raw.get("name", "")), body=to_text(raw.get("content", "")),
                      created_at=created, status=STATUS_NAMES.get(raw.get("status"), "new"))

    def _all(self) -> list[dict]:
        return self._list("/Ticket", {"sort": "id", "order": "DESC", "is_deleted": 0})

    def create(self, requester: str, title: str, body: str, created_at: datetime | None = None) -> str:
        user_id = self.user_id(requester)
        if user_id is None:
            raise GlpiError(f"no GLPI user '{requester}'")
        made = self._request("POST", "/Ticket", {"input": {
            "name": title, "content": to_html(body), "_users_id_requester": user_id,
            "requesttypes_id": 1, "entities_id": 0}})
        return str(made["id"])

    def get(self, ref: str) -> Ticket | None:
        try:
            return self._to_ticket(self._request("GET", f"/Ticket/{int(ref)}"))
        except GlpiError:
            return None

    def new_tickets(self) -> list[Ticket]:
        return [self._to_ticket(raw) for raw in self._all() if raw.get("status") == NEW]

    def recent_open(self, limit: int = 15) -> list[Ticket]:
        open_ = [raw for raw in self._all() if raw.get("status") in (NEW, ASSIGNED, PLANNED, WAITING)]
        return [self._to_ticket(raw) for raw in open_[:limit]]

    def add_note(self, ref: str, text: str) -> None:
        self._request("POST", "/ITILFollowup", {"input": {
            "itemtype": "Ticket", "items_id": int(ref), "content": to_html(text)}})

    def solve(self, ref: str, text: str) -> None:
        self._request("POST", "/ITILSolution", {"input": {
            "itemtype": "Ticket", "items_id": int(ref), "content": to_html(text)}})

    def wait_for_requester(self, ref: str, text: str) -> None:
        self.add_note(ref, text)
        self._request("PUT", f"/Ticket/{int(ref)}", {"input": {"status": WAITING}})

    def hand_to_owner(self, ref: str, text: str) -> None:
        self.add_note(ref, text)
        owner = self.user_id(self.owner_login)
        if owner is None:
            raise GlpiError(f"no GLPI user '{self.owner_login}' to hand the ticket to")
        self._request("POST", "/Ticket_User", {"input": {
            "tickets_id": int(ref), "users_id": owner, "type": ASSIGNEE}})
        self._request("PUT", f"/Ticket/{int(ref)}", {"input": {"status": ASSIGNED}})

    def link_duplicate(self, ref: str, of_ref: str, text: str) -> None:
        self.solve(ref, text)

    def purge(self, ref: str) -> None:
        """Remove a ticket completely. Used only by the integration test, with the admin account."""
        self._request("DELETE", f"/Ticket/{int(ref)}", query={"force_purge": 1})
