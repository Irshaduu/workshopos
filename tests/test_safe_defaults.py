"""Safe defaults from the first app: sign-in, a strict CSP, one language, a small admin, records
that are kept for good, and the files from outside as they were checked: htmx and the heading
font."""

import hashlib

import pytest
from django.contrib import admin
from django.http import HttpResponse
from django.urls import path

from apps.core.models import KeptForGood, KeptForGoodQuerySet


def plain_page(request):
    return HttpResponse("A page nobody marked public.")


urlpatterns = [path("plain/", plain_page)]

#: The only models in the Django admin, and why. The admin is for emergencies
#: (ADR-0023). A business record is never in it: it changes only through its
#: service, so the audit log and every rule run, and platform staff never read
#: a workshop's data (ADR-0007).
ADMIN_MODELS = {
    "accounts.User": "set up or turn off an account",
    "accounts.Membership": "an account's workshop and role",
    "auth.Group": "Django's own, for staff permissions; workshop roles are memberships",
    "workshops.Workshop": "suspend or rename a workshop",
    "workshops.Branch": "rename a branch",
}

#: The htmx file kept in the repo (ADR-0016): `dist/htmx.min.js` of htmx.org 4.0.2, from the
#: npm registry, whose own checksums matched it on 2026-12-22. A new version changes this line
#: in the same commit, so a file changed by anything else fails here.
HTMX_SHA256 = "fd25ba3fe5e44768756f23862a6daa4f928192199a121e825e882e719bc8aabd"

#: The heading font kept in the repo (ADR-0037): Google Fonts' file of Anek Malayalam's English
#: letters, weights 500 to 700. A new file changes this line in the same commit, so a file
#: changed by anything else fails here.
FONT_SHA256 = "c85ad831a67708182cd61eb83d50ae1a0f519c09eac9f93be4aaada5e50bd5d2"

#: The bill's font kept in the repo (ADR-0039): Bill Sans, three files cut down from Carlito
#: 1.104 and renamed, as Carlito's licence asks of a changed copy. A new file changes its line
#: in the same commit, so a file changed by anything else fails here.
BILL_FONT_SHA256 = {
    "regular.woff2": "cde651ec7db0f3bbdd606871afac91c289c8435be0418f3ac23e6daf36bc5886",
    "bold.woff2": "33117fbb0997333f229ab2433db6f70692850718191e3dfcec6d953d534df9f1",
    "bold-italic.woff2": "0e4a2cddfadde080f8efb242e978cfd2e598b82aff2d6d29a7bb6d4bc45d8367",
}


def test_a_page_needs_sign_in_unless_it_is_marked_public(client, settings):
    settings.ROOT_URLCONF = __name__

    response = client.get("/plain/")

    assert response.status_code == 302
    assert response.url.startswith(settings.LOGIN_URL)


def test_every_answer_carries_a_strict_content_security_policy(client, settings):
    settings.ROOT_URLCONF = __name__

    policy = client.get("/plain/")["Content-Security-Policy"]

    assert "script-src 'self'" in policy
    assert "style-src 'self'" in policy
    assert "object-src 'none'" in policy
    assert "unsafe-inline" not in policy
    assert "unsafe-eval" not in policy


def test_english_is_the_only_language_until_a_second_is_wanted(settings):
    assert [code for code, _name in settings.LANGUAGES] == ["en"]
    assert settings.LOCALE_PATHS == [settings.BASE_DIR / "locale"]


def test_business_records_are_never_in_the_admin():
    assert {model._meta.label for model in admin.site._registry} == ADMIN_MODELS.keys()


def test_the_htmx_file_is_the_one_checked(settings):
    htmx = settings.BASE_DIR / "static" / "vendor" / "htmx" / "htmx.min.js"

    assert hashlib.sha256(htmx.read_bytes()).hexdigest() == HTMX_SHA256


def test_the_heading_font_is_the_one_checked(settings):
    font = settings.BASE_DIR / "static" / "fonts" / "anek-malayalam" / "latin.woff2"

    assert hashlib.sha256(font.read_bytes()).hexdigest() == FONT_SHA256
    # Its licence travels with it (SIL Open Font Licence 1.1).
    assert (
        (font.parent / "OFL.txt")
        .read_text(encoding="utf-8-sig")
        .startswith("Copyright 2021 The Anek Project Authors")
    )


def test_the_bill_font_is_the_one_checked(settings):
    folder = settings.BASE_DIR / "static" / "fonts" / "bill"

    assert {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in BILL_FONT_SHA256
    } == BILL_FONT_SHA256
    # Its licence travels with it (SIL Open Font Licence 1.1), naming the font it was made from.
    assert (
        (folder / "OFL.txt")
        .read_text(encoding="utf-8-sig")
        .startswith("Copyright 2013 The Carlito Project Authors")
    )


@pytest.mark.django_db
def test_a_form_too_big_to_be_real_is_refused_before_any_page_reads_it(client, settings):
    """Anyone may send to the sign-in page, so what one send may hold has a limit of ours."""
    limit = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
    # Ours, not Django's own of 2.5 MB.
    assert limit == 1024 * 1024

    assert client.post("/sign-in/", {"who": "x" * (limit // 2)}).status_code == 200
    assert client.post("/sign-in/", {"who": "x" * (limit + 1)}).status_code == 400


def test_every_record_kept_for_good_is_guarded_one_by_one_and_many_at_once(our_models):
    """The model stops a save and a delete of one; its manager stops them for many, and a model that
    forgot that manager would look guarded and not be (KeptForGood, apps/core/models.py). And what
    it links to has no way back to it, like bill.lines, because Django's own manager there goes past
    both."""
    kept = [model for model in our_models if issubclass(model, KeptForGood)]

    assert {model._meta.label for model in kept} == {
        "audit.Change",
        "billing.BillLine",
        "workshops.Letterhead",
    }
    for model in kept:
        assert isinstance(model.objects.all(), KeptForGoodQuerySet), model
        links = [field for field in model._meta.get_fields() if field.many_to_one]
        assert [link.name for link in links if not link.remote_field.hidden] == [], model
