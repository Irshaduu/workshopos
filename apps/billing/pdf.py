"""What the bill's PDF reads besides its stylesheets and its font: the letterhead's logo
(ADR-0040). The PDF itself is made in apps/core/pdf.py, as every paper's (ADR-0039)."""

from apps.core.pdf import PDF_ORIGIN
from apps.workshops.models import LOGO_CONTENT_TYPES

#: Where the PDF reads the letterhead's logo (PRINT-6).
LOGO_ADDRESS = f"{PDF_ORIGIN}/letterhead/logo"


def logo_files(logo):
    """The logo, its bytes and its kind as logo_of() reads them from the database, as the file
    the PDF is given."""
    data, kind = logo
    return {LOGO_ADDRESS: (data, LOGO_CONTENT_TYPES[kind])}
