"""Turns whatever a phone sends into two small, clean pictures."""

from io import BytesIO
from typing import NamedTuple

from PIL import Image, ImageOps, UnidentifiedImageError

SIZES = {"large": 1600, "small": 320}
# In the shop, one photo fills a whole card.
SHOP_SIZES = SIZES | {"medium": 800}
FORMATS = ["JPEG", "PNG", "WEBP"]
# A tiny file can unpack to a gigantic picture and fill the memory. Phones stay below this.
MOST_PIXELS = 60_000_000


class NotAPicture(Exception):
    pass


class Copies(NamedTuple):
    width: int
    height: int
    files: dict[str, bytes]


def copies_of(original: bytes, sizes: dict[str, int] = SIZES) -> Copies:
    """New files hold only the picture. The original also says where and when it was taken."""
    try:
        picture = Image.open(BytesIO(original), formats=FORMATS)
        if picture.width * picture.height > MOST_PIXELS:
            raise NotAPicture()
        upright = on_paper(ImageOps.exif_transpose(picture))
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise NotAPicture() from error
    files = {}
    for name, longest_side in sizes.items():
        copy = upright.copy()
        copy.thumbnail((longest_side, longest_side))
        file = BytesIO()
        copy.save(file, "WEBP", quality=80)
        files[name] = file.getvalue()
    return Copies(upright.width, upright.height, files)


def on_paper(picture: Image.Image) -> Image.Image:
    """Photos from a manufacturer are often see-through around the camera. That would turn black."""
    if not picture.has_transparency_data:
        return picture.convert("RGB")
    seen = picture.convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", seen.size, "white"), seen).convert("RGB")
