"""Checks what an owner types on the page Settings (docs/rules/parts.md, PART-32, PART-37)."""

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.core.forms import WordsField, asks_as_it_is_typed, opened_with, text_box
from apps.core.numbers import typed_number
from apps.jobs.models import MARKUP_MOST

MARKUP_WORDS = gettext_lazy("Type a whole number from 0 to 999, like 40.")
#: No saved markup is below 0, so an opening value that cannot be read is never the one of now.
NOT_READ = -1


class MarkupField(forms.IntegerField):
    """The box for a whole percent, or left empty for none. It is read as every number a person
    types is (ADR-0047): Python alone would also take 4_0 for 40, and the digits of other scripts.
    """

    widget = forms.TextInput(attrs={"inputmode": "numeric"})
    default_error_messages = {"invalid": MARKUP_WORDS}

    def __init__(self, **kwargs):
        super().__init__(
            min_value=0,
            max_value=MARKUP_MOST,
            error_messages={"min_value": MARKUP_WORDS, "max_value": MARKUP_WORDS},
            **kwargs,
        )

    def to_python(self, value):
        if isinstance(value, str) and (value := value.strip()):
            value = typed_number(value, self)
        return super().to_python(value)


class SettingsForm(forms.Form):
    """What a workshop does its own way, as its owner types it. It starts with one box. The box
    keeps what the page opened with, in a hidden opening value, so a number that someone else
    changed meanwhile is never written over unseen (PART-37). Why is asked only of a change, by the
    service, so the page shows that box only then."""

    #: The line under the box, which says what the number does.
    line_id = "markup-says"

    spare_markup = MarkupField(
        label=gettext_lazy("Spare parts markup"),
        required=False,
        help_text=gettext_lazy(
            "A percent, put on what the shop asks, for each part bought for a car. The person who "
            "types the shop price sees the customer price fill, and may type another. A price that "
            "is saved already never moves."
        ),
    )
    reason = WordsField(
        label=gettext_lazy("Why does it change?"),
        required=False,
        max_length=255,
        help_text=gettext_lazy("Kept in the change history, with what it was."),
        widget=text_box(),
    )

    def __init__(self, *args, saved, **kwargs):
        super().__init__(*args, **kwargs)
        self.saved = saved
        box = self.fields["spare_markup"]
        box.initial = saved.spare_markup
        box.show_hidden_initial = True
        box.widget.attrs |= {
            "class": "field__input num",
            "autocomplete": "off",
            **asks_as_it_is_typed(
                reverse("jobs:markup_line"),
                boxes=[self.auto_id % "spare_markup"],
                line=self.line_id,
            ),
        }

    def opened(self):
        """What the box held as the page opened."""
        try:
            return self.fields["spare_markup"].to_python(opened_with(self, "spare_markup"))
        except ValidationError:
            return NOT_READ

    def moved_to(self, now):
        """Shows beside the box that someone else changed it meanwhile, and to what. What was typed
        stays. The page goes on from the number of now, so the next save is judged from that: the
        person has seen it (as a job's amount, JOB-79)."""
        if now is None:
            words = _("It was emptied while your page was open. Check it, then save again.")
        else:
            words = _(
                "It was changed to %(markup)s while your page was open. Check it, then save again."
            ) % {"markup": f"{now}%"}
        self.add_error("spare_markup", words)
        self.data = self.data.copy()
        self.data[self.add_initial_prefix("spare_markup")] = "" if now is None else now
