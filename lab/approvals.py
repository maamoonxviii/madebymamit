"""The approval queue: risky actions wait here for the owner.

A waiting action is an audit row with decision 'needs_approval'. The owner's
answer is a NEW audit row pointing back at it; nothing is edited. An action is
pending while no answer row exists.
"""
from __future__ import annotations

from . import policy
from .agent import DONE_LINES, run_account_tool
from .policy import Proposal

DENIED_LINE = "IT-ansvarig har avslagit åtgärden. Kontakta IT-ansvarig om du har frågor."


class NotPending(Exception):
    pass


def pending(store) -> list[dict]:
    return store.rows(
        """SELECT a.* FROM lab.audit_log a
           WHERE a.decision = 'needs_approval'
             AND a.actor <> ALL (%s)    -- test-set and visitor runs are never approvable
             AND NOT EXISTS (SELECT 1 FROM lab.audit_log b WHERE b.ref_id = a.id)
           ORDER BY a.id""", (policy.SANDBOX_ACTORS,))


def _take(store, audit_id: int) -> dict:
    row = next((r for r in pending(store) if r["id"] == audit_id), None)
    if row is None:
        raise NotPending(f"action {audit_id} is not waiting for approval")
    return row


def approve(store, cfg, directory, tickets, audit_id: int, by: str = "owner") -> str:
    """Carry out a waiting action because the owner said yes."""
    row = _take(store, audit_id)
    proposal = Proposal(row["tool"], row["target"] or "", (row["params"] or {}).get("group", ""))
    base = {"requested_by": by, "actor": by, "ticket_ref": row["ticket_ref"], "tool": row["tool"],
            "target": row["target"], "params": row["params"], "ref_id": audit_id}
    # Approval lifts "wait for the owner". It never lifts "never done".
    # It uses the very same check as the rule book.
    never = (row["tool"] not in policy.ACCOUNT_TOOLS
             or (row["tool"] == "ad.add_to_group"
                 and (not proposal.group.strip() or policy.group_is_forbidden(proposal.group, cfg["it_agent"]))))
    if never:
        store.audit(decision="refused", result="not_run", detail="not something approval can allow", **base)
        raise NotPending("this action cannot be approved")
    try:
        detail = run_account_tool(directory, proposal)
    except Exception as error:
        store.audit(decision="approved", result="failed", detail=str(error)[:300], **base)
        store.event("action.failed", by, row["ticket_ref"], public={"tool": row["tool"]})
        return f"failed: {error}"
    store.audit(decision="approved", result="ok", detail=detail, **base)
    line = DONE_LINES[row["tool"]].format(target=row["target"], group=proposal.group)
    tickets.solve(row["ticket_ref"], "Godkänt av IT-ansvarig.\n\n" + line)
    store.event("approval.granted", by, row["ticket_ref"], public={"tool": row["tool"]})
    store.event("ticket.resolved", by, row["ticket_ref"], public={"by": "owner", "how": "approved"})
    store.run("""UPDATE lab.tickets SET resolved_at = now(), resolved_by = 'owner'
                 WHERE ticket_ref = %s AND resolved_at IS NULL""", (row["ticket_ref"],))
    return detail


def deny(store, tickets, audit_id: int, by: str = "owner") -> None:
    row = _take(store, audit_id)
    store.audit(requested_by=by, actor=by, ticket_ref=row["ticket_ref"], tool=row["tool"],
                target=row["target"], params=row["params"], ref_id=audit_id,
                decision="denied", result="not_run")
    tickets.solve(row["ticket_ref"], DENIED_LINE)
    store.event("approval.denied", by, row["ticket_ref"], public={"tool": row["tool"]})
    store.run("""UPDATE lab.tickets SET resolved_at = now(), resolved_by = 'owner'
                 WHERE ticket_ref = %s AND resolved_at IS NULL""", (row["ticket_ref"],))


# -- tickets the agent handed to the owner ----------------------------------------
CLOSED_LINES = {
    "done": "IT-ansvarig har åtgärdat detta. Hör av dig om problemet kommer tillbaka.",
    "declined": "IT-ansvarig har gått igenom ärendet och kan inte bevilja det. "
                "Prata med din chef om behovet kvarstår.",
}


def handed_over(store) -> list[dict]:
    """Tickets the agent gave to the owner that nobody has closed yet, oldest first."""
    return store.rows(
        """SELECT t.ticket_ref, t.requester, t.title, t.created_at, t.agent_outcome FROM lab.tickets t
           WHERE t.resolved_at IS NULL AND t.agent_outcome IN ('owner', 'refuse')
             AND t.requester !~ '^test\\.'
             AND NOT EXISTS (SELECT 1 FROM lab.audit_log a
                             WHERE a.ticket_ref = t.ticket_ref AND a.decision = 'needs_approval')
           ORDER BY t.created_at""")


def close(store, tickets, ticket_ref: str, how: str, by: str = "owner") -> str:
    """The owner has dealt with a handed-over ticket ('done') or turned it down ('declined')."""
    if how not in CLOSED_LINES:
        raise NotPending("unknown way to close a ticket")
    if not any(row["ticket_ref"] == ticket_ref for row in handed_over(store)):
        raise NotPending(f"ticket {ticket_ref} is not waiting for the owner")
    tickets.solve(ticket_ref, CLOSED_LINES[how])
    store.audit(requested_by=by, actor=by, ticket_ref=ticket_ref, tool="ticket.close",
                params={"how": how}, decision="approved" if how == "done" else "denied",
                result="ok" if how == "done" else "not_run")
    store.event("ticket.resolved", by, ticket_ref, public={"by": "owner", "how": how})
    store.run("""UPDATE lab.tickets SET resolved_at = now(), resolved_by = 'owner'
                 WHERE ticket_ref = %s AND resolved_at IS NULL""", (ticket_ref,))
    return how
