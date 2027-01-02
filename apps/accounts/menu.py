"""Each role's tab bar and menu, and the sidebar that shows both on a laptop with a
mouse (ADR-0026, docs/rules/roles.md).

Written once, here, beside the roles. A tab or a menu row names its page by
the page's address name: text, never an import, so accounts stays under the
apps above it (ADR-0005). It shows only when that page's own mark lets this
person in, through the same check as the page, so the screen never offers a
door the page refuses (ROLE-12). A new page adds its line here in the same
pull request; a page that is not built has no line (ROLE-32). The sidebar
reads these same lines, so it never needs its own (ROLE-23).
"""

from dataclasses import dataclass

from django.urls import resolve, reverse
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Role
from apps.accounts.selectors import may_open


@dataclass(frozen=True)
class Link:
    """A tab or a menu row: a page by its address name, with its word and icon."""

    page: str
    word: str
    icon: str
    #: The start of the addresses this tab also lights for, when no other tab is lit.
    under: str = ""


@dataclass(frozen=True)
class Section:
    """A named part of the menu. A thin line splits its groups of rows (ROLE-36)."""

    word: str
    groups: tuple[tuple[Link, ...], ...]


@dataclass(frozen=True)
class RoleMenu:
    """One role's tab bar and menu (ROLE-24). The menu button's word is v1's."""

    tabs: tuple[Link, ...]
    menu_word: str
    sections: tuple[Section, ...] = ()


def _home(role):
    # The home tab is named after the role (ROLE-25). A job card's page has no tab of its
    # own, so it lights this one (JOB-63).
    return Link("jobs:live_board", role.label, "house", under="/job-cards/")


#: The cars waiting for their bill, for owners and Office (ROLE-24, COMPLETED-21), with v1's
#: tick in a circle. A completed card's pages light it too (JOB-63).
COMPLETED = Link("jobs:completed_list", _("Completed"), "circle-check")


#: The shop parts on no car, for every role, Floor too (SHOP-39).
PARTS_IN_HAND = Link("suppliers:parts_in_hand", _("Parts in hand"), "package")
#: What the workshop keeps on its shelf, for every role: a menu row for Office and owners, and a tab
#: of its own for Floor (ROLE-24, STOCK-34).
STOCK = Link("inventory:stock_list", _("Stock"), "boxes")


#: The menu of Owner and Office, one shape as in v1 (ROLE-36). A row shows only to
#: the roles its page lets in, and a section with no row does not show.
OFFICE_SECTIONS = (
    # v1's Money section; its other rows come with their pages (ROLE-32). The discount audit
    # shows only to owners, because only they may open it (PAID-16).
    Section(
        _("Money"),
        groups=(
            (
                Link("billing:paid_bills", _("Paid bills"), "receipt-indian-rupee"),
                Link("billing:discount_audit", _("Discount audit"), "badge-percent"),
            ),
        ),
    ),
    Section(
        _("Stock and shops"),
        groups=(
            (
                Link("suppliers:spare_shops", _("Spare shops"), "cog"),
                PARTS_IN_HAND,
                STOCK,
                Link("suppliers:stock_shops", _("Stock shops"), "truck"),
            ),
        ),
    ),
    # v1's Records section; its other rows come with their pages (ROLE-32). No count on the
    # Follow-up row, because a count would ask the database on every page (FOLLOW-12).
    Section(
        _("Records"),
        groups=((Link("jobs:follow_up_list", _("Follow-up"), "list-todo"),),),
    ),
    Section(
        _("Administration"),
        groups=(
            (
                Link("staff:list", _("Staff list"), "users"),
                Link("accounts:logins_and_devices", _("Logins and devices"), "monitor-smartphone"),
                # What every bill of the branch prints about it (PROFILE-1).
                Link("billing:workshop_profile", _("Workshop profile"), "store"),
                # What the workshop does its own way, like its spare parts markup (PART-32).
                Link("jobs:workshop_settings", _("Settings"), "sliders-horizontal"),
            ),
        ),
    ),
)

#: Every role's own tab bar and menu. A new role names its own here.
ROLE_MENUS = {
    Role.OWNER: RoleMenu(
        tabs=(_home(Role.OWNER), COMPLETED), menu_word=_("Manage"), sections=OFFICE_SECTIONS
    ),
    Role.OFFICE: RoleMenu(
        tabs=(_home(Role.OFFICE), COMPLETED), menu_word=_("Manage"), sections=OFFICE_SECTIONS
    ),
    # Floor makes most job cards, so its New is on the bar (ROLE-26), and so is the stock it takes
    # parts from (ROLE-24). The page of what was used joins its section with Parts on the job card
    # (ROLE-36).
    Role.FLOOR: RoleMenu(
        tabs=(_home(Role.FLOOR), Link("jobs:new", _("New"), "plus"), STOCK),
        menu_word=_("Menu"),
        sections=(Section(_("Stock and shops"), groups=((PARTS_IN_HAND,),)),),
    ),
}


def _shown(links, request, own_tab=None):
    """The links whose page lets this person in, each with its address and whether
    it is lit: the page open now, or a page under it. The home page's address, "/",
    is under nothing but itself. A page that names its own tab or row lights that one, and
    nothing else, like a completed card's pages (JOB-63) and a part's card, whose address is
    under no page (SHOP-38)."""
    found = []
    for link in links:
        address = reverse(link.page)
        if may_open(request.user, resolve(address).func):
            if own_tab:
                lit = link.page == own_tab
            else:
                lit = request.path == address or (
                    address != "/" and request.path.startswith(address)
                )
            found.append(
                {
                    "address": address,
                    "word": link.word,
                    "icon": link.icon,
                    "lit": lit,
                    "under": link.under,
                }
            )
    return found


def _sections(role_menu, request, own_tab=None):
    """The menu's sections for this person, with no empty one. A row ends its group
    when another group follows it in the section."""
    sections = []
    for section in role_menu.sections:
        groups = [_shown(group, request, own_tab) for group in section.groups]
        groups = [group for group in groups if group]
        if groups:
            for group in groups[:-1]:
                group[-1]["ends_group"] = True
            rows = [row for group in groups for row in group]
            sections.append({"word": section.word, "rows": rows})
    return sections


def tab_bar(request, own_tab=None):
    """What the tab bar shows this person. One tab is lit: the page's own, or the
    menu button for a page reached from the menu (ROLE-28). `own_tab` is the tab a
    page names as its own (JOB-63); a role that has no such tab lights its usual one."""
    role_menu = ROLE_MENUS[request.membership.role]
    tabs = _shown(role_menu.tabs, request, own_tab)
    tab_lit = any(tab["lit"] for tab in tabs)
    if not tab_lit:
        for tab in tabs:
            if tab["under"] and request.path.startswith(tab["under"]):
                tab["lit"] = tab_lit = True
                break
    row_lit = any(
        row["lit"] for section in _sections(role_menu, request, own_tab) for row in section["rows"]
    )
    return {"tabs": tabs, "menu_word": role_menu.menu_word, "menu_lit": row_lit and not tab_lit}


def on_the_tab_bar(request, page):
    """Whether this person's tab bar already has this page, so another page need not offer
    it too (ROLE-26). The sidebar shows the same tabs."""
    return any(link.page == page for link in ROLE_MENUS[request.membership.role].tabs)


def menu(request, own_tab=None):
    """What the menu shows this person: who is signed in, Sign out when their role may
    sign out (ROLE-34, SIGN-65), and their rows (ROLE-36). Its rows light the page open
    now (ROLE-37), or the row a page names as its own, and none on a page that names a tab
    (JOB-63)."""
    role_menu = ROLE_MENUS[request.membership.role]
    return {
        "name": request.user.shown_name(),
        "role": request.membership.get_role_display(),
        # The same permission the sign-out page asks (ROLE-12).
        "may_sign_out": request.user.has_perm("accounts.sign_out"),
        "menu_word": role_menu.menu_word,
        "sections": _sections(role_menu, request, own_tab),
    }


def sidebar(request, own_tab=None):
    """What the sidebar shows this person (ROLE-39): who is signed in and the menu's
    sections, as the menu shows them, after the tabs, as the bar shows them. One row is
    lit: the menu's lit row, or the bar's lit tab when the page has no row in the menu
    (ROLE-41)."""
    shown = menu(request, own_tab)
    tabs = tab_bar(request, own_tab)["tabs"]
    if any(row["lit"] for section in shown["sections"] for row in section["rows"]):
        tabs = [{**tab, "lit": False} for tab in tabs]
    return {**shown, "tabs": tabs}
