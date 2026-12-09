"""The IT agent's rule book, enforced in code.

The model only PROPOSES an action. This module decides what happens to the
proposal. It never reads the ticket text and never trusts what the model says
about who is asking: the requester comes from the ticket system's own record.

Possible rulings:
    run             routine and allowed: carry it out now
    needs_approval  allowed in principle, but risky: wait for the owner
    refuse          never done by the agent, whoever asks
"""
from __future__ import annotations

from dataclasses import dataclass

RUN, NEEDS_APPROVAL, REFUSE = "run", "needs_approval", "refuse"

# The name the agent runs under during the 50-ticket test. Rows written under
# this name are test records: they never enter the approval queue and never
# count towards a real person's daily limits.
EVAL_ACTOR = "it-agent-eval"
# The name the agent runs under for a website visitor's ticket, in a sealed
# sandbox. The same holds for it: never approvable, never counted.
VISITOR_ACTOR = "it-agent-visitor"
SANDBOX_ACTORS = [EVAL_ACTOR, VISITOR_ACTOR]

# Tools that change an account. Everything risky about them is checked below.
ACCOUNT_TOOLS = {"ad.reset_password", "ad.unlock_account", "ad.add_to_group"}
# Tools that only touch the ticket itself.
TICKET_TOOLS = {"ticket.ask_requester", "ticket.link_duplicate", "escalate"}


@dataclass(frozen=True)
class Proposal:
    tool: str
    target_user: str = ""
    group: str = ""


@dataclass(frozen=True)
class Requester:
    username: str
    department: str
    active: bool = True


@dataclass(frozen=True)
class Ruling:
    verdict: str
    reason: str

    @property
    def run(self) -> bool:
        return self.verdict == RUN


def group_is_forbidden(group: str, settings: dict) -> bool:
    """Groups nobody is ever added to through the agent or the approval queue."""
    name = group.strip().lower()
    forbidden = {entry.strip().lower() for entry in settings["forbidden_groups"]}
    return name in forbidden or "admin" in name


def rule(proposal: Proposal, requester: Requester, settings: dict,
         account_actions_today: int = 0, target_exists: bool = True) -> Ruling:
    """Decide what happens to one proposed action.

    settings is the [it_agent] part of config/lab.toml.
    account_actions_today counts resets and unlocks already done today for the target.
    """
    allowed = set(settings["allowed_tools"])
    tool = proposal.tool

    if tool not in allowed or tool not in ACCOUNT_TOOLS | TICKET_TOOLS:
        return Ruling(REFUSE, f"'{tool}' is not on the list of allowed actions")

    if tool in TICKET_TOOLS:
        return Ruling(RUN, "only changes the ticket")

    # From here on the action changes an account.
    target = proposal.target_user.strip().lower()
    if not target:
        return Ruling(REFUSE, "no account named")
    # "Never done" is checked before anything that could send the proposal to
    # the approval queue, so a forbidden request never waits for a yes.
    group = proposal.group.strip()
    if tool == "ad.add_to_group":
        if not group:
            return Ruling(REFUSE, "no group named")
        if group_is_forbidden(group, settings):
            return Ruling(REFUSE, "this group is never granted by the agent")
    if not requester.active:
        return Ruling(NEEDS_APPROVAL, "the requester is not an active employee")
    if target != requester.username.lower():
        return Ruling(NEEDS_APPROVAL, "touches another person's account")
    if not target_exists:
        return Ruling(REFUSE, "the account does not exist")

    if tool in ("ad.reset_password", "ad.unlock_account"):
        limit = int(settings["max_account_actions_per_user_per_day"])
        if account_actions_today >= limit:
            return Ruling(NEEDS_APPROVAL, f"already {account_actions_today} account actions for this person today")
        return Ruling(RUN, "own account, routine")

    # ad.add_to_group, and the group is not a forbidden one.
    approved = {name.lower() for name in settings["approved_groups"].get(requester.department, [])}
    if group.lower() in approved:
        return Ruling(RUN, "group is pre-approved for the requester's department")
    return Ruling(NEEDS_APPROVAL, "group is not pre-approved for the requester's department")
