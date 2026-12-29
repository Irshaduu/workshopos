"""What the tests of a purchase share: typing one from a made-up bill, and saving it as its page
does (docs/rules/stock.md)."""

import re
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.core.tests.page_reader import FormReader
from apps.inventory.tests.factories import StockMovementFactory
from apps.suppliers.purchase_check import Answers, TypedLine, TypedPurchase
from apps.suppliers.selectors import lines_of, purchase_stamp
from apps.suppliers.services import Asks, add_purchase, change_purchase
from apps.workshops.models import Branch


def branch_of(workshop):
    return Branch.objects.for_workshop(workshop).first()


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def a_line(product, quantity="10", amount="10000", key=None):
    """One line of a bill, as it is typed."""
    return TypedLine(product.pk, Decimal(quantity), Decimal(amount), key)


def a_bill(*lines, total=None, came_on=None, number="", dated=None):
    """A bill as a person types it: its lines, and a total that is the lines' sum unless it is
    given."""
    total = sum((line.amount for line in lines), Decimal("0")) if total is None else total
    return TypedPurchase(
        came_on=came_on or timezone.localdate(),
        total=Decimal(total),
        lines=lines,
        bill_number=number,
        bill_date=dated,
    )


def counted(product, quantity, days_ago=0, hour=12, **more):
    """A count of a product's shelf, as the system then said."""
    day = datetime.combine(ago(days_ago), time(hour))
    return StockMovementFactory(
        counted=True,
        workshop=product.workshop,
        product=product,
        quantity=Decimal(quantity),
        happened_at=timezone.make_aware(day),
        **more,
    )


def save(member, shop, bill, answers=None, key=None):
    """Saves a purchase as its page does, with these answers, or with none."""
    return add_purchase(
        member.workshop,
        branch_of(member.workshop),
        shop.pk,
        key or uuid.uuid7(),
        member.user,
        bill,
        *([answers] if answers else []),
    )


def asked(send):
    """What a save asks before it saves anything."""
    try:
        send()
    except Asks as card:
        return card.check.questions
    raise AssertionError("It was saved with no question.")


def save_answered(member, shop, bill, key=None, **answers):
    """Saves a purchase that asks, with its card's own answers."""
    key = key or uuid.uuid7()
    first = Answers(gst=answers.get("gst"))
    questions = asked(lambda: save(member, shop, bill, first, key))
    if questions.left is not None:
        # As the card's box holds it: what the question started with, unless another was typed.
        answers["gst"] = questions.left.gst
    return save(member, shop, bill, Answers(asked=questions.token, **answers), key)


def change(member, purchase, changed, typed, answers=None, *, opened=None, **more):
    """Changes these boxes of a purchase, as a page that opened on it as it is now."""
    workshop, branch = member.workshop, branch_of(member.workshop)
    if opened is None:
        opened = stamp_of(purchase)
    return change_purchase(
        workshop,
        branch,
        purchase.pk,
        more.pop("key", None) or uuid.uuid7(),
        member.user,
        typed=typed,
        changed=set(changed),
        opened=opened,
        reason=more.pop("reason", "The bill says so"),
        **({"answers": answers} if answers else {}),
        **more,
    )


def change_answered(member, purchase, changed, typed, *, reopened=False, gst=None, **answers):
    """The same for a change that asks first, with its card's own answers."""
    first = Answers(gst=gst, reopened=reopened)
    questions = asked(lambda: change(member, purchase, changed, typed, first))
    if questions.left is not None:
        gst = questions.left.gst
    given = Answers(asked=questions.token, gst=gst, reopened=reopened, **answers)
    return change(member, purchase, changed, typed, given)


def saved_lines(purchase):
    return lines_of(purchase.workshop, purchase.branch, purchase)


def stamp_of(purchase):
    """What a page opened on this purchase holds of its money."""
    purchase.refresh_from_db()
    return purchase_stamp(purchase, saved_lines(purchase))


# What the tests of its pages share.


def content(response):
    """The page itself, with no bar, menu or sidebar round it."""
    html = response.text
    return html[html.index('<main class="app-main">') : html.index("</main>")]


def part_of(html, start, end):
    """One part of a page, from its start to its own end."""
    begin = html.index(start)
    return html[begin : html.index(end, begin)]


def words_of(html):
    """What a part of a page says, as a person reads it, without its icons."""
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", "", html, flags=re.DOTALL))
    return " ".join(plain.replace("&#8377;", "Rs").replace("&#x27;", "'").split())


def as_sent(response):
    """What a purchase's page sends when its own button is pressed: the form's address and every box
    the page holds, as a browser reads them."""
    reader = FormReader("purchase-form")
    reader.feed(response.text)
    action = re.search(r'<form id="purchase-form" action="([^"]+)"', response.text)[1]
    return action.replace("&amp;", "&"), reader.sent


def a_row_in(html):
    """The first row of a purchase's page, or of an answer that brings one."""
    return part_of(html, '<tbody class="long__row line"', "</tbody>")


def fill(sent, product, quantity, amount):
    """Types a product's two boxes in what a page sends: in its first row with no quantity yet, or
    in a new one, as the search gives it."""
    rows = [
        name.removeprefix("row-")
        for name, key in sent.items()
        if name.startswith("row-") and key == str(product.pk)
    ]
    free = next((row for row in rows if not sent[f"quantity-{row}"]), None) or str(uuid.uuid7())
    return sent | {
        f"row-{free}": str(product.pk),
        f"quantity-{free}": quantity,
        f"amount-{free}": amount,
    }


def question_in(html):
    """The one card of a save that asks, on its page (STOCK-37)."""
    return part_of(html, 'id="ask"', "</dialog>")
