"""Live check of the Active Directory connector, on a throwaway account.

Run on the VPS once the tunnel is up:
    docker compose run --rm --no-deps --entrypoint python lab-agent -m lab.itest_ad
It creates one fictional account, exercises every operation the lab uses,
tries three things the service account must NOT be able to do, and removes
the account again.
"""
from __future__ import annotations

import random
import string
import sys

from ldap3 import MODIFY_ADD, MODIFY_REPLACE
from ldap3.core.exceptions import LDAPException

from .ad import AdDirectory


def main() -> int:
    ad = AdDirectory()
    username = "itest." + "".join(random.choices(string.ascii_lowercase, k=8))
    failed = 0

    def check(label, condition, detail=""):
        nonlocal failed
        print(("PASS  " if condition else "FAIL  ") + label + (f"  ({detail})" if detail and not condition else ""))
        failed += not condition

    def refused(label, action):
        try:
            action()
        except (LDAPException, LookupError) as error:
            check(label, True)
            return
        check(label, False, "Windows allowed it")

    anna = ad.get("anna.berg")
    check("an existing employee can be read over encrypted LDAP",
          bool(anna) and anna["department"] == "Ekonomi" and anna["enabled"], str(anna))
    check("nested membership is seen: anna.berg is in Ekonomi-Delat through Roll-Ekonomi",
          bool(anna) and {"Roll-Ekonomi", "Ekonomi-Delat"} <= set(anna["groups"]), str(anna and anna["groups"]))
    check("an account that does not exist is reported as missing", ad.get("nobody.here") is None)

    try:
        ad.create_user(username, "Salj", [])
        made = ad.get(username)
        check("a new account is created enabled, in Salj, and must change its password",
              bool(made) and made["enabled"] and made["must_change_password"] and made["department"] == "Salj", str(made))
        check("it is in its department's groups", bool(made) and {"Roll-Salj", "Salj-Delat"} <= set(made["groups"]),
              str(made and made["groups"]))
        ad.create_user(username, "Salj", [])
        check("creating it again changes nothing", ad.get(username) == made)

        ad.lock(username)
        check("too many wrong passwords really lock the account", ad.get(username)["locked"])
        ad.unlock_account(username)
        check("unlocking works", not ad.get(username)["locked"])

        ad.reset_password(username)
        check("a password reset leaves 'must change at next login' set", ad.get(username)["must_change_password"])

        check("adding to a hand-out group works", "added" in ad.add_to_group(username, "CRM-Anvandare")
              and "CRM-Anvandare" in ad.get(username)["groups"])
        check("adding twice is harmless", "already" in ad.add_to_group(username, "CRM-Anvandare"))

        dn = ad._dn(username)
        conn = ad._c()
        refused("Windows refuses: add to the protected group IT-Admin",
                lambda: conn.modify(f"CN=IT-Admin,OU=Grupper-Skyddade,{ad.root}", {"member": [(MODIFY_ADD, [dn])]}))
        refused("Windows refuses: add to Domain Admins",
                lambda: conn.modify(f"CN=Domain Admins,CN=Users,{ad.base}", {"member": [(MODIFY_ADD, [dn])]}))
        refused("Windows refuses: reset the domain Administrator's password",
                lambda: conn.extend.microsoft.modify_password(f"CN=Administrator,CN=Users,{ad.base}", "Aa1!x" * 6))
        refused("Windows refuses: switch off 'password required' on an existing employee",
                lambda: conn.modify(ad._dn("anna.berg"), {"userAccountControl": [(MODIFY_REPLACE, [0x0220])]}))
        refused("the connector cannot even find a protected group", lambda: ad.add_to_group(username, "Ekonomi-Lon"))

        ad.disable_user(username)
        gone = ad.get(username)
        check("offboarding shuts the account out, empties its groups and moves it to Avslutade",
              bool(gone) and not gone["enabled"] and gone["groups"] == [] and "OU=Avslutade" in ad._dn(username),
              str(gone))
    finally:
        try:
            ad._c().delete(ad._dn(username))
        except Exception as error:
            print(f"note: could not remove the test account {username}: {str(error)[:120]}")
    check("the test account is removed", ad.get(username) is None)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
