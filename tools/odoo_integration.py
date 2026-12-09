#!/usr/bin/env python3
"""Gives the onboarding flow its own Odoo login, with no rights of its own.

Run on the VPS:  python3 tools/odoo_integration.py     (safe to repeat)

It installs the small add-on lab_onboarding (copy odoo_addons/lab_onboarding
into ./addons first), creates the login "lab-integration" as a member of that
add-on's group only, and then PROVES the login is harmless: it tries to promote
itself, to edit the administrator and to install a module, and each must be
refused. The password comes from .env and is not printed.
"""
import sys
import xmlrpc.client
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sso_setup import ENV  # noqa: E402
from sso_odoo import Odoo  # noqa: E402

LOGIN = "lab-integration"
URL = "http://127.0.0.1:19069"


def main():
    odoo = Odoo()
    odoo("ir.module.module", "update_list")
    module = odoo("ir.module.module", "search_read", [["name", "=", "lab_onboarding"]], fields=["state"])
    if not module:
        sys.exit("the add-on lab_onboarding is not in ./addons")
    if module[0]["state"] != "installed":
        odoo("ir.module.module", "button_immediate_install", [module[0]["id"]])
        odoo = Odoo()
    print("add-on lab_onboarding: installed")

    def group(module_name, name):
        return odoo("ir.model.data", "search_read", [["module", "=", module_name], ["name", "=", name]],
                    fields=["res_id"])[0]["res_id"]

    # A portal-type account: it sees no menus and none of the company's data.
    wanted = [group("base", "group_portal"), group("lab_onboarding", "group_integration")]
    system = group("base", "group_system")
    values = {"name": "Labbets integration (onboarding)", "login": LOGIN,
              "email": f"{LOGIN}@madebymam.example", "password": ENV["ODOO_INTEGRATION_PASSWORD"]}
    existing = odoo("res.users", "search", [["login", "=", LOGIN]], context={"active_test": False})
    for field in ("group_ids", "groups_id"):
        try:
            if existing:
                odoo("res.users", "write", existing, {**values, "active": True, field: [(6, 0, wanted)]})
                me = existing[0]
            else:
                me = odoo("res.users", "create", {**values, field: [(6, 0, wanted)]})
            group_field = field
            break
        except xmlrpc.client.Fault as fault:
            if field == "groups_id":
                sys.exit(f"could not create the integration login: {str(fault)[-200:]}")

    uid = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/common").authenticate("madebymam", LOGIN, ENV["ODOO_INTEGRATION_PASSWORD"], {})
    if not uid:
        sys.exit("the integration login cannot log in")
    rpc = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/object", allow_none=True)

    def as_me(model, method, *args, **kwargs):
        return rpc.execute_kw("madebymam", uid, ENV["ODOO_INTEGRATION_PASSWORD"], model, method, list(args), kwargs)

    failed = 0

    def refused(label, attempt, undo=None):
        nonlocal failed
        try:
            attempt()
        except xmlrpc.client.Fault:
            print(f"PASS  refused: {label}")
            return
        print(f"FAIL  ALLOWED: {label}")
        failed += 1
        if undo:
            undo()

    admin_row = odoo("res.users", "read", [2], fields=["signature"])[0]
    mine = odoo("res.users", "read", [me], fields=["partner_id", "company_id"])[0]
    company_partner = odoo("res.company", "read", [mine["company_id"][0]], fields=["partner_id"])[0]["partner_id"][0]
    own_partners = {mine["partner_id"][0], company_partner}   # its own card and the company's public card
    refused("promote itself to system administrator",
            lambda: as_me("res.users", "write", [me], {group_field: [(4, system)]}),
            undo=lambda: odoo("res.users", "write", [me], {group_field: [(6, 0, wanted)]}))
    # A harmless field is used for this probe, so that nothing is damaged if it is ever allowed.
    refused("edit the administrator's account",
            lambda: as_me("res.users", "write", [2], {"signature": admin_row["signature"] or ""}))

    def sees(label, fetch, allowed):
        """Reading is not refused outright in Odoo; what matters is what comes back."""
        nonlocal failed
        try:
            rows = fetch()
        except xmlrpc.client.Fault:
            rows = []
        extra = [row for row in rows if not allowed(row)]
        print(("PASS  " if not extra else "FAIL  ") + label + (f"  (saw {len(extra)} it should not)" if extra else ""))
        failed += bool(extra)

    sees("of the user list it sees only itself",
         lambda: as_me("res.users", "search_read", [], fields=["login"], limit=50), lambda row: row["login"] == LOGIN)
    sees("it sees no staff and no customers among the contacts",
         lambda: as_me("res.partner", "search_read", [], fields=["name", "email"], limit=200),
         lambda row: row["id"] in own_partners)
    sees("it sees no sales orders", lambda: as_me("sale.order", "search_read", [], fields=["name"], limit=5), lambda row: False)
    refused("install a module", lambda: as_me("ir.module.module", "button_immediate_install", [module[0]["id"]]))
    refused("create a user called 'admin2' through the add-on",
            lambda: as_me("res.users", "lab_ensure_user", "admin2", "X", "x@madebymam.example"))
    refused("archive the administrator through the add-on", lambda: as_me("res.users", "lab_archive_user", "admin"))
    refused("archive itself through the add-on", lambda: as_me("res.users", "lab_archive_user", LOGIN))

    for field in ("all_group_ids", "group_ids", "groups_id"):
        try:
            is_system = bool(odoo("res.users", "search", [["id", "=", me], [field, "in", [system]]]))
            break
        except xmlrpc.client.Fault:
            continue
    print(("PASS  " if not is_system else "FAIL  ") + "it is not a system administrator")
    sys.exit(1 if failed or is_system else 0)


if __name__ == "__main__":
    main()
