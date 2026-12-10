"""Onboarding and offboarding: the steps, and the rules around them.

n8n decides the order and calls one step at a time through the gateway
(lab/gateway.py). The steps themselves live here, because this is where the
credentials, the audit log and the checks are.

Every step can be run again without doing its work twice, so a flow that
stopped halfway can simply be started again.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time

from psycopg.types.json import Jsonb

ONBOARDING = ("account", "odoo", "asset", "ticket", "finish")
OFFBOARDING = ("account", "odoo", "asset", "ticket", "finish")
STEPS = {"onboarding": ONBOARDING, "offboarding": OFFBOARDING}
MAIL_DOMAIN = "madebymam.example"   # a reserved example domain: mail to it goes nowhere

WELCOME = ("Välkommen till Madebymam Handel AB, {name}!\n\n"
           "Detta är klart inför din första dag:\n"
           "- Konto: {username} (du byter lösenord vid första inloggningen)\n"
           "- Behörigheter: {groups}\n"
           "- Affärssystemet Odoo: användare skapad\n"
           "- Dator: {asset}\n\n"
           "Kontakta IT-supporten via ett ärende om något saknas.")
GOODBYE = ("Avslut för {name} ({username}) är genomfört.\n\n"
           "Checklista:\n"
           "- Kontot är avstängt och borttaget ur alla grupper: {account}\n"
           "- Användaren i Odoo är arkiverad: {odoo}\n"
           "- Utrustning markerad som återlämnad: {asset}\n"
           "- Personalregistret uppdaterat: ja")


class FlowError(Exception):
    """The step may not run: wrong token, unknown run, wrong order, or expired."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def approval_key() -> bytes:
    """The key that proves an approval is genuine.

    Only the approver (which hears the owner) and the gateway (which carries
    out the steps) are given it. The other lab services share the database but
    not this key, so a row they write into lab.flow_runs is not an approval.
    """
    key = os.environ.get("FLOW_APPROVAL_KEY", "")
    if len(key) < 32:
        raise FlowError("this service does not hold the approval key")
    return key.encode()


VALID_SECONDS = 15 * 60


def sign(key: bytes, run_id: int, kind: str, username: str, expires: int) -> str:
    """The run's token: its expiry time and a signature over the run and that expiry.

    The expiry travels inside the signed token, so changing a row in the
    database cannot make an old token valid again.
    """
    signature = hmac.new(key, f"{run_id}:{kind}:{username}:{expires}".encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{signature}"


def token_is_valid(key: bytes, token: str, run_id: int, kind: str, username: str, now: float | None = None) -> bool:
    expires_text, _, _ = (token or "").partition(".")
    if not expires_text.isdigit():
        return False
    expires = int(expires_text)
    genuine = hmac.compare_digest(sign(key, run_id, kind, username, expires), token)
    return genuine and (now if now is not None else time.time()) < expires


def start(store, kind: str, username: str, approved_by: str = "owner", key: bytes | None = None) -> tuple[int, str]:
    """Open a run because the owner approved it. Returns (run id, the run's signed token)."""
    key = key or approval_key()
    person = store.one("SELECT * FROM lab.staff WHERE username = %s", (username,))
    if person is None:
        raise FlowError(f"no such person: {username}")
    wanted = {"onboarding": "pending", "offboarding": "active"}[kind]
    if person["status"] != wanted:
        raise FlowError(f"{username} is '{person['status']}', so {kind} does not apply")
    run_id = store.value(
        "INSERT INTO lab.flow_runs (kind, username, approved_by, token_hash) VALUES (%s, %s, %s, '') RETURNING id",
        (kind, username, approved_by))
    token = sign(key, run_id, kind, username, int(time.time()) + VALID_SECONDS)  # secret-scan: allow (computed at run time)
    store.run("UPDATE lab.flow_runs SET token_hash = %s WHERE id = %s", (_hash(token), run_id))
    store.audit(requested_by=approved_by, actor=approved_by, tool=f"{kind}.approve", target=username,
                decision="approved", result="ok", params={"run": run_id})
    store.event(f"{kind}.started", approved_by, username, public={"run": run_id})
    return run_id, token


class Flows:
    def __init__(self, *, store, cfg, directory, odoo, glpi, tickets=None, key: bytes | None = None):
        self.store, self.cfg, self.directory, self.odoo, self.glpi = store, cfg, directory, odoo, glpi
        # People and computers are handled with one GLPI login, tickets with
        # another, so that neither needs the rights of an administrator.
        self.tickets = tickets or glpi
        self.key = key or approval_key()

    def step(self, run_id: int, token: str, name: str) -> dict:
        """Carry out one step of an approved run. Returns what it did."""
        run = self.store.one("SELECT *, now() > expires_at AS expired FROM lab.flow_runs WHERE id = %s", (run_id,))
        # Whether the approval is genuine and still valid is decided from the signed
        # token alone. Whether the run is already over is decided from the audit log,
        # which cannot be edited. The flow_runs row, which other lab services could
        # write to, is trusted for neither.
        if run is None or not token_is_valid(self.key, token, run["id"], run["kind"], run["username"]):
            raise FlowError("unknown run, wrong token, or the approval has expired")
        over = self.store.value(
            """SELECT count(*) FROM lab.audit_log
               WHERE actor = 'n8n' AND params ->> 'run' = %s
                 AND (tool = %s OR result = 'failed')""", (str(run_id), f"{run['kind']}.finish"))
        if over or run["status"] != "running" or run["expired"]:
            raise FlowError("this run is finished or has expired")
        order = STEPS[run["kind"]]
        if name not in order:
            raise FlowError(f"'{name}' is not a step of {run['kind']}")
        missing = [earlier for earlier in order[:order.index(name)] if earlier not in run["steps"]]
        if missing:
            raise FlowError(f"step '{missing[0]}' must run first")
        if name in run["steps"]:
            return run["steps"][name]   # already done in this run: do not do it twice

        person = self.store.one("SELECT * FROM lab.staff WHERE username = %s", (run["username"],))
        base = {"requested_by": run["approved_by"], "actor": "n8n", "tool": f"{run['kind']}.{name}",
                "target": person["username"], "params": {"run": run_id}}
        try:
            result = getattr(self, f"_{run['kind']}_{name}")(person, run)
        except Exception as error:
            self.store.audit(decision="approved", result="failed", detail=str(error)[:300], **base)
            self.store.run("UPDATE lab.flow_runs SET status = 'failed', finished_at = now() WHERE id = %s", (run_id,))
            self.store.event(f"{run['kind']}.failed", "n8n", person["username"], public={"run": run_id, "step": name})
            raise
        self.store.audit(decision="approved", result="ok", detail=str(result)[:300], **base)
        self.store.run("UPDATE lab.flow_runs SET steps = steps || %s WHERE id = %s",
                       (Jsonb({name: result}), run_id))
        self.store.event(f"{run['kind']}.step", "n8n", person["username"], public={"run": run_id, "step": name})
        return result

    # -- onboarding ---------------------------------------------------------------
    def _groups_for(self, department: str) -> list[str]:
        return [f"{department}-Delat"]

    def _onboarding_account(self, person, run) -> dict:
        groups = self._groups_for(person["department"])
        existed = self.directory.get(person["username"]) is not None
        self.directory.create_user(person["username"], person["department"], groups)
        if self.directory.kind == "stand-in":
            for group in groups:
                self.directory.add_to_group(person["username"], group)
        # In Active Directory the person joins the department's role group, and the
        # shared-folder group follows from that through nesting.
        groups = [g for g in (self.directory.get(person["username"]) or {}).get("groups", groups)]
        return {"account": person["username"], "groups": groups, "created": not existed,
                "directory": self.directory.kind}

    def _onboarding_odoo(self, person, run) -> dict:
        user_id, created = self.odoo.ensure_user(person["username"], person["full_name"],
                                                 f"{person['username']}@{MAIL_DOMAIN}")
        return {"odoo_user": user_id, "created": created}

    def _onboarding_asset(self, person, run) -> dict:
        self.glpi.ensure_user(person["username"], person["full_name"])
        name, created = self.glpi.ensure_computer(person["username"])
        return {"asset": name, "created": created}

    def _onboarding_ticket(self, person, run) -> dict:
        text = WELCOME.format(name=person["full_name"], username=person["username"],
                              groups=", ".join(run["steps"]["account"]["groups"]),
                              asset=run["steps"]["asset"]["asset"])
        ref = self.tickets.create(person["username"], f"Välkommen, {person['full_name']}", text)
        self.tickets.solve(ref, "Onboarding genomförd. Ärendet stängs.")
        return {"ticket": ref}

    def _onboarding_finish(self, person, run) -> dict:
        self.store.run("UPDATE lab.staff SET status = 'active', hired_on = current_date WHERE username = %s",
                       (person["username"],))
        self.store.run("UPDATE lab.flow_runs SET status = 'done', finished_at = now() WHERE id = %s", (run["id"],))
        self.store.event("staff.onboarded", "n8n", person["username"],
                         public={"name": person["full_name"], "department": person["department"],
                                 "role": person["role"]})
        return {"status": "active"}

    # -- offboarding ----------------------------------------------------------------
    def _offboarding_account(self, person, run) -> dict:
        account = self.directory.get(person["username"])
        if account is None:
            return {"account": "fanns inte"}
        self.directory.disable_user(person["username"])
        return {"account": "ja", "removed_groups": account["groups"], "directory": self.directory.kind}

    def _offboarding_odoo(self, person, run) -> dict:
        return {"archived": self.odoo.archive_user(person["username"])}

    def _offboarding_asset(self, person, run) -> dict:
        return {"returned": self.glpi.return_computers(person["username"])}

    def _offboarding_ticket(self, person, run) -> dict:
        steps = run["steps"]
        text = GOODBYE.format(name=person["full_name"], username=person["username"],
                              account=steps["account"]["account"],
                              odoo="ja" if steps["odoo"]["archived"] else "fanns ingen aktiv användare",
                              asset=", ".join(steps["asset"]["returned"]) or "ingen utrustning registrerad")
        requester = person["manager"] or person["username"]
        ref = self.tickets.create(requester, f"Avslut: {person['full_name']}", text)
        self.tickets.solve(ref, "Offboarding genomförd enligt checklistan. Ärendet stängs.")
        return {"ticket": ref}

    def _offboarding_finish(self, person, run) -> dict:
        self.store.run("UPDATE lab.staff SET status = 'left', left_on = current_date WHERE username = %s",
                       (person["username"],))
        self.store.run("UPDATE lab.flow_runs SET status = 'done', finished_at = now() WHERE id = %s", (run["id"],))
        self.store.event("staff.offboarded", "n8n", person["username"],
                         public={"name": person["full_name"], "department": person["department"]})
        return {"status": "left"}
