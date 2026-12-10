#!/usr/bin/env python3
"""Single sign-on, part 3: staff log in to GLPI with their domain account, over SAML.

Run on the VPS:  python3 tools/sso_glpi.py          set up (safe to repeat)
                 python3 tools/sso_glpi.py check    a scripted browser logs in end to end, then cleans up

Uses the free samlSSO plugin for GLPI and a SAML client in Keycloak. No
accounts are created at login: only people who already have a GLPI user get in.
"""
import html
import re
import secrets
import string
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sso_setup import ENV, REALM, ROOT, admin_token, call  # noqa: E402

GLPI = "http://localhost:19081"
KEYCLOAK = "http://localhost:19080"
NAME = "Företagskonto (Keycloak)"


def sql(statement: str) -> str:
    done = subprocess.run(
        ["docker", "compose", "exec", "-T", "glpi-db", "sh", "-c",
         'exec mariadb -N -uroot -p"$MARIADB_ROOT_PASSWORD" glpi'],
        cwd=ROOT, input=statement, capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"database statement failed: {done.stderr.strip()[:300]}")
    return done.stdout.strip()


def q(value) -> str:
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def setup() -> int:
    token = admin_token()
    subprocess.run(["docker", "compose", "exec", "-T", "glpi", "sh", "-c",
                    f"cd /var/www/glpi && bin/console config:set url_base {GLPI} --no-interaction"],
                   cwd=ROOT, capture_output=True)

    with urllib.request.urlopen(f"{KEYCLOAK}/realms/{REALM}/protocol/saml/descriptor", timeout=30) as reply:
        descriptor = reply.read().decode()
    raw = re.sub(r"\s+", "", re.search(r"<(?:ds:)?X509Certificate>([^<]+)<", descriptor).group(1))
    certificate = ("-----BEGIN CERTIFICATE-----\n" + "\n".join(raw[i:i + 64] for i in range(0, len(raw), 64))
                   + "\n-----END CERTIFICATE-----")

    fields = {
        "name": NAME, "conf_domain": "", "conf_icon": "fa-solid fa-right-to-bracket", "conf_icon_url": "",
        "login_header_text": "Logga in med företagskontot", "enforce_sso": 0, "proxied": 0, "strict": 1, "debug": 0,
        # No account is created at login. People get a GLPI user through onboarding only.
        "user_jit": 0, "sync_on_login": 0, "sp_certificate": "", "sp_private_key": "", "sp_private_key_source": "db",
        "sp_nameid_format": "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified",
        "idp_entity_id": f"{KEYCLOAK}/realms/{REALM}",
        "idp_single_sign_on_service": f"{KEYCLOAK}/realms/{REALM}/protocol/saml",
        "idp_single_logout_service": f"{KEYCLOAK}/realms/{REALM}/protocol/saml",
        "idp_certificate": certificate, "requested_authn_context": "none",
        "requested_authn_context_comparison": "exact",
        # Keycloak signs every assertion and GLPI refuses one that is not signed.
        "security_wantassertionssigned": 1, "security_wantmessagessigned": 0, "security_wantnameid": 1,
        "compress_requests": 1, "compress_responses": 1, "validate_xml": 1, "validate_destination": 1,
        "comment": "Madebymam Handel AB (labbmiljö). Skapad av tools/sso_glpi.py", "is_active": 1, "is_deleted": 0,
    }
    existing = sql(f"SELECT id FROM glpi_plugin_samlsso_configs WHERE name = {q(NAME)} LIMIT 1")
    if existing:
        sql("UPDATE glpi_plugin_samlsso_configs SET " + ", ".join(f"`{k}` = {q(v)}" for k, v in fields.items())
            + f" WHERE id = {int(existing)}")
        config_id = int(existing)
    else:
        sql("INSERT INTO glpi_plugin_samlsso_configs (" + ", ".join(f"`{k}`" for k in fields) + ") VALUES ("
            + ", ".join(q(v) for v in fields.values()) + ")")
        config_id = int(sql(f"SELECT id FROM glpi_plugin_samlsso_configs WHERE name = {q(NAME)} LIMIT 1"))
    print(f"GLPI SAML settings: in place (id {config_id})")

    # The plugin shows its SAML details only while its debug switch is on, so it
    # is switched on for this one request and off again straight after.
    sql(f"UPDATE glpi_plugin_samlsso_configs SET debug = 1 WHERE id = {config_id}")
    try:
        with urllib.request.urlopen(f"{GLPI}/plugins/samlsso/front/meta/{config_id}", timeout=30) as reply:
            metadata = reply.read().decode()
    finally:
        sql(f"UPDATE glpi_plugin_samlsso_configs SET debug = 0 WHERE id = {config_id}")
    if "entityID" not in metadata:
        sys.exit(f"GLPI did not return its SAML details: {metadata[:200]}")
    entity = re.search(r'entityID="([^"]+)"', metadata).group(1)
    acs = re.search(r'AssertionConsumerService[^>]*Location="([^"]+)"', metadata).group(1)
    print(f"GLPI as a SAML service: {entity}  answers at {acs}")

    client = {
        "clientId": entity, "name": "GLPI", "protocol": "saml", "enabled": True, "frontchannelLogout": True,
        "redirectUris": [f"{GLPI}/*"], "fullScopeAllowed": False,
        "attributes": {
            "saml.assertion.signature": "true", "saml.server.signature": "true", "saml.client.signature": "false",
            "saml.authnstatement": "true", "saml.force.post.binding": "true",
            # The person's login name is what GLPI matches on.
            "saml_name_id_format": "username", "saml.force.name.id.format": "true",
            "saml_assertion_consumer_url_post": acs,
        },
    }
    status, clients = call("GET", f"/admin/realms/{REALM}/clients?clientId={urllib.parse.quote(entity, safe='')}", token)
    if clients:
        status, _ = call("PUT", f"/admin/realms/{REALM}/clients/{clients[0]['id']}", token, {**clients[0], **client})
    else:
        status, _ = call("POST", f"/admin/realms/{REALM}/clients", token, client)
    print(f"Keycloak SAML client for GLPI: in place (HTTP {status})")
    # The plugin identifies people by login name and requires an e-mail address too.
    status, clients = call("GET", f"/admin/realms/{REALM}/clients?clientId={urllib.parse.quote(entity, safe='')}", token)
    client_id = clients[0]["id"]
    status, mappers = call("GET", f"/admin/realms/{REALM}/clients/{client_id}/protocol-mappers/models", token)
    if not any(m["name"] == "email for GLPI" for m in mappers or []):
        status, _ = call("POST", f"/admin/realms/{REALM}/clients/{client_id}/protocol-mappers/models", token, {
            "name": "email for GLPI", "protocol": "saml", "protocolMapper": "saml-user-property-mapper",
            "config": {"user.attribute": "email", "friendly.name": "email", "attribute.nameformat": "URI Reference",
                       "attribute.name": "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"}})
        print(f"e-mail passed to GLPI: rule added (HTTP {status})")

    # The plugin refuses accounts that use GLPI's own passwords. Staff accounts
    # are therefore marked "authenticated elsewhere" and their GLPI password is
    # emptied. The administrator and the lab's service accounts are left alone.
    status, users = call("GET", f"/admin/realms/{REALM}/users?max=200", token)
    names = [u["username"] for u in users if re.fullmatch(r"[a-z]+\.[a-z]+", u["username"])]
    if names:
        sql("UPDATE glpi_users SET authtype = 4, auths_id = 0, password = '' WHERE authtype = 1 AND name IN ("
            + ", ".join(q(n) for n in names) + ")")
    marked = sql("SELECT count(*) FROM glpi_users WHERE authtype = 4 AND name IN (" + ", ".join(q(n) for n in names) + ")")
    print(f"staff GLPI users set to company login only: {marked}")
    return config_id


class Browser:
    """Just enough of a browser to follow a SAML login: cookies, redirects, one form.

    Like a real browser it treats http://localhost as a secure place, so it
    sends back cookies marked "Secure" there. Python's own cookie handling
    does not, which would make Keycloak lose track of the login.
    """

    def __init__(self):
        self.cookies: dict[str, dict[str, str]] = {}
        self.opener = urllib.request.build_opener(_NoRedirect)

    def go(self, url, data=None):
        for _ in range(12):
            host = urllib.parse.urlsplit(url).netloc
            headers = {"User-Agent": "lab-sso-check"}
            if self.cookies.get(host):
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies[host].items())
            request = urllib.request.Request(
                url, data=urllib.parse.urlencode(data).encode() if data else None, headers=headers)
            try:
                reply = self.opener.open(request, timeout=60)
            except urllib.error.HTTPError as error:
                reply = error
            for cookie in reply.headers.get_all("Set-Cookie") or []:
                name, _, value = cookie.split(";", 1)[0].partition("=")
                if "max-age=0" in cookie.lower() or value == "":
                    self.cookies.get(host, {}).pop(name.strip(), None)
                else:
                    self.cookies.setdefault(host, {})[name.strip()] = value
            status = getattr(reply, "status", None) or reply.code
            location = reply.headers.get("Location")
            if status in (301, 302, 303, 307, 308) and location:
                url, data = urllib.parse.urljoin(url, location), (data if status in (307, 308) else None)
                continue
            return status, url, reply.read().decode("utf-8", "replace")
        return 0, url, ""

    @staticmethod
    def form(page):
        action = re.search(r'<form[^>]*action="([^"]+)"', page, re.I)
        inputs = dict(re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', page, re.I))
        return (html.unescape(action.group(1)) if action else None), {k: html.unescape(v) for k, v in inputs.items()}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def saml_login(config_id, username, password):
    """Returns (logged in to GLPI?, what happened)."""
    browser = Browser()
    status, url, page = browser.go(f"{GLPI}/?samlIdpId={config_id}")
    if "/protocol/saml" not in url:
        return False, f"GLPI did not send the browser to Keycloak (ended at {url.split('?')[0]})"
    action, _ = browser.form(page)
    if not action:
        return False, "no login form at Keycloak"
    status, url, page = browser.go(action, {"username": username, "password": password, "credentialId": ""})
    action, fields = browser.form(page)
    if "SAMLResponse" not in fields:
        return False, "Keycloak did not issue a SAML answer (login refused)"
    status, url, page = browser.go(action, fields)
    # A page only a logged-in person can open: anyone else is sent back to the login page.
    status, url, page = browser.go(f"{GLPI}/front/preference.php")
    # And the plugin's own record of this login: accepted by SAML and logged in to GLPI.
    recorded = sql("SELECT count(*) FROM glpi_plugin_samlsso_loginstates "
                   f"WHERE userName = {q(username)} AND glpiAuthed = 1 AND samlAuthed = 1 "
                   "AND loginTime > now() - interval 2 minute") != "0"
    inside = status == 200 and url.split("?")[0].endswith("/front/preference.php") and recorded
    return inside, ("inside GLPI as " + username) if inside else f"GLPI did not open a session (ended at {url.split('?')[0]})"


def check():
    config_id = setup()
    from sso_check import CREATE, REMOVE, SHUT_OUT, hold_for_browser
    import os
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

    try:
        ok("a throwaway domain account exists", in_lab(CREATE) == "created")
        inside, what = saml_login(config_id, user, password)
        ok("a company login without a GLPI user is not let in, and no user is created for it",
           not inside and sql(f"SELECT count(*) FROM glpi_users WHERE name = {q(user)}") == "0", what)

        sql(f"INSERT INTO glpi_users (name, realname, firstname, authtype, auths_id, is_active, profiles_id, entities_id) "
            f"VALUES ({q(user)}, 'Sso', 'Itest', 4, 0, 1, 1, 0)")
        user_id = int(sql(f"SELECT id FROM glpi_users WHERE name = {q(user)}"))
        sql(f"INSERT INTO glpi_profiles_users (users_id, profiles_id, entities_id, is_recursive) VALUES ({user_id}, 1, 0, 1)")

        inside, what = saml_login(config_id, user, password + "x")
        ok("a wrong password is refused", not inside, what)
        inside, what = saml_login(config_id, user, password)
        ok("the domain account logs in to GLPI through Keycloak with SAML", inside, what)
        hold_for_browser(user, password)
        inside, what = saml_login(config_id, "glpi", ENV["GLPI_ADMIN_PASSWORD"])
        ok("the GLPI administrator cannot be reached through the company login", not inside, what)

        ok("the account is shut out the way offboarding does it", in_lab(SHUT_OUT).startswith("account expired"))
        inside, what = saml_login(config_id, user, password)
        ok("the shut-out account can no longer log in to GLPI", not inside, what)
    finally:
        sql(f"DELETE pu FROM glpi_profiles_users pu JOIN glpi_users u ON u.id = pu.users_id WHERE u.name = {q(user)}; "
            f"DELETE FROM glpi_users WHERE name = {q(user)};")
        ok("the domain test account is removed", in_lab(REMOVE) == "removed")
        token = admin_token()
        status, users = call("GET", f"/admin/realms/{REALM}/users?username={user}&exact=true", token)
        for found in users or []:
            call("DELETE", f"/admin/realms/{REALM}/users/{found['id']}", token)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else setup()
