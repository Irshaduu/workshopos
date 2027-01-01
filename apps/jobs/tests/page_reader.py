"""What a test reads from a job card's page and from a card's menu: what its form would send,
its menu's rows, and the button Enter presses."""

import re
from typing import NamedTuple

from django.urls import reverse

from apps.core.tests.page_reader import FormReader


def what_the_page_sends(html, **typed):
    """What the job card's form sends as it came, with these boxes typed over it."""
    reader = FormReader("job-form")
    reader.feed(html)
    return {**reader.sent, **typed}


def answer_no_charge(client, card, reason):
    """Opens No charge's question, and presses its button with this reason."""
    address = reverse("jobs:no_charge", kwargs={"key": card.pk})
    seen = re.search(r'name="seen" value="([^"]+)"', client.get(address, follow=True).text)
    return client.post(address, {"reason": reason, "seen": seen[1] if seen else ""})


class AskedOnTheCard(NamedTuple):
    """A question's card as a person reads it (KNOWN-13)."""

    title: str
    words: str
    buttons: list
    more: str


def question_of(html):
    """The question at the top of a job card's form: its title, its words, its buttons, and the
    small words under them."""
    card = html[html.index('<div class="card card--warning job-question"') :]

    def read(pattern):
        return [
            " ".join(re.sub(r"<[^>]+>", " ", found).split())
            for found in re.findall(pattern, card, re.S)
        ]

    return AskedOnTheCard(
        title=read(r'<h2 class="job-question__title">(.*?)</h2>')[0],
        words=read(r'<p class="job-question__text">(.*?)</p>')[0],
        buttons=read(r'<button[^>]*name="answers"[^>]*>(.*?)</button>'),
        more=read(r'<p class="job-question__more">(.*?)</p>')[0],
    )


def menu_rows(html, card):
    """The words of a card's menu rows, in order, on the board, the Completed list or the job
    card's head. Bill's button on a job card is left out: it stands in its link's place only while
    something is not saved (JOB-72)."""
    start = html.index(f'aria-label="Actions for {card.car.name}, {card.plate}"')
    menu = html[start : html.index("</details>", start)]
    return re.findall(r"</svg>([^<]+)</(?:a|button)>", BILL_THAT_SAVES.sub("", menu))


#: Bill's button on a job card (JOB-72).
BILL_THAT_SAVES = re.compile(r'<button class="card-menu__item job-bill--saves".*?</button>', re.S)


def first_button_of(html, form_id="job-form"):
    """The first submit button of a form in the page's order, the one a browser presses for
    Enter in a box: one inside the form, or one anywhere that names the form."""
    start = html.index(f'<form id="{form_id}"')
    end = html.index("</form>", start)
    for found in re.finditer(r"<button[^>]*>", html):
        tag = found[0]
        belongs = start < found.start() < end or f'form="{form_id}"' in tag
        if belongs and 'type="button"' not in tag:
            return tag
    return None
