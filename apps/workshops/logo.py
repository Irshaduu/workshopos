"""A letterhead's logo: what Pillow checks in the file a person chose, and how it is kept
(docs/rules/workshop-profile.md, PROFILE-8 to PROFILE-10).

Pillow reads the file itself, and only as a PNG or a JPEG, so a file is never judged by its
name and no other reader ever sees it (ADR-0039). What is kept is Pillow's own new copy, shrunk
to fit 800 by 400 pixels, so every PDF that prints it stays quick to make.
"""

import io
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageCms, ImageFile, ImageOps

from apps.workshops.models import LogoKind

#: The largest file a person may choose (PROFILE-9).
MAX_FILE_BYTES = 5 * 1024 * 1024
#: The fewest pixels across that print sharp at the logo's width (PROFILE-9, PRINT-18).
MIN_WIDTH = 300
#: The most pixels a file may hold, read from its first bytes before anything is unpacked, so
#: a small file that would unpack into a huge picture never fills the server's memory: 4,000 by
#: 4,000 unpack into 64 MB (PROFILE-9).
MAX_PIXELS = 16_000_000
#: The box a kept logo fits in: 800 pixels is over 300 dots an inch at 56 mm wide, and 400 at
#: 20 mm tall (PROFILE-10, PRINT-18).
KEPT_SIZE = (800, 400)
JPEG_QUALITY = 90
#: The two readers a file may reach (PROFILE-8).
READERS = ["PNG", "JPEG"]
#: Pillow's names for what they read, and what each is kept as. MPO is a JPEG with more pictures
#: behind its first, like many an iPhone's photo: only the first is read.
KINDS = {"PNG": LogoKind.PNG, "JPEG": LogoKind.JPEG, "MPO": LogoKind.JPEG}
#: The colours every screen and the PDF take a picture to be in.
SRGB = ImageCms.createProfile("sRGB")

NOT_A_LOGO = _("This file is not a PNG or a JPEG. Choose the logo's PNG or JPEG file.")


@dataclass(frozen=True)
class KeptLogo:
    """A logo as it is kept: Pillow's own copy, with its kind and size in pixels."""

    data: bytes
    kind: str
    width: int
    height: int


def logo_from_file(file):
    """The logo to keep from a file a person chose (PROFILE-8 to PROFILE-10). A file that
    cannot be one raises ValidationError, in words that say what to choose instead."""
    if file.size > MAX_FILE_BYTES:
        raise ValidationError(
            _("A logo file is at most 5 MB, and this one is %(size)s MB. Choose a smaller file.")
            % {"size": f"{file.size / (1024 * 1024):.1f}"}
        )
    # WeasyPrint turns this on for the whole process when it first makes a PDF, so that Pillow
    # reads a cut picture without a word. A logo must be whole, so it is turned off again
    # before every read. The PDF loses nothing: its one picture is a logo Pillow saved itself.
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    file.seek(0)
    try:
        with Image.open(file, formats=READERS) as image:
            # From the file's first bytes: nothing is unpacked yet.
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError(
                    _(
                        "This logo is too big to read: at most 16 million pixels, like 4,000 by "
                        "4,000. Choose a smaller copy of it."
                    )
                )
            kind = KINDS[image.format]
            if kind == LogoKind.JPEG:
                # A big JPEG unpacks at a half, a quarter or an eighth of its size, never
                # smaller than the kept size.
                image.draft("RGB", KEPT_SIZE)
            image.load()
            picture = ImageOps.exif_transpose(image)
    except OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError:
        # Not a PNG or a JPEG, or a broken one: Pillow says so in one of these.
        raise ValidationError(NOT_A_LOGO) from None
    if picture.width < MIN_WIDTH:
        raise ValidationError(
            _(
                "This logo is %(width)d pixels wide, too small to print sharp. Choose one at "
                "least 300 pixels wide."
            )
            % {"width": picture.width}
        )
    return _kept(picture, kind)


def _kept(picture, kind):
    """Pillow's new copy: in sRGB, shrunk to fit KEPT_SIZE, with nothing else from the file,
    like a phone's location (PROFILE-10). A PNG keeps its clear parts."""
    mode = "RGBA" if kind == LogoKind.PNG and _has_clear_parts(picture) else "RGB"
    picture = _in_srgb(picture, mode)
    picture.thumbnail(KEPT_SIZE, Image.Resampling.LANCZOS)
    # Pillow carries the file's details along, its colour profile among them, and a PNG would
    # write that profile again: the copy keeps none of them.
    picture.info = {}
    buffer = io.BytesIO()
    if kind == LogoKind.PNG:
        picture.save(buffer, "PNG", optimize=True)
    else:
        picture.save(buffer, "JPEG", quality=JPEG_QUALITY, optimize=True)
    return KeptLogo(buffer.getvalue(), kind, picture.width, picture.height)


def _has_clear_parts(picture):
    """Whether a PNG has a clear background, or any clear part, to keep."""
    return picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info


def _in_srgb(picture, mode):
    """The picture in sRGB, the colours every screen and the PDF take a picture to be in. A
    file with a colour profile, like an iPhone's or a print shop's CMYK one, is turned from
    it, so its colours stay as drawn; a file with none, or one that cannot be read, already
    is sRGB as far as anyone can tell."""
    profile = picture.info.get("icc_profile")
    if profile:
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            return ImageCms.profileToProfile(picture, source, SRGB, outputMode=mode)
        except ImageCms.PyCMSError, OSError, TypeError, ValueError:
            pass
    return picture.convert(mode)
