"""A printed paper's PDF: what it may read, and what making one leaves behind (apps/core/pdf.py,
ADR-0039). The papers themselves are tested in their own apps: the bill in
apps/billing/tests/test_printed_bill.py, a shop's statement in
apps/suppliers/tests/test_statement_pages.py and test_stock_statement.py.

Each PDF here is paper.html with nothing on it, so the tests need no paper of an app above.
"""

import gc
from pathlib import Path

import pytest
from django.test import RequestFactory

from apps.core.pdf import (
    PDF_ORIGIN,
    _fonts,
    own_files_only,
    pdf_answer,
    render_pdf,
    static_file,
)

A_PAPER = {"file_name": "A paper"}


def an_empty_paper(files=None):
    return render_pdf(RequestFactory().get("/"), "paper.html", A_PAPER, files)


# ---------- What a PDF may read (PRINT-6) ----------


def test_print_6_a_pdf_reads_our_own_stylesheets_and_fonts():
    for name in ("css/tokens.css", "css/paper.css", "fonts/bill/regular.woff2"):
        assert static_file(f"{PDF_ORIGIN}/static/{name}").is_file()


@pytest.mark.parametrize(
    "address",
    [
        "file:///C:/Windows/win.ini",
        "file:///etc/passwd",
        "https://example.com/static/css/tokens.css",
        "http://pdf.invalid.example.com/static/css/tokens.css",
        "data:text/css,body{color:red}",
        f"{PDF_ORIGIN}/static/../config/settings/base.py",
        f"{PDF_ORIGIN}/static/css/..%2F..%2Fmanage.py",
        f"{PDF_ORIGIN}/static/css\\..\\..\\manage.css",
        f"{PDF_ORIGIN}/static/js/busy.js",
        f"{PDF_ORIGIN}/static/css/no-such-file.css",
        f"{PDF_ORIGIN}/static/css/tokens.css?x=1",
        f"{PDF_ORIGIN}/media/tokens.css",
        f"{PDF_ORIGIN}/admin/",
    ],
)
def test_print_6_a_pdf_refuses_every_other_address(address):
    assert static_file(address) is None
    with pytest.raises(ValueError, match="reads only its own files"):
        own_files_only().fetch(address)


def test_print_6_a_file_is_read_only_when_its_page_gave_it():
    address = f"{PDF_ORIGIN}/a/picture"
    with pytest.raises(ValueError, match="reads only its own files"):
        own_files_only().fetch(address)

    given = own_files_only({address: (b"\x89PNG", "image/png")})
    response = given.fetch(address)

    assert response.read() == b"\x89PNG"
    assert response.content_type == "image/png"
    with pytest.raises(ValueError, match="reads only its own files"):
        given.fetch(f"{address}?x=1")


# ---------- The file, and what making it leaves behind ----------


def test_print_7_a_pdf_opens_in_the_browser_under_its_own_name():
    answer = pdf_answer(RequestFactory().get("/"), "paper.html", A_PAPER)

    assert answer["Content-Type"] == "application/pdf"
    assert answer["Content-Disposition"] == 'inline; filename="A paper.pdf"'
    assert answer.content.startswith(b"%PDF-")


def test_print_1_the_kept_fonts_take_their_folder_away_when_let_go():
    an_empty_paper()
    folder = Path(_fonts()._folder)
    assert folder.is_dir()

    # What the end of the process does (pdf.py, atexit).
    _fonts.cache_clear()
    gc.collect()

    assert not folder.exists()


def test_print_6_profile_8_making_a_pdf_leaves_pillow_refusing_a_cut_picture():
    from PIL import ImageFile

    ImageFile.LOAD_TRUNCATED_IMAGES = True
    an_empty_paper()

    assert ImageFile.LOAD_TRUNCATED_IMAGES is False
