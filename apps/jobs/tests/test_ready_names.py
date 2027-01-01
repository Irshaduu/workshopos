"""The ready lists of jobs and of concerns as they are written (apps/jobs/ready_names.py,
docs/rules/names.md)."""

from datetime import date

import pytest

from apps.core.ready_names import ENDS, FACES, HANDS, LEVELS, SIDES, names_offered, words_not_known
from apps.core.text import kept_as_typed
from apps.inventory.ready_parts import USED_UP
from apps.jobs.follow_up_selectors import inspection_words
from apps.jobs.models import CONCERN_MAX_LENGTH, JOB_MAX_LENGTH
from apps.jobs.ready_names import READY_CONCERNS, READY_JOBS, WORDS_KNOWN

LISTS = [
    pytest.param(READY_JOBS, JOB_MAX_LENGTH, id="jobs"),
    pytest.param(READY_CONCERNS, CONCERN_MAX_LENGTH, id="concerns"),
]

#: Jobs as an old Excel bill has them: what was done, in place of the name of the work.
ON_OLD_BILLS = """
    Steering tie rod end replaced; Transfer case cleaned; Transfer case Oil replaced;
    Front and rear differential oil replaced; Front left axle wheel side replaced;
    Front right wheel bearing replaced; Front shock absorbers replaced; Engine mounts replaced;
    Rear left shock bolt replaced; Propeller shaft center bearing replaced;
    Strut kit front replaced; Windshield washer cap replaced; Cabin filter cleaned;
    Tire pressure sensor replaced;
    Fender liner installed; DPF Pressure sensor replace, Data reset; Oxygen sensor replaced X2;
    ECM Wiring diagnose and repair; Exhaust removal and installation, Gasket replaced;
    Engine oil, Oil filter replace; Fuel gauge repair
"""


@pytest.mark.parametrize(("ready_list", "longest"), LISTS)
def test_name_15_no_name_is_twice_on_its_list_and_no_other_name_is_a_name(ready_list, longest):
    names = [one.with_sides().lower() for one in ready_list.names]
    assert len(names) > 100
    assert sorted({name for name in names if names.count(name) > 1}) == []
    others = {
        f"{other} {one.work}".strip().lower() for one in ready_list.names for other in one.also
    }
    assert sorted(others & set(names)) == []


@pytest.mark.parametrize(("ready_list", "longest"), LISTS)
def test_every_name_is_written_as_a_card_shows_it_and_fits_its_column(ready_list, longest):
    wrong = []
    for one in ready_list.names:
        name = one.with_sides()
        every_side = [pair[0] for pair in (ENDS, HANDS, LEVELS, FACES) if pair[0] in one.sides]
        if (
            name != kept_as_typed(name)
            or not name[0].isupper()
            or not set(one.sides) <= set(SIDES)
            or len(one.with_sides(every_side)) > longest
        ):
            wrong.append(name)
    assert wrong == []


@pytest.mark.parametrize(("ready_list", "longest"), LISTS)
def test_every_name_is_offered_when_it_is_typed_in_full(ready_list, longest):
    hidden = [
        name
        for one in ready_list.names
        if (name := one.with_sides())
        not in [offered.name for offered in names_offered(name, [], ready_list)]
    ]
    assert hidden == []


def test_name_18_a_job_is_made_from_every_part_that_can_be_replaced():
    names = {one.with_sides() for one in READY_JOBS.names}

    assert {
        "Oil filter replacement",
        "Air filter cleaning",
        "Steering rack repair",
        "Engine removal and installation",
        "Wheel alignment",
    } <= names
    # Nobody replaces a brake cleaner, or the fuel in the tank.
    assert not names & {f"{part.name} replacement" for part in USED_UP}


def test_name_18_what_was_done_finds_the_name_of_the_work():
    """A job card shows it before the work too (JOB-34), and people type it as the old bills had
    it."""

    def first(typed):
        return names_offered(typed, [], READY_JOBS)[0].name

    assert first("front shock absorbers replaced") == "Front shock absorber replacement"
    assert first("strut kit front replaced") == "Front strut kit replacement"
    assert first("transfer case cleaned") == "Transfer case cleaning"
    assert first("oil change") == "Engine oil replacement"
    assert first("exhaust pipe removed") == "Exhaust pipe removal and installation"


@pytest.mark.parametrize("month", range(1, 13))
def test_name_20_the_job_that_the_system_writes_itself_has_no_mark(month):
    """Inspection on 12 Nov 2026 (FOLLOW-6), in any month."""
    assert words_not_known(inspection_words(date(2026, month, 12)), WORDS_KNOWN) == []


def test_name_20_the_jobs_of_old_bills_get_no_mark_and_slips_do():
    def marked(names):
        return [name.strip() for name in names.split(";") if words_not_known(name, WORDS_KNOWN)]

    assert marked(ON_OLD_BILLS) == []
    slips = "Frnt brak pad; Front brake paf; Bra; TTMMCC; Break pad; Coolent; Weel bearing; Axel"
    assert marked(slips) == slips.split("; ")
