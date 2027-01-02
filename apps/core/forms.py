"""Checks what was typed, for tools many apps share (docs/ARCHITECTURE.md).

PeriodForm reads a list's period from its page's address (docs/rules/period.md), and
ListSearchForm its search. WordsField is a box for words, read as they are kept. OpensOnToday is
for a form whose money day has the chip that says Today. old_form_words() says what an old form did
not save, opened_with() reads what a box held when its page opened, refuse() shows why a service
refused, beside the box it is about, and point_at_the_problem() gives the first wrong box the
keyboard, or point_at_the_question() the question. NamesBox is a box that offers names under it
as a person types, and asks_as_it_is_typed() makes one for a figure ask the server what it comes to.
"""

import uuid

from django import forms
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from apps.core.days import is_an_old_today
from apps.core.pages import SEARCH
from apps.core.periods import ADDRESS_DATE, FROM, PERIOD, TO, Period, chosen_period
from apps.core.text import kept_as_typed


class WordsField(forms.CharField):
    """A box for words, read as they are kept: the capitals as typed, the spaces tidied (SHOP-4,
    STOCK-1). Its opening value is read the same way, so a box changed only by its spaces is no
    change."""

    def to_python(self, value):
        return kept_as_typed(super().to_python(value))


class OpensOnToday:
    """For a form with a money day that opens on today, on a page that stays open. Left open past
    midnight, its box still holds the day before, which nobody chose: a send with that day is
    refused, and the box comes back at today, with everything else as it was typed (CHANGE-20). Its
    page sends the day it calls today, with {% page_today %} (apps/core/templatetags/date_chip.py).
    It stands before the form's other bases."""

    #: Its boxes that open on today.
    opens_on_today = ("paid_on",)
    #: The days that are saved already, which are never asked about: the one a change opened with
    #: (SETTLE-54), or those of a send saved the first time and sent again (SETTLE-25, SHOP-33,
    #: SHOP-54).
    saved_days = ()
    #: The last day its boxes take, when that is not today (SETTLE-44).
    latest = None

    def clean(self):
        super().clean()
        typed = {box: self.cleaned_data.get(box) for box in self.opens_on_today}
        old = [
            box
            for box, day in typed.items()
            if day not in self.saved_days and is_an_old_today(day, self.data)
        ]
        if old:
            today = timezone.localdate()
            self.data = self.data.copy()
            for box in old:
                self.data[self.add_prefix(box)] = min(today, self.latest or today).isoformat()
            words = _(
                "This page was opened on %(then)s. Today is %(today)s. Check the day, then go on."
            )
            self.add_error(
                old[0], words % {"then": date_format(typed[old[0]]), "today": date_format(today)}
            )
        return self.cleaned_data


def text_box(**attrs):
    """A box in a card over the page, with no suggestions from the browser."""
    return forms.TextInput(attrs=_box_attrs(attrs))


def names_box(page, *, shows_all=True, spelling=None, **attrs):
    """The same box, which offers names as a person types (NamesBox)."""
    return NamesBox(page, shows_all=shows_all, spelling=spelling, attrs=_box_attrs(attrs))


def _box_attrs(attrs):
    return {"class": "field__input", "autocomplete": "off", **attrs}


class NamesBox(forms.TextInput):
    """A box for words that offers names under it as a person types (docs/rules/names.md, NAME-1),
    in a list of our own: the browser's own one stands above the keyboard on a phone.

    The list comes with the box, wherever a form shows it (templates/components/names_box.html), and
    static/js/name-list.js opens it. Its `page` answers a typed word with the names that fit. With
    `shows_all` a tap on the box asks with nothing typed, and the page answers with all it offers; a
    box with too many names for that, like a job's, opens only while someone types (NAME-22). A
    newer ask of either kind stops an older one. With no script it is a plain box.

    `spelling` is the page that says whether a word in the box is one that nobody knows, for its
    mark, Check spelling (NAME-20)."""

    #: Whether the mark stands in the box as its page opens.
    to_check = False
    #: Off where nobody may type, like on a settled job card: a plain box then.
    offers_names = True

    def __init__(self, page, *, shows_all=True, spelling=None, attrs=None):
        super().__init__(attrs)
        self.page, self.shows_all, self.spelling = page, shows_all, spelling

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if not self.offers_names:
            return context
        box = context["widget"]["attrs"]
        names = f"{box['id']}-names"
        if self.spelling:
            # After an error or a hint of its own. While there is no mark it says nothing.
            said = [box.get("aria-describedby"), f"{box['id']}-mark"]
            box["aria-describedby"] = " ".join(filter(None, said))
        box |= {
            "role": "combobox",
            "aria-autocomplete": "list",
            "aria-expanded": "false",
            "aria-controls": names,
            "hx-get": reverse(self.page),
            # Also for the word it asked for last: a tap may have brought all the names since.
            "hx-trigger": "input delay:300ms",
            "hx-target": f"#{names}",
            "hx-swap": "innerHTML",
            "hx-sync": f"#{names}:replace",
        }
        return context

    def render(self, name, value, attrs=None, renderer=None):
        box = super().render(name, value, attrs, renderer)
        if not self.offers_names:
            return box
        return render_to_string(
            "components/names_box.html",
            {
                "box": box,
                "id": attrs["id"],
                "page": reverse(self.page),
                "shows_all": self.shows_all,
                "spelling": self.spelling and reverse(self.spelling),
                "to_check": self.to_check,
            },
        )


def refuse(form, refusal):
    """Shows why a service refused, beside the box it is about, or for the whole form when it has no
    such box, as one its role may not change."""
    if not hasattr(refusal, "error_dict"):
        form.add_error(None, refusal)
        return
    for box, reasons in refusal.error_dict.items():
        form.add_error(box if box in form.fields else None, reasons)


def point_at_the_problem(form):
    """The first box with an error takes the keyboard when a refused form comes back, which brings
    it into view: in a row that scrolls sideways, or in a long card, it may be out of it. With none,
    the box that had the keyboard keeps it."""
    first = next((name for name in form.fields if name in form.errors), None)
    if first is None:
        return
    point_at_the_question(form)
    form.fields[first].widget.attrs["autofocus"] = True


def point_at_the_question(form):
    """No box takes the keyboard when a card comes back with a question: its notice does, by an
    autofocus of its own (inventory/_same_name.html). So a question at the end of a tall card is in
    view at once, and one more Enter answers nothing."""
    for field in form.fields.values():
        field.widget.attrs.pop("autofocus", None)


#: What a card says whose key was used already, like one brought back by Back, when it opens again
#: under a new key with what was typed.
FORM_USED = _("This form was used already, so nothing was saved. Check it, then save it again.")


def key_sent(data, name):
    """The key a question's button sent, so a yes is about what the person saw; None for any other
    send."""
    try:
        return uuid.UUID(data.get(name, ""))
    except ValueError:
        return None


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


def searches_as_it_is_typed(page, part, progress):
    """What makes a list's search box ask the server as the person types (docs/DESIGN.md,
    ADR-0016): 300 ms after the last key, and only when the text changed; a newer ask stops an
    older one; the answer goes in place of the list under its head (`part`), with its loading
    bar (`progress`) while it comes. Enter still sends the box's form, which loads the page."""
    return {
        "hx-get": reverse(page),
        "hx-trigger": "input changed delay:300ms",
        "hx-target": f"#{part}",
        "hx-swap": "innerHTML",
        "hx-sync": "this:replace",
        "hx-indicator": f"#{progress}",
    }


def asks_as_it_is_typed(address, *, boxes, line):
    """What makes a box for a figure ask the server what it comes to, alone or with the other
    `boxes` beside it, 300 ms after the last key, as a list's search does (ADR-0016): like a part's
    sum (SHOP-24), what is left to pay (SHOP-89), or what a markup does (PART-32). They send only
    each other, by their ids, never the words beside them, and a newer ask stops an older one,
    whichever box it came from. The answer goes in the line under them, by its id. The same figure
    typed again is asked again (no `changed` here), because the first ask may have failed on a weak
    network."""
    return {
        "hx-get": address,
        "hx-trigger": "input delay:300ms",
        "hx-include": ", ".join(f"#{box}" for box in boxes),
        "hx-target": f"#{line}",
        "hx-swap": "innerHTML",
        "hx-sync": "closest form:replace",
    }


class ListSearchForm(forms.Form):
    """A list's search, read from the page's address and never saved. Its box is the shared
    list search, which has no visible label: its icon and hint say what it is, and a screen
    reader hears its name (docs/DESIGN.md, Accessibility). It finds as the person types. Each
    list names its page, the part of it the answer replaces, its loading bar, the box's hint and
    name, and how long the longest thing it finds is, the most its box takes."""

    page = part = progress = ""
    box_hint = box_name = ""
    longest = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields[SEARCH] = forms.CharField(
            required=False,
            max_length=self.longest,
            widget=forms.SearchInput(
                attrs={
                    "class": "search__input",
                    "autocomplete": "off",
                    "spellcheck": "false",
                    "enterkeyhint": "search",
                    "placeholder": self.box_hint,
                    "aria-label": self.box_name,
                    **searches_as_it_is_typed(self.page, self.part, self.progress),
                }
            ),
        )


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
