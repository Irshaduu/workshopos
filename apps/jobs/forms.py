"""Checks what was typed on a job card (ADR-0005, docs/rules/job-card.md).

A form holds only what its role may change (ROLE-13): JobCardForm and JobLineForm are Floor's.
OfficeJobCardForm adds the customer, and PricedJobLineForm each job's amount and its Later, each
chosen by a permission of its own.

Every box keeps the value the page opened with (show_hidden_initial), so changed_data says
what this person changed, not how the page differs from the record. A service applies only
that, so nobody undoes another person's save by accident (JOB-43), and it gets what a box of money
opened with too, because nobody writes over a price they did not see (JOB-79).

Each form here stands by itself: card_forms.py puts them together for the job card's page.
"""

import re

from django import forms
from django.core.exceptions import ValidationError
from django.forms import formset_factory
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.days import wrong_day
from apps.core.forms import ListSearchForm, names_box, opened_with
from apps.core.money import MoneyFormField
from apps.core.numbers import DIGITS
from apps.core.text import tidy_name, tidy_spaces
from apps.jobs.card_total import JobNow
from apps.jobs.models import (
    CONCERN_MAX_LENGTH,
    HOLD_NOTE_MAX_LENGTH,
    JOB_MAX_LENGTH,
    MILEAGE_MAX,
    ConcernStatus,
    HoldReason,
)
from apps.staff.models import StaffMember
from apps.staff.selectors import may_lead
from apps.vehicles.models import (
    CHASSIS_CODE_MAX_LENGTH,
    OWN_COLOUR,
    PLATE_MAX_LENGTH,
    CarBrand,
    CarModel,
    Colour,
    contact_number_problem,
    plate_problem,
    tidy_chassis_code,
    tidy_contact_number,
    tidy_plate,
    tidy_vin,
    vin_problem,
)

#: The colour box starts here when a car has no colour of its own. A browser's colour box
#: always sends a colour, so this keeps an untouched box from looking changed, and tells
#: Other with nothing chosen from a real pick (JOB-21).
OTHER_STARTS_AT = "#808080"

#: A mileage as people write it: digits, with commas only where they truly group a number, as in
#: every box (ADR-0047), and km after it (JOB-22).
READING = re.compile(
    rf"(?P<digits>{DIGITS})\s*(?:k\s*\.?\s*m\s*\.?\s*s?|kilomet(?:er|re)s?)?", re.IGNORECASE
)
#: Longer than any odometer, and Python refuses to read a very long line of digits.
READING_MAX_LENGTH = 20
#: The most the box reads, km and spaces with it: the pattern tries again for each space, so a very
#: long line of them would hold the server for seconds.
TYPED_MAX_LENGTH = 40
MILEAGE_WORDS = _("Type the kilometres as a whole number, like 132022. Miles are not taken.")


def box(extra=None, **attrs):
    """The attributes of a box on this page. A box with a placeholder wears the red hairline
    while it is empty (JOB-48): the mark is declared here, beside the field."""
    return {"class": "job-input", **(extra or {}), **attrs}


#: The empty placeholder that gives a box its hairline. No hint text in an empty box.
MARKED = {"placeholder": " "}
#: A box for letters and digits off the car: capitals as you type, and no spelling help.
OFF_THE_CAR = {"autocapitalize": "characters", "spellcheck": "false", "autocomplete": "off"}


class MileageField(forms.IntegerField):
    """A whole number of kilometres. Anything else is refused, never guessed (JOB-22)."""

    widget = forms.TextInput(attrs=box(MARKED, inputmode="numeric", autocomplete="off"))
    default_error_messages = {"invalid": MILEAGE_WORDS}

    def __init__(self, **kwargs):
        super().__init__(
            min_value=1,
            max_value=MILEAGE_MAX,
            error_messages={"min_value": MILEAGE_WORDS, "max_value": MILEAGE_WORDS},
            **kwargs,
        )

    def to_python(self, value):
        typed = "" if value is None else str(value).strip()
        if not typed:
            return None
        match = READING.fullmatch(typed) if len(typed) <= TYPED_MAX_LENGTH else None
        if match is None or len(match["digits"]) > READING_MAX_LENGTH:
            raise ValidationError(self.error_messages["invalid"], code="invalid")
        return int(match["digits"].replace(",", ""))


class LeadMechanicField(forms.ModelChoiceField):
    """The picker (JOB-23): a card keeps the person it has, shown with "not current" when
    they have been turned off or their designation has changed."""

    def label_from_instance(self, member):
        if member.may_lead:
            return member.name
        return f"{member.name}, {member.get_designation_display()}, {_('not current')}"


class JobCardForm(forms.Form):
    """The boxes every role may change. This is Floor's form (JOB-54).

    No box for the plate, the chassis code or the VIN tells the browser a length: it would
    cut a VIN typed in groups (JOB-19). Each is measured after it is tidied.
    """

    plate = forms.CharField(
        label=_("Plate Number"),
        error_messages={"required": _("Type the plate.")},
        widget=forms.TextInput(attrs=box(MARKED, **OFF_THE_CAR)),
    )
    brand = forms.CharField(
        label=_("Car Brand"),
        max_length=100,
        error_messages={"required": _("Type the brand.")},
        widget=forms.TextInput(attrs=box(MARKED, autocomplete="off")),
    )
    car_model = forms.CharField(
        label=_("Car Model"),
        max_length=100,
        error_messages={"required": _("Type the model.")},
        widget=forms.TextInput(attrs=box(MARKED, autocomplete="off")),
    )
    chassis_code = forms.CharField(
        label=_("Chassis Code"),
        required=False,
        widget=forms.TextInput(attrs=box(MARKED, **OFF_THE_CAR)),
    )
    vin = forms.CharField(
        label=_("VIN"),
        required=False,
        widget=forms.TextInput(attrs=box(MARKED, **OFF_THE_CAR)),
    )
    colour = forms.ChoiceField(
        label=_("Colour"),
        required=False,
        choices=[*Colour.choices, ("", _("Not set"))],
        widget=forms.RadioSelect,
    )
    colour_other = forms.CharField(
        label=_("Other colour"),
        required=False,
        widget=forms.TextInput(attrs={"type": "color", "class": "job-other"}),
    )
    mileage = MileageField(label=_("Mileage (Km)"), required=False)
    lead_mechanic = LeadMechanicField(
        label=_("Lead Mechanic"),
        queryset=StaffMember.objects.none(),
        required=False,
        empty_label=_("Not picked"),
        error_messages={"invalid_choice": _("This person can no longer be picked. Pick again.")},
        widget=forms.Select(attrs=box()),
    )
    admitted_date = forms.DateField(
        label=_("Admitted Date"),
        error_messages={
            "required": _("Type the date the car came in."),
            "invalid": _("Type a date, day first."),
        },
        widget=forms.DateInput(format="%Y-%m-%d", attrs=box(type="date", autocomplete="off")),
    )
    note = forms.CharField(
        label=_("Internal Note"),
        required=False,
        max_length=255,
        widget=forms.Textarea(attrs=box(rows=1, **{"class": "job-input job-note"})),
    )

    def __init__(self, *args, workshop, branch, mechanic_key=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lead_mechanic"].queryset = may_lead(workshop, branch, mechanic_key)
        # The picker stops at today, read on each page, but only the server decides (JOB-24).
        self.fields["admitted_date"].widget.attrs["max"] = timezone.localdate().isoformat()
        for field in self.fields.values():
            field.show_hidden_initial = True

    def opening_colour(self):
        """The colour's opening value, for a page that draws its choices one by one."""
        return self["colour"].as_hidden(only_initial=True)

    def paint(self):
        """The paint class's last word for what the colour says now. No colour has its own,
        never grey (JOB-21)."""
        return self["colour"].value() or "unset"

    def own_colour(self):
        """Other's own colour, which a script paints: a page has no inline style. Empty for
        every other colour."""
        return self["colour_other"].value() if self["colour"].value() == Colour.OTHER else ""

    def colour_word(self):
        """What the colour is called now, for a screen reader on the swatch."""
        return dict(self.fields["colour"].choices).get(self["colour"].value() or "", "")

    def clean_plate(self):
        plate = tidy_plate(self.cleaned_data["plate"])
        if problem := plate_problem(plate):
            raise ValidationError(problem)
        return plate

    def clean_brand(self):
        return tidy_name(self.cleaned_data["brand"])

    def clean_car_model(self):
        return tidy_spaces(self.cleaned_data["car_model"])

    def clean_chassis_code(self):
        code = tidy_chassis_code(self.cleaned_data["chassis_code"])
        if len(code) > CHASSIS_CODE_MAX_LENGTH:
            raise ValidationError(_("A chassis code has at most 20 characters."))
        return code

    def clean_vin(self):
        vin = tidy_vin(self.cleaned_data["vin"])
        if problem := vin_problem(vin):
            raise ValidationError(problem)
        return vin

    def clean_admitted_date(self):
        """Refused, never moved to today (JOB-24)."""
        admitted = self.cleaned_data["admitted_date"]
        if admitted > timezone.localdate():
            raise ValidationError(_("A car cannot be admitted on a date in the future."))
        if problem := wrong_day(admitted):
            raise ValidationError(problem)
        return admitted

    def clean(self):
        cleaned = super().clean()
        # Only Other has a colour of its own (JOB-21).
        if cleaned.get("colour") == Colour.OTHER:
            own = cleaned.get("colour_other", "").lower()
            if not OWN_COLOUR.fullmatch(own) or own == OTHER_STARTS_AT:
                self.add_error("colour_other", _("Pick a colour."))
            cleaned["colour_other"] = own
        else:
            cleaned["colour_other"] = ""
        return cleaned

    def changes(self):
        """Only what this person changed since opening the page (JOB-43)."""
        changed = {name: self.cleaned_data[name] for name in self.changed_data}
        # The two colour boxes are one answer, and the second alone means nothing.
        if "colour" not in changed and "colour_other" in changed:
            if self.cleaned_data["colour"] == Colour.OTHER:
                changed["colour"] = Colour.OTHER
            else:
                del changed["colour_other"]
        elif "colour" in changed:
            changed["colour_other"] = self.cleaned_data["colour_other"]
        return changed


class OfficeJobCardForm(JobCardForm):
    """Floor's boxes, and who the customer is (ROLE-17)."""

    customer_name = forms.CharField(
        label=_("Customer Name"),
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs=box(autocomplete="off")),
    )
    contact_number = forms.CharField(
        label=_("Contact Number"),
        required=False,
        widget=forms.TextInput(attrs=box(inputmode="tel", autocomplete="off")),
    )

    def clean_customer_name(self):
        return tidy_name(self.cleaned_data["customer_name"])

    def clean_contact_number(self):
        number = tidy_contact_number(self.cleaned_data["contact_number"])
        if problem := contact_number_problem(number):
            raise ValidationError(problem)
        return number


def form_for(user):
    """The form this person's role may change, chosen by a permission (ROLE-13)."""
    if user.has_perm("jobs.save_customer"):
        return OfficeJobCardForm
    return JobCardForm


class RowForm(forms.Form):
    """One row of a list. Empty words remove a saved row, and a new empty row is never
    saved (JOB-35, JOB-36), so no row requires them."""

    #: The box that says what the row is about. A page sends it for every row it shows, so it tells
    #: a row that was on the page from one that someone else added since; and a new row with nothing
    #: in it is no row yet.
    named_by: str

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.show_hidden_initial = True

    @classmethod
    def opening_of(cls, row):
        """What a saved row's boxes open with: what the row holds under each box's name."""
        return {name: getattr(row, name) for name in cls.base_fields}

    def changes(self):
        """Only what this person changed on this row (JOB-43). A changed amount comes with what its
        box held when the page opened, so the service can tell whether someone else changed it
        meanwhile (JOB-79)."""
        changed = {name: self.cleaned_data[name] for name in self.changed_data}
        for name in self.changed_data:
            if getattr(self.fields[name], "is_money", False):
                changed[f"{name}_opened"] = self._read(name, opened_with(self, name))
        return changed

    def refuse(self, problem):
        """Shows why a service refused this row, next to the box it is about (RowProblem). The page
        goes on from what the card holds in that box now: the next save is judged from it, because
        the person has seen it (JOB-79), and a name that was emptied stands in its box again
        (JOB-77)."""
        self.add_error(problem.box, problem.words)
        if problem.is_news:
            holds = self.fields[problem.box].prepare_value(problem.holds)
            self.data = self.data.copy()
            self.data[self.add_initial_prefix(problem.box)] = "" if holds is None else holds
            if problem.box == self.named_by:
                self.data[self.add_prefix(problem.box)] = holds

    def _read(self, name, text):
        """What a box's text says, or None when it says nothing that can be kept."""
        if text in (None, ""):
            return None
        try:
            return self.fields[name].clean(text)
        except ValidationError:
            return None


class ConcernForm(RowForm):
    named_by = "text"

    text = forms.CharField(
        label=_("Concern"),
        required=False,
        max_length=CONCERN_MAX_LENGTH,
        widget=names_box("jobs:concern_names", shows_all=False, **box()),
    )
    status = forms.ChoiceField(
        label=_("Status"),
        choices=ConcernStatus.choices,
        initial=ConcernStatus.PENDING,
        widget=forms.Select(attrs={"class": "job-status"}),
    )


class JobLineForm(RowForm):
    named_by = "text"

    text = forms.CharField(
        label=_("Job"),
        required=False,
        max_length=JOB_MAX_LENGTH,
        widget=names_box("jobs:job_names", shows_all=False, spelling="jobs:job_spelling", **box()),
    )
    # The job's Done tick, in every role's form: whoever does the work, or Office before the
    # bill, ticks it (JOB-68).
    done = forms.BooleanField(
        label=_("Done"),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "job-done__box"}),
    )


class PricedJobLineForm(JobLineForm):
    """A job with its amount and its Later, for who prices the work (JOB-73, JOB-75). Floor's form
    has neither, not even hidden (JOB-54)."""

    amount = MoneyFormField(
        label=_("Amount"),
        allow_zero=True,
        required=False,
        widget=forms.TextInput(
            attrs=box(
                MARKED,
                **{"class": "job-input num"},
                inputmode="decimal",
                autocomplete="off",
            )
        ),
    )
    later = forms.BooleanField(
        label=_("Later"),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "job-later__box"}),
    )

    def clean(self):
        cleaned = super().clean()
        # A saved job whose words are emptied goes with its amount, unless another one was typed.
        is_typed = "amount" in self.changed_data and cleaned.get("amount") is not None
        if is_typed and not tidy_spaces(cleaned.get("text", "")) and "text" not in self.errors:
            self.add_error("text", _("Type the job this amount is for."))
        if cleaned.get("done") and cleaned.get("later"):
            self.add_error(None, _("A job is done or for later, never both."))
        return cleaned

    def job_now(self):
        """The job as its boxes stand, saved or just typed, for the card's sums (JOB-74, JOB-76);
        None for a row with no words, which is no job yet (JOB-35). An amount that cannot be read
        counts as none: the save says what is wrong with it."""
        if not tidy_spaces(self["text"].value() or ""):
            return None
        amount = self._read("amount", self["amount"].value())
        return JobNow(bool(self["done"].value()), bool(self["later"].value()), amount)


NewConcerns = formset_factory(ConcernForm, extra=1)
NewJobLines = formset_factory(JobLineForm, extra=1)
NewPricedJobLines = formset_factory(PricedJobLineForm, extra=1)


class CancelForm(forms.Form):
    """The reason a job card ends with no bill (JOB-50). Its box has an id of its own, because
    No charge's question on the same page has a reason box too, and a label names the first box
    with its id."""

    reason = forms.CharField(
        label=_("Reason"),
        max_length=255,
        error_messages={"required": _("Type why this job card is cancelled.")},
        widget=forms.TextInput(attrs={"class": "field__input", "autocomplete": "off"}),
    )

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("auto_id", "cancel-%s")
        super().__init__(*args, **kwargs)


class NoChargeForm(forms.Form):
    """Why the customer pays nothing for this visit (NOCHARGE-5), with any amount an owner names
    for the check at the car's next visit. Its step keeps it (NOCHARGE-11)."""

    reason = forms.CharField(
        label=_("Reason"),
        max_length=255,
        error_messages={"required": _("Type why the customer pays nothing.")},
        widget=forms.TextInput(attrs={"class": "field__input", "autocomplete": "off"}),
    )


class HoldForm(forms.Form):
    """Why a car goes on hold (BOARD-19, BOARD-21). Put On Hold: Parts sends its reason from its
    menu row and asks nothing. Put On Hold: Other sends its note from the card over the board,
    where it must be typed."""

    hold = forms.ChoiceField(choices=HoldReason.choices)
    note = forms.CharField(
        label=_("What does it wait for?"),
        required=False,
        max_length=HOLD_NOTE_MAX_LENGTH,
        # The box is only on Other's card, so the browser asks for it too.
        widget=forms.TextInput(
            attrs={"class": "field__input", "autocomplete": "off", "required": True}
        ),
    )

    def clean_note(self):
        return tidy_spaces(self.cleaned_data["note"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("hold") == HoldReason.OTHER and not cleaned.get("note"):
            self.add_error("note", _("Type what the car waits for."))
        return cleaned


#: The longest search a list of cars takes: a car's whole name and its plate, with a space
#: between each, is never longer (BOARD-31).
SEARCH_MAX_LENGTH = (
    CarBrand._meta.get_field("name").max_length
    + CarModel._meta.get_field("name").max_length
    + PLATE_MAX_LENGTH
    + 2
)


class CarSearchForm(ListSearchForm):
    """The search of a list of cars: the board, the Completed list, the Follow-up list and Paid
    bills."""

    longest = SEARCH_MAX_LENGTH


class BoardSearchForm(CarSearchForm):
    """The board's search (BOARD-31), which finds as the person types (BOARD-32)."""

    page, part, progress = "jobs:live_board", "board-body", "board-progress"
    box_hint = _("Search plate or car")
    box_name = _("Search the board")


class CompletedSearchForm(CarSearchForm):
    """The Completed list's search (COMPLETED-24), which finds as the person types
    (COMPLETED-25)."""

    page, part, progress = "jobs:completed_list", "completed-body", "completed-progress"
    box_hint = _("Search plate, car or customer")
    box_name = _("Search the completed cars")
