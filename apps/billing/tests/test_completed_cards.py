"""A completed card's bill (docs/rules/completed-list.md): the settle box settles it as it
settles an open card, and a card still open is completed by its settle, in the same step
(COMPLETED-13, SETTLE-23)."""

import pytest

from apps.jobs.models import StepKind
from apps.jobs.services import mark_completed

pytestmark = pytest.mark.django_db


def kinds(card):
    return [step.kind for step in card.steps.all()]


def test_completed_13_the_settle_box_settles_a_completed_card(office):
    card = office.card()
    mark_completed(office.workshop, office.branch, card.pk, office.by)

    bill = office.settle(card)

    card.refresh_from_db()
    assert card.is_settled
    assert bill.job_card_id == card.pk
    assert kinds(card).count(StepKind.COMPLETED) == 1
    assert kinds(card)[-1] == StepKind.SETTLED


def test_completed_13_settling_a_card_still_open_completes_it_in_the_same_step(office):
    card = office.card()

    office.settle(card)

    card.refresh_from_db()
    assert card.is_settled
    assert kinds(card)[-2:] == [StepKind.COMPLETED, StepKind.SETTLED]
