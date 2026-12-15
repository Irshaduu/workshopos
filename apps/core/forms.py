"""Checks what was typed, for tools many apps share (docs/ARCHITECTURE.md).

PeriodForm reads a list's period from its page's address (docs/rules/period.md), old_form_words()
says what an old form did not save, and opened_with() reads what a box held when its page opened.
"""

from django import forms
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.periods import ADDRESS_DATE, FROM, PERIOD, TO, Period, chosen_period


def old_form_words(saved, typed):
    """What a page says when a form that already added one record, like a page brought back by
    Back, is sent again with another name: that one was not saved (docs/ARCHITECTURE.md, Saving
    once)."""
    return _(
        "This form already added %(saved)s, so %(typed)s was not saved. Add %(typed)s again."
    ) % {"saved": saved, "typed": typed}


def old_form_change_words(saved):
    """What a page says when such a form is sent again with the same name and something else
    changed in it."""
    return _("This form already added %(saved)s, so what you changed in it was not saved.") % {
        "saved": saved
    }


def opened_with(form, box):
    """What a box held when its page opened, as its hidden opening value sent it back; None when
    the send does not hold one (show_hidden_initial, ADR-0030). It is text: the box's own field
    reads it."""
    hidden = form.fields[box].hidden_widget()
    return hidden.value_from_datadict(form.data, form.files, form.add_initial_prefix(box))


class PeriodForm(forms.Form):
    """A list's period, read from its page's address and never saved. Each page names the
    periods it offers, in the menu's order, and the one it opens on (PERIOD-2).

    Custom range needs both its dates, and a From after the To is read the other way round
    (PERIOD-8). Anything else the page cannot read, like a period it does not offer or a date
    that is not one, shows its first period (PERIOD-9).
    """

    def __init__(self, data, *, offered, first_period):
        super().__init__(data)
        self.offered = tuple(offered)
        self.first_period = first_period
        # "from" is a word of Python, so the fields are named here, as the address names them.
        self.fields[PERIOD] = forms.ChoiceField(
            required=False, choices=[(period, Period(period).label) for period in self.offered]
        )
        # Its dates only for Custom range, so a stray date never spoils another period.
        if data.get(PERIOD) == Period.CUSTOM:
            self.fields[FROM] = forms.DateField(required=False, input_formats=[ADDRESS_DATE])
            self.fields[TO] = forms.DateField(required=False, input_formats=[ADDRESS_DATE])

    def chosen(self, today=None):
        """The period as its page shows it, its days from India's today (PERIOD-3)."""
        today = today or timezone.localdate()
        period, first, last = self.first_period, None, None
        if self.is_valid():
            asked = self.cleaned_data[PERIOD] or self.first_period
            first, last = self.cleaned_data.get(FROM), self.cleaned_data.get(TO)
            if asked != Period.CUSTOM or (first and last):
                period = asked
        return chosen_period(
            period,
            today,
            offered=self.offered,
            first_period=self.first_period,
            first=first,
            last=last,
        )
