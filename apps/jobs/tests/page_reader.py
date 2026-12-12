"""What a browser would send for a page's form, read from the page itself.

So a page test sends what the page really holds, with its hidden opening values, and a box
that is missing from the page cannot be sent by accident.
"""

import re
from html.parser import HTMLParser


class FormReader(HTMLParser):
    """Reads one form's boxes. A template's rows are not on the page, and neither is what a
    disabled fieldset holds."""

    def __init__(self, form_id):
        super().__init__(convert_charrefs=True)
        self.form_id = form_id
        self.sent = {}
        self.inside = False
        self.in_template = 0
        self.disabled = False
        self.textarea = None
        self.select = None
        self.first_option = None
        self.chosen = False
        # The form's first submit button with a name: a browser sends its name and value
        # when it is pressed, and so does Enter in a box. A test adds it when it presses it.
        self.pressed = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("id") == self.form_id:
            self.inside = True
        elif tag == "template":
            self.in_template += 1
        if not self.inside or self.in_template:
            return
        if tag == "fieldset" and "disabled" in attrs:
            self.disabled = True
        elif self.disabled:
            return
        elif tag == "input":
            self._read_input(attrs)
        elif tag == "button":
            if attrs.get("type", "submit") == "submit" and attrs.get("name") and not self.pressed:
                self.pressed = {attrs["name"]: attrs.get("value", "")}
        elif tag == "textarea":
            self.textarea = attrs.get("name")
            self.sent[self.textarea] = ""
        elif tag == "select":
            self.select = attrs.get("name")
            self.first_option = None
            self.chosen = False
        elif tag == "option" and self.select:
            value = attrs.get("value", "")
            if self.first_option is None:
                self.first_option = value
            if "selected" in attrs:
                self.sent[self.select] = value
                self.chosen = True

    def _read_input(self, attrs):
        kind = attrs.get("type", "text")
        name = attrs.get("name")
        if not name or kind in ("submit", "button"):
            return
        if kind in ("radio", "checkbox") and "checked" not in attrs:
            return
        # A ticked box with no value of its own sends "on", as a browser does, like a job's
        # Done tick (JOB-68).
        value = attrs.get("value", "on" if kind in ("radio", "checkbox") else "")
        if name in self.sent:
            # A name the page holds more than once, like the answers already given, is sent
            # once for each, as a browser sends it.
            before = self.sent[name]
            self.sent[name] = [*before, value] if isinstance(before, list) else [before, value]
        else:
            self.sent[name] = value

    def handle_data(self, data):
        if self.textarea:
            self.sent[self.textarea] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "template":
            self.in_template -= 1
        elif tag == "textarea" and self.textarea:
            # A browser drops the newline right after the tag; this parser keeps it.
            self.sent[self.textarea] = self.sent[self.textarea].removeprefix("\n")
            self.textarea = None
        elif tag == "select" and self.select:
            if not self.chosen and self.first_option is not None:
                self.sent[self.select] = self.first_option
            self.select = None


def what_the_page_sends(html, **typed):
    """What the job card's form sends as it came, with these boxes typed over it."""
    reader = FormReader("job-form")
    reader.feed(html)
    return {**reader.sent, **typed}


def notices_of(response):
    """The notices a page answered with, like "JC-0007 cancelled.", as words."""
    return [str(message) for message in response.wsgi_request._messages]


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
