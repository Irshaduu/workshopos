"""The permission matrix: every page, for every kind of visitor (ADR-0026).

It finds every page by itself, from the project's own list of addresses, so
a new page with no row fails here. Each answer is typed by hand, never read
from the permission lists: this test is the second opinion on them.

A page with a record's key in its address is also asked for a record of another
workshop, of another branch, and for a key that does not exist. Each must answer
"Not found" and change nothing, not even a box no form shows, like a job card's hold
(ROLE-10). The first such pages are the Staff list's.

A page that only shows refuses a save, so a read-only role added later can never
save (ROLE-5). A form never hides a field a role may not change (ROLE-13).
"""

import re
import uuid
from decimal import Decimal
from functools import partial
from urllib.parse import urlsplit

import pytest
from django import forms
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from test_queries import form_classes

from apps.accounts.models import Role
from apps.accounts.selectors import membership_of
from apps.accounts.tests.factories import (
    DeviceCodeFactory,
    MembershipFactory,
    UserFactory,
    signed_in_device,
)
from apps.billing.models import Bill
from apps.billing.tests.factories import BillFactory
from apps.inventory.tests.factories import ProductFactory
from apps.jobs.models import HoldReason, JobCardStatus
from apps.jobs.tests.factories import JobCardFactory, JobLineFactory
from apps.staff.tests.factories import StaffMemberFactory
from apps.suppliers.tests.factories import (
    PurchaseFactory,
    ShopDiscountFactory,
    ShopFactory,
    ShopPartFactory,
    ShopPaymentFactory,
)
from apps.workshops.models import Branch
from apps.workshops.modules import MODULES
from apps.workshops.tests.factories import BranchFactory, LetterheadFactory, WorkshopFactory

#: Addresses that are not pages of the app, and why.
NOT_PAGES = {
    "admin": "the Django admin: for platform staff only, with its own checks (ADR-0023)",
    "health": "the host's health check: public, and part of no module (ADR-0014)",
}

#: Addresses of the matrix that answer 200 but are not a page, and why. The tests that
#: open every page, like the accessibility check, leave them out.
NOT_A_PAGE = {
    "jobs:known_plate": "a part of the job card's page, for the plate lookup (KNOWN-19)",
    "jobs:concern_names": "the names a concern's box offers as it is typed (NAME-1)",
    "jobs:job_names": "the names a job's box offers",
    "jobs:job_spelling": "the mark of a job with a word that nobody knows (NAME-20)",
    "jobs:markup_line": "the line under the markup in Settings, as it is typed (PART-32)",
    "billing:bill_pdf": "the bill's PDF, a file and not a page (PRINT-1)",
    "billing:logo": "a letterhead's logo, a picture and not a page (PROFILE-17)",
    "inventory:category_names": "the names a product's Category box offers (NAME-25, NAME-27)",
    "inventory:count_difference": "the line in a count's card, as its number is typed (STOCK-9)",
    "suppliers:part_sum": "the sum inside a part's card, as it is typed (SHOP-24)",
    "suppliers:part_names": "the names a part's box offers as it is typed (NAME-1)",
    "suppliers:part_spelling": "the mark of a part with a word that nobody knows (NAME-20)",
    "suppliers:what_is_left": "the line under Record a payment, as it is typed (SHOP-89)",
    "suppliers:stock_shop_what_is_left": "the same for a stock shop's",
    "suppliers:statement_pdf": "a shop's statement as its PDF, a file and not a page (SHOP-74)",
    "suppliers:stock_shop_statement_pdf": "the same for a stock shop's (STOCK-31)",
}

SIGNED_OUT = "signed out"
OWNER = "owner"
OFFICE = "office"
FLOOR = "floor"
STAFF = "platform staff"
SUPERUSER = "superuser"
VISITORS = (SIGNED_OUT, OWNER, OFFICE, FLOOR, STAFF, SUPERUSER)

#: Where a visitor is sent: the sign-in page, the home page, the Staff list, or Logins
#: and devices.
TO_SIGN_IN = "/sign-in/"
TO_HOME = "/"
TO_STAFF_LIST = "/staff/"
TO_NEW_JOB_CARD = "/job-cards/new/"
TO_LOGINS = "/logins/"
TO_PROFILE = "/profile/"
TO_SETTINGS = "/settings/"
TO_STOCK_LIST = "/stock/"
#: A stock shop's page, whose address holds that shop's own key.
TO_ITS_STOCK_SHOP = re.compile(r"/stock-shops/[0-9a-f-]{36}/")

#: A page's answer when only owners may in, and a GET goes on to this page.
ONLY_OWNERS_GO_TO_STAFF_LIST = {
    SIGNED_OUT: TO_SIGN_IN,
    OWNER: TO_STAFF_LIST,
    OFFICE: 403,
    FLOOR: 403,
    STAFF: 403,
    SUPERUSER: 403,
}

#: The same, for the pages of Logins and devices.
ONLY_OWNERS_GO_TO_LOGINS = {**ONLY_OWNERS_GO_TO_STAFF_LIST, OWNER: TO_LOGINS}

#: A page's answer when Office and owners may in, and Floor may not.
OFFICE_AND_OWNERS = {
    SIGNED_OUT: TO_SIGN_IN,
    OWNER: 200,
    OFFICE: 200,
    FLOOR: 403,
    STAFF: 403,
    SUPERUSER: 403,
}

#: A page's answer when every role of a workshop may in.
EVERY_ROLE_OPENS = {
    SIGNED_OUT: TO_SIGN_IN,
    OWNER: 200,
    OFFICE: 200,
    FLOOR: 200,
    STAFF: 403,
    SUPERUSER: 403,
}

#: The same, when a GET goes on to the home page.
EVERY_ROLE_GOES_HOME = {**EVERY_ROLE_OPENS, OWNER: TO_HOME, OFFICE: TO_HOME, FLOOR: TO_HOME}

#: Each page's answer for each visitor: a status code, or the page it sends
#: them to. Typed by hand.
MATRIX = {
    # The home page, and a job card's pages: every role makes and changes job cards
    # (JOB-53).
    "jobs:live_board": EVERY_ROLE_OPENS,
    "jobs:new": EVERY_ROLE_OPENS,
    "jobs:edit": EVERY_ROLE_OPENS,
    # A known plate fills a new card for every role (KNOWN-18).
    "jobs:known_plate": EVERY_ROLE_OPENS,
    # Every role types a card's concerns and jobs, and sees them all on the board.
    "jobs:concern_names": EVERY_ROLE_OPENS,
    "jobs:job_names": EVERY_ROLE_OPENS,
    "jobs:job_spelling": EVERY_ROLE_OPENS,
    # A job card's sums as its amounts are typed: only for who prices the work, and always with what
    # the page holds, so a GET is refused (JOB-76).
    "jobs:card_total": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 405,
        OFFICE: 405,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # A GET on a new key that is not saved goes back to the form, so a session that ended
    # while someone saved comes back to a real page (SIGN-38).
    "jobs:create": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: TO_NEW_JOB_CARD,
        OFFICE: TO_NEW_JOB_CARD,
        FLOOR: TO_NEW_JOB_CARD,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # Every role puts a car on hold and takes it off (BOARD-23). A GET of the hold address
    # shows the board with Put On Hold: Other's card open, for no script (BOARD-21); a GET of
    # the other goes to the board (SIGN-38).
    "jobs:hold": EVERY_ROLE_OPENS,
    "jobs:off_hold": EVERY_ROLE_GOES_HOME,
    # Every role marks a car completed, from the board; a GET goes to the board (COMPLETED-7,
    # COMPLETED-29).
    "jobs:mark_completed": EVERY_ROLE_GOES_HOME,
    # The Completed list and its undo are Office's and owners' (COMPLETED-14, COMPLETED-21). A
    # GET of the undo address shows the list with its question open, for no script.
    "jobs:completed_list": OFFICE_AND_OWNERS,
    "jobs:undo_completion": OFFICE_AND_OWNERS,
    # Only Office and owners cancel (JOB-50).
    "jobs:cancel": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 200,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # Office and owners end a card as No charge, and only owners undo it (NOCHARGE-15). A GET
    # of each address shows the job card with its question open, for no script.
    "jobs:no_charge": OFFICE_AND_OWNERS,
    "jobs:undo_no_charge": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # The Follow-up list, its Not coming back, and the follow-up note's two buttons are Office's
    # and owners', because they name the customer (FOLLOW-14). A GET of Not coming back shows
    # the list with its question open; a GET of a note's button shows the job card (SIGN-38).
    "jobs:follow_up_list": OFFICE_AND_OWNERS,
    "jobs:not_coming_back": OFFICE_AND_OWNERS,
    "jobs:close_follow_up": OFFICE_AND_OWNERS,
    "jobs:add_inspection": OFFICE_AND_OWNERS,
    # Office and owners see a bill and settle it; Floor never sees a bill (SETTLE-47). A GET
    # on the settle address shows the bill page (SIGN-38).
    "billing:bill": OFFICE_AND_OWNERS,
    "billing:settle": OFFICE_AND_OWNERS,
    # The bill's PDF, for the roles that see bills (PRINT-5).
    "billing:bill_pdf": OFFICE_AND_OWNERS,
    # Office sees the last 7 days of them, and owners every bill (PAID-4, ROLE-20).
    "billing:paid_bills": OFFICE_AND_OWNERS,
    # Only owners open the discount audit (PAID-16, ROLE-21).
    "billing:discount_audit": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # Office and owners change a settled bill's payments; past the edit window the page
    # refuses Office in words, not by role (SETTLE-38, CHANGE-12). A GET shows the bill page.
    "billing:change_payments": OFFICE_AND_OWNERS,
    # Office and owners cancel a bill settled by mistake; past the edit window, or for a day
    # too far back, the page refuses Office in words, not by role (SETTLE-60). A GET shows the
    # bill with its question open.
    "billing:cancel_bill": OFFICE_AND_OWNERS,
    # Only owners open the Workshop profile and save it; a GET of the saving address goes to
    # the page (PROFILE-1, SIGN-38). The logo's picture is for whoever sees a bill too
    # (PROFILE-17).
    "billing:workshop_profile": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    "billing:workshop_profile_save": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: TO_PROFILE,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    "billing:logo": OFFICE_AND_OWNERS,
    # Only owners open Settings and save there, because its markup tells what a shop asks (PART-32,
    # PART-37). A GET of the saving address goes to the page (SIGN-38).
    "jobs:workshop_settings": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    "jobs:markup_line": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    "jobs:workshop_settings_save": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: TO_SETTINGS,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # The sign-in steps: public; a signed-in person goes home (SIGN-12), and a
    # later step opened first goes back to step 1 (SIGN-26).
    "accounts:sign_in": {
        SIGNED_OUT: 200,
        OWNER: TO_HOME,
        OFFICE: TO_HOME,
        FLOOR: TO_HOME,
        STAFF: TO_HOME,
        SUPERUSER: TO_HOME,
    },
    "accounts:sign_in_code": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: TO_HOME,
        OFFICE: TO_HOME,
        FLOOR: TO_HOME,
        STAFF: TO_HOME,
        SUPERUSER: TO_HOME,
    },
    # Signing out works with or without a workshop (SIGN-42), but never for Floor: nobody
    # on the floor could sign back in alone (SIGN-65).
    "accounts:sign_out": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 200,
        FLOOR: 403,
        STAFF: 200,
        SUPERUSER: 200,
    },
    # Only owners see the logins, make a device code and remove a device (SIGN-62). A GET
    # of the two saving addresses goes to the page (SIGN-38).
    "accounts:logins_and_devices": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    "accounts:link_device": ONLY_OWNERS_GO_TO_LOGINS,
    "accounts:remove_device": ONLY_OWNERS_GO_TO_LOGINS,
    # Only owners open the Staff list (STAFF-18).
    "staff:list": {
        SIGNED_OUT: TO_SIGN_IN,
        OWNER: 200,
        OFFICE: 403,
        FLOOR: 403,
        STAFF: 403,
        SUPERUSER: 403,
    },
    # The addresses that save. A GET goes to the list, so a session that ended while
    # someone saved comes back to a real page (SIGN-38).
    "staff:new": ONLY_OWNERS_GO_TO_STAFF_LIST,
    "staff:edit": ONLY_OWNERS_GO_TO_STAFF_LIST,
    "staff:turn_off": ONLY_OWNERS_GO_TO_STAFF_LIST,
    "staff:turn_on": ONLY_OWNERS_GO_TO_STAFF_LIST,
    # Every role sees the Stock list and a product's page, Floor with no price on them (STOCK-34).
    # Office and owners add and change a product, type and keep its selling price (STOCK-50,
    # STOCK-52), count, and see every count that differed (STOCK-56). A GET of an address that saves
    # shows the page it belongs to, with its card open when it has one (SIGN-38).
    "inventory:stock_list": EVERY_ROLE_OPENS,
    "inventory:product": EVERY_ROLE_OPENS,
    "inventory:new_product": OFFICE_AND_OWNERS,
    "inventory:change_category": OFFICE_AND_OWNERS,
    # Only Office and owners have the box, and every role sees the same names on the Stock list.
    "inventory:category_names": EVERY_ROLE_OPENS,
    "inventory:edit_product": OFFICE_AND_OWNERS,
    "inventory:keep_selling_price": OFFICE_AND_OWNERS,
    "inventory:turn_off_product": OFFICE_AND_OWNERS,
    "inventory:turn_on_product": OFFICE_AND_OWNERS,
    "inventory:count_product": OFFICE_AND_OWNERS,
    "inventory:count_history": OFFICE_AND_OWNERS,
    # It says only what the number on the page says already.
    "inventory:count_difference": EVERY_ROLE_OPENS,
    # Office and owners see the shops and save them; Floor opens no page about them
    # (SHOP-77, ROLE-18). A GET of an address that saves shows the page it belongs to, with
    # its card open when it has one (SIGN-38).
    "suppliers:spare_shops": OFFICE_AND_OWNERS,
    "suppliers:new_shop": OFFICE_AND_OWNERS,
    "suppliers:shop": OFFICE_AND_OWNERS,
    "suppliers:edit_shop": OFFICE_AND_OWNERS,
    "suppliers:turn_off_shop": OFFICE_AND_OWNERS,
    "suppliers:turn_on_shop": OFFICE_AND_OWNERS,
    # One tap makes the workshop's Cash purchase (SHOP-68).
    "suppliers:add_cash_purchase": OFFICE_AND_OWNERS,
    # They pay the shops, see what was paid, and delete a payment or a discount; past the edit
    # window the page refuses Office in words, not by role (SHOP-61, SHOP-77).
    "suppliers:pay_shop": OFFICE_AND_OWNERS,
    "suppliers:what_is_left": OFFICE_AND_OWNERS,
    "suppliers:payments": OFFICE_AND_OWNERS,
    "suppliers:delete_payment": OFFICE_AND_OWNERS,
    "suppliers:delete_discount": OFFICE_AND_OWNERS,
    # A shop's statement and its PDF are for the roles that see the shops' money (SHOP-74).
    "suppliers:statement": OFFICE_AND_OWNERS,
    "suppliers:statement_pdf": OFFICE_AND_OWNERS,
    # Stock shops: the same pages as Spare shops, for the same roles (STOCK-34).
    "suppliers:stock_shops": OFFICE_AND_OWNERS,
    "suppliers:new_stock_shop": OFFICE_AND_OWNERS,
    "suppliers:stock_shop": OFFICE_AND_OWNERS,
    "suppliers:edit_stock_shop": OFFICE_AND_OWNERS,
    "suppliers:turn_off_stock_shop": OFFICE_AND_OWNERS,
    "suppliers:turn_on_stock_shop": OFFICE_AND_OWNERS,
    "suppliers:pay_stock_shop": OFFICE_AND_OWNERS,
    "suppliers:stock_shop_what_is_left": OFFICE_AND_OWNERS,
    "suppliers:stock_shop_payments": OFFICE_AND_OWNERS,
    "suppliers:stock_shop_statement": OFFICE_AND_OWNERS,
    "suppliers:stock_shop_statement_pdf": OFFICE_AND_OWNERS,
    "suppliers:delete_stock_payment": OFFICE_AND_OWNERS,
    # They type a purchase from its bill, and change and delete it (STOCK-34, STOCK-35).
    "suppliers:new_purchase": OFFICE_AND_OWNERS,
    "suppliers:change_purchase": OFFICE_AND_OWNERS,
    "suppliers:delete_purchase": OFFICE_AND_OWNERS,
    # It opens a purchase on its shop's page (STOCK-13).
    "suppliers:purchase": {
        **OFFICE_AND_OWNERS,
        OWNER: TO_ITS_STOCK_SHOP,
        OFFICE: TO_ITS_STOCK_SHOP,
    },
    # A card for the script of a purchase's page. With none, a product is added on the Stock list
    # (STOCK-22).
    "suppliers:new_product_of_purchase": {
        **OFFICE_AND_OWNERS,
        OWNER: TO_STOCK_LIST,
        OFFICE: TO_STOCK_LIST,
    },
    # Every role sees Parts in hand and adds a part there, Floor with no price (SHOP-32,
    # SHOP-77). Only Office and owners type a shop price, and change or delete a part. A GET of
    # each card's address shows its page with the card open, for no script.
    "suppliers:parts_in_hand": EVERY_ROLE_OPENS,
    "suppliers:add_part": EVERY_ROLE_OPENS,
    "suppliers:change_part": OFFICE_AND_OWNERS,
    "suppliers:delete_part": OFFICE_AND_OWNERS,
    "suppliers:part_sum": OFFICE_AND_OWNERS,
    # Every role adds a part in hand (SHOP-37).
    "suppliers:part_names": EVERY_ROLE_OPENS,
    "suppliers:part_spelling": EVERY_ROLE_OPENS,
}


def a_floor_login(workshop=None):
    """A Floor login, which takes a device code (SIGN-50)."""
    return MembershipFactory(**({"workshop": workshop} if workshop else {}))


def a_follow_up(**more):
    """A visit that ended settled with a job not done, so its car is on the Follow-up list
    (FOLLOW-8): Not coming back's key. To choose the branch, give the workshop too."""
    card = JobCardFactory(status=JobCardStatus.SETTLED, **more)
    JobLineFactory(workshop=card.workshop, job_card=card)
    return card


def a_signed_in_device(workshop=None):
    """The code a Floor login's device signed in with: Remove's key (SIGN-63)."""
    login = a_floor_login(workshop)
    code = DeviceCodeFactory(user=login.user, used=True)
    signed_in_device(login.user, code)
    return code


def a_stock_shop_payment(**more):
    """A payment to a stock shop, whose pages alone reach it (STOCK-17). To choose the branch, give
    the workshop too."""
    workshop = more.pop("workshop", None) or WorkshopFactory()
    shop = ShopFactory(workshop=workshop, stock=True)
    return ShopPaymentFactory(workshop=workshop, shop=shop, **more)


#: Each page that finds a record by the key in its address, and how to make such a
#: record, in the state the page would change. A new one adds its line here.
RECORD_PAGES = {
    "billing:bill": JobCardFactory,
    "billing:bill_pdf": JobCardFactory,
    "billing:settle": JobCardFactory,
    # A settled card, with its bill.
    "billing:change_payments": lambda **more: BillFactory(**more).job_card,
    # The bill a cancel names, under its settled card (RECORD_UNDER_A_CARD).
    "billing:cancel_bill": BillFactory,
    # A letterhead with a logo, whose picture the address gives.
    "billing:logo": partial(
        LetterheadFactory, logo=b"\x89PNG", logo_kind="png", logo_width=1, logo_height=1
    ),
    "jobs:edit": JobCardFactory,
    "jobs:cancel": JobCardFactory,
    # A card that comes to 0, so its No charge question opens (NOCHARGE-3).
    "jobs:no_charge": partial(JobCardFactory, labour=Decimal("0")),
    "jobs:undo_no_charge": partial(JobCardFactory, status=JobCardStatus.NO_CHARGE),
    "jobs:hold": JobCardFactory,
    "jobs:off_hold": partial(JobCardFactory, hold=HoldReason.PARTS),
    "jobs:mark_completed": JobCardFactory,
    "jobs:undo_completion": partial(JobCardFactory, status=JobCardStatus.COMPLETED),
    "jobs:not_coming_back": a_follow_up,
    # The job card whose follow-up note the button is on.
    "jobs:close_follow_up": JobCardFactory,
    "jobs:add_inspection": JobCardFactory,
    "staff:edit": StaffMemberFactory,
    "staff:turn_off": StaffMemberFactory,
    "staff:turn_on": partial(StaffMemberFactory, is_active=False),
    "accounts:remove_device": a_signed_in_device,
    "inventory:product": ProductFactory,
    "inventory:edit_product": ProductFactory,
    "inventory:keep_selling_price": ProductFactory,
    "inventory:turn_off_product": ProductFactory,
    "inventory:turn_on_product": partial(ProductFactory, is_active=False),
    "inventory:count_product": ProductFactory,
    "inventory:count_difference": ProductFactory,
    "suppliers:shop": ShopFactory,
    "suppliers:edit_shop": ShopFactory,
    "suppliers:turn_off_shop": ShopFactory,
    "suppliers:turn_on_shop": partial(ShopFactory, is_active=False),
    "suppliers:pay_shop": ShopFactory,
    "suppliers:what_is_left": ShopFactory,
    "suppliers:payments": ShopFactory,
    "suppliers:statement": ShopFactory,
    "suppliers:statement_pdf": ShopFactory,
    "suppliers:delete_payment": ShopPaymentFactory,
    "suppliers:delete_discount": ShopDiscountFactory,
    "suppliers:change_part": ShopPartFactory,
    "suppliers:delete_part": ShopPartFactory,
    "suppliers:stock_shop": partial(ShopFactory, stock=True),
    "suppliers:edit_stock_shop": partial(ShopFactory, stock=True),
    "suppliers:turn_off_stock_shop": partial(ShopFactory, stock=True),
    "suppliers:turn_on_stock_shop": partial(ShopFactory, stock=True, is_active=False),
    "suppliers:pay_stock_shop": partial(ShopFactory, stock=True),
    "suppliers:stock_shop_what_is_left": partial(ShopFactory, stock=True),
    "suppliers:stock_shop_payments": partial(ShopFactory, stock=True),
    "suppliers:stock_shop_statement": partial(ShopFactory, stock=True),
    "suppliers:stock_shop_statement_pdf": partial(ShopFactory, stock=True),
    "suppliers:delete_stock_payment": a_stock_shop_payment,
    # The shop the purchase, or the product's card, is for.
    "suppliers:new_purchase": partial(ShopFactory, stock=True),
    "suppliers:new_product_of_purchase": partial(ShopFactory, stock=True),
    "suppliers:change_purchase": PurchaseFactory,
    "suppliers:delete_purchase": PurchaseFactory,
    "suppliers:purchase": PurchaseFactory,
}

A_PRODUCT_IS_SHARED = "a product is shared by the workshop's branches (STOCK-1)"
A_SHOP_IS_SHARED = "a shop is shared by the workshop's branches (SHOP-3)"

#: Pages whose record belongs to the workshop, not to one of its branches, and why. The
#: test for another branch leaves them out.
WORKSHOP_WIDE_PAGES = {
    "accounts:remove_device": "a device's login belongs to the workshop (ADR-0028)",
    "inventory:product": A_PRODUCT_IS_SHARED,
    "inventory:edit_product": A_PRODUCT_IS_SHARED,
    "inventory:keep_selling_price": A_PRODUCT_IS_SHARED,
    "inventory:turn_off_product": A_PRODUCT_IS_SHARED,
    "inventory:turn_on_product": A_PRODUCT_IS_SHARED,
    "inventory:count_product": A_PRODUCT_IS_SHARED,
    "inventory:count_difference": A_PRODUCT_IS_SHARED,
    "suppliers:shop": A_SHOP_IS_SHARED,
    "suppliers:edit_shop": A_SHOP_IS_SHARED,
    "suppliers:turn_off_shop": A_SHOP_IS_SHARED,
    "suppliers:turn_on_shop": A_SHOP_IS_SHARED,
    "suppliers:pay_shop": A_SHOP_IS_SHARED,
    "suppliers:what_is_left": A_SHOP_IS_SHARED,
    "suppliers:payments": A_SHOP_IS_SHARED,
    "suppliers:statement": A_SHOP_IS_SHARED,
    "suppliers:statement_pdf": A_SHOP_IS_SHARED,
    "suppliers:stock_shop": A_SHOP_IS_SHARED,
    "suppliers:edit_stock_shop": A_SHOP_IS_SHARED,
    "suppliers:turn_off_stock_shop": A_SHOP_IS_SHARED,
    "suppliers:turn_on_stock_shop": A_SHOP_IS_SHARED,
    "suppliers:pay_stock_shop": A_SHOP_IS_SHARED,
    "suppliers:stock_shop_what_is_left": A_SHOP_IS_SHARED,
    "suppliers:stock_shop_payments": A_SHOP_IS_SHARED,
    "suppliers:stock_shop_statement": A_SHOP_IS_SHARED,
    "suppliers:stock_shop_statement_pdf": A_SHOP_IS_SHARED,
    "suppliers:new_purchase": A_SHOP_IS_SHARED,
    "suppliers:new_product_of_purchase": A_SHOP_IS_SHARED,
}

#: Each page whose key is a new record's, not yet saved (ADR-0022).
NEW_KEY_PAGES = {
    "staff:new",
    "jobs:create",
    "jobs:workshop_settings_save",
    "billing:workshop_profile_save",
    "accounts:link_device",
    "inventory:new_product",
    "suppliers:new_shop",
    "suppliers:new_stock_shop",
    "suppliers:add_part",
}

#: Each page with a record's key and a new record's key too: the new key's name.
SECOND_NEW_KEY = {
    "billing:settle": "new_key",
    "billing:change_payments": "change_key",
    "inventory:count_product": "count_key",
    "suppliers:pay_shop": "new_key",
    "suppliers:delete_payment": "change_key",
    "suppliers:delete_discount": "change_key",
    "suppliers:change_part": "change_key",
    "suppliers:delete_part": "change_key",
    "suppliers:pay_stock_shop": "new_key",
    "suppliers:delete_stock_payment": "change_key",
    "suppliers:new_purchase": "new_key",
    "suppliers:new_product_of_purchase": "new_key",
    "suppliers:change_purchase": "change_key",
    "suppliers:delete_purchase": "change_key",
}


#: Each page whose record is named by a second key, under its job card's key: that key's name.
RECORD_UNDER_A_CARD = {
    "billing:cancel_bill": "bill_key",
}


def keys_of(name, key):
    """The address's keys: the record's, and a new record's when the page has one. A record
    under a job card is named by its own key, after its card's: a key that names no record
    gets a card key that names none either."""
    if name in RECORD_UNDER_A_CARD:
        bill = Bill.objects.filter(pk=key).first()
        card_key = bill.job_card_id if bill is not None else uuid.uuid7()
        return {"key": card_key, RECORD_UNDER_A_CARD[name]: key}
    keys = {"key": key}
    if name in SECOND_NEW_KEY:
        keys[SECOND_NEW_KEY[name]] = uuid.uuid7()
    return keys


#: A permission that starts with one of these only shows (ROLE-5).
SHOWING_WORDS = ("see_", "open_")


def found_pages(resolver=None, prefix=""):
    """Every address in the project, by name, like "staff:list", with its view."""
    for item in (resolver or get_resolver()).url_patterns:
        if isinstance(item, URLResolver):
            if item.namespace in NOT_PAGES:
                continue
            yield from found_pages(item, f"{prefix}{item.namespace}:" if item.namespace else prefix)
        elif isinstance(item, URLPattern):
            assert item.name, f"Give every page a name: {item.pattern} has none."
            if item.name not in NOT_PAGES:
                yield f"{prefix}{item.name}", item


FOUND = dict(found_pages())
PAGES = sorted(FOUND)
VIEWS = {name: found.callback for name, found in FOUND.items()}


def address_of(name, workshop):
    """The page's address, with a key of this workshop's when the page has one."""
    if name in NEW_KEY_PAGES:
        return reverse(name, kwargs={"key": uuid.uuid7()})
    if name in RECORD_PAGES:
        return reverse(name, kwargs=keys_of(name, RECORD_PAGES[name](workshop=workshop).pk))
    return reverse(name)


def only_shows(name):
    # A page with no mark is reported by its own test, not here.
    mark = getattr(VIEWS[name], "page_mark", None)
    return mark is not None and bool(mark.permission) and showing(mark.permission)


def showing(permission):
    return permission.split(".")[1].startswith(SHOWING_WORDS)


def visitor_account(visitor):
    """A signed-in account for this kind of visitor; None when signed out."""
    if visitor == SIGNED_OUT:
        return None
    if visitor == STAFF:
        return UserFactory(is_staff=True)
    if visitor == SUPERUSER:
        return UserFactory(is_staff=True, is_superuser=True)
    return MembershipFactory(role=Role(visitor)).user


def test_every_page_has_a_row_and_every_row_a_page():
    assert PAGES, "The walk found no page."
    assert sorted(MATRIX) == PAGES


def test_what_is_not_a_page_names_real_addresses():
    """A renamed address must not leave a stale line that hides nothing."""
    assert set(NOT_A_PAGE) <= set(MATRIX)


@pytest.mark.parametrize("name", PAGES)
def test_role_6_every_page_names_a_module_from_the_list(name):
    mark = getattr(VIEWS[name], "page_mark", None)

    assert mark is not None, f"{name} has no page mark."
    assert mark.module in MODULES, f"{name} names {mark.module!r}, which is not in the list."


@pytest.mark.parametrize("name", PAGES)
def test_role_8_every_page_that_needs_a_workshop_names_a_permission(name):
    view = VIEWS[name]
    public = not getattr(view, "login_required", True)
    needs_a_workshop = getattr(view, "workshop_required", True)

    if not public and needs_a_workshop:
        assert view.page_mark.permission, f"{name} needs a workshop but names no permission."


@pytest.mark.django_db
@pytest.mark.parametrize("visitor", VISITORS)
@pytest.mark.parametrize("name", PAGES)
def test_role_9_each_visitor_gets_in_or_is_refused(client, name, visitor):
    account = visitor_account(visitor)
    if account is not None:
        client.force_login(account)
    # A key of the visitor's own workshop, so only the role decides the answer.
    membership = membership_of(account) if account is not None else None
    workshop = membership.workshop if membership else WorkshopFactory()

    response = client.get(address_of(name, workshop))

    expected = MATRIX[name][visitor]
    if isinstance(expected, int):
        assert response.status_code == expected
        return
    assert response.status_code == 302
    went_to = urlsplit(response.url).path
    if isinstance(expected, re.Pattern):
        assert expected.fullmatch(went_to), went_to
    else:
        assert went_to == expected


def test_role_10_every_page_with_a_key_says_what_its_key_is():
    with_a_key = {name for name, found in FOUND.items() if found.pattern.converters}

    assert with_a_key == RECORD_PAGES.keys() | NEW_KEY_PAGES


def not_found(name):
    """A GET and a POST for a key the visitor may not reach. A page that only shows refuses
    every POST first (ROLE-5), so it never reads the key."""
    return 404, 405 if only_shows(name) else 404


def as_saved(record):
    """Every column of a record as saved, the ones no form shows too."""
    record.refresh_from_db()
    return {field.attname: getattr(record, field.attname) for field in record._meta.concrete_fields}


def changed_by_a_send(client, name, key):
    """The answer to a GET and a POST for this key. A POST carries what the page's form
    would, so nothing but the key can refuse it."""
    address = reverse(name, kwargs=keys_of(name, key))
    typed = {"name": "Changed", "designation": "general_helper", "reason": "Sent by hand"}
    return client.get(address).status_code, client.post(address, typed).status_code


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(RECORD_PAGES))
def test_role_10_a_record_of_another_workshop_is_not_found_and_stays_as_it_was(client, name):
    client.force_login(MembershipFactory(owner=True).user)
    theirs = RECORD_PAGES[name]()
    before = as_saved(theirs)

    assert changed_by_a_send(client, name, theirs.pk) == not_found(name)

    assert as_saved(theirs) == before


def test_every_workshop_wide_page_has_a_key():
    assert WORKSHOP_WIDE_PAGES.keys() <= RECORD_PAGES.keys()


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(RECORD_PAGES.keys() - WORKSHOP_WIDE_PAGES.keys()))
def test_role_10_a_record_of_another_branch_is_not_found_and_stays_as_it_was(client, name):
    # Today every page works in the workshop's first branch (branch_of()).
    member = MembershipFactory(owner=True)
    client.force_login(member.user)
    there = BranchFactory(workshop=member.workshop)
    assert Branch.objects.for_workshop(member.workshop).first() != there
    other = RECORD_PAGES[name](workshop=member.workshop, branch=there)
    before = as_saved(other)

    assert changed_by_a_send(client, name, other.pk) == not_found(name)

    assert as_saved(other) == before


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(RECORD_PAGES))
def test_role_10_a_key_that_does_not_exist_answers_the_same(client, name):
    client.force_login(MembershipFactory(owner=True).user)

    assert changed_by_a_send(client, name, uuid.uuid7()) == not_found(name)


def test_role_5_a_showing_page_exists_to_check():
    assert [name for name in PAGES if only_shows(name)]


@pytest.mark.django_db
@pytest.mark.parametrize("name", [name for name in PAGES if only_shows(name)])
def test_role_5_a_page_that_only_shows_refuses_a_save(client, name):
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    assert client.post(address_of(name, member.workshop)).status_code == 405


@pytest.mark.django_db
@pytest.mark.parametrize(
    "name",
    [
        name
        for name in PAGES
        if getattr(VIEWS[name], "page_mark", None)
        and VIEWS[name].page_mark.permission
        and not only_shows(name)
    ],
)
def test_role_5_a_page_with_any_other_permission_really_takes_a_save(client, name):
    # So a page that only shows cannot pass for a saving one under another word, like
    # list_staff, and get past the test above.
    member = MembershipFactory(owner=True)
    client.force_login(member.user)

    assert client.post(address_of(name, member.workshop)).status_code != 405


def hidden_fields(form_class):
    return [name for name, field in form_class.base_fields.items() if field.widget.is_hidden]


def test_role_13_no_form_hides_a_field():
    found_forms = form_classes()
    # A floor, so a search that found nothing cannot pass for being clean.
    assert found_forms

    found = {form: names for form in found_forms if (names := hidden_fields(form))}

    assert found == {}, "Leave the field out of this role's form, never hide it."


def test_role_13_a_hidden_field_is_caught():
    class PlantedForm(forms.Form):
        shown = forms.CharField()
        price = forms.CharField(widget=forms.HiddenInput)

    assert hidden_fields(PlantedForm) == ["price"]
