"""Every printed paper, found by itself: each template that extends templates/paper.html, like the
bill's and a shop's statement's (ADR-0039). A new one is checked with no new line here."""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders

EXTENDS_PAPER = '{% extends "paper.html" %}'
STYLESHEET = re.compile(r"""{% static ['"]([^'"]+\.css)['"] %}""")
#: The colours a paper may take, besides white: those every paper shares, and the bill's own only
#: on billing's papers, so nothing else can pass for a bill (SHOP-74).
SHARED, THE_BILLS = "--color-paper-", "--color-bill-"
WHITE = {"--color-surface", "--color-text-on-strong"}


def papers():
    """Each paper's template, by its path, with the stylesheets of its own design."""
    found = {}
    for template in sorted(Path(settings.BASE_DIR, "apps").glob("*/templates/**/*.html")):
        html = template.read_text(encoding="utf-8")
        if html.startswith(EXTENDS_PAPER):
            found[template.relative_to(settings.BASE_DIR).as_posix()] = STYLESHEET.findall(html)
    return found


def stylesheet(name):
    return Path(finders.find(name)).read_text(encoding="utf-8")


def colours_of(css):
    return set(re.findall(r"--color-[\w-]+", css))


def test_the_papers_are_found():
    assert "apps/billing/templates/billing/bill_pdf.html" in papers()


def test_print_21_a_paper_takes_no_colour_from_the_screens():
    """So a paper prints as it did before, whatever the app's look becomes: each colour is one of
    the papers' own tokens, or white. Only the bill has the bill's bands (SHOP-74)."""
    for paper, stylesheets in papers().items():
        used = colours_of("".join(map(stylesheet, ["css/paper.css", *stylesheets])))

        assert used, f"{paper} names no colour: check how it is read."
        own = (SHARED, THE_BILLS) if paper.startswith("apps/billing/") else (SHARED,)
        theirs = {name for name in used - WHITE if not name.startswith(own)}
        assert theirs == set(), f"{paper} takes a colour that is not its own."


def test_print_21_every_paper_prints_its_bands_and_colours():
    assert "print-color-adjust: exact" in stylesheet("css/paper.css")
