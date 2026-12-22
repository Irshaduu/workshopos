"""A logo: what Pillow checks in the file a person chose, and the copy it keeps
(apps/workshops/logo.py, docs/rules/workshop-profile.md, PROFILE-8 to PROFILE-10).

Every picture is made here with Pillow, never a file from somewhere else.
"""

import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageCms, ImageFile, PngImagePlugin
from PIL.PngImagePlugin import PngImageFile

from apps.workshops.logo import KEPT_SIZE, MAX_FILE_BYTES, NOT_A_LOGO, logo_from_file

ORIENTATION = 0x0112
GPS = 0x8825


def picture(kind="PNG", size=(1320, 300), mode="RGBA", colour=(35, 38, 43, 255), **save):
    """A picture's file bytes, as a person's computer would hold them."""
    image = Image.new(mode, size, colour if mode in ("RGBA", "RGB", "CMYK") else 0)
    buffer = io.BytesIO()
    image.save(buffer, kind, **save)
    return buffer.getvalue()


def chosen(data, name="logo.png"):
    return SimpleUploadedFile(name, data, content_type="application/octet-stream")


def kept_picture(kept):
    image = Image.open(io.BytesIO(kept.data))
    image.load()
    return image


def refusal(data, name="logo.png"):
    with pytest.raises(ValidationError) as refused:
        logo_from_file(chosen(data, name))
    return refused.value.messages[0]


# ---------- Only a PNG or a JPEG (PROFILE-8) ----------


def test_profile_8_a_phones_photo_with_a_second_picture_is_a_jpeg_and_its_first_is_kept():
    """Pillow names such a JPEG MPO, and many an iPhone's photo is one."""
    first = Image.new("RGB", (900, 400), (200, 30, 30))
    buffer = io.BytesIO()
    first.save(buffer, "MPO", save_all=True, append_images=[Image.new("RGB", (900, 400), "black")])

    kept = logo_from_file(chosen(buffer.getvalue(), "IMG_2041.jpg"))

    picture_kept = kept_picture(kept)
    assert (kept.kind, picture_kept.format, picture_kept.size) == ("jpeg", "JPEG", (800, 356))
    assert picture_kept.getpixel((400, 178))[0] > 150


def test_profile_8_a_png_is_kept_as_a_png():
    kept = logo_from_file(chosen(picture("PNG")))

    assert kept.kind == "png"
    assert kept_picture(kept).format == "PNG"


def test_profile_8_a_jpeg_is_kept_as_a_jpeg():
    kept = logo_from_file(chosen(picture("JPEG", mode="RGB", colour=(35, 38, 43)), "logo.jpg"))

    assert kept.kind == "jpeg"
    assert kept_picture(kept).format == "JPEG"


def test_profile_8_a_file_is_read_for_what_it_is_not_for_its_name():
    kept = logo_from_file(chosen(picture("PNG"), "logo.jpg"))

    assert kept.kind == "png"


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (picture("GIF", mode="P"), "logo.gif"),
        (picture("WEBP", mode="RGB", colour=(1, 2, 3)), "logo.webp"),
        (picture("BMP", mode="RGB", colour=(1, 2, 3)), "logo.png"),
        (b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n", "logo.eps"),
        (b"Workshop A, 1 Example Road", "logo.png"),
        (b"", "logo.png"),
        (picture("PNG")[:200], "logo.png"),
        (picture("JPEG", mode="RGB", colour=(1, 2, 3))[:300], "logo.jpg"),
    ],
    ids=["gif", "webp", "bmp-named-png", "eps", "text", "empty", "cut-png", "cut-jpeg"],
)
def test_profile_8_anything_else_or_a_broken_file_is_refused_in_plain_words(data, name):
    assert refusal(data, name) == NOT_A_LOGO


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (picture("PNG")[:200], "logo.png"),
        (picture("JPEG", mode="RGB", colour=(1, 2, 3))[:300], "logo.jpg"),
    ],
    ids=["cut-png", "cut-jpeg"],
)
def test_profile_8_a_cut_file_is_refused_even_after_weasyprint_let_pillow_read_one(
    monkeypatch, data, name
):
    # What WeasyPrint does to the whole process when it first makes a PDF.
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)

    assert refusal(data, name) == NOT_A_LOGO


# ---------- Its size (PROFILE-9) ----------


def test_profile_9_a_file_over_5_mb_is_refused():
    message = refusal(b"\0" * (MAX_FILE_BYTES + 1))

    assert message == "A logo file is at most 5 MB, and this one is 5.0 MB. Choose a smaller file."


def test_profile_9_a_logo_under_300_pixels_wide_is_refused():
    message = refusal(picture(size=(299, 100)))

    assert message == (
        "This logo is 299 pixels wide, too small to print sharp. Choose one at least 300 "
        "pixels wide."
    )


def test_profile_9_a_logo_300_pixels_wide_is_kept():
    assert logo_from_file(chosen(picture(size=(300, 100)))).width == 300


def test_profile_9_a_huge_picture_is_refused_before_anything_is_unpacked(monkeypatch):
    # One bit a pixel packs 16,004,000 pixels into a small file.
    data = picture(size=(4001, 4000), mode="1", optimize=True)

    def unpacked(self):
        raise AssertionError("the picture was unpacked")

    monkeypatch.setattr(PngImageFile, "load", unpacked)

    assert refusal(data).startswith("This logo is too big to read: at most 16 million pixels")


# ---------- The copy that is kept (PROFILE-10) ----------


@pytest.mark.parametrize(
    ("size", "kept_size"),
    [((1600, 300), (800, 150)), ((600, 600), (400, 400)), ((500, 100), (500, 100))],
)
def test_profile_10_a_logo_is_shrunk_to_fit_800_by_400_and_never_grown(size, kept_size):
    kept = logo_from_file(chosen(picture(size=size)))

    assert (kept.width, kept.height) == kept_size
    assert kept_picture(kept).size == kept_size
    assert kept_size[0] <= KEPT_SIZE[0]


def test_profile_10_a_clear_background_is_kept():
    image = Image.new("RGBA", (400, 100), (0, 0, 0, 0))
    image.paste((35, 38, 43, 255), (100, 25, 300, 75))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")

    kept = kept_picture(logo_from_file(chosen(buffer.getvalue())))

    assert kept.mode == "RGBA"
    assert kept.getpixel((0, 0))[3] == 0
    assert kept.getpixel((200, 50)) == (35, 38, 43, 255)


def test_profile_10_a_palette_png_with_a_clear_colour_keeps_it_clear():
    data = picture(size=(400, 100), mode="P", transparency=0)

    kept = kept_picture(logo_from_file(chosen(data)))

    assert kept.mode == "RGBA"
    assert kept.getpixel((0, 0))[3] == 0


def test_profile_10_a_png_with_nothing_clear_is_kept_in_rgb():
    data = picture(size=(400, 100), mode="RGB", colour=(35, 38, 43))

    assert kept_picture(logo_from_file(chosen(data))).mode == "RGB"


def test_profile_10_a_cmyk_jpeg_is_kept_in_rgb():
    data = picture("JPEG", size=(400, 100), mode="CMYK", colour=(0, 255, 255, 0))

    kept = kept_picture(logo_from_file(chosen(data, "logo.jpg")))

    assert kept.mode == "RGB"


def test_profile_10_a_phones_turn_is_applied():
    # Kept on its side, as a phone keeps a photo, with the turn written in its EXIF.
    image = Image.new("RGB", (400, 800), (35, 38, 43))
    exif = image.getexif()
    exif[ORIENTATION] = 6
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)

    kept = logo_from_file(chosen(buffer.getvalue(), "logo.jpg"))

    assert (kept.width, kept.height) == (800, 400)


def test_profile_9_the_width_is_read_after_the_phones_turn():
    image = Image.new("RGB", (1000, 200), (35, 38, 43))
    exif = image.getexif()
    exif[ORIENTATION] = 6
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)

    assert "200 pixels wide" in refusal(buffer.getvalue(), "logo.jpg")


def test_profile_10_a_phones_location_and_every_other_detail_are_left_out():
    image = Image.new("RGB", (400, 100), (35, 38, 43))
    exif = image.getexif()
    exif[0x010F] = "Phone maker"
    exif.get_ifd(GPS)[2] = (11.0, 0.0, 0.0)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif, comment=b"a note")

    kept = kept_picture(logo_from_file(chosen(buffer.getvalue(), "logo.jpg")))

    assert dict(kept.getexif()) == {}
    assert "exif" not in kept.info
    assert "comment" not in kept.info


def test_profile_10_a_pngs_words_and_colour_profile_are_left_out():
    words = PngImagePlugin.PngInfo()
    words.add_text("Author", "Someone")
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    data = picture(size=(400, 100), pnginfo=words, icc_profile=srgb)

    kept = kept_picture(logo_from_file(chosen(data)))

    assert "Author" not in kept.info
    assert "icc_profile" not in kept.info


def test_profile_10_a_colour_profile_turns_the_colours_into_srgb():
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    data = picture(size=(400, 100), mode="RGB", colour=(200, 30, 40), icc_profile=srgb)

    kept = kept_picture(logo_from_file(chosen(data)))

    # From sRGB to sRGB, the colour stays as it was drawn, give or take a step.
    assert all(abs(a - b) <= 1 for a, b in zip(kept.getpixel((0, 0)), (200, 30, 40), strict=True))


def test_profile_10_a_colour_profile_that_cannot_be_read_is_left_out():
    data = picture(size=(400, 100), mode="RGB", colour=(200, 30, 40), icc_profile=b"not a profile")

    kept = kept_picture(logo_from_file(chosen(data)))

    assert kept.getpixel((0, 0)) == (200, 30, 40)
    assert "icc_profile" not in kept.info
