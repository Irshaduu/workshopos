"""What a test reads from a job card's page and from a card's menu: what its form would send,
its menu's rows, and the button Enter presses."""

import re

from apps.core.tests.page_reader import FormReader


def what_the_page_sends(html, **typed):
    """What the job card's form sends as it came, with these boxes typed over it."""
    reader = FormReader("job-form")
    reader.feed(html)
    return {**reader.sent, **typed}


def menu_rows(html, card):
    """The words of a card's menu rows, in order, on the board, the Completed list or the job
    card's head."""
    start = html.index(f'aria-label="Actions for {card.car.name}, {card.plate}"')
    menu = html[start : html.index("</details>", start)]
    return re.findall(r"</svg>([^<]+)</(?:a|button)>", menu)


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
