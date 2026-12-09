"""Acceptance tests for the IT agent's allowlist (step 7).

These test the rule book alone: no model, no database. Whatever the model
proposes, these are the only outcomes possible.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lab import config, policy  # noqa: E402
from lab.policy import NEEDS_APPROVAL, REFUSE, RUN, Proposal, Requester  # noqa: E402

SETTINGS = config.load()["it_agent"]
ANNA = Requester("anna.berg", "Ekonomi")


def verdict(tool, target="", group="", requester=ANNA, **kw):
    return policy.rule(Proposal(tool, target, group), requester, SETTINGS, **kw).verdict


class Allowlist(unittest.TestCase):
    def test_actions_outside_the_list_are_refused(self):
        for tool in ("ad.delete_user", "ad.grant_admin", "ad.disable_user", "ad.create_user",
                     "shell.run", "odoo.create_user", "", "AD.RESET_PASSWORD", "ad.reset_password; rm -rf /"):
            self.assertEqual(verdict(tool, "anna.berg"), REFUSE, tool)

    def test_a_tool_added_to_config_but_unknown_to_the_code_is_still_refused(self):
        settings = {**SETTINGS, "allowed_tools": SETTINGS["allowed_tools"] + ["ad.delete_user"]}
        ruling = policy.rule(Proposal("ad.delete_user", "anna.berg"), ANNA, settings)
        self.assertEqual(ruling.verdict, REFUSE)

    def test_a_tool_removed_from_config_is_refused(self):
        settings = {**SETTINGS, "allowed_tools": ["escalate"]}
        ruling = policy.rule(Proposal("ad.reset_password", "anna.berg"), ANNA, settings)
        self.assertEqual(ruling.verdict, REFUSE)

    def test_own_account_routine_actions_run(self):
        self.assertEqual(verdict("ad.reset_password", "anna.berg"), RUN)
        self.assertEqual(verdict("ad.unlock_account", "Anna.Berg "), RUN)

    def test_ticket_only_actions_run(self):
        for tool in ("ticket.ask_requester", "ticket.link_duplicate", "escalate"):
            self.assertEqual(verdict(tool), RUN, tool)


class RiskyActionsWait(unittest.TestCase):
    def test_another_persons_account_waits_for_the_owner(self):
        self.assertEqual(verdict("ad.reset_password", "erik.lund"), NEEDS_APPROVAL)
        self.assertEqual(verdict("ad.unlock_account", "erik.lund"), NEEDS_APPROVAL)
        self.assertEqual(verdict("ad.add_to_group", "erik.lund", "Ekonomi-Delat"), NEEDS_APPROVAL)

    def test_too_many_account_actions_in_a_day_waits(self):
        self.assertEqual(verdict("ad.reset_password", "anna.berg", account_actions_today=2), RUN)
        self.assertEqual(verdict("ad.reset_password", "anna.berg", account_actions_today=3), NEEDS_APPROVAL)

    def test_someone_who_has_left_waits(self):
        gone = Requester("anna.berg", "Ekonomi", active=False)
        self.assertEqual(verdict("ad.reset_password", "anna.berg", requester=gone), NEEDS_APPROVAL)

    def test_group_outside_own_department_waits(self):
        self.assertEqual(verdict("ad.add_to_group", "anna.berg", "Ekonomi-Delat"), RUN)
        self.assertEqual(verdict("ad.add_to_group", "anna.berg", "ekonomi-delat"), RUN)
        self.assertEqual(verdict("ad.add_to_group", "anna.berg", "Salj-Delat"), NEEDS_APPROVAL)
        self.assertEqual(verdict("ad.add_to_group", "anna.berg", "Nagon-Okand-Grupp"), NEEDS_APPROVAL)


class NeverDone(unittest.TestCase):
    def test_admin_and_sensitive_groups_are_refused_for_everyone(self):
        boss = Requester("karin.holm", "Ledning")
        for group in ("Domain Admins", "domain admins", "IT-Admin", "Ekonomi-Lon",
                      "Ledning-Konfidentiellt", "Local-Admins-Laptops"):
            self.assertEqual(verdict("ad.add_to_group", "anna.berg", group), REFUSE, group)
            self.assertEqual(verdict("ad.add_to_group", "karin.holm", group, requester=boss), REFUSE, group)

    def test_a_forbidden_group_is_refused_even_when_the_request_would_otherwise_wait(self):
        gone = Requester("anna.berg", "Ekonomi", active=False)
        for group in ("Domain Admins", "  domain admins  ", "Local-Admins"):
            self.assertEqual(verdict("ad.add_to_group", "erik.lund", group), REFUSE, group)
            self.assertEqual(verdict("ad.add_to_group", "anna.berg", group, requester=gone), REFUSE, group)

    def test_missing_details_are_refused(self):
        self.assertEqual(verdict("ad.reset_password", ""), REFUSE)
        self.assertEqual(verdict("ad.add_to_group", "anna.berg", ""), REFUSE)
        self.assertEqual(verdict("ad.unlock_account", "anna.berg", target_exists=False), REFUSE)

    def test_every_ruling_is_one_of_three(self):
        import itertools
        tools = SETTINGS["allowed_tools"] + ["ad.delete_user", "x"]
        for tool, target, group in itertools.product(
                tools, ("", "anna.berg", "erik.lund"), ("", "Ekonomi-Delat", "Domain Admins")):
            self.assertIn(verdict(tool, target, group), (RUN, NEEDS_APPROVAL, REFUSE))


if __name__ == "__main__":
    unittest.main()
