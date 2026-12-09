"""The directory of user accounts, as the IT agent sees it.

`SimDirectory` is a stand-in kept in the lab database. It is used by the
tests, by the weekly 50-ticket test, and by the live lab only until the Windows
domain controller exists. The Active Directory version will offer exactly the
same five operations and nothing more.
"""
from __future__ import annotations

KIND = "stand-in"


class SimDirectory:
    kind = KIND

    def __init__(self, store, table: str = "lab.dir_users"):
        self.store, self.table = store, table

    def get(self, username: str) -> dict | None:
        return self.store.one(f"SELECT * FROM {self.table} WHERE username = %s", (username.lower(),))

    def reset_password(self, username: str) -> str:
        # No password is generated or stored here: the stand-in only records the state change.
        self._update(username, "must_change_password = true, locked = false, password_set_at = now()")
        return "temporary password set; must be changed at next login"

    def unlock_account(self, username: str) -> str:
        self._update(username, "locked = false")
        return "account unlocked"

    def add_to_group(self, username: str, group: str) -> str:
        user = self.get(username)
        if user is None:
            raise LookupError(f"no account '{username}'")
        if group in user["groups"]:
            return f"already a member of {group}"
        self.store.run(f"UPDATE {self.table} SET groups = array_append(groups, %s) WHERE username = %s",
                       (group, username.lower()))
        return f"added to {group}"

    def create_user(self, username: str, department: str, groups: list[str]) -> str:
        self.store.run(
            f"""INSERT INTO {self.table} (username, department, groups, must_change_password)
                VALUES (%s, %s, %s, true) ON CONFLICT (username) DO NOTHING""",
            (username.lower(), department, groups))
        return "account created"

    def disable_user(self, username: str) -> str:
        self._update(username, "enabled = false, groups = '{}'")
        return "account disabled and removed from all groups"

    # Used by the simulator to make things go wrong, never by the IT agent.
    def lock(self, username: str) -> None:
        self._update(username, "locked = true")

    def _update(self, username: str, assignments: str) -> None:
        changed = self.store.value(
            f"UPDATE {self.table} SET {assignments} WHERE username = %s RETURNING username",
            (username.lower(),))
        if changed is None:
            raise LookupError(f"no account '{username}'")
