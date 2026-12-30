"""Turns whatever a phone sends into two small, clean pictures."""

from io import BytesIO
from typing import NamedTuple

from PIL import Image, ImageOps, UnidentifiedImageError

SIZES = {"large": 1600, "small": 320}
FORMATS = ["JPEG", "PNG", "WEBP"]
# A tiny file can unpack to a gigantic picture and fill the memory. Phones stay below this.
MOST_PIXELS = 60_000_000


class NotAPicture(Exception):
    pass


class Copies(NamedTuple):
    width: int
    height: int
    files: dict[str, bytes]


def copies_of(original: bytes) -> Copies:
    """New files hold only the picture. The original also says where and when it was taken."""
    try:
        picture = Image.open(BytesIO(original), formats=FORMATS)
        if picture.width * picture.height > MOST_PIXELS:
            raise NotAPicture()
        upright = ImageOps.exif_transpose(picture).convert("RGB")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise NotAPicture() from error
    files = {}
    for name, longest_side in SIZES.items():
        copy = upright.copy()
        copy.thumbnail((longest_side, longest_side))
        file = BytesIO()
        copy.save(file, "WEBP", quality=80)
        files[name] = file.getvalue()
    return Copies(upright.width, upright.height, files)
