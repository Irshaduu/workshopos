"""Everything a job card's page holds, as one set of forms (ADR-0005, docs/rules/job-card.md): its
boxes, and its lists, each with a form for every saved row and its new rows. Each form by itself is
in forms.py, and knows nothing of the others."""

import re
from dataclasses import dataclass

from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.forms import opened_with
from apps.core.text import tidy_spaces
from apps.jobs.card_total import CardTotal
from apps.jobs.forms import (
    OTHER_STARTS_AT,
    ConcernForm,
    JobCardForm,
    JobLineForm,
    NewConcerns,
    NewJobLines,
    NewPricedJobLines,
    PricedJobLineForm,
    form_for,
)


@dataclass(frozen=True)
class LostChange:
    """What a person changed on a row that someone else took off the card meanwhile: the row's
    words as the page opened with them, and the words typed there, empty when only its status or
    its tick changed (JOB-71)."""

    row: str
    typed: str

    @property
    def words(self):
        if self.typed:
            return _(
                "%(row)s was taken off this card while you had it open, so what you typed there "
                "was not saved: %(typed)s. Type it again if it is still needed."
            ) % {"row": self.row, "typed": self.typed}
        return _(
            "%(row)s was taken off this card while you had it open, so your change to it was not "
            "saved."
        ) % {"row": self.row}


def lost_changes(data, rows, form_class, word):
    """What this send changed on rows that are not on the card any more. Each sent box says what it
    opened with, so a row nobody touched, or one emptied here too, is not named (JOB-71). One with
    something wrong in it, like an amount that is no figure, is named too: it has no box any more
    that could say so."""
    there = {str(row.pk) for row in rows}
    named_by = form_class.named_by
    lost = []
    for name in data:
        sent = re.fullmatch(rf"{word}-([0-9a-f-]{{36}})-{named_by}", name)
        if sent is None or sent[1] in there:
            continue
        prefix = f"{word}-{sent[1]}"
        form = form_class(data, prefix=prefix, empty_permitted=True, use_required_attribute=False)
        words = tidy_spaces(data[name])
        if words and form.has_changed():
            typed = words if named_by in form.changed_data else ""
            lost.append(LostChange(opened_with(form, named_by) or "", typed))
    return lost


def marks_not_taken(job_rows, lines):
    """What is said of each tick and each Later of a send that its job did not take, though the rest
    was saved. `lines` are the card's jobs as they are now. A job is done or for later, never both,
    so the one that someone else put on it while this page was open stays (JOB-75). A job typed
    again keeps its state when its page did not show it (JOB-37), and one for later stays so
    (JOB-80)."""
    by_key = {line.pk: line for line in lines}
    by_words = {line.text.lower(): line for line in lines}
    said = []
    for key, changes in job_rows.saved_changes():
        line = by_key.get(key)
        if line is not None and changes.get("done") and line.later:
            said.append((line, PUT_OFF_MEANWHILE))
        elif line is not None and changes.get("later") and line.done:
            said.append((line, DONE_MEANWHILE))
    for row in job_rows.new_rows():
        line = by_words.get(tidy_spaces(row["text"]).lower())
        if line is not None and line.later and not row.get("later"):
            said.append((line, FOR_LATER_ALREADY))
        elif line is not None and row["done"] and not line.done:
            said.append((line, NOT_DONE_ALREADY))
        elif line is not None and row.get("later") and not line.later:
            said.append((line, NOT_PUT_OFF_ALREADY))
    return [words % {"job": line.text} for line, words in said]


PUT_OFF_MEANWHILE = _(
    "%(job)s was put off for later while your page was open, so your tick was not saved. If it was "
    "done, the office takes Later off it first."
)
DONE_MEANWHILE = _(
    "%(job)s was ticked done while your page was open, so it was not put off. If it was not done, "
    "untick it first."
)
FOR_LATER_ALREADY = _(
    "%(job)s is on this card already, for later, and stays so. The office takes Later off it when "
    "it is wanted."
)
NOT_DONE_ALREADY = _(
    "%(job)s was on this card already, not done, so your tick was not saved. Tick it there if it "
    "is done."
)
NOT_PUT_OFF_ALREADY = _(
    "%(job)s was on this card already, so it was not put off. Put it off there if it is for later."
)


def taken_off(jobs):
    """Of the jobs that a save took off its card, each that had an amount, with what it came to, in
    words: a price never goes unseen (JOB-36)."""
    return [
        _("%(job)s, %(amount)s, was taken off.")
        % {"job": job.text, "amount": floatformat(job.amount, "-2g")}
        for job in jobs
        if job.amount is not None
    ]


@dataclass
class RowList:
    """One list on the page: a form for each saved row, with its key in its names, and the
    new rows. So a row someone else removed is simply not there to save (JOB-43), and a row
    someone else added after this page opened is left alone. What a row is, and which of its boxes
    names it, is its form's to say (RowForm)."""

    words: dict
    saved: list
    new: object

    @classmethod
    def of(cls, rows, form_class, new_rows, word, words, *, data=None, locked=False):
        saved = []
        for number, row in enumerate(rows, start=1):
            prefix = f"{word}-{row.pk}"
            sent = data is not None and f"{prefix}-{form_class.named_by}" in data
            form = form_class(
                data if sent else None,
                prefix=prefix,
                initial=form_class.opening_of(row),
                empty_permitted=True,
                use_required_attribute=False,
            )
            form.key = row.pk
            # Nobody types on an ended card, so its boxes offer no names.
            form.fields[form.named_by].widget.offers_names = not locked
            label(form, words, number)
            saved.append(form)
        new = None if locked else new_rows(data, prefix=f"{word}s")
        if new is not None:
            for form in new:
                label(form, words)
        return cls(words=words, saved=saved, new=new)

    def blank(self):
        """The row a script copies when the open row is typed into (JOB-35)."""
        form = self.new.empty_form
        label(form, self.words)
        return form

    def is_valid(self):
        # Each is asked, so every row's errors show at once.
        checks = [form.is_valid() for form in self.saved if form.is_bound]
        return all(checks) and (self.new is None or self.new.is_valid())

    def saved_changes(self):
        """Each saved row this person changed: its key, and what changed."""
        return [
            (form.key, form.changes())
            for form in self.saved
            if form.is_bound and form.has_changed()
        ]

    def new_rows(self):
        """Each new row with words in it. A status or a tick alone is not typing (JOB-35)."""
        return [form.cleaned_data for form in self.new if form.cleaned_data.get(form.named_by)]

    def shown(self):
        """The keys of the saved rows that the page which sent this showed."""
        return [form.key for form in self.saved if form.is_bound]

    def forms(self):
        return [*self.saved, *(self.new.forms if self.new is not None else [])]

    def refuse(self, problem):
        """Shows why a service refused one of this list's rows, next to that row: a saved one by its
        key, a new one by what was typed in it, which the service got as it stands."""
        for form in self.saved:
            if form.key == problem.row:
                form.refuse(problem)
        for form in self.new:
            if form.cleaned_data is problem.row:
                form.refuse(problem)

    def mark(self, to_check):
        """Puts the mark Check spelling on each row whose name needs it, as the page shows it, saved
        or just typed. `to_check` is asked once, for all of them (NAME-20)."""
        shown = [(form, form[form.named_by].value() or "") for form in self.forms()]
        wrong = to_check({name for _form, name in shown})
        for form, name in shown:
            form.fields[form.named_by].widget.to_check = name in wrong


def label(form, words, number=None):
    """Every box of a list has a name for a screen reader (docs/DESIGN.md)."""
    for name, field in form.fields.items():
        field.widget.attrs["aria-label"] = (
            words[name] % {"number": number} if number else words[f"new_{name}"]
        )


CONCERN_WORDS = {
    "text": _("Concern %(number)d"),
    "status": _("Status of concern %(number)d"),
    "new_text": _("New concern"),
    "new_status": _("Status of the new concern"),
}
JOB_LINE_WORDS = {
    "text": _("Job %(number)d"),
    "done": _("Job %(number)d done"),
    "amount": _("Amount of job %(number)d"),
    "later": _("Job %(number)d for later"),
    "new_text": _("New job"),
    "new_done": _("The new job done"),
    "new_amount": _("Amount of the new job"),
    "new_later": _("The new job for later"),
}


def initial_of(card):
    """What a saved card's boxes open with."""
    car = card.car
    customer = card.customer
    return {
        "plate": card.plate,
        "brand": car.car_model.brand.name,
        "car_model": car.car_model.name,
        "chassis_code": car.chassis_code,
        "vin": car.vin,
        "colour": car.colour,
        "colour_other": car.colour_other or OTHER_STARTS_AT,
        "mileage": card.mileage,
        "lead_mechanic": card.lead_mechanic_id,
        "admitted_date": card.admitted_date,
        "note": card.note,
        "customer_name": customer.name if customer else "",
        "contact_number": customer.contact_number if customer else "",
    }


def initial_of_a_new_card():
    return {
        "admitted_date": timezone.localdate(),
        "colour": "",
        "colour_other": OTHER_STARTS_AT,
    }


def asks_what_it_names():
    """What makes a new card's plate box ask the server what the plate names, when the box
    is left (KNOWN-4, ADR-0016). A newer ask replaces an older one (KNOWN-5)."""
    return {
        "hx-get": reverse("jobs:known_plate"),
        "hx-trigger": "change",
        "hx-target": "#known-plate",
        "hx-swap": "innerHTML",
        "hx-sync": "this:replace",
    }


def was_sent(data, line):
    """Whether a page that sent this had a row for this job."""
    return data is not None and f"job_line-{line.pk}-{JobLineForm.named_by}" in data


def total_as_typed(data):
    """What a card comes to as its page has it now, while someone types (JOB-76): every row of jobs
    that it sent, a saved one or a new one. It reads no record: the page sends all that counts."""
    row = re.compile(rf"(job_line-[0-9a-f-]{{36}}|job_lines-\d+)-{PricedJobLineForm.named_by}")
    sent = [row.fullmatch(name) for name in data]
    return _total_of(PricedJobLineForm(data, prefix=match[1]) for match in sent if match)


def _total_of(rows):
    """What these rows come to. The same words twice are one job, as the save has it, or the figure
    for the call would count that job twice (JOB-37, JOB-80)."""
    jobs = {}
    for form in rows:
        if (job := form.job_now()) is not None:
            words = tidy_spaces(form[form.named_by].value()).lower()
            jobs[words] = jobs[words].typed_again(job) if words in jobs else job
    return CardTotal.of(jobs.values())


@dataclass
class CardForms:
    """Everything a job card's page holds: its boxes and its two lists. `prices` says whether this
    person prices the work, so each job has its amount and its Later. For anyone else `later` has
    the words of the jobs put off, which have no row there (JOB-75)."""

    main: JobCardForm
    concerns: RowList
    job_lines: RowList
    prices: bool
    later: list

    @classmethod
    def of(cls, user, workshop, branch, *, card=None, data=None):
        locked = card is not None and card.has_ended
        form_class = form_for(user)
        opening = initial_of(card) if card else initial_of_a_new_card()
        main = form_class(
            data,
            workshop=workshop,
            branch=branch,
            mechanic_key=card.lead_mechanic_id if card else None,
            # Only this form's boxes: what a role may not see never reaches its form.
            initial={box: value for box, value in opening.items() if box in form_class.base_fields},
        )
        if card is None:
            # Only a new card is filled from a known plate (KNOWN-4).
            main.fields["plate"].widget.attrs.update(asks_what_it_names())
        concerns = list(card.concerns.all()) if card else []
        lines = list(card.job_lines.all()) if card else []
        later = []
        prices = user.has_perm("jobs.save_prices")
        if not prices:
            # One that was put off while its page was open is still a row there, so what was typed
            # on it is read, and not taken for a row that is gone (JOB-71).
            later = [line for line in lines if line.later and not was_sent(data, line)]
            lines = [line for line in lines if line not in later]
        return cls(
            main=main,
            concerns=RowList.of(
                concerns,
                ConcernForm,
                NewConcerns,
                "concern",
                CONCERN_WORDS,
                data=data,
                locked=locked,
            ),
            job_lines=RowList.of(
                lines,
                PricedJobLineForm if prices else JobLineForm,
                NewPricedJobLines if prices else NewJobLines,
                "job_line",
                JOB_LINE_WORDS,
                data=data,
                locked=locked,
            ),
            prices=prices,
            later=[line.text for line in later],
        )

    def is_valid(self):
        # Each is asked, so every error shows at once.
        checks = [self.main.is_valid(), self.concerns.is_valid(), self.job_lines.is_valid()]
        return all(checks)

    def left_out(self, card, *, saved):
        """What this send changed that is not on this card as it is now, in words: on rows that
        someone else took off, before the send or while it waited for the card (JOB-71); and, once
        it is saved, a tick or a Later that its job did not take (JOB-37, JOB-75, JOB-80)."""
        sent, lines = self.main.data, list(card.job_lines.all())
        job_form = PricedJobLineForm if self.prices else JobLineForm
        lost = lost_changes(sent, card.concerns.all(), ConcernForm, "concern")
        lost += lost_changes(sent, lines, job_form, "job_line")
        words = [change.words for change in lost]
        if saved:
            words += marks_not_taken(self.job_lines, lines)
        return words

    def refuse(self, refused):
        """Shows a service's refusal next to its box, or above the form when the box is not on
        this form."""
        if not hasattr(refused, "error_dict"):
            self.main.add_error(None, refused)
            return
        for name, errors in refused.error_dict.items():
            self.main.add_error(name if name in self.main.fields else None, errors)

    def refuse_rows(self, refused):
        """Shows each refused row's problem next to that row (RowsRefused)."""
        for problem in refused.problems:
            self.concerns.refuse(problem)
            self.job_lines.refuse(problem)

    def total(self):
        """What the card comes to, as its boxes stand (JOB-74, JOB-76). Only for a person who prices
        the work: nobody else's rows have an amount."""
        return _total_of(self.job_lines.forms())

    def problems(self):
        """Everything that stopped this save, each named by what it holds (JOB-44)."""
        found = [
            (self.main[name].label, error)
            for name, errors in self.main.errors.items()
            if name in self.main.fields
            for error in errors
        ]
        found += [(_("Job card"), error) for error in self.main.non_field_errors()]
        for row_list, word in ((self.concerns, _("Concern")), (self.job_lines, _("Job"))):
            for form in row_list.forms():
                words = form[form.named_by].value() or ""
                named = f"{word}, {words}" if words else word
                found += [(named, error) for errors in form.errors.values() for error in errors]
            if row_list.new is not None:
                found += [(word, error) for error in row_list.new.non_form_errors()]
        return found
