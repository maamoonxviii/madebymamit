"""The only two things the lab's onboarding flow may do in Odoo.

The flow logs in with an account that has no rights of its own. These two
methods do the work on its behalf, and each one checks who is calling, which
login is being touched, and that the target is not a privileged account.
There is no way through here to change a password, a group or any other field.
"""
import re

from odoo import api, models
from odoo.exceptions import AccessError, UserError

STAFF_LOGIN = re.compile(r"^[a-z]+\.[a-z]+$")
GROUP = "lab_onboarding.group_integration"


class ResUsers(models.Model):
    _inherit = "res.users"

    def _lab_guard(self, login):
        if not self.env.user.has_group(GROUP):
            raise AccessError("Only the lab onboarding integration may do this.")
        if not isinstance(login, str) or not STAFF_LOGIN.match(login):
            raise UserError("Only staff logins of the form firstname.lastname are handled.")

    def _lab_is_privileged(self):
        self.ensure_one()
        return (self.id <= 2 or self.has_group("base.group_system") or self.has_group("base.group_erp_manager")
                or self.has_group(GROUP))

    @api.model
    def lab_ensure_user(self, login, name, email):
        """Create an internal user for a new employee. Returns [id, created]."""
        self._lab_guard(login)
        user = self.sudo().with_context(active_test=False).search([("login", "=", login)], limit=1)
        if user:
            if user._lab_is_privileged():
                raise AccessError("That login belongs to a privileged account.")
            if not user.active:
                raise UserError("archived: a user with this login was shut out on purpose; the owner must review it.")
            return [user.id, False]
        created = self.sudo().with_context(no_reset_password=True).create(
            {"name": str(name)[:120], "login": login, "email": str(email)[:120]})
        return [created.id, True]

    @api.model
    def lab_archive_user(self, login):
        """Archive a leaver's user. Returns True if something was archived."""
        self._lab_guard(login)
        user = self.sudo().search([("login", "=", login)], limit=1)
        if not user:
            return False
        if user._lab_is_privileged():
            raise AccessError("That login belongs to a privileged account.")
        user.active = False
        return True
