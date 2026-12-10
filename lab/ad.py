"""Active Directory as the lab's directory, over encrypted LDAP (LDAPS).

Offers the same operations as directory.SimDirectory. It logs in as the
service account svc-itagent, whose rights in the domain are delegated on three
OUs only, so Windows itself refuses anything outside what these methods do.
"""
from __future__ import annotations

import os
import secrets
import ssl
import time
import string
from datetime import datetime, timezone

from ldap3 import ALL_ATTRIBUTES, BASE, MODIFY_ADD, MODIFY_DELETE, MODIFY_REPLACE, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPBindError, LDAPEntryAlreadyExistsResult, LDAPException
from ldap3.utils.conv import escape_filter_chars

KIND = "active-directory"
ACCOUNT_DISABLED = 0x0002
NORMAL_ACCOUNT = 0x0200
LOCKED_OUT = 0x0010          # bit in msDS-User-Account-Control-Computed
IN_CHAIN = "1.2.840.113556.1.4.1941"   # "is a member, directly or through nested groups"


def _filetime(moment: datetime) -> int:
    """Windows counts time in 100-nanosecond steps from the year 1601."""
    return int((moment.timestamp() + 11644473600) * 10_000_000)


def _expired(value) -> bool:
    """True if an accountExpires value lies in the past. Zero and the maximum both mean "never"."""
    if value is None:
        return False
    if isinstance(value, datetime):
        return 1602 < value.year < 9000 and value < datetime.now(timezone.utc)
    try:
        number = int(value)
    except (TypeError, ValueError):
        return False
    return 0 < number < 9_000_000_000_000_000_000 and number < _filetime(datetime.now(timezone.utc))


def random_password(length: int = 24) -> str:
    alphabet = string.ascii_letters + string.digits
    return "Aa1!" + "".join(secrets.choice(alphabet) for _ in range(length))


class AdDirectory:
    kind = KIND

    def __init__(self, host: str | None = None, user: str | None = None, password: str | None = None,
                 ca_file: str | None = None, server_name: str = "dc01.corp.madebymam.com",
                 base: str = "DC=corp,DC=madebymam,DC=com"):
        self.host = host or os.environ["AD_HOST"]
        self.user = user or os.environ.get("AD_USER", "svc-itagent@corp.madebymam.com")
        self.password = password or os.environ["AD_SERVICE_ACCOUNT_PASSWORD"]
        self.base = base
        self.root = f"OU=Madebymam,{base}"
        # The server must present the certificate we were given a copy of. It is
        # reached by its tunnel address, so its real name is checked explicitly.
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=ca_file or os.environ["AD_CA_FILE"],
                  valid_names=[server_name, server_name.split(".")[0]])
        self.server = Server(self.host, port=636, use_ssl=True, tls=tls, connect_timeout=10)
        self._conn: Connection | None = None
        self._used = 0.0

    # -- connection -------------------------------------------------------------
    def _c(self) -> Connection:
        # A connection left idle is dropped by the server or the tunnel without
        # this side noticing, and every later call then fails. So a connection
        # that has rested for more than a few seconds is replaced, not trusted.
        now = time.monotonic()
        stale = now - self._used > 20
        if self._conn is None or self._conn.closed or not self._conn.bound or stale:
            if self._conn is not None:
                try:
                    self._conn.unbind()
                except Exception:
                    pass
            self._conn = Connection(self.server, user=self.user, password=self.password,
                                    auto_bind=True, raise_exceptions=True, receive_timeout=20)
        self._used = now
        return self._conn

    def _find(self, username: str, attributes=None) -> dict | None:
        conn = self._c()
        conn.search(self.root, f"(&(objectClass=user)(sAMAccountName={escape_filter_chars(username)}))",
                    SUBTREE, attributes=attributes or ["distinguishedName"])
        return conn.entries[0].entry_attributes_as_dict | {"dn": conn.entries[0].entry_dn} if conn.entries else None

    def _dn(self, username: str) -> str:
        found = self._find(username)
        if found is None:
            raise LookupError(f"no account '{username}'")
        return found["dn"]

    def _group_dn(self, group: str) -> str:
        conn = self._c()
        conn.search(f"OU=Grupper,{self.root}", f"(&(objectClass=group)(cn={escape_filter_chars(group)}))", SUBTREE)
        if not conn.entries:
            raise LookupError(f"no group '{group}'")
        return conn.entries[0].entry_dn

    def _groups_of(self, user_dn: str) -> list[str]:
        """Every group the person is in, including through nested groups."""
        conn = self._c()
        conn.search(f"OU=Grupper,{self.root}",
                    f"(&(objectClass=group)(member:{IN_CHAIN}:={escape_filter_chars(user_dn)}))",
                    SUBTREE, attributes=["cn"])
        return sorted(str(entry.cn) for entry in conn.entries)

    # -- what the IT agent may read -------------------------------------------------
    def get(self, username: str) -> dict | None:
        found = self._find(username, ["department", "userAccountControl", "pwdLastSet", "accountExpires",
                                      "msDS-User-Account-Control-Computed"])
        if found is None:
            return None

        def first(name, default=None):
            value = found.get(name)
            return (value[0] if isinstance(value, list) and value else value) or default

        control = int(first("userAccountControl", 0))
        computed = int(first("msDS-User-Account-Control-Computed", 0))
        changed = first("pwdLastSet")
        return {
            "username": username.lower(),
            "department": first("department", "okänd"),
            # Shut out either way: disabled by an administrator, or expired by offboarding.
            "enabled": not control & ACCOUNT_DISABLED and not _expired(first("accountExpires")),
            "locked": bool(computed & LOCKED_OUT),
            # Active Directory shows "must change at next logon" as a password date of zero (year 1601).
            "must_change_password": changed is None or getattr(changed, "year", 1601) <= 1601,
            "groups": self._groups_of(found["dn"]),
        }

    # -- the five operations -------------------------------------------------------------
    def reset_password(self, username: str) -> str:
        dn = self._dn(username)
        conn = self._c()
        # The temporary password is random and is not kept anywhere by the lab.
        conn.extend.microsoft.modify_password(dn, random_password())
        conn.modify(dn, {"pwdLastSet": [(MODIFY_REPLACE, [0])], "lockoutTime": [(MODIFY_REPLACE, [0])]})
        return "temporary password set; must be changed at next login"

    def unlock_account(self, username: str) -> str:
        self._c().modify(self._dn(username), {"lockoutTime": [(MODIFY_REPLACE, [0])]})
        return "account unlocked"

    def add_to_group(self, username: str, group: str) -> str:
        dn = self._dn(username)
        if group in self._groups_of(dn):
            return f"already a member of {group}"
        self._c().modify(self._group_dn(group), {"member": [(MODIFY_ADD, [dn])]})
        return f"added to {group}"

    def create_user(self, username: str, department: str, groups: list[str]) -> str:
        if self._find(username) is None:
            name = " ".join(part.capitalize() for part in username.split("."))
            dn = f"CN={name},OU={department},OU=Anvandare,{self.root}"
            # Everything is set in the one "add": name, department, a random password
            # nobody knows, enabled, and "must change password at next logon". The
            # service account therefore needs no right to edit accounts afterwards.
            self._c().add(dn, ["top", "person", "organizationalPerson", "user"], {
                "sAMAccountName": username, "userPrincipalName": f"{username}@corp.madebymam.com",
                "displayName": name, "givenName": name.split(" ")[0], "sn": name.split(" ")[-1],
                "department": department, "company": "Madebymam Handel AB (fiktivt)",
                "mail": f"{username}@madebymam.example",   # a reserved example domain: goes nowhere
                "unicodePwd": f'"{random_password()}"'.encode("utf-16-le"),
                "userAccountControl": NORMAL_ACCOUNT, "pwdLastSet": 0})
        # People go into their department's role group; the resource groups follow from that.
        self.add_to_group(username, f"Roll-{department}")
        return "account created"

    def disable_user(self, username: str) -> str:
        dn = self._dn(username)
        conn = self._c()
        found = self._find(username, ["memberOf"])
        # Shut the account out by making it expire now.
        conn.modify(dn, {"accountExpires": [(MODIFY_REPLACE, [_filetime(datetime.now(timezone.utc))])]})
        for group_dn in found.get("memberOf") or []:
            if group_dn.lower().endswith(f"ou=grupper,{self.root}".lower()):
                conn.modify(group_dn, {"member": [(MODIFY_DELETE, [dn])]})
        # Leavers are kept, shut out, in their own OU instead of being deleted.
        conn.modify_dn(dn, dn.split(",", 1)[0], new_superior=f"OU=Avslutade,{self.root}")
        return "account expired, removed from all groups and moved to Avslutade"

    # -- used by the simulator only ----------------------------------------------------------
    def lock(self, username: str) -> None:
        """Lock the account the way it happens for real: by getting the password wrong too often."""
        for _ in range(7):
            try:
                Connection(self.server, user=f"{username}@corp.madebymam.com",
                           password=random_password(), auto_bind=True, receive_timeout=10).unbind()
            except LDAPBindError:
                continue
            except LDAPException:
                break
