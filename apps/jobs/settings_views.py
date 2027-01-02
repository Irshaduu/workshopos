"""The page Settings, what an owner's workshop does its own way (ADR-0005, docs/rules/parts.md,
PART-32). Its name in the code is workshop_settings, so no view hides Django's own settings."""

import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.decorators import page
from apps.core.forms import point_at_the_problem, refuse
from apps.jobs.settings_forms import SettingsForm
from apps.jobs.settings_selectors import jobs_settings, look_at_markup
from apps.jobs.settings_services import MarkupMoved, save_spare_markup


@page("workshop_settings", "jobs.see_settings")
@require_GET
def workshop_settings(request):
    """What the workshop does its own way, with the next change's key in the form's address. It has
    no back control: the menu opens it, as the Workshop profile."""
    saved = jobs_settings(request.workshop)
    look = look_at_markup(saved, saved.spare_markup)
    return _settings_page(request, uuid.uuid7(), SettingsForm(saved=saved), look)


@page("workshop_settings", "jobs.see_settings")
@require_GET
def markup_line(request):
    """What the number in the box does, as it is typed, for the line under it (PART-32); or, when it
    cannot be read, what to type."""
    form = SettingsForm(request.GET, saved=jobs_settings(request.workshop))
    context = {"look": _look(form), "problems": form.errors.get("spare_markup")}
    return render(request, "jobs/_markup_line.html", context)


@page("workshop_settings", "jobs.save_settings")
@require_http_methods(["GET", "POST"])
def workshop_settings_save(request, key):
    """Saves what an owner changed, with why (PART-32, PART-37). A GET goes to the page, so a
    session that ended during a save is no dead end (SIGN-38)."""
    if request.method == "GET":
        return redirect("jobs:workshop_settings")
    form = SettingsForm(request.POST, saved=jobs_settings(request.workshop))
    look = _look(form)
    if form.is_valid():
        markup = form.cleaned_data["spare_markup"]
        if "spare_markup" not in form.changed_data:
            messages.info(request, _("Nothing changed, so nothing was saved."))
            return redirect("jobs:workshop_settings")
        try:
            save_spare_markup(
                request.workshop,
                request.branch,
                request.user,
                key,
                opened=form.opened(),
                markup=markup,
                reason=form.cleaned_data["reason"],
            )
        except MarkupMoved as moved:
            form.moved_to(moved.now)
        except ValidationError as refused:
            refuse(form, refused)
        else:
            messages.success(request, _saved_words(markup))
            return redirect("jobs:workshop_settings")
    point_at_the_problem(form)
    return _settings_page(request, key, form, look)


def _look(form):
    """What the number in the box does; None when it cannot be read."""
    form.is_valid()
    if "spare_markup" not in form.cleaned_data:
        return None
    return look_at_markup(form.saved, form.cleaned_data["spare_markup"])


def _saved_words(markup):
    if markup is None:
        return _("No price is filled from now on. No saved price moved.")
    return _("The markup is %(markup)s from now on. No saved price moved.") % {
        "markup": f"{markup}%"
    }


def _settings_page(request, key, form, look):
    context = {"key": key, "form": form, "look": look}
    return render(request, "jobs/workshop_settings.html", context)
