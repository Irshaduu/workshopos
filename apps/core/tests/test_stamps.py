"""A stamp of what a page showed (apps/core/stamps.py)."""

from decimal import Decimal

import pytest

from apps.core.money import PaymentMethod
from apps.core.stamps import STAMP_LETTERS, stamp_of

SHOWN = [("Clutch plate", Decimal("43000.00")), None, 45230]


def test_the_same_words_and_figures_have_one_stamp():
    assert stamp_of(SHOWN) == stamp_of([("Clutch plate", Decimal("43000.00")), None, 45230])
    assert len(stamp_of(SHOWN)) == STAMP_LETTERS
    assert stamp_of(SHOWN).isalnum()


def test_a_figure_has_one_stamp_however_it_came():
    """A preview is stamped as its page opens and again at the save, from two reads."""
    assert stamp_of([Decimal("43000")]) == stamp_of([Decimal("43000.00")])
    assert stamp_of([(Decimal("2.5"), None)]) == stamp_of([[Decimal("2.50"), None]])
    assert stamp_of([PaymentMethod.CASH]) == stamp_of(["cash"])


@pytest.mark.parametrize(
    "other",
    [
        pytest.param([("Clutch plates", Decimal("43000.00")), None, 45230], id="another word"),
        pytest.param([("Clutch plate", Decimal("43000.01")), None, 45230], id="another figure"),
        pytest.param([("Clutch plate", Decimal("43000.00")), 45230, None], id="another order"),
        pytest.param([("Clutch plate", Decimal("43000.00")), "None", 45230], id="a word for none"),
        pytest.param([("Clutch", "plate", Decimal("43000.00")), None, 45230], id="cut elsewhere"),
    ],
)
def test_anything_else_has_another(other):
    assert stamp_of(other) != stamp_of(SHOWN)
