"""The modules of jobs (docs/MODULES.md), for the module list (ADR-0011)."""

from django.utils.translation import gettext_lazy as _

from apps.workshops.modules import Module

MODULES = (
    Module("live_board", _("Live board")),
    Module("job_card", _("Job card")),
    # An amount on each job, with Later and the card's total (JOB-73 to JOB-76).
    Module("job_amounts", _("Job amounts")),
    # Here, not in vehicles: it reads job cards, for old plates and the last customer.
    Module("known_plate", _("Known plate")),
    # The cars whose work is done, with Mark Completed and its undo (COMPLETED-1).
    Module("completed_list", _("Completed list")),
    # A visit that ends with nothing to pay, from the job card's menu, and its undo
    # (NOCHARGE-1). The bill of 0 points to it.
    Module("no_charge", _("No charge")),
    # The jobs a visit left not done: the note on the car's next card, and the list of the cars
    # that have not come back (FOLLOW-1).
    Module("follow_up", _("Follow-up")),
    # The page Settings, what an owner's workshop does its own way: it starts with the spare parts
    # markup (PART-32).
    Module("workshop_settings", _("Workshop settings")),
)
