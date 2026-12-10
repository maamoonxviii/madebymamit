#!/usr/bin/env python3
"""Single sign-on, part 2: staff log in to Odoo with their domain account.

Run on the VPS:  python3 tools/sso_odoo.py          set up (safe to repeat)
                 python3 tools/sso_odoo.py check    prove a login end to end, then clean up

Uses Odoo's own OAuth login module and a Keycloak client called "odoo".
Each employee's Odoo user is tied to their Keycloak identity, so only people
who already have an Odoo user can get in; a stranger with a valid company
login does not get an Odoo account created for them.
"""
import json
import os
import re
import secrets
import string
import subprocess
import sys
import urllib.parse
import urllib.request
import xmlrpc.client
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sso_setup import ENV, REALM, ROOT, admin_token, call  # noqa: E402

ODOO = "http://127.0.0.1:19069"
ODOO_PUBLIC = "http://localhost:19069"        # what a browser uses, through the SSH tunnel
KEYCLOAK_PUBLIC = "http://localhost:19080"
KEYCLOAK_INSIDE = "http://keycloak:8080"       # what the Odoo container uses
DB = "madebymam"
PROVIDER = "Företagskonto (Keycloak)"


class Odoo:
    def __init__(self):
        self.uid = xmlrpc.client.ServerProxy(f"{ODOO}/xmlrpc/2/common").authenticate(DB, "admin", ENV["ODOO_ADMIN_PASSWORD"], {})
        if not self.uid:
            sys.exit("Odoo refused the administrator login")
        self.models = xmlrpc.client.ServerProxy(f"{ODOO}/xmlrpc/2/object", allow_none=True)

    def __call__(self, model, method, *args, **kwargs):
        return self.models.execute_kw(DB, self.uid, ENV["ODOO_ADMIN_PASSWORD"], model, method, list(args), kwargs)


def keycloak_id(token, username):
    status, users = call("GET", f"/admin/realms/{REALM}/users?username={urllib.parse.quote(username)}&exact=true", token)
    return users[0]["id"] if status == 200 and users else None


def setup():
    odoo, token = Odoo(), admin_token()

    module = odoo("ir.module.module", "search_read", [["name", "=", "auth_oauth"]], fields=["state"])[0]
    if module["state"] != "installed":
        odoo("ir.module.module", "button_immediate_install", [module["id"]])
        odoo = Odoo()
    print("Odoo OAuth login module: installed")

    status, clients = call("GET", f"/admin/realms/{REALM}/clients?clientId=odoo", token)
    client = {
        "clientId": "odoo", "name": "Odoo", "enabled": True, "publicClient": True,
        # Odoo's built-in module uses the implicit flow: the browser brings the token back.
        "implicitFlowEnabled": True, "standardFlowEnabled": False, "directAccessGrantsEnabled": False,
        "redirectUris": [f"{ODOO_PUBLIC}/auth_oauth/signin"], "webOrigins": [ODOO_PUBLIC],
        "attributes": {"access.token.lifespan": "300"},
    }
    if clients:
        status, _ = call("PUT", f"/admin/realms/{REALM}/clients/{clients[0]['id']}", token, {**clients[0], **client})
    else:
        status, _ = call("POST", f"/admin/realms/{REALM}/clients", token, client)
    print(f"Keycloak client 'odoo': in place (HTTP {status})")

    values = {
        "name": PROVIDER, "client_id": "odoo", "enabled": True, "body": "Logga in med företagskontot",
        "auth_endpoint": f"{KEYCLOAK_PUBLIC}/realms/{REALM}/protocol/openid-connect/auth",
        "validation_endpoint": f"{KEYCLOAK_INSIDE}/realms/{REALM}/protocol/openid-connect/userinfo",
        "scope": "openid profile", "css_class": "fa fa-fw fa-sign-in text-primary",
    }
    found = odoo("auth.oauth.provider", "search", [["client_id", "=", "odoo"]])
    if found:
        odoo("auth.oauth.provider", "write", found, values)
        provider_id = found[0]
    else:
        provider_id = odoo("auth.oauth.provider", "create", values)
    # Keycloak wants the token in the Authorization header, not in the address.
    def setting(key, value):
        found = odoo("ir.config_parameter", "search", [["key", "=", key]])
        if found:
            odoo("ir.config_parameter", "write", found, {"value": value})
        else:
            odoo("ir.config_parameter", "create", {"key": key, "value": value})

    setting("auth_oauth.authorization_header", "True")
    # Invitation only: a valid company login must NOT get an Odoo account made
    # for it automatically. Accounts are created by onboarding, nowhere else.
    setting("auth_signup.invitation_scope", "b2b")
    others = odoo("auth.oauth.provider", "search", [["id", "!=", provider_id], ["enabled", "=", True]])
    if others:
        odoo("auth.oauth.provider", "write", others, {"enabled": False})
    print(f"Odoo login provider '{PROVIDER}': in place; {len(others)} other providers switched off")

    # Tie each employee's existing Odoo user to their Keycloak identity.
    #
    # This must never hand an Odoo account to the wrong person, so it is strict:
    #   - only logins of the form firstname.lastname (never "admin" or a service login)
    #   - only Odoo users that already exist; accounts are created by onboarding, not here
    #   - never an Odoo administrator, whatever the login is called
    #   - never an archived user
    group = odoo("ir.model.data", "search_read", [["module", "=", "base"], ["name", "=", "group_system"]],
                 fields=["res_id"])
    admins = set()
    for field in ("all_group_ids", "group_ids", "groups_id"):
        try:
            admins = set(odoo("res.users", "search", [[field, "in", [group[0]["res_id"]]]], context={"active_test": False}))
            break
        except xmlrpc.client.Fault:
            continue
    else:
        sys.exit("could not work out who the Odoo administrators are; nothing was linked")
    status, users = call("GET", f"/admin/realms/{REALM}/users?max=200", token)
    linked = skipped = 0
    for person in users:
        login = person["username"]
        if not re.fullmatch(r"[a-z]+\.[a-z]+", login) or login.startswith("itest."):
            continue
        existing = odoo("res.users", "search_read", [["login", "=", login]], fields=["id", "active"],
                        context={"active_test": False})
        if not existing or not existing[0]["active"] or existing[0]["id"] in admins or existing[0]["id"] in (1, 2):
            skipped += 1
            continue
        odoo("res.users", "write", [existing[0]["id"]], {"oauth_provider_id": provider_id, "oauth_uid": person["id"]})
        linked += 1
    print(f"Odoo users tied to their company login: {linked} (left alone: {skipped}; Odoo administrators: {len(admins)})")
    return provider_id


def check():
    provider_id = setup()
    odoo, token = Odoo(), admin_token()
    user = "itest." + "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    password = "Aa1!" + secrets.token_urlsafe(18)
    failed = 0

    def ok(label, condition, detail=""):
        nonlocal failed
        print(("PASS  " if condition else "FAIL  ") + label + (f"  ({detail})" if detail and not condition else ""))
        failed += not condition

    def in_lab(code):
        done = subprocess.run(
            ["docker", "compose", "run", "--rm", "-T", "--no-deps", "--entrypoint", "python",
             "-e", "SSO_USER", "-e", "SSO_PASSWORD", "lab-agent", "-c", code],
            cwd=ROOT, capture_output=True, text=True, env={**os.environ, "SSO_USER": user, "SSO_PASSWORD": password})
        out = (done.stdout + done.stderr).strip()
        return out.splitlines()[-1] if out else ""

    def signin(access_token):
        """What the browser does when it comes back from Keycloak: hand Odoo the token."""
        state = json.dumps({"d": DB, "p": provider_id, "r": f"{ODOO_PUBLIC}/odoo"})
        url = f"{ODOO}/auth_oauth/signin?" + urllib.parse.urlencode({"access_token": access_token, "state": state})
        opener = urllib.request.build_opener(NoRedirect)
        try:
            reply = opener.open(url, timeout=60)
            return reply.status, reply.headers.get("Location", ""), reply.headers.get_all("Set-Cookie") or []
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get("Location", ""), error.headers.get_all("Set-Cookie") or []

    from sso_check import CREATE, REMOVE, hold_for_browser  # the same throwaway-account steps
    odoo_user = None
    try:
        ok("a throwaway domain account exists", in_lab(CREATE) == "created")
        call("POST", f"/admin/realms/{REALM}/clients", token, {
            "clientId": "lab-selftest", "publicClient": True, "directAccessGrantsEnabled": True,
            "standardFlowEnabled": False, "description": "Exists only while a check runs"})
        status, grant = call("POST", f"/realms/{REALM}/protocol/openid-connect/token", form={
            "grant_type": "password", "client_id": "lab-selftest", "username": user, "password": password,
            "scope": "openid profile"})
        ok("it gets a Keycloak token with its domain password", status == 200, f"HTTP {status}")
        access = (grant or {}).get("access_token", "")

        status, location, _ = signin(access)
        ok("Odoo refuses a valid company login that has no Odoo user",
           "oauth_error" in location or status >= 400, f"HTTP {status} -> {location}")

        strays = odoo("res.users", "search", [["oauth_uid", "=", keycloak_id(token, user)]], context={"active_test": False})
        ok("no Odoo account was created for it behind our back", strays == [], str(strays))
        odoo_user = odoo("res.users", "create", {"name": "Itest Sso", "login": user, "email": f"{user}@madebymam.example",
                                                "oauth_provider_id": provider_id, "oauth_uid": keycloak_id(token, user)})
        status, location, cookies = signin(access)
        session = next((c.split(";")[0] for c in cookies if c.startswith("session_id=")), "")
        ok("with an Odoo user tied to the account, Odoo lets it in", status in (302, 303) and "oauth_error" not in location
           and bool(session), f"HTTP {status} -> {location}")
        request = urllib.request.Request(f"{ODOO}/web/session/get_session_info", data=b'{"jsonrpc":"2.0","params":{}}',
                                         headers={"Content-Type": "application/json", "Cookie": session})
        with urllib.request.urlopen(request, timeout=60) as reply:
            info = json.load(reply).get("result", {})
        ok("the Odoo session belongs to that person", info.get("uid") == odoo_user and info.get("username") == user,
           str({k: info.get(k) for k in ("uid", "username")}))
        hold_for_browser(user, password)

        status, location, _ = signin("not-a-real-token")
        ok("Odoo refuses a made-up token", "oauth_error" in location or status >= 400, f"HTTP {status} -> {location}")
        sara = odoo("res.users", "search_read", [["login", "=", "sara.lindqvist"]], fields=["oauth_uid"])
        ok("the real staff are tied to their company login", bool(sara) and bool(sara[0]["oauth_uid"]))
        boss = odoo("res.users", "search_read", [["login", "=", "admin"]], fields=["oauth_uid"], context={"active_test": False})
        ok("the Odoo administrator is not tied to any company login", bool(boss) and not boss[0]["oauth_uid"])
    finally:
        if odoo_user:
            try:
                odoo("res.users", "unlink", [odoo_user])
            except Exception:
                odoo("res.users", "write", [odoo_user], {"active": False, "oauth_uid": False})
        # Remove anything a failed earlier run may have left in Odoo.
        for stray in odoo("res.users", "search", ["|", ["login", "=like", "itest.%"], ["email", "=like", "itest.%"]],
                          context={"active_test": False}):
            try:
                odoo("res.users", "unlink", [stray])
            except Exception:
                odoo("res.users", "write", [stray], {"active": False, "oauth_uid": False})
        ok("the domain test account is removed", in_lab(REMOVE) == "removed")
        token = admin_token()
        for path, key in ((f"clients?clientId=lab-selftest", "clients"), (f"users?username={user}&exact=true", "users")):
            status, items = call("GET", f"/admin/realms/{REALM}/{path}", token)
            for item in items or []:
                call("DELETE", f"/admin/realms/{REALM}/{key}/{item['id']}", token)
    sys.exit(1 if failed else 0)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else setup()
