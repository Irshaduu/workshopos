"""For a bad day: a device code the developer makes on the server (SIGN-64).

For when no owner can make one, for example when every owner's phone is out of
reach. Run on the server, with the workshop's short code, the role, and who the
code is for:

    uv run python manage.py device_code ab floor "Floor tablet"

It makes the code as New code does, with its own new login (SIGN-70). On the
owners' page, a device that signs in with it shows "with a code made on the
server".
"""

import uuid

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.selectors import role_takes_device_code, shown_code
from apps.accounts.services import link_device
from apps.workshops.models import Workshop


class Command(BaseCommand):
    help = (
        "Makes a device code, with its new login, to give to the person who will type it "
        "on the new device (SIGN-64)."
    )

    def add_arguments(self, parser):
        parser.add_argument("short_code", help="The workshop's short code, like ab.")
        parser.add_argument("role", help="The role the device signs in as, like floor.")
        parser.add_argument("name", help="Who the code is for, like Priya or Floor tablet.")

    def handle(self, *args, short_code, role, name, **options):
        workshop = Workshop.objects.filter(short_code=short_code).first()
        if workshop is None:
            raise CommandError("No workshop has this short code.")
        if not role_takes_device_code(role):
            raise CommandError(
                "No role that signs in with a device code has this name. An owner signs "
                "in with their email: when the email does not come, use sign_in_code."
            )
        try:
            code, record = link_device(workshop, role, name, uuid.uuid7(), by=None)
        except ValidationError as refused:
            raise CommandError(" ".join(refused.messages)) from refused
        ends = timezone.localtime(record.ends_at)
        self.stdout.write(
            f"Code {shown_code(code)}, for {record.user.shown_name()} "
            f"({Role(role).label}, {workshop.name}). It works once, until {ends:%H:%M}.\n"
            "Give it to the person who will type it on the new device."
        )
