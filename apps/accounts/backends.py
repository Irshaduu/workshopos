"""The one way to sign in (ADR-0025, ADR-0027).

It is the only backend in AUTHENTICATION_BACKENDS, so every way in comes
through it: our sign-in page, the Django admin's sign-in page, and the tests.
"""

from asgiref.sync import sync_to_async
from django.contrib.auth.backends import ModelBackend
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import User
from apps.accounts.roles import permissions_of
from apps.accounts.selectors import (
    account_by_username,
    membership_of,
    minutes_locked,
    signs_in_by_email,
)
from apps.accounts.services import (
    check_device_code,
    check_sign_in_code,
    clear_wrong_passwords,
    count_wrong_password,
)


class SignInBackend(ModelBackend):
    """Django's own backend, with its sign-in check and its permissions replaced.

    Three ways in: an owner's emailed code (SIGN-3), a device code that an owner
    made, for every other login (SIGN-6), and a username and a password, for
    platform staff only, at the Django admin's page (SIGN-35). A backend can only
    say yes or no, never why.

    A code that lets someone in is handed back beside the account, as Django puts
    the backend beside it (user.backend), so the sign-in can keep how this device
    got in (ADR-0027).

    has_perm and perms in templates stay Django's own; only the permissions
    they read change: a workshop member's come from the list in the code
    (ADR-0026).
    """

    def get_all_permissions(self, user_obj, obj=None):
        """A member's permissions come from the list, for their role (ADR-0026).

        Platform staff keep Django's own, from the database, for the admin; a
        member never gets those, so the two kinds never mix. A turned-off
        account has none. The role is read once per request (ROLE-11).
        """
        if not user_obj.is_active or user_obj.is_anonymous or obj is not None:
            return set()
        if user_obj.is_platform_staff:
            return super().get_all_permissions(user_obj, obj)
        membership = membership_of(user_obj)
        return permissions_of(membership.role) if membership else set()

    async def aget_all_permissions(self, user_obj, obj=None):
        return await sync_to_async(self.get_all_permissions)(user_obj, obj)

    # Every typed code and password is hidden from error reports, here and in what
    # this calls (SIGN-60). The codes come under names with "secret" in them, which
    # Django masks when it tells user_login_failed's receivers about a failed try.
    @sensitive_variables()
    def authenticate(
        self,
        request,
        username=None,
        password=None,
        sign_in_code_id=None,
        code_secret=None,
        device_code_secret=None,
        **kwargs,
    ):
        if device_code_secret is not None:
            return self._with_device_code(device_code_secret)
        if sign_in_code_id is not None and code_secret is not None:
            return self._with_code(sign_in_code_id, code_secret)
        if username is not None and password is not None:
            return self._with_password(username, password)
        return None

    @sensitive_variables()
    async def aauthenticate(self, request, **credentials):
        # Django's async sign-in goes through the same check, never around it.
        return await sync_to_async(self.authenticate)(request, **credentials)

    def _with_code(self, sign_in_code_id, code):
        """The code the browser holds, for a login that signs in by email (SIGN-3, SIGN-16)."""
        record = check_sign_in_code(sign_in_code_id, code)
        if record is None or not signs_in_by_email(membership_of(record.user)):
            return None
        return self._let_in(record)

    def _with_device_code(self, code):
        """A device code that an owner made for a login (SIGN-6, SIGN-53)."""
        record = check_device_code(code)
        return None if record is None else self._let_in(record)

    def _let_in(self, record):
        """The code's account, with the code beside it; None when it is turned off."""
        account = record.user
        if not self.user_can_authenticate(account):
            return None
        account.sign_in_code = record
        return account

    def _with_password(self, username, password):
        account = account_by_username(username)
        # Only platform staff have a password (ADR-0027). Any other username finds
        # no one, and the try is not counted (SIGN-5).
        if account is not None and not account.is_platform_staff:
            account = None
        if account is None:
            # The password hasher runs anyway, so the answer takes as long as
            # a real check and never tells which usernames exist (SIGN-11).
            User().set_password(password)
            return None
        # Refused even with the right password, and not counted, so the lock
        # never grows longer (SIGN-32). The hasher still runs, so a locked
        # account answers as slowly as any other, and the time never tells
        # which usernames exist (SIGN-11, SIGN-33).
        if minutes_locked(account):
            User().set_password(password)
            return None
        if not account.check_password(password):
            count_wrong_password(account)
            return None
        clear_wrong_passwords(account)
        return account if self.user_can_authenticate(account) else None
