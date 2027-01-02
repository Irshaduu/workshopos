"""Reads for the page Settings (docs/rules/parts.md, PART-32), and for what uses a setting."""

from apps.jobs.markup import MarkupLook
from apps.jobs.models import JobsSettings


def jobs_settings(workshop):
    """The workshop's own settings for its job cards. Reading never writes (ADR-0024): the answer
    for a workshop that never typed one is an empty row that is never saved."""
    return JobsSettings.objects.for_workshop(workshop).first() or JobsSettings(workshop=workshop)


def look_at_markup(saved, typed):
    """What a markup typed over the workshop's `saved` settings would do (PART-32). Its save asks
    why when it moves, but for the very first one, which changes nothing that was there (PART-37).
    """
    was_typed = not saved._state.adding
    return MarkupLook(typed, asks_why=was_typed and typed != saved.spare_markup)
