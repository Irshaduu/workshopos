"""What the pages of Follow-up are sent (ADR-0005, docs/rules/follow-up.md): the search of its list,
and the visit that a button of the note is about."""

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.jobs.forms import CarSearchForm


class FollowUpSearchForm(CarSearchForm):
    """The Follow-up list's search (FOLLOW-11), which finds as the person types, by the
    customer's number too."""

    page, part, progress = "jobs:follow_up_list", "follow-up-body", "follow-up-progress"
    box_hint = _("Search plate, name or phone")
    box_name = _("Search the follow-ups")


class FollowUpForm(forms.Form):
    """The visit a follow-up note's button is about, sent as the button's own value, so a newer
    visit, or a close made in between, is refused (FOLLOW-3, FOLLOW-4)."""

    visit = forms.UUIDField()
