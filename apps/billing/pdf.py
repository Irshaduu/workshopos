"""The bill as one PDF, made by the server (ADR-0039, docs/rules/printed-bill.md).

WeasyPrint turns the bill sheet, the template and stylesheet the bill page shows, into one A4
file, the same on every phone and laptop (PRINT-1, PRINT-2). It is imported only when a PDF is
made, so a process that makes none, like a migration check, needs no Pango and holds no more
memory.
"""

import atexit
import functools
import importlib
import threading
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string

from apps.workshops.models import LOGO_CONTENT_TYPES

#: The address the PDF's own files are read under. A ".invalid" name never resolves (RFC
#: 2606), and the fetcher answers it alone, from the disk, so nothing is fetched from a network.
PDF_ORIGIN = "http://pdf.invalid"
#: The kinds of file the PDF reads: its stylesheets and its fonts (PRINT-6).
FILE_KINDS = {".css": "text/css", ".woff2": "font/woff2"}
#: Where the PDF reads the letterhead's logo: the fetcher answers it with the logo it was
#: given, read from the database by the page, never from what an address says (PRINT-6).
LOGO_ADDRESS = f"{PDF_ORIGIN}/letterhead/logo"
#: One PDF at a time in a process: they share one set of fonts, which is not safe to share
#: between two PDFs at once (below).
_one_at_a_time = threading.Lock()


def render_bill_pdf(request, context, logo=None):
    """The bill's PDF, as bytes, from billing/bill_pdf.html with this context (PRINT-1).
    `logo` is the letterhead's logo, its bytes and kind (logo_of()), for LOGO_ADDRESS."""
    with _one_at_a_time:
        return bill_document(request, context, logo).write_pdf()


def bill_document(request, context, logo=None):
    """The bill laid out in pages, as its PDF will be: WeasyPrint's own document, which the
    tests read too. A caller writing it holds _one_at_a_time, as render_bill_pdf does."""
    from PIL import ImageFile
    from weasyprint import HTML  # here, not at the top: see the module's note

    # WeasyPrint's pictures module lets Pillow read a cut picture without a word, for the
    # whole process, when it is first imported. The PDF's one picture is a logo Pillow saved
    # itself, and a logo being checked must be whole (PROFILE-8), so it is turned off again at
    # once; logo_from_file() does too.
    importlib.import_module("weasyprint.images")
    ImageFile.LOAD_TRUNCATED_IMAGES = False

    html = render_to_string("billing/bill_pdf.html", context, request=request)
    document = HTML(string=html, base_url=f"{PDF_ORIGIN}/", url_fetcher=own_files_only(logo))
    return document.render(font_config=_fonts())


@functools.cache
def _fonts():
    """WeasyPrint's set of fonts, one for the process and kept, so each font file is unpacked
    once and not for every PDF: unpacking the four took about a second each time (measured on
    2026-12-12). One for the process, not for each thread, because a server may answer every
    request in a new thread."""
    from weasyprint.text.fonts import FontConfiguration

    return FontConfiguration()


# Let the set of fonts go while the process ends normally, so it takes away its folder of
# unpacked fonts. Left to the very end, Python has already emptied what it needs, and the
# folder stays behind in the temp folder after every restart.
atexit.register(_fonts.cache_clear)


def own_files_only(logo=None):
    """The fetcher of one PDF, with the letterhead's logo when it has one. A file it refuses
    stops the PDF, so a bill never prints without its stylesheet, its font or its logo."""
    return _fetcher_class()(logo, fail_on_errors=True)


@functools.cache
def _fetcher_class():
    """WeasyPrint's fetcher, answering only the PDF's own files. Made on first use, so the
    module imports no WeasyPrint."""
    from weasyprint.urls import URLFetcher, URLFetcherResponse

    class OwnFilesOnly(URLFetcher):
        """Reads the PDF's stylesheets and fonts from the disk, and the logo from what it was
        given, and refuses any other address, so a name typed on a job card can never make the
        server fetch something (PRINT-6)."""

        def __init__(self, logo=None, **options):
            super().__init__(**options)
            self.logo = logo

        def fetch(self, url, headers=None):
            if url == LOGO_ADDRESS and self.logo is not None:
                data, kind = self.logo
                return URLFetcherResponse(url, data, {"Content-Type": LOGO_CONTENT_TYPES[kind]})
            path = static_file(url)
            if path is None:
                raise ValueError(f"The bill's PDF reads only its own files, not {url}")
            with open(path, "rb") as file:
                body = file.read()
            return URLFetcherResponse(url, body, {"Content-Type": FILE_KINDS[path.suffix]})

    return OwnFilesOnly


def static_file(url):
    """The file on the disk for one of our static files' addresses under PDF_ORIGIN; None for
    any other address: another scheme or host, a query, a path outside the static files or
    through ".." or a backslash, another kind of file, or a file that is not there (PRINT-6)."""
    parts = urlsplit(url)
    prefix = "/" + settings.STATIC_URL.lstrip("/")
    if f"{parts.scheme}://{parts.netloc}" != PDF_ORIGIN or parts.query or parts.fragment:
        return None
    if not parts.path.startswith(prefix):
        return None
    name = PurePosixPath(parts.path.removeprefix(prefix))
    if ".." in name.parts or "\\" in str(name) or name.suffix not in FILE_KINDS:
        return None
    # In development and in the tests, the files where the app keeps them. Hashed names, once
    # the static files are collected for the servers, come with Phase 7 (docs/PLAN.md).
    found = finders.find(str(name))
    return Path(found) if found else None
