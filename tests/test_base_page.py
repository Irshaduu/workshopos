"""The page base: the layout every page builds on, its notices, and the state pages."""

import pytest
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.template import engines
from django.test import Client
from django.urls import path

PAGE = """{% extends "base.html" %}
{% block title %}A page{% endblock %}
{% block body %}{% include "components/notices.html" %}{% endblock %}"""


def render_page(request):
    return HttpResponse(engines["django"].from_string(PAGE).render({}, request))


# The pages below are public: they only test the layout and show nothing private.


@login_not_required
def plain_page(request):
    return render_page(request)


@login_not_required
def page_with_message(request, level):
    messages.add_message(request, level, "Saved, or not.")
    return render_page(request)


@login_not_required
def refused_with_reason(request):
    raise PermissionDenied("This workshop is suspended.")


@login_not_required
def refused(request):
    raise PermissionDenied


@login_not_required
def broken(request):
    raise RuntimeError("This page breaks on purpose.")


urlpatterns = [
    path("page/", plain_page),
    path("message/<int:level>/", page_with_message),
    path("refused-with-reason/", refused_with_reason),
    path("refused/", refused),
    path("broken/", broken),
]

pytestmark = pytest.mark.urls(__name__)


def test_a_page_on_the_base_layout_loads_the_shared_css_and_the_busy_button(client):
    html = client.get("/page/").content.decode()

    for file in ("css/tokens.css", "css/base.css", "css/components.css", "js/busy.js"):
        assert f"/static/{file}" in html
    assert "<title>A page | WorkshopOS</title>" in html


def test_every_page_holds_what_it_says_when_a_send_did_not_go(client):
    # Hidden, and with its words from the start: with no internet nothing more can be asked for
    # (static/js/busy.js). Outside the app nothing is saved, so it does not say Not saved.
    html = client.get("/page/").content.decode()
    notice = html[html.index('<div class="notice notice--danger notice--over" id="not-sent"') :]

    assert notice.index(" hidden ") < notice.index(">")
    assert 'data-silent="No internet, or it is too slow. Try again when' in notice
    assert 'data-broken="Something went wrong on our side. Try again' in notice
    assert "saved" not in notice


def test_a_page_asks_early_for_the_heading_font(client):
    # Asked for before the styles, so a heading rarely shows in the device's font first, and
    # the browser keeps the file for the next page (ADR-0037).
    html = client.get("/page/").content.decode()
    preload = (
        '<link rel="preload" href="/static/fonts/anek-malayalam/latin.woff2" as="font" '
        'type="font/woff2" crossorigin>'
    )

    assert preload in html
    assert html.index(preload) < html.index("/static/css/tokens.css")


def test_a_page_says_it_is_indian_english(client):
    # A screen reader on a phone picks its voice from this.
    assert '<html lang="en-in">' in client.get("/page/").content.decode()


@pytest.mark.parametrize(
    ("level", "look", "role"),
    [
        (messages.ERROR, "notice notice--danger", "alert"),
        (messages.WARNING, "notice notice--warning", "alert"),
        (messages.SUCCESS, "notice notice--success", "status"),
        (messages.INFO, "notice", "status"),
    ],
)
def test_a_message_shows_as_a_notice_of_its_level(client, level, look, role):
    html = client.get(f"/message/{level}/").content.decode()

    assert f'<div class="{look}" role="{role}"' in html
    assert '<p class="notice__text">Saved, or not.</p>' in html


@pytest.mark.parametrize(
    ("level", "tag"),
    [
        (messages.ERROR, "error"),
        (messages.WARNING, "warning"),
        (messages.SUCCESS, "success"),
    ],
)
def test_a_notice_carries_its_sound(client, level, tag):
    assert f'data-sound-tag="{tag}"' in client.get(f"/message/{level}/").content.decode()


def test_an_info_notice_stays_silent(client):
    assert "data-sound-tag" not in client.get(f"/message/{messages.INFO}/").content.decode()


def test_an_unknown_address_shows_our_page_not_found(client):
    response = client.get("/no-such-page/")

    assert response.status_code == 404
    assert "Page not found" in response.content.decode()


def test_a_refusal_that_says_why_shows_its_reason(client):
    response = client.get("/refused-with-reason/")

    assert response.status_code == 403
    html = response.content.decode()
    assert "Not allowed" in html
    assert "This workshop is suspended." in html


def test_a_refusal_with_no_reason_says_the_page_is_for_other_roles(client):
    response = client.get("/refused/")

    assert response.status_code == 403
    assert "Not open to your role" in response.content.decode()


def test_a_server_failure_shows_our_page_and_says_nothing_was_saved():
    client = Client(raise_request_exception=False)

    response = client.get("/broken/")

    assert response.status_code == 500
    assert "Nothing was saved." in response.content.decode()
