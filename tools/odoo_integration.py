#!/usr/bin/env python3
"""Gives the onboarding flow its own Odoo login instead of the administrator's.

Run on the VPS:  python3 tools/odoo_integration.py     (safe to repeat)

The login "lab-integration" may manage users (create and archive them) and
nothing else: it is not an Odoo system administrator, so it cannot install
modules or change settings. Its password comes from .env and is not printed.
"""
import sys
import xmlrpc.client
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sso_setup import ENV  # noqa: E402
from sso_odoo import Odoo  # noqa: E402

LOGIN = "lab-integration"


def main():
    odoo = Odoo()

    def group(name):
        return odoo("ir.model.data", "search_read", [["module", "=", "base"], ["name", "=", name]], fields=["res_id"])[0]["res_id"]

    wanted = [group("group_user"), group("group_erp_manager")]
    system = group("group_system")
    values = {"name": "Labbets integration (onboarding)", "login": LOGIN,
              "email": f"{LOGIN}@madebymam.example", "password": ENV["ODOO_INTEGRATION_PASSWORD"]}
    existing = odoo("res.users", "search", [["login", "=", LOGIN]], context={"active_test": False})
    for field in ("group_ids", "groups_id"):
        try:
            if existing:
                odoo("res.users", "write", existing, {**values, "active": True, field: [(6, 0, wanted)]})
                user_id = existing[0]
            else:
                user_id = odoo("res.users", "create", {**values, field: [(6, 0, wanted)]})
            break
        except xmlrpc.client.Fault as fault:
            if field == "groups_id":
                sys.exit(f"could not create the integration login: {str(fault)[:200]}")
    for field in ("all_group_ids", "group_ids", "groups_id"):
        try:
            is_system = bool(odoo("res.users", "search", [["id", "=", user_id], [field, "in", [system]]]))
            break
        except xmlrpc.client.Fault:
            continue
    print(f"Odoo login '{LOGIN}': in place; system administrator: {'YES (wrong)' if is_system else 'no'}")
    uid = xmlrpc.client.ServerProxy("http://127.0.0.1:19069/xmlrpc/2/common").authenticate(
        "madebymam", LOGIN, ENV["ODOO_INTEGRATION_PASSWORD"], {})
    print(f"it can log in: {'yes' if uid else 'NO'}")
    sys.exit(0 if uid and not is_system else 1)


if __name__ == "__main__":
    main()
