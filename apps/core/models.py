"""The base that every model in our apps builds on, and the guard of a record that is kept for
good."""

import uuid

from django.db import models
from django.db.models.functions import UUID7


class BaseModel(models.Model):
    """Gives a model its key: a UUID7 (ADR-0022).

    Python makes the key when the record is created, so records can be linked
    to each other before they are saved, one by one or in bulk. PostgreSQL
    makes one for a row added outside Django. A UUID7 never repeats on any
    server, so a workshop can move from its own server to a shared one.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, db_default=UUID7(), editable=False)

    class Meta:
        abstract = True


def _kept_for_good(model, done):
    """What stops a change to a record that is kept for good: a programmer's mistake, which no page
    ever shows."""
    return TypeError(f"A {model._meta.verbose_name} is kept for good, so it is never {done}.")


class KeptForGoodQuerySet(models.QuerySet):
    """Records kept for good are never changed or removed, not even many at once (KeptForGood)."""

    def bulk_create(
        self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, **names
    ):
        """New records only: told what to do on a conflict, PostgreSQL writes over the old one."""
        if update_conflicts:
            raise _kept_for_good(self.model, "changed")
        return super().bulk_create(objs, batch_size, ignore_conflicts, **names)

    def update(self, **kwargs):
        raise _kept_for_good(self.model, "changed")

    def delete(self):
        raise _kept_for_good(self.model, "removed")


class KeptForGood(models.Model):
    """A record that is written once, like a change to money (CHANGE-6), a line of a settled bill
    (SETTLE-74) or a letterhead that a bill was settled with (PROFILE-13): after its first save
    nothing changes it and nothing removes it, in the app or in the shell. It stands before the
    model's other base, and the model's manager builds on KeptForGoodQuerySet, which a test holds
    (tests/test_safe_defaults.py)."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        # Only a first insert: a saved record, or an update forced onto a kept key, is refused.
        if not self._state.adding or kwargs.get("force_update") or kwargs.get("update_fields"):
            raise _kept_for_good(type(self), "changed")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise _kept_for_good(type(self), "removed")
