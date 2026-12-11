"""Reads for vehicles (apps/vehicles/selectors.py) that need no database. Numbers here are
plainly fake, like 9000000001: never a real one."""

import pytest

from apps.vehicles.selectors import whatsapp_chat_url

CHAT = "https://wa.me/919000000001"


@pytest.mark.parametrize(
    "number",
    [
        "9000000001",
        "09000000001",
        "919000000001",
        "+919000000001",
        "+91 90000 00001",
        "+91-90000-00001",
        "(+91) 90000-00001",
    ],
)
def test_print_9_a_mobile_written_as_people_write_it_opens_its_chat(number):
    assert whatsapp_chat_url(number) == CHAT


def test_print_9_every_mobile_start_opens_a_chat():
    for start in "6789":
        assert whatsapp_chat_url(f"{start}000000001") == f"https://wa.me/91{start}000000001"


@pytest.mark.parametrize(
    "number",
    [
        "",
        None,
        "not a number",
        # A landline, which after its 0 starts with neither 6, 7, 8 nor 9.
        "04800000000",
        # A 10-digit number starting 5: no Indian mobile does.
        "5000000001",
        # Too few, or too many, digits, never cut down to ten.
        "900000000",
        "90000000011",
        "0091 9000000001",
        "+91 0 9000000001",
        "+44 7000 000001",
    ],
)
def test_print_9_any_other_number_opens_no_chat_never_a_guess(number):
    assert whatsapp_chat_url(number) == ""
