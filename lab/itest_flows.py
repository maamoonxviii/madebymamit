"""Live check of onboarding and offboarding through the real n8n, Odoo and GLPI.

Run by tools/flows_itest.sh, against a scratch lab database and a temporary
gateway, with a throwaway fictional hire. Everything it creates is removed.
"""
from __future__ import annotations

import os
import random
import string
import sys

from . import staff
from .odoo import Odoo
from .run import directory_for, glpi_as, save_glpi_users, start_flow
from .store import connect_from_env


def main() -> int:
    store = connect_from_env()
    assert store.value("SELECT current_database()") != "lab", "refusing to run against the real lab database"
    people = staff.load_people()
    staff.seed(store, people)
    admin = glpi_as("GLPI_ADMIN")
    save_glpi_users(store, admin, people)
    odoo = Odoo(os.environ.get("ODOO_URL", "http://odoo:8069"), "madebymam", "admin", os.environ["ODOO_ADMIN_PASSWORD"])
    directory = directory_for(store)
    print(f"directory in use: {directory.kind}")
    username = "itest." + "".join(random.choices(string.ascii_lowercase, k=8))
    store.run(
        """INSERT INTO lab.staff (username, full_name, role, department, manager, it_skill, habits, status)
           VALUES (%s, 'Itest Provanställd', 'Säljare', 'Salj', 'sara.lindqvist', 3, 'testperson', 'pending')""",
        (username,))
    failed = 0

    def check(label, condition, detail=""):
        nonlocal failed
        print(("PASS  " if condition else "FAIL  ") + label + (f"  ({detail})" if detail and not condition else ""))
        failed += not condition

    def computers():
        admin._users = {}
        user_id = admin.user_id(username)
        return [c for c in admin._list("/Computer", {"is_deleted": 0}) if user_id and c.get("users_id") == user_id]

    def tickets_about():
        return [t for t in admin._all() if "Itest Provanställd" in t.get("name", "")]

    try:
        ok, message = start_flow(store, "onboarding", username, approved_by="owner")
        check("n8n ran the onboarding flow to the end", ok, message)
        account = directory.get(username)
        check("the account exists, enabled, with the department's shared-folder group",
              bool(account) and account["enabled"] and "Salj-Delat" in account["groups"], str(account))
        user = odoo.find_user(username)
        check("the Odoo user exists and is active", bool(user) and user["active"])
        check("one computer is registered to the person in GLPI", len(computers()) == 1)
        welcome = tickets_about()
        check("one welcome ticket exists and is solved", len(welcome) == 1 and welcome[0]["status"] == 5,
              str([(t["name"], t["status"]) for t in welcome]))
        check("the person is now an active employee",
              store.value("SELECT status FROM lab.staff WHERE username = %s", (username,)) == "active")
        tools = [r["tool"] for r in store.rows(
            "SELECT tool FROM lab.audit_log WHERE target = %s AND result = 'ok' ORDER BY id", (username,))]
        check("six audit rows: the approval and five steps, all by n8n after approval",
              tools == ["onboarding.approve", "onboarding.account", "onboarding.odoo", "onboarding.asset",
                        "onboarding.ticket", "onboarding.finish"], str(tools))

        ok, message = start_flow(store, "onboarding", username, approved_by="owner")
        check("a second onboarding of the same person is refused", not ok, message)
        check("and it created nothing more", len(computers()) == 1 and len(tickets_about()) == 1)

        ok, message = start_flow(store, "offboarding", username, approved_by="owner")
        check("n8n ran the offboarding flow to the end", ok, message)
        account = directory.get(username)
        check("the account is shut out and in no groups", bool(account) and not account["enabled"] and account["groups"] == [],
              str(account))
        check("the Odoo user is archived", not odoo.find_user(username)["active"])
        check("the computer is no longer registered to the person", len(computers()) == 0)
        closing = [t for t in tickets_about() if t["name"].startswith("Avslut")]
        check("a solved ticket holds the offboarding checklist",
              len(closing) == 1 and closing[0]["status"] == 5 and "Checklista" in closing[0]["content"])
        check("the person is recorded as having left",
              store.value("SELECT status FROM lab.staff WHERE username = %s", (username,)) == "left")
        check("the audit chain is intact", store.value("SELECT lab.audit_first_broken_row()") is None)
    finally:
        for ticket in tickets_about():
            admin.purge(str(ticket["id"]))
        for computer in admin._list("/Computer"):
            if computer["name"] == "MBM-LT-" + username.replace(".", "-").upper():
                admin._request("DELETE", f"/Computer/{computer['id']}", query={"force_purge": 1})
        admin._users = {}
        glpi_user = admin.user_id(username)
        if glpi_user:
            admin._request("DELETE", f"/User/{glpi_user}", query={"force_purge": 1})
        if directory.kind == "active-directory":
            try:
                directory._c().delete(directory._dn(username))
            except Exception as error:
                print(f"note: the domain test account {username} could not be removed: {str(error)[:120]}")
        found = odoo.find_user(username)
        if found:
            try:
                odoo._call("res.users", "unlink", [found["id"]])
            except Exception as error:
                print(f"note: the archived Odoo test user {username} could not be deleted: {str(error)[:120]}")
    admin._users = {}
    check("the test's tickets, computer and GLPI user are removed",
          not tickets_about() and admin.user_id(username) is None)
    if directory.kind == "active-directory":
        check("the domain test account is removed", directory.get(username) is None)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
