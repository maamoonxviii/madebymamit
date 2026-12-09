"""Odoo, as far as onboarding needs it: create a staff user, and archive one.

The login used here has no rights of its own in Odoo. It can only call the two
operations of the small add-on in odoo_addons/lab_onboarding, which check the
caller, the login and the target themselves.
"""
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
        models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)
        return models.execute_kw(self.database, self._uid, self.password, model, method, list(args), kwargs)

    def ensure_user(self, login: str, full_name: str, email: str) -> tuple[int, bool]:
        """Create an internal user if missing. Returns (id, created).

        An archived user with the same login is never switched back on:
        someone was deliberately shut out, and undoing that is the owner's decision.
        """
        try:
            user_id, created = self._call("res.users", "lab_ensure_user", login, full_name, email)
        except xmlrpc.client.Fault as fault:
            raise PermissionError(_reason(fault)) from None
        return user_id, created

    def archive_user(self, login: str) -> bool:
        try:
            return bool(self._call("res.users", "lab_archive_user", login))
        except xmlrpc.client.Fault as fault:
            raise PermissionError(_reason(fault)) from None

    # Used only by the live tests, which log in as the Odoo administrator.
    def find_user(self, login: str) -> dict | None:
        found = self._call("res.users", "search_read", [["login", "=", login]],
                           fields=["id", "active"], context={"active_test": False})
        return found[0] if found else None


def _reason(fault: xmlrpc.client.Fault) -> str:
    lines = [line for line in str(fault.faultString).strip().splitlines() if line.strip()]
    return lines[-1][:200] if lines else "Odoo refused the request"
