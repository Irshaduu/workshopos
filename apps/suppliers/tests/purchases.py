"""What the tests of a purchase share: typing one from a made-up bill, and saving it as its page
does (docs/rules/stock.md)."""

import re
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.core.tests.page_reader import FormReader
from apps.inventory.tests.factories import StockMovementFactory
from apps.suppliers.purchase_check import (
    Answers,
    Said,
    TypedLine,
    TypedPurchase,
    ask_on_the_page,
    typed_as,
)
from apps.suppliers.selectors import lines_of, purchase_stamp
from apps.suppliers.services import Asks, add_purchase, change_purchase
from apps.workshops.models import Branch

#: What the page says of a usual bill's total (STOCK-59).
MATCHES_AT_18 = "Matches the bill. GST 18% is added."
#: What the boxes under the total start with, while the page cannot say what is left (STOCK-24).
CHECK_FIRST = (
    "First check the amounts and the total: is a product missing, or a figure typed wrong?"
)


def branch_of(workshop):
    return Branch.objects.for_workshop(workshop).first()


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def a_line(product, quantity="10", amount="10000", key=None):
    """One line of a bill, as it is typed."""
    return TypedLine(product.pk, Decimal(quantity), Decimal(amount), key)


def a_bill(*lines, total=None, bill_date=None, number="", **under):
    """A bill as a person types it, of today unless its date is given: its lines, and a total that
    is the lines' sum unless it is given. `under` is what it has under them: its charge, its
    discount, a GST that a person typed, and the amount ticked as parts for a car (STOCK-24)."""
    total = sum((line.amount for line in lines), Decimal("0")) if total is None else total
    return TypedPurchase(
        bill_date=bill_date or timezone.localdate(),
        total=Decimal(total),
        lines=lines,
        bill_number=number,
        **{box: Decimal(amount) for box, amount in under.items()},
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


def answered(questions, *, another=False, came=""):
    """What a person answers to these questions: that it is `another` bill, and whether the goods of
    every product that was counted `came` before that."""
    return Answers(
        another=questions.twin.purchase.pk if another else None,
        said={one.product.pk: Said(came, one.about) for one in questions.counts},
    )


def save_answered(member, shop, bill, key=None, **answers):
    """Saves a purchase that asks, with the answers to its own questions."""
    key = key or uuid.uuid7()
    questions = asked(lambda: save(member, shop, bill, key=key))
    return save(member, shop, bill, answered(questions, **answers), key)


def change(member, purchase, changed, typed, answers=None, *, opened=None, **more):
    """Changes these boxes of a purchase, as a page that opened on it as it is now."""
    workshop, branch = member.workshop, branch_of(member.workshop)
    if opened is None:
        opened = stamp_now(purchase)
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


def change_answered(member, purchase, changed, typed, **answers):
    """The same for a change that asks first, with the answers to its own questions."""
    questions = asked(lambda: change(member, purchase, changed, typed))
    return change(member, purchase, changed, typed, answered(questions, **answers))


def its_question(member, purchase, product, typed=None):
    """What the last count of a product asks about its goods on a saved purchase, as its change's
    page shows it, or as `typed` would change it (STOCK-64)."""
    lines = saved_lines(purchase)
    place = (member.workshop, branch_of(member.workshop), purchase.shop)
    bill = typed or typed_as(purchase, lines)
    questions = ask_on_the_page(*place, bill, purchase=purchase, lines=lines)
    return next((one for one in questions.counts if one.product == product), None)


def said_of(question, came):
    """What a person sends who picks this under a count's question."""
    return Answers(said={question.product.pk: Said(came, question.about)})


def saved_lines(purchase):
    return lines_of(purchase.workshop, purchase.branch, purchase)


def stamp_now(purchase):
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
    """What a part of a page says, as a person reads it, without its icons, and without the rest of
    the tag it was cut inside."""
    html = re.sub(r"^[^<>]*>", "", re.sub(r"<svg.*?</svg>", "", html, flags=re.DOTALL))
    plain = re.sub(r"<[^>]+>", " ", html)
    return " ".join(plain.replace("&#8377;", "Rs").replace("&#x27;", "'").split())


def as_sent(response):
    """What a purchase's page sends when its own button is pressed: the form's address and every box
    the page holds, as a browser reads them."""
    reader = FormReader("purchase-form")
    reader.feed(response.text)
    action = re.search(r'id="purchase-form" action="([^"]+)"', response.text)[1]
    return action.replace("&amp;", "&"), reader.sent


def a_row_in(html):
    """The first row of a purchase's page, or of an answer that brings one."""
    return part_of(html, '<tbody class="long__row line"', "</tbody>")


def fill(sent, product, quantity, amount):
    """Types a product's two boxes in what a page sends: in its first row with no quantity yet, or
    in a new one, as the search gives it. A bill with no date yet is of today."""
    sent = sent | {"bill_date": sent["bill_date"] or ago(0).isoformat()}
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


def says_in(html):
    """What a page, or an answer as its bill is typed, says of the total under it (STOCK-24)."""
    return words_of(part_of(html, 'id="bill-says"', "</div>"))


def shows_boxes(html):
    """Whether the boxes under the total stand open, with what else the bill prints (STOCK-24)."""
    return "data-needed" in part_of(html, 'id="left-state"', "</span>")


def is_calm(html):
    """Whether those boxes stand in calm sand, because the bill adds up."""
    return "data-calm" in part_of(html, 'id="left-state"', "</span>")


def box_in(html, name):
    """What a box of a page holds, by its name; "" for an empty one."""
    tag = re.search(rf'<input [^>]*name="{name}"[^>]*>', html)[0]
    held = re.search(r' value="([^"]*)"', tag)
    return held[1] if held else ""


def tick_in(html):
    """The tick on parts for a car: the amount it is for, and whether it is set; None when the page
    offers none (STOCK-24)."""
    tag = re.search(r'<input type="checkbox" name="car_parts" value="([^"]*)"( checked)?>', html)
    return (tag[1], bool(tag[2])) if tag else None


def under_the_date(html):
    """What stands under the bill's two boxes: a date to look at, or a bill that is here already
    (STOCK-26, STOCK-36)."""
    return words_of(part_of(html, 'id="bill-asks"', "</section>"))


def counts_in(html):
    """Each question a count asks on a page, by the words of its title, with the answers as they
    stand: in the count, after it, and which one is picked (STOCK-11)."""
    found = {}
    for block in html.split('<div class="ask-here ask-here--row"')[1:]:
        title = words_of(part_of(block, '<p class="ask-here__title"', "</p>"))
        picked = re.search(r'<input type="radio"[^>]* value="(\w+)" checked>', block)
        found[title] = picked and picked[1]
    return found


def starts_at(html):
    """The id of what has the keyboard as a page opens: a box, or a question."""
    tags = re.findall(r"<[^>]*\sautofocus[^>]*>", html)
    assert len(tags) <= 1, tags
    return re.search(r'\sid="([^"]+)"', tags[0])[1] if tags else None


def needs_in(html):
    """What the page says over its button, "" when it says nothing (STOCK-37)."""
    return words_of(part_of(html, 'id="save-says"', "</div>"))
