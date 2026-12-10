#!/usr/bin/env python3
"""Proves that Keycloak logins are checked against Active Directory.

Run on the VPS:  python3 tools/sso_check.py
It creates a throwaway domain account with a random password, logs in with it
through Keycloak, tries a wrong password, shuts the account out the way
offboarding does and tries again, then removes everything it created.
Exit code 0 means every check passed. No password is printed.
"""
import os
import secrets
import string
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sso_setup import REALM, ROOT, admin_token, call  # noqa: E402

USER = "itest." + "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
PASSWORD = "Aa1!" + secrets.token_urlsafe(18)
CLIENT = "lab-selftest"
failed = 0


def hold_for_browser(user: str, password: str) -> None:
    """Pause so that somebody can log in with a real browser as the throwaway account.

    Only when SSO_HOLD_FILE is set. The account's name and password are written
    to that file (readable by its owner only) and the check waits until the file
    is deleted, at most fifteen minutes. Then it goes on and removes the account.
    """
    import time
    path = os.environ.get("SSO_HOLD_FILE")
    if not path:
        return
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(f"{user}\n{password}\n")
    waited = 0
    while os.path.exists(path) and waited < 900:
        time.sleep(3)
        waited += 3
    if os.path.exists(path):
        os.remove(path)


def check(label, condition, detail=""):
    global failed
    print(("PASS  " if condition else "FAIL  ") + label + (f"  ({detail})" if detail and not condition else ""))
    failed += not condition


def in_lab(code: str) -> str:
    """Run a few lines against Active Directory with the IT agent's delegated account."""
    done = subprocess.run(
        ["docker", "compose", "run", "--rm", "-T", "--no-deps", "--entrypoint", "python",
         "-e", "SSO_USER", "-e", "SSO_PASSWORD", "lab-agent", "-c", code],
        cwd=ROOT, capture_output=True, text=True, env={**os.environ, "SSO_USER": USER, "SSO_PASSWORD": PASSWORD})
    return (done.stdout + done.stderr).strip().splitlines()[-1] if (done.stdout + done.stderr).strip() else ""


CREATE = '''
import os
from lab.ad import AdDirectory, NORMAL_ACCOUNT
ad = AdDirectory(); u = os.environ["SSO_USER"]
dn = f"CN=Itest Sso {u[-4:]},OU=Salj,OU=Anvandare,{ad.root}"
ad._c().add(dn, ["top", "person", "organizationalPerson", "user"], {
    "sAMAccountName": u, "userPrincipalName": f"{u}@corp.madebymam.com", "displayName": "Itest Sso",
    "givenName": "Itest", "sn": "Sso", "department": "Salj", "mail": f"{u}@madebymam.example",
    "unicodePwd": ('"' + os.environ["SSO_PASSWORD"] + '"').encode("utf-16-le"),
    "userAccountControl": NORMAL_ACCOUNT})
print("created" if ad.get(u)["enabled"] else "not enabled")
'''
SHUT_OUT = 'import os\nfrom lab.ad import AdDirectory\nprint(AdDirectory().disable_user(os.environ["SSO_USER"])[:15])'
REMOVE = ('import os\nfrom lab.ad import AdDirectory\nad = AdDirectory(); u = os.environ["SSO_USER"]\n'
          'ad._c().delete(ad._dn(u)); print("removed" if ad.get(u) is None else "still there")')


def login(password):
    return call("POST", f"/realms/{REALM}/protocol/openid-connect/token", form={
        "grant_type": "password", "client_id": CLIENT, "username": USER, "password": password, "scope": "openid"})


def main():
    token = admin_token()
    try:
        check("a domain account is created by the IT agent's delegated account", in_lab(CREATE) == "created")
        status, _ = call("POST", f"/admin/realms/{REALM}/clients", token, {
            "clientId": CLIENT, "publicClient": True, "directAccessGrantsEnabled": True,
            "standardFlowEnabled": False, "description": "Exists only while tools/sso_check.py runs"})
        check("a temporary test login client exists in Keycloak", status in (201, 409))

        status, reply = login(PASSWORD)
        check("the domain account logs in through Keycloak with its domain password", status == 200,
              f"HTTP {status}: {reply if status != 200 else ''}")
        if status == 200:
            status, info = call("GET", f"/realms/{REALM}/protocol/openid-connect/userinfo", reply["access_token"])
            check("Keycloak reports the right person", status == 200 and info.get("preferred_username") == USER, str(info))
        status, reply = login(PASSWORD + "x")
        check("a wrong password is refused", status in (400, 401) and "access_token" not in (reply or {}),
              f"HTTP {status}")

        check("the account is shut out the way offboarding does it", in_lab(SHUT_OUT).startswith("account expired"))
        status, reply = login(PASSWORD)
        check("the shut-out account can no longer log in, with the right password",
              status in (400, 401) and "access_token" not in (reply or {}), f"HTTP {status}")
    finally:
        check("the domain test account is removed", in_lab(REMOVE) == "removed")
        token = admin_token()
        status, clients = call("GET", f"/admin/realms/{REALM}/clients?clientId={CLIENT}", token)
        for client in clients or []:
            call("DELETE", f"/admin/realms/{REALM}/clients/{client['id']}", token)
        status, users = call("GET", f"/admin/realms/{REALM}/users?username={USER}&exact=true", token)
        for user in users or []:
            call("DELETE", f"/admin/realms/{REALM}/users/{user['id']}", token)
        status, clients = call("GET", f"/admin/realms/{REALM}/clients?clientId={CLIENT}", token)
        check("the temporary test client is removed from Keycloak", clients == [])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
