"""The tab bar, the menu and the sidebar on every page of the app
(apps/accounts/menu.py).

Opening and closing the menu needs a browser: tests/e2e/test_sign_in.py does
both, as an owner signs out. Which of the bar and the sidebar shows, the
sidebar's scroll and the look of a row need one too: tests/e2e/test_sidebar.py.
Every page's one lit tab and one lit row: tests/test_frame.py.
"""

import re

import pytest
from django.http import HttpResponse
from django.template import engines
from django.urls import include, path, resolve, reverse

from apps.accounts import menu
from apps.accounts.decorators import page
from apps.accounts.menu import ROLE_MENUS, Link, RoleMenu, Section
from apps.accounts.models import Role
from apps.accounts.roles import PERMISSIONS
from apps.accounts.tests.factories import MembershipFactory, UserFactory

APP_PAGE = """{% extends "app.html" %}
{% block title %}A page{% endblock %}
{% block content %}<p>A page</p>{% endblock %}"""


def render_app_page(request):
    return HttpResponse(engines["django"].from_string(APP_PAGE).render({}, request))


@page("roles", "tests.see_money")
def money_page(request):
    return render_app_page(request)


@page("roles", "tests.see_profit")
def profit_page(request):
    return render_app_page(request)


@page("roles", "tests.see_stock")
def stock_page(request):
    return render_app_page(request)


@page("roles", "tests.see_stock")
def home_page(request):
    return render_app_page(request)


urlpatterns = [
    path("", include("apps.accounts.urls")),
    path("", home_page, name="home"),
    path("money/", money_page, name="money"),
    path("profit/", profit_page, name="profit"),
    path("stock/", stock_page, name="stock"),
    path("stock/low/", stock_page, name="low_stock"),
    path("shops/", stock_page, name="shops"),
]

HOME = Link("home", "Home", "house")
MONEY = Link("money", "Money", "wallet")
STOCK = Link("stock", "Stock", "package")
LOW_STOCK = Link("low_stock", "Low stock", "triangle-alert")
SHOPS = Link("shops", "Shops", "cog")
PROFIT = Link("profit", "Profit", "trending-up")

#: Like v1: Owner and Office share one shape, and Floor has its own, where a
#: tab owns the stock pages.
OFFICE_SHAPE = RoleMenu(
    tabs=(HOME, MONEY),
    menu_word="Manage",
    sections=(
        Section("Stock", groups=((STOCK,), (SHOPS,))),
        Section("Insights", groups=((PROFIT,),)),
    ),
)
SAMPLE_MENUS = {
    Role.OWNER: OFFICE_SHAPE,
    Role.OFFICE: OFFICE_SHAPE,
    Role.FLOOR: RoleMenu(
        tabs=(HOME, STOCK),
        menu_word="Menu",
        sections=(Section("Stock", groups=((LOW_STOCK,),)),),
    ),
}


@pytest.fixture
def sample_app(settings, monkeypatch):
    """These pages and these tabs. Money is for Owner and Office, profit for owners,
    stock for every role."""
    settings.ROOT_URLCONF = __name__
    monkeypatch.setattr(menu, "ROLE_MENUS", SAMPLE_MENUS)
    monkeypatch.setitem(PERMISSIONS, "tests.see_money", frozenset({Role.OWNER, Role.OFFICE}))
    monkeypatch.setitem(PERMISSIONS, "tests.see_profit", frozenset({Role.OWNER}))
    monkeypatch.setitem(PERMISSIONS, "tests.see_stock", frozenset(set(Role)))


def signed_in(client, role):
    client.force_login(MembershipFactory(role=role).user)
    return client


def bar_of(response):
    # Its own end: a page may hold another <nav>, like the live board's chips.
    html = response.text
    start = html.index('<nav class="tab-bar"')
    return html[start : html.index("</nav>", start)]


def menu_of(response):
    # Its own end: a page may hold another card over it, like the live board's hold card.
    html = response.text
    start = html.index('<dialog class="menu"')
    return html[start : html.index("</dialog>", start)]


def sidebar_of(response):
    # Its own end: it holds no other <nav>.
    html = response.text
    start = html.index('<nav class="sidebar"')
    return html[start : html.index("</nav>", start)]


def addresses(html, kind):
    """The addresses of the links of this kind, like "tab", in their order."""
    return re.findall(rf'<a class="{kind}" href="([^"]+)"', html)


def test_role_5_every_role_has_its_tab_bar_and_menu():
    assert set(ROLE_MENUS) == set(Role)


def test_role_32_every_tab_and_row_names_a_page_that_exists_and_has_a_mark():
    for role_menu in ROLE_MENUS.values():
        rows = [row for section in role_menu.sections for group in section.groups for row in group]
        for link in [*role_menu.tabs, *rows]:
            assert resolve(reverse(link.page)).func.page_mark


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "word"), [(Role.OWNER, "Owner"), (Role.OFFICE, "Office"), (Role.FLOOR, "Floor")]
)
def test_role_25_the_home_tab_is_named_after_the_role(client, role, word):
    bar = bar_of(signed_in(client, role).get("/"))

    assert f'<span class="tab__label">{word}</span>' in bar
    assert "Admin" not in bar


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "word"), [(Role.OWNER, "Manage"), (Role.OFFICE, "Manage"), (Role.FLOOR, "Menu")]
)
def test_role_24_the_last_tab_opens_the_menu_with_v1s_word(client, role, word):
    bar = bar_of(signed_in(client, role).get("/"))

    assert 'aria-controls="app-menu"' in bar
    assert f'<span class="tab__label">{word}</span>' in bar


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "tab_shown", "row_shown"),
    [(Role.OWNER, True, True), (Role.OFFICE, True, False)],
)
def test_role_12_a_tab_or_row_shows_only_to_the_roles_its_page_lets_in(
    client, sample_app, role, tab_shown, row_shown
):
    response = signed_in(client, role).get("/")

    assert ('href="/money/"' in bar_of(response)) is tab_shown
    assert ('href="/profit/"' in menu_of(response)) is row_shown


@pytest.mark.django_db
def test_role_12_a_door_the_page_refuses_is_never_offered(client, sample_app):
    client = signed_in(client, Role.FLOOR)

    response = client.get("/")

    assert 'href="/money/"' not in response.text
    assert client.get("/money/").status_code == 403


@pytest.mark.django_db
def test_role_28_the_home_page_lights_its_own_tab_only(client, sample_app):
    bar = bar_of(signed_in(client, Role.OWNER).get("/"))

    assert '<a class="tab" href="/" aria-current="page">' in bar
    assert bar.count('aria-current="page"') == 1
    assert "data-lit" not in bar


@pytest.mark.django_db
def test_role_28_a_page_with_its_own_tab_lights_that_tab(client, sample_app):
    bar = bar_of(signed_in(client, Role.OWNER).get("/money/"))

    assert '<a class="tab" href="/money/" aria-current="page">' in bar
    assert bar.count('aria-current="page"') == 1
    assert "data-lit" not in bar


@pytest.mark.django_db
def test_role_28_and_37_a_page_from_the_menu_lights_the_menu_tab_and_its_row(client, sample_app):
    response = signed_in(client, Role.OWNER).get("/stock/")

    assert "aria-current" not in bar_of(response)
    assert "data-lit" in bar_of(response)
    assert '<a class="menu-link" href="/stock/" aria-current="page">' in menu_of(response)
    assert menu_of(response).count('aria-current="page"') == 1


@pytest.mark.django_db
def test_role_28_floors_stock_pages_light_its_stock_tab_not_the_menu_tab(client, sample_app):
    response = signed_in(client, Role.FLOOR).get("/stock/low/")

    assert '<a class="tab" href="/stock/" aria-current="page">' in bar_of(response)
    assert "data-lit" not in bar_of(response)
    assert '<a class="menu-link" href="/stock/low/" aria-current="page">' in menu_of(response)


@pytest.mark.django_db
def test_role_29_every_tab_has_its_word(client, sample_app):
    bar = bar_of(signed_in(client, Role.OWNER).get("/"))

    assert bar.count('class="tab"') == bar.count('class="tab__label"') == 3


@pytest.mark.django_db
def test_role_31_the_bar_holds_only_its_tabs_and_the_menu_tab(client):
    bar = bar_of(signed_in(client, Role.OWNER).get("/"))

    # The owner's tabs built so far: the home tab and Completed (ROLE-24, COMPLETED-21).
    assert bar.count("<a ") == 2
    assert bar.count("<button") == 1


@pytest.mark.django_db
def test_role_36_a_thin_line_splits_the_groups_of_a_section(client, sample_app):
    html = menu_of(signed_in(client, Role.OWNER).get("/"))

    # The class is on the group's last row, the one before the line.
    assert html.count('class="menu-group-end"') == 1
    assert html.index("menu-group-end") < html.index("/stock/") < html.index("/shops/")


@pytest.mark.django_db
def test_role_36_a_section_with_no_row_for_this_role_does_not_show(client, sample_app):
    response = signed_in(client, Role.OFFICE).get("/")

    assert "Stock" in menu_of(response)
    assert "Insights" not in menu_of(response)


@pytest.mark.django_db
def test_staff_26_owners_see_the_staff_list_in_administration(client):
    html = menu_of(signed_in(client, Role.OWNER).get("/"))

    assert '<h2 class="menu-label">Administration</h2>' in html
    assert '<a class="menu-link" href="/staff/">' in html
    assert html.index("Administration") < html.index("Staff list")


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OFFICE, Role.FLOOR])
def test_staff_26_other_roles_see_no_door_to_the_staff_list(client, role):
    html = menu_of(signed_in(client, role).get("/"))

    assert "/staff/" not in html
    assert "Administration" not in html


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE])
def test_paid_3_owners_and_office_see_paid_bills_in_money_first(client, role):
    html = menu_of(signed_in(client, role).get("/"))

    # Money is the menu's first section (ROLE-36), and Paid bills is in it.
    assert re.findall(r'<h2 class="menu-label">([^<]+)</h2>', html)[0] == "Money"
    assert '<a class="menu-link" href="/paid-bills/">' in html
    assert html.index(">Money<") < html.index("Paid bills")


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE])
def test_role_36_owners_and_office_find_spare_shops_in_stock_and_shops(client, role):
    html = menu_of(signed_in(client, role).get("/"))

    sections = re.findall(r'<h2 class="menu-label">([^<]+)</h2>', html)
    assert sections[:2] == ["Money", "Stock and shops"]
    assert '<a class="menu-link" href="/spare-shops/">' in html
    assert html.index(">Stock and shops<") < html.index("Spare shops</a>")


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE])
def test_shop_39_owners_and_office_find_parts_in_hand_after_spare_shops(client, role):
    html = menu_of(signed_in(client, role).get("/"))

    assert html.index("Spare shops</a>") < html.index("Parts in hand</a>") < html.index(">Records<")


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE])
def test_role_36_owners_and_office_find_the_stock_after_parts_in_hand(client, role):
    response = signed_in(client, role).get("/stock/")

    html = menu_of(response)
    assert '<a class="menu-link" href="/stock/" aria-current="page">' in html
    assert html.index("Parts in hand</a>") < html.index("Stock</a>") < html.index(">Records<")
    assert "/stock/" not in addresses(bar_of(response), "tab")


@pytest.mark.django_db
def test_role_24_the_stock_is_floors_third_tab_and_no_row_of_its_menu(client):
    response = signed_in(client, Role.FLOOR).get("/stock/")

    assert addresses(bar_of(response), "tab") == ["/", "/job-cards/new/", "/stock/"]
    assert '<a class="tab" href="/stock/" aria-current="page">' in bar_of(response)
    assert "/stock/" not in menu_of(response)


@pytest.mark.django_db
def test_shop_39_floor_finds_parts_in_hand_in_its_own_stock_and_shops(client):
    response = signed_in(client, Role.FLOOR).get("/")

    # Its one section so far, in the menu and in the sidebar alike.
    for html in (menu_of(response), sidebar_of(response)):
        assert re.findall(r'<h2 class="menu-label">([^<]+)</h2>', html) == ["Stock and shops"]
        assert '<a class="menu-link" href="/parts-in-hand/">' in html


@pytest.mark.django_db
def test_role_18_floor_has_no_door_to_the_spare_shops(client):
    assert "/spare-shops/" not in signed_in(client, Role.FLOOR).get("/").text


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE])
def test_follow_12_owners_and_office_find_follow_up_in_records_after_the_shops(client, role):
    html = menu_of(signed_in(client, role).get("/"))

    sections = re.findall(r'<h2 class="menu-label">([^<]+)</h2>', html)
    assert sections[:3] == ["Money", "Stock and shops", "Records"]
    assert '<a class="menu-link" href="/follow-up/">' in html
    assert html.index(">Records<") < html.index("Follow-up</a>")
    # No count on the row: it would ask the database on every page (FOLLOW-12).
    assert "Follow-up</a>" in html


@pytest.mark.django_db
def test_follow_12_records_comes_before_administration_for_owners(client):
    html = menu_of(signed_in(client, Role.OWNER).get("/"))

    sections = re.findall(r'<h2 class="menu-label">([^<]+)</h2>', html)
    assert sections == ["Money", "Stock and shops", "Records", "Administration"]


@pytest.mark.django_db
def test_follow_12_the_row_is_lit_on_the_follow_up_list(client):
    html = menu_of(signed_in(client, Role.OFFICE).get("/follow-up/"))

    assert '<a class="menu-link" href="/follow-up/" aria-current="page">' in html


@pytest.mark.django_db
def test_follow_14_floor_has_no_door_to_the_follow_up_list(client):
    html = menu_of(signed_in(client, Role.FLOOR).get("/"))

    assert "/follow-up/" not in html
    assert "Records" not in html


@pytest.mark.django_db
def test_paid_16_only_owners_see_the_discount_audit_after_paid_bills(client):
    owner = menu_of(signed_in(client, Role.OWNER).get("/"))
    client.logout()
    office = menu_of(signed_in(client, Role.OFFICE).get("/"))

    assert '<a class="menu-link" href="/discount-audit/">' in owner
    assert owner.index("Paid bills") < owner.index("Discount audit")
    # A row Office can see but not open would be worse than none (v1's note).
    assert "/discount-audit/" not in office


@pytest.mark.django_db
def test_settle_47_floor_sees_no_door_to_paid_bills(client):
    html = menu_of(signed_in(client, Role.FLOOR).get("/"))

    assert "/paid-bills/" not in html
    assert ">Money<" not in html


@pytest.mark.django_db
def test_role_23_every_page_of_the_app_has_one_bar_one_menu_and_one_sidebar(client):
    html = signed_in(client, Role.FLOOR).get("/").text

    assert html.count('class="tab-bar"') == 1
    assert html.count('<dialog class="menu"') == 1
    assert html.count('<nav class="sidebar"') == 1
    assert "css/app.css" in html
    assert "js/menu.js" in html
    assert "js/dialog.js" in html
    assert 'data-dialog-open="app-menu"' in html


def has_a_frame(html):
    return "tab-bar" in html or "sidebar" in html or 'class="menu"' in html


@pytest.mark.django_db
def test_role_23_the_sign_in_steps_have_no_bar_menu_or_sidebar(client):
    assert not has_a_frame(client.get("/sign-in/").text)


@pytest.mark.django_db
def test_role_23_the_sign_out_card_has_no_bar_menu_or_sidebar(client):
    response = signed_in(client, Role.OFFICE).get("/sign-out/")

    assert "Sign out?" in response.text
    assert not has_a_frame(response.text)


@pytest.mark.django_db
def test_role_23_the_state_pages_have_no_bar_menu_or_sidebar(client):
    assert not has_a_frame(signed_in(client, Role.FLOOR).get("/no-such-page/").text)
    client.force_login(UserFactory(is_staff=True))
    assert not has_a_frame(client.get("/").text)


@pytest.mark.django_db
def test_role_39_the_sidebar_holds_who_is_signed_in_then_the_tabs_then_the_sections(client):
    member = MembershipFactory(role=Role.OFFICE, user__first_name="Anil")
    client.force_login(member.user)

    html = sidebar_of(client.get("/"))

    assert 'aria-label="Main"' in html
    name = html.index('<span class="menu-account__name">Anil</span>')
    tabs = html.index('<ul class="menu-list sidebar__tabs">')
    first_section = html.index('<h2 class="menu-label">')
    assert name < tabs < first_section


@pytest.mark.django_db
@pytest.mark.parametrize("role", list(Role))
def test_role_39_the_sidebar_is_the_bars_tabs_then_the_menus_rows_for_every_role(client, role):
    response = signed_in(client, role).get("/")

    shown = addresses(sidebar_of(response), "menu-link")

    assert shown == addresses(bar_of(response), "tab") + addresses(menu_of(response), "menu-link")


@pytest.mark.django_db
def test_role_39_the_sidebar_and_the_menu_agree_on_a_sample_app_too(client, sample_app):
    for role in Role:
        response = signed_in(client, role).get("/")
        bar, rows = addresses(bar_of(response), "tab"), addresses(menu_of(response), "menu-link")

        assert addresses(sidebar_of(response), "menu-link") == bar + rows
        assert rows, role


@pytest.mark.django_db
def test_role_39_the_sidebar_has_no_manage_or_close_button(client):
    html = sidebar_of(signed_in(client, Role.OWNER).get("/"))

    assert "data-dialog-open" not in html
    assert "data-dialog-close" not in html
    assert "Manage" not in html


@pytest.mark.django_db
def test_role_41_the_home_page_lights_the_home_row_only(client, sample_app):
    html = sidebar_of(signed_in(client, Role.OWNER).get("/"))

    assert '<a class="menu-link" href="/" aria-current="page">' in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.django_db
def test_role_41_a_page_with_its_own_tab_lights_that_row_only(client, sample_app):
    html = sidebar_of(signed_in(client, Role.OWNER).get("/money/"))

    assert '<a class="menu-link" href="/money/" aria-current="page">' in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.django_db
def test_role_41_a_page_from_the_menu_lights_its_own_row_and_no_tab(client, sample_app):
    html = sidebar_of(signed_in(client, Role.OWNER).get("/stock/"))

    assert '<a class="menu-link" href="/stock/" aria-current="page">' in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.django_db
def test_role_41_floors_stock_page_lights_its_row_not_the_stock_tab(client, sample_app):
    response = signed_in(client, Role.FLOOR).get("/stock/low/")

    # The bar lights its Stock tab (ROLE-28); the sidebar holds the page's own row too.
    assert '<a class="tab" href="/stock/" aria-current="page">' in bar_of(response)
    html = sidebar_of(response)
    assert '<a class="menu-link" href="/stock/low/" aria-current="page">' in html
    assert '<a class="menu-link" href="/stock/">' in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.django_db
def test_role_41_a_job_cards_page_lights_the_home_row_as_on_the_bar(client):
    # Office has no New tab, so the page lights the home tab (JOB-63).
    html = sidebar_of(signed_in(client, Role.OFFICE).get("/job-cards/new/"))

    assert '<a class="menu-link" href="/" aria-current="page">' in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.django_db
def test_role_34_the_menus_head_shows_the_name_and_the_role_and_the_sidebar_too(client):
    member = MembershipFactory(role=Role.OFFICE, user__first_name="Anil")
    client.force_login(member.user)
    response = client.get("/")

    for html in (menu_of(response), sidebar_of(response)):
        assert '<span class="menu-account__name">Anil</span>' in html
        assert '<span class="menu-account__role">Office account</span>' in html


@pytest.mark.django_db
def test_role_34_a_login_with_no_name_shows_its_login_name_with_a_capital(client):
    member = MembershipFactory(user__username="ab.floor")
    client.force_login(member.user)

    html = menu_of(client.get("/"))

    assert '<span class="menu-account__name">Floor</span>' in html
    assert '<span class="menu-account__role">Floor account</span>' in html


@pytest.mark.django_db
def test_role_34_the_menu_and_the_sidebar_have_the_sounds_switch_with_both_its_words(client):
    response = signed_in(client, Role.FLOOR).get("/")

    for html in (menu_of(response), sidebar_of(response)):
        assert html.count('role="switch"') == 1
        assert "data-menu-sounds" in html
        assert "Sounds on" in html
        assert "Sounds off" in html


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OWNER, Role.OFFICE])
def test_role_35_one_sign_out_in_the_menu_one_in_the_sidebar_and_none_elsewhere(client, role):
    response = signed_in(client, role).get("/")

    # The menu and the sidebar never show on one screen together (ROLE-40).
    assert menu_of(response).count('href="/sign-out/"') == 1
    assert sidebar_of(response).count('href="/sign-out/"') == 1
    assert response.text.count('href="/sign-out/"') == 2
    assert "Only an owner can sign this device out." not in response.text


@pytest.mark.django_db
def test_sign_65_floors_menu_and_sidebar_have_no_sign_out_and_say_who_can(client):
    response = signed_in(client, Role.FLOOR).get("/")

    assert "/sign-out/" not in response.text
    for html in (menu_of(response), sidebar_of(response)):
        assert '<p class="menu-note">Only an owner can sign this device out.</p>' in html
        assert "Sounds on" in html


@pytest.mark.django_db
def test_sign_62_owners_see_logins_and_devices_in_administration(client):
    html = menu_of(signed_in(client, Role.OWNER).get("/"))

    assert '<a class="menu-link" href="/logins/">' in html
    assert html.index("Administration") < html.index("Staff list") < html.index("Logins")


@pytest.mark.django_db
@pytest.mark.parametrize("role", [Role.OFFICE, Role.FLOOR])
def test_sign_62_other_roles_see_no_door_to_logins_and_devices(client, role):
    assert "/logins/" not in menu_of(signed_in(client, role).get("/"))


@pytest.mark.django_db
def test_role_11_the_bar_the_menu_and_the_sidebar_cost_no_query(
    client, sample_app, django_assert_num_queries
):
    client = signed_in(client, Role.OWNER)

    # The same 6 as a page with no bar (test_middleware.py): the session, the
    # account, the membership, and saving the session.
    with django_assert_num_queries(6):
        client.get("/")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "has_new"), [(Role.OWNER, False), (Role.OFFICE, False), (Role.FLOOR, True)]
)
def test_role_26_only_floor_has_new_on_the_bar(client, role, has_new):
    bar = bar_of(signed_in(client, role).get("/"))

    assert ('href="/job-cards/new/"' in bar) is has_new
