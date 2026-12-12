"""The settle box, the change box and the cancel question (docs/rules/settle-bill.md), the
Workshop profile (docs/rules/workshop-profile.md) and Paid bills' search
(docs/rules/paid-bills.md). A form checks what was typed, box by box; the rules that need the
bill, like never above its total, are the service's (check_settle, check_change)."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.audit.selectors import earliest_money_date
from apps.billing.models import CANCEL_REASON_MAX_LENGTH, PaymentMethod
from apps.billing.selectors import BOXES, bill_figures, financial_year_days, financial_year_of
from apps.billing.services import CANCEL_NEEDS_A_REASON
from apps.core.money import MoneyFormField
from apps.core.text import tidy_name, tidy_spaces
from apps.jobs.forms import ListSearchForm
from apps.workshops.logo import logo_from_file
from apps.workshops.models import (
    CONTACT_NAME_MAX_LENGTH,
    CONTACT_PHONE_NEEDED,
    EMAIL_MAX_LENGTH,
    PHONE_MAX_LENGTH,
    address_problem,
    phone_problem,
    tidy_address,
)
from apps.workshops.services import TYPED_BOXES


class SettleForm(forms.Form):
    """The date paid, and one money box for each payment method, all empty at first
    (SETTLE-15, SETTLE-21). Each box's name is its method, so a box is a payment by that
    method. Only Office and owners ever get it (SETTLE-47)."""

    #: The id of the words over the date box, which name it for a screen reader.
    date_label_id = "settle-date-label"

    paid_on = forms.DateField(
        label=_("Date paid"),
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    # Each box takes its method's own word, so the box, the check and the bill say the same.
    # A test checks there is one box for each method, in its order.
    cash = MoneyFormField(label=PaymentMethod.CASH.label, required=False)
    upi = MoneyFormField(label=PaymentMethod.UPI.label, required=False)
    card = MoneyFormField(label=PaymentMethod.CARD.label, required=False)
    bank_transfer = MoneyFormField(label=PaymentMethod.BANK_TRANSFER.label, required=False)

    def __init__(self, *args, workshop, user, job_card, **kwargs):
        super().__init__(*args, **kwargs)
        self.today = timezone.localdate()
        self.fields["paid_on"].initial = self.today
        earliest, latest = self.date_limits(workshop, user, job_card)
        self.fields["paid_on"].widget.attrs.update(
            max=latest.isoformat(),
            min=min(earliest, latest).isoformat(),
            # Its words are the chip's label above it (billing/_pay_boxes.html), and the chip
            # reads today from here, because the last day offered may be another.
            **{"aria-labelledby": self.date_label_id, "data-today-iso": self.today.isoformat()},
        )
        for method in PaymentMethod.values:
            self.fields[method].widget.attrs.update(
                {"class": "field__input pay__amount num", "autocomplete": "off"}
            )

    def date_limits(self, workshop, user, job_card):
        """The first and the last day the date box offers: the days this person may choose,
        never after today, never before the car came in, and for Office not before the
        back-date limit. Only the server decides (CHANGE-15)."""
        earliest = job_card.admitted_date
        if (limit := earliest_money_date(workshop, user, self.today)) is not None:
            earliest = max(earliest, limit)
        return earliest, self.today

    def money_boxes(self):
        """The box for each method, in the box's order."""
        return [self[method] for method in PaymentMethod.values]

    def payments(self):
        """Each method typed, with its amount, in the box's order."""
        return {
            method: amount
            for method in PaymentMethod.values
            if (amount := self.cleaned_data.get(method)) is not None
        }


class ChangePaymentsForm(SettleForm):
    """The settle box as the bill was saved, and why (SETTLE-39). Each box keeps what it held
    when the box opened, in a hidden opening value, so a change someone else saved first is
    refused (SETTLE-52). Why is checked by the service, because only a change needs one."""

    date_label_id = "change-date-label"

    reason = forms.CharField(
        label=_("Why are you changing this bill?"),
        max_length=255,
        required=False,
        help_text=_("Kept in the change history, with what it was."),
    )

    def __init__(self, *args, workshop, user, job_card, bill, **kwargs):
        self.bill = bill
        super().__init__(*args, workshop=workshop, user=user, job_card=job_card, **kwargs)
        saved = bill_figures(workshop, bill)
        for box in BOXES:
            self.fields[box].initial = saved[box]
            self.fields[box].show_hidden_initial = True
        self.fields["reason"].widget.attrs.update({"class": "field__input", "autocomplete": "off"})

    def date_limits(self, workshop, user, job_card):
        """The settle box's days, kept inside the bill's financial year (SETTLE-44), and the
        saved day always offered, even one Office could not type today (SETTLE-54). So for a
        bill dated further back than Office may date, the box also offers the days between,
        and only the server refuses them."""
        earliest, latest = super().date_limits(workshop, user, job_card)
        first, last = financial_year_days(financial_year_of(self.bill.date))
        return min(max(earliest, first), self.bill.date), min(latest, last)

    def opening(self):
        """What each box held when the box opened, from its hidden opening values; None when
        one cannot be read. A send that does not hold them never matches the saved bill, whose
        date paid is never empty, so it is refused as a box opened on another bill
        (SETTLE-52)."""
        found = {}
        for box in BOXES:
            field = self.fields[box]
            sent = field.hidden_widget().value_from_datadict(
                self.data, self.files, self.add_initial_prefix(box)
            )
            try:
                found[box] = field.to_python(sent)
            except ValidationError:
                return None
        return found


class CancelBillForm(forms.Form):
    """Why a bill settled by mistake is cancelled (SETTLE-61). The bill keeps it, and shows it
    with who cancelled it and when (SETTLE-57). Its box has an id of its own, because the change
    box on the same page has a reason box too, and a label names the first box with its id."""

    reason = forms.CharField(
        label=_("Reason"),
        max_length=CANCEL_REASON_MAX_LENGTH,
        error_messages={"required": CANCEL_NEEDS_A_REASON},
        widget=forms.TextInput(attrs={"class": "field__input", "autocomplete": "off"}),
    )

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("auto_id", "cancel-%s")
        super().__init__(*args, **kwargs)


#: What a refused save says under the file box, when it held a logo that was fine: a browser
#: never keeps a chosen file, so the box comes back empty (PROFILE-12).
CHOOSE_AGAIN = _("The page came back without your new logo. Choose it again.")


class PaidBillsSearchForm(ListSearchForm):
    """Paid bills' search (PAID-9), which finds as the person types, inside the period chosen
    (PERIOD-15): its ask carries its form's hidden period keys, as Enter does with no script."""

    page, part, progress = "billing:paid_bills", "bills-body", "bills-progress"
    box_hint = _("Search plate, car or customer")
    box_name = _("Search the paid bills")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["search"].widget.attrs["hx-include"] = "closest form"


class WorkshopProfileForm(forms.Form):
    """The Workshop profile's boxes (PROFILE-3). Each typed box keeps the value the page opened
    with, in a hidden opening value, so changes() gives only what this person changed, and two
    owners saving at once never undo each other (PROFILE-14, ADR-0030). The logo and Remove the
    logo are actions: they have no opening value."""

    logo = forms.FileField(
        label=_("New logo"),
        required=False,
        help_text=_(
            "A PNG or JPEG, at least 300 pixels wide. It prints in place of the workshop's "
            "name, so choose one that shows the name."
        ),
        # The browser's own file box, which names the file chosen. Its accept list only helps
        # the picker: Pillow decides (PROFILE-8).
        widget=forms.FileInput(
            attrs={"class": "field__input profile-file", "accept": "image/png,image/jpeg"}
        ),
    )
    remove_logo = forms.BooleanField(label=_("Remove the logo"), required=False)
    # No length here beyond a guard: a browser sends each line break as two characters, and
    # the address is judged line by line once tidied (PROFILE-3, PROFILE-4).
    address = forms.CharField(
        label=_("Address"),
        required=False,
        max_length=500,
        help_text=_("Up to 3 lines, as they print."),
        widget=forms.Textarea(attrs={"class": "field__input profile-address", "rows": 3}),
    )
    phone = forms.CharField(
        label=_("Phone"),
        required=False,
        max_length=PHONE_MAX_LENGTH,
        help_text=_("As it prints, like +91 90000 00001."),
        widget=forms.TextInput(
            attrs={"class": "field__input", "inputmode": "tel", "autocomplete": "off"}
        ),
    )
    email = forms.EmailField(
        label=_("Email"),
        required=False,
        max_length=EMAIL_MAX_LENGTH,
        widget=forms.EmailInput(
            attrs={"class": "field__input", "autocomplete": "off", "spellcheck": "false"}
        ),
    )
    contact_name = forms.CharField(
        label=_("Name"),
        required=False,
        max_length=CONTACT_NAME_MAX_LENGTH,
        widget=forms.TextInput(
            attrs={
                "class": "field__input",
                "autocomplete": "off",
                "autocapitalize": "words",
                "spellcheck": "false",
            }
        ),
    )
    contact_phone = forms.CharField(
        label=_("Phone"),
        required=False,
        max_length=PHONE_MAX_LENGTH,
        widget=forms.TextInput(
            attrs={"class": "field__input", "inputmode": "tel", "autocomplete": "off"}
        ),
    )

    def __init__(self, *args, letterhead=None, **kwargs):
        """`letterhead` is the newest version, whose boxes the page opens with."""
        super().__init__(*args, **kwargs)
        self.has_logo = letterhead is not None and letterhead.has_logo
        for box in TYPED_BOXES:
            self.fields[box].initial = getattr(letterhead, box) if letterhead else ""
            self.fields[box].show_hidden_initial = True

    def clean_logo(self):
        """The logo as it would be kept, from the file chosen; None when none was."""
        chosen = self.cleaned_data["logo"]
        return logo_from_file(chosen) if chosen else None

    def clean_address(self):
        address = tidy_address(self.cleaned_data["address"])
        if problem := address_problem(address):
            raise ValidationError(problem)
        return address

    def clean_phone(self):
        return _phone(self.cleaned_data["phone"])

    def clean_contact_phone(self):
        return _phone(self.cleaned_data["contact_phone"])

    def clean_contact_name(self):
        return tidy_name(self.cleaned_data["contact_name"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("logo") and cleaned.get("remove_logo"):
            self.add_error("remove_logo", _("Choose a new logo or remove the logo, not both."))
        if (
            cleaned.get("contact_name")
            and "contact_phone" in cleaned
            and not cleaned["contact_phone"]
        ):
            self.add_error("contact_phone", CONTACT_PHONE_NEEDED)
        return cleaned

    def changes(self):
        """The typed boxes this person changed since the page opened (PROFILE-14). Each box is
        compared with its opening value as both would be kept, tidied: a browser may send a
        box's line breaks one way and its opening value another, and a box changed only by its
        spaces is no change, so neither is ever laid over another owner's newer save."""
        found = {}
        for box in TYPED_BOXES:
            if box not in self.changed_data:
                continue
            opening = (
                self.fields[box]
                .hidden_widget()
                .value_from_datadict(self.data, self.files, self.add_initial_prefix(box))
            )
            if TIDY[box](opening or "") != self.cleaned_data[box]:
                found[box] = self.cleaned_data[box]
        return found

    def ask_for_the_logo_again(self):
        """After a refused save, the file box comes back empty: when it held a logo that was
        fine, its error says to choose it again (PROFILE-12)."""
        if self.cleaned_data.get("logo") and not self.has_error("logo"):
            self.add_error("logo", CHOOSE_AGAIN)


#: How each typed box is kept, so an opening value compares as the box does.
TIDY = {
    "address": tidy_address,
    "phone": tidy_spaces,
    "email": str.strip,
    "contact_name": tidy_name,
    "contact_phone": tidy_spaces,
}


def _phone(typed):
    """A phone as it prints, tidied, or its problem raised (PROFILE-5)."""
    phone = tidy_spaces(typed)
    if problem := phone_problem(phone):
        raise ValidationError(problem)
    return phone
