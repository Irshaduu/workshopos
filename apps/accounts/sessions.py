"""The session store: Django's database sessions, with each device's login (ADR-0027).

Named in SESSION_ENGINE, so every session is a Device row (models.py). Django
builds a new row object at every save and writes every column again, so each
added column is filled here, from the session's own data, at every save:

- the login, from what Django's login() keeps in the session, so a signed-in
  browser always has its login, whatever way it signed in (SIGN-62);
- the code it signed in with, and its system and browser, which the sign-in
  keeps under DEVICE (views.py);
- when it was last used: the session is saved at every visit (SIGN-36).

Two of Django's ways are changed, both in save():
- Django tries a refused first save again with a new key, for ever, as if the
  key were taken. Here it tries again only when the key really was taken; any
  other refusal, like a link to a login deleted while the request ran, is raised.
- A session row that went while its request ran (an owner removed the device,
  SIGN-63) made Django answer 400 to that request, after its work was done. Here
  the answer goes through, and the device's next request finds no session.

Each value is still cleaned before it is saved, so a save is never refused for
a value of ours (Device's docstring).
"""

import uuid

from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.backends.base import CreateError, UpdateError
from django.contrib.sessions.backends.db import SessionStore as DatabaseSessionStore
from django.db import IntegrityError
from django.utils import timezone

from apps.accounts.models import Browser, Device, DeviceSystem

#: What a sign-in keeps in the session about the device (views.py): the code it
#: signed in with ("code"), and its system and browser.
DEVICE = "device"


class SessionStore(DatabaseSessionStore):
    """Django's database store, saving each session as a Device."""

    @classmethod
    def get_model_class(cls):
        return Device

    def create_model_instance(self, data):
        return _with_device(super().create_model_instance(data), data)

    async def acreate_model_instance(self, data):
        # Django's async save builds its row here: without this, it would empty the
        # columns, and the device would leave the owners' list.
        return _with_device(await super().acreate_model_instance(data), data)

    def save(self, must_create=False):
        try:
            super().save(must_create=must_create)
        except CreateError as refused:
            # Tried again with a new key only when this key was taken.
            if not self.exists(self._session_key):
                raise IntegrityError(_REFUSED) from refused
            raise
        except UpdateError:
            # The row went while this request ran. A real database error leaves it.
            if self.exists(self._session_key):
                raise

    async def asave(self, must_create=False):
        try:
            await super().asave(must_create=must_create)
        except CreateError as refused:
            if not await self.aexists(self._session_key):
                raise IntegrityError(_REFUSED) from refused
            raise
        except UpdateError:
            if await self.aexists(self._session_key):
                raise


_REFUSED = "PostgreSQL refused a new session, though its key was free."


def _with_device(row, data):
    """The row, with its added columns filled from the session's data."""
    device = data.get(DEVICE)
    if not isinstance(device, dict):
        device = {}
    row.user_id = _key(data.get(SESSION_KEY))
    row.sign_in_code_id = _key(device.get("code"))
    row.system = device.get("system") if device.get("system") in DeviceSystem.values else ""
    row.browser = device.get("browser") if device.get("browser") in Browser.values else ""
    row.last_used_at = timezone.now()
    return row


def _key(value):
    """A record's key from the session's data, or None when there is none."""
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None
