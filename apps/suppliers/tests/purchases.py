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


def branch_of(workshop):
    return Branch.objects.for_workshop(workshop).first()


def ago(days):
    return timezone.localdate() - timedelta(days=days)


def a_line(product, quantity="10", amount="10000", key=None):
    """One line of a bill, as it is typed."""
    return TypedLine(product.pk, Decimal(quantity), Decimal(amount), key)


def a_bill(*lines, total=None, bill_date=None, number=""):
    """A bill as a person types it, of today unless its date is given: its lines, and a total that
    is the lines' sum unless it is given."""
    total = sum((line.amount for line in lines), Decimal("0")) if total is None else total
    return TypedPurchase(
        bill_date=bill_date or timezone.localdate(),
        total=Decimal(total),
        lines=lines,
        bill_number=number,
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


def answered(questions, *, another=False, came="", **card):
    """What a person answers to these questions: at their own places, that it is `another` bill, and
    whether the goods of every product that was counted `came` before that; and on the card about
    the total its GST and why."""
    if questions.left is not None:
        # As the card's box holds it: what the question started with, unless another was typed.
        card["gst"] = questions.left.gst
    return Answers(
        another=questions.twin.purchase.pk if another else None,
        said={one.product.pk: Said(came, one.about) for one in questions.counts},
        asked=questions.token,
        **card,
    )


def save_answered(member, shop, bill, key=None, **answers):
    """Saves a purchase that asks, with the answers to its own questions."""
    key = key or uuid.uuid7()
    first = Answers(gst=answers.get("gst"))
    questions = asked(lambda: save(member, shop, bill, first, key))
    return save(member, shop, bill, answered(questions, **answers), key)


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
    """The same for a change that asks first, with the answers to its own questions."""
    first = Answers(gst=gst, reopened=reopened)
    questions = asked(lambda: change(member, purchase, changed, typed, first))
    given = answered(questions, gst=gst, reopened=reopened, **answers)
    return change(member, purchase, changed, typed, given)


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


def question_in(html):
    """The card about the total of a save that asks, on its page (STOCK-24)."""
    return part_of(html, 'id="ask"', "</dialog>")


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
