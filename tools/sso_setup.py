#!/usr/bin/env python3
"""Single sign-on, part 1: Keycloak knows the people in Active Directory.

Run on the VPS:  python3 tools/sso_setup.py
Safe to run again. Reads passwords from .env and prints none.

It creates the realm "madebymam" and connects it to Active Directory over
encrypted LDAP with the read-only account svc-keycloak. Keycloak never stores
a password: every login is checked against the domain controller, so an
account that is shut out there is shut out here at once.
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://localhost:19080"
REALM = "madebymam"
ENV = dict(line.split("=", 1) for line in (ROOT / ".env").read_text().splitlines() if "=" in line and not line.startswith("#"))


def call(method, path, token=None, body=None, form=None):
    headers = {}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            raw = reply.read()
            return reply.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", "replace")
        try:
            return error.code, json.loads(raw)
        except ValueError:
            return error.code, raw[:300]


def admin_token():
    status, reply = call("POST", "/realms/master/protocol/openid-connect/token", form={
        "grant_type": "password", "client_id": "admin-cli",
        "username": "lab-admin", "password": ENV["KEYCLOAK_ADMIN_PASSWORD"]})
    if status != 200:
        sys.exit(f"could not log in to Keycloak as lab-admin (HTTP {status})")
    return reply["access_token"]


def main():
    token = admin_token()

    status, _ = call("GET", f"/admin/realms/{REALM}", token)
    if status == 404:
        status, reply = call("POST", "/admin/realms", token, {
            "realm": REALM, "enabled": True, "displayName": "Madebymam Handel AB (labbmiljö)",
            "registrationAllowed": False, "resetPasswordAllowed": False, "editUsernameAllowed": False,
            "loginWithEmailAllowed": False, "bruteForceProtected": True,
            "internationalizationEnabled": True, "supportedLocales": ["sv", "en"], "defaultLocale": "sv"})
        print(f"realm {REALM}: created (HTTP {status})")
    else:
        print(f"realm {REALM}: already there")

    status, realm = call("GET", f"/admin/realms/{REALM}", token)
    status, components = call("GET", f"/admin/realms/{REALM}/components?type=org.keycloak.storage.UserStorageProvider", token)
    existing = next((c for c in components if c["name"] == "active-directory"), None)
    config = {
        "enabled": ["true"], "priority": ["0"], "vendor": ["ad"],
        # By name, so the server's certificate is checked against the name it was issued for.
        "connectionUrl": ["ldaps://dc01.corp.madebymam.com:636"], "useTruststoreSpi": ["always"],
        "authType": ["simple"], "bindDn": ["svc-keycloak@corp.madebymam.com"],
        "bindCredential": [ENV["AD_READONLY_PASSWORD"]],
        # Only the staff OU: service accounts and administrators cannot log in through Keycloak.
        "usersDn": ["OU=Anvandare,OU=Madebymam,DC=corp,DC=madebymam,DC=com"], "searchScope": ["2"],
        "usernameLDAPAttribute": ["sAMAccountName"], "rdnLDAPAttribute": ["cn"],
        "uuidLDAPAttribute": ["objectGUID"], "userObjectClasses": ["person, organizationalPerson, user"],
        # Keycloak may read the directory, never change it.
        "editMode": ["READ_ONLY"], "importEnabled": ["true"], "syncRegistrations": ["false"],
        "pagination": ["true"], "connectionPooling": ["true"], "cachePolicy": ["NO_CACHE"],
        "fullSyncPeriod": ["86400"], "changedSyncPeriod": ["300"], "batchSizeForSync": ["500"],
        "validatePasswordPolicy": ["false"], "trustEmail": ["false"],
    }
    component = {"name": "active-directory", "providerId": "ldap",
                 "providerType": "org.keycloak.storage.UserStorageProvider",
                 "parentId": realm["id"], "config": config}
    if existing:
        status, _ = call("PUT", f"/admin/realms/{REALM}/components/{existing['id']}", token, {**component, "id": existing["id"]})
        component_id = existing["id"]
        print(f"Active Directory connection: updated (HTTP {status})")
    else:
        status, reply = call("POST", f"/admin/realms/{REALM}/components", token, component)
        if status != 201:
            sys.exit(f"could not create the Active Directory connection (HTTP {status}): {reply}")
        status, components = call("GET", f"/admin/realms/{REALM}/components?type=org.keycloak.storage.UserStorageProvider", token)
        component_id = next(c["id"] for c in components if c["name"] == "active-directory")
        print("Active Directory connection: created")

    status, reply = call("POST", f"/admin/realms/{REALM}/testLDAPConnection", token, {
        "action": "testAuthentication", "connectionUrl": config["connectionUrl"][0],
        "bindDn": config["bindDn"][0], "bindCredential": ENV["AD_READONLY_PASSWORD"],
        "useTruststoreSpi": "always", "authType": "simple", "componentId": component_id})
    print(f"encrypted LDAP login from Keycloak to DC01: {'works' if status == 204 else f'FAILED (HTTP {status}) {reply}'}")
    if status != 204:
        sys.exit(1)

    status, reply = call("POST", f"/admin/realms/{REALM}/user-storage/{component_id}/sync?action=triggerFullSync", token)
    print(f"people read from Active Directory: {reply}")
    status, count = call("GET", f"/admin/realms/{REALM}/users/count", token)
    status, users = call("GET", f"/admin/realms/{REALM}/users?max=50", token)
    print(f"users known to Keycloak: {count}: {sorted(u['username'] for u in users)[:14]}")
    status, mappers = call("GET", f"/admin/realms/{REALM}/components?parent={component_id}", token)
    print("attribute rules in place:", sorted(m["name"] for m in mappers))


if __name__ == "__main__":
    main()
