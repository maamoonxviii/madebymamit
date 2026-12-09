"""Odoo, as far as onboarding needs it: create a user, and archive one."""
from __future__ import annotations

import xmlrpc.client


class Odoo:
    def __init__(self, url: str, database: str, login: str, password: str):
        self.url, self.database, self.login, self.password = url.rstrip("/"), database, login, password
        self._uid: int | None = None

    def _call(self, model: str, method: str, *args, **kwargs):
        if self._uid is None:
            common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
            self._uid = common.authenticate(self.database, self.login, self.password, {})
            if not self._uid:
                raise PermissionError("Odoo refused the integration login")
        models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
        return models.execute_kw(self.database, self._uid, self.password, model, method, list(args), kwargs)

    def find_user(self, login: str) -> dict | None:
        found = self._call("res.users", "search_read", [["login", "=", login]],
                           fields=["id", "active"], context={"active_test": False})
        return found[0] if found else None

    def ensure_user(self, login: str, full_name: str, email: str) -> tuple[int, bool]:
        """Create an internal user if missing. Returns (id, created).

        An archived user with the same login is never switched back on here:
        someone was deliberately shut out, and undoing that is the owner's decision.
        """
        existing = self.find_user(login)
        if existing:
            if not existing["active"]:
                raise PermissionError(f"an archived Odoo user '{login}' exists; the owner must review it")
            return existing["id"], False
        # No password is set: the person signs in through single sign-on.
        return self._call("res.users", "create", {"name": full_name, "login": login, "email": email}), True

    def archive_user(self, login: str) -> bool:
        existing = self.find_user(login)
        if not existing or not existing["active"]:
            return False
        self._call("res.users", "write", [existing["id"]], {"active": False})
        return True
