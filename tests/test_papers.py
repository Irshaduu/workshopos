"""Every printed paper, found by itself: each template that extends templates/paper.html, like the
bill's and a shop's statement's (ADR-0039). A new one is checked with no new line here."""

import re
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders

EXTENDS_PAPER = '{% extends "paper.html" %}'
STYLESHEET = re.compile(r"""{% static ['"]([^'"]+\.css)['"] %}""")
#: The papers' own colours, shared or one paper's, and white.
OWN_COLOUR = re.compile(r"--color-(paper|bill)-")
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
    the papers' own tokens, or white."""
    for paper, stylesheets in papers().items():
        used = colours_of("".join(map(stylesheet, ["css/paper.css", *stylesheets])))

        assert used, f"{paper} names no colour: check how it is read."
        theirs = {name for name in used - WHITE if not OWN_COLOUR.match(name)}
        assert theirs == set(), f"{paper} takes a colour of the screens."


def test_print_21_every_paper_prints_its_bands_and_colours():
    assert "print-color-adjust: exact" in stylesheet("css/paper.css")
