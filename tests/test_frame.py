"""Every page of the app sits in one frame (ROLE-23): one tab bar with exactly one lit tab
(ROLE-28), and one sidebar with exactly one lit row (ROLE-41), as every role that may open
the page. Every page holds both, and app.css shows one of them (ROLE-40).

It finds the pages by itself, from the permission matrix (tests/test_permissions.py), each
with a record of the role's own workshop for a page with a key. So a new page is checked
with no new line here.
"""

import pytest
from test_permissions import FLOOR, MATRIX, NOT_A_PAGE, OFFICE, OWNER, address_of

from apps.accounts.models import Role
from apps.accounts.tests.factories import MembershipFactory

#: Pages of the matrix that open, but with no frame, and why.
NO_FRAME = {
    "accounts:sign_out": "the sign-out card: a page of its own, with two buttons only (ROLE-23)",
}

ROLES = (OWNER, OFFICE, FLOOR)


def framed_pages():
    """Each page with the frame, with each role that may open it."""
    return [
        (name, role)
        for name in sorted(MATRIX)
        if name not in NOT_A_PAGE and name not in NO_FRAME
        for role in ROLES
        if MATRIX[name][role] == 200
    ]


def nav(html, start):
    """One <nav> of the page, from its start to its own end: it holds no other."""
    begin = html.index(start)
    return html[begin : html.index("</nav>", begin)]


def test_what_has_no_frame_names_real_pages():
    """A renamed address must not leave a stale line that hides nothing."""
    assert set(NO_FRAME) <= set(MATRIX)


def test_every_role_has_a_page_to_check():
    # A floor, so a matrix that lost its pages cannot pass for clean.
    assert {role for _, role in framed_pages()} == set(ROLES)


@pytest.mark.django_db
@pytest.mark.parametrize(("name", "role"), framed_pages())
def test_role_28_and_41_every_page_lights_one_tab_and_one_row_of_the_sidebar(client, name, role):
    member = MembershipFactory(role=Role(role))
    client.force_login(member.user)

    response = client.get(address_of(name, member.workshop))

    assert response.status_code == 200
    html = response.text
    assert html.count('<nav class="tab-bar"') == 1
    assert html.count('<nav class="sidebar"') == 1
    bar = nav(html, '<nav class="tab-bar"')
    assert bar.count('aria-current="page"') + bar.count(" data-lit") == 1
    assert nav(html, '<nav class="sidebar"').count('aria-current="page"') == 1


@pytest.mark.django_db
def test_a_page_of_the_app_says_not_saved_when_a_send_did_not_go(client):
    # The words wait on the page, hidden (static/js/busy.js). One layout brings them and the frame
    # (templates/app.html), so one page is enough.
    client.force_login(MembershipFactory(role=Role.FLOOR).user)

    html = client.get("/").text
    notice = html[html.index('id="not-sent"') :]

    assert html.count('id="not-sent"') == 1
    assert (
        'data-silent="No internet, or it is too slow. Not&nbsp;saved. Nothing you typed was lost.'
    ) in notice
    assert 'data-broken="Not saved. Something went wrong on our side.' in notice
