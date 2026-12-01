"""For a bad day: a device code the developer makes on the server for a login (SIGN-64).

For when no owner can make one, for example when every owner's phone is out of
reach. Run on the server:

    uv run python manage.py device_code ab.floor

On the owners' page, a device that signs in with it shows "with a code made on
the server".
"""

import uuid

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.selectors import (
    account_by_username,
    membership_of,
    shown_code,
    signs_in_by_email,
    takes_device_code,
)
from apps.accounts.services import link_device


class Command(BaseCommand):
    help = (
        "Makes a device code for a login, to give to the person who will type it on the "
        "new device (SIGN-64)."
    )

    def add_arguments(self, parser):
        parser.add_argument("username", help="The login's username, like ab.floor.")

    def handle(self, *args, username, **options):
        account = account_by_username(username)
        membership = membership_of(account) if account is not None else None
        if membership is None:
            raise CommandError("No login of a workshop has this username.")
        if signs_in_by_email(membership):
            raise CommandError(
                "This login signs in with its email, so it never gets a device code. "
                "When the email does not come, use sign_in_code."
            )
        if not takes_device_code(membership):
            raise CommandError("This login is turned off, so no code works for it.")
        code, record = link_device(membership, uuid.uuid7(), by=None)
        ends = timezone.localtime(record.ends_at)
        self.stdout.write(
            f"Code {shown_code(code)}, for {account.shown_name()} ({account.username}). "
            f"It works once, until {ends:%H:%M}.\n"
            "Give it to the person who will type it on the new device."
        )
