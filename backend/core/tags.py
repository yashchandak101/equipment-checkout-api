"""Tags for items that don't have one yet, such as CAM-001."""

from collections.abc import Callable, Collection

from django.utils.text import slugify

from .models import Asset


def prefix_for(category: str) -> str:
    letters = [letter for letter in slugify(category) if letter.isalpha()]
    return "".join(letters[:3]).upper() or "KIT"


def new_tags(company_id: int, others: Collection[str] = ()) -> Callable[[str], str]:
    """A function that knows the next tag for a category, after the highest one that's there.

    Two categories can share their first letters. Then they also share the numbers.
    """
    highest: dict[str, int] = {}

    def next_tag(category: str) -> str:
        prefix = prefix_for(category)
        if prefix not in highest:
            highest[prefix] = highest_number(prefix)
        highest[prefix] += 1
        return f"{prefix}-{highest[prefix]:03}"

    def highest_number(prefix: str) -> int:
        ours = Asset.objects.filter(company_id=company_id, asset_tag__startswith=f"{prefix}-")
        numbers = [
            tag.removeprefix(f"{prefix}-")
            for tag in [*ours.values_list("asset_tag", flat=True), *others]
        ]
        return max((int(number) for number in numbers if number.isdecimal()), default=0)

    return next_tag
