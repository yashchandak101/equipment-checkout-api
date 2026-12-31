import math
from collections import defaultdict
from itertools import batched

from django.db import transaction
from django.db.models import Q

from companies.models import Company
from core.models import Asset
from core.shapes import Shape

from .exceptions import NoSuchSpot, SpotTaken, StoreroomInUse
from .models import MOST_COLUMNS, Rack, Spot

ROWS = 3
# In meters. The web app draws them the same size, see web/src/lib/storeroom.ts.
BETWEEN_HOOKS = 0.6
BETWEEN_RACKS = 0.8
BETWEEN_LINES = 3.0
WIDEST_ROOM = 14.0
# How far the walls at the sides are turned towards you, in degrees.
OPEN = 60
MOST_ITEMS = 2000


@transaction.atomic
def hang(asset: Asset, rack: Rack, row: int, column: int) -> Spot:
    """Gives an item its place. If something else hangs there, the two swap places."""
    now = lock(asset.company_id).get(rack.pk)
    if now is None or row > now.rows or column > now.columns:
        raise NoSuchSpot()
    mine = Spot.objects.filter(asset=asset).first()
    there = Spot.objects.filter(rack=rack, row=row, column=column).exclude(asset=asset).first()
    if there:
        if not mine:
            raise SpotTaken()
        there.rack_id, there.row, there.column = mine.rack_id, mine.row, mine.column
        there.save()
    spot = Spot(company_id=asset.company_id, asset=asset, rack=rack, row=row, column=column)
    spot.save(force_insert=mine is None, force_update=mine is not None)
    return spot


def lock(company_id: int) -> dict[int, Rack]:
    """One change at a time. It's rare and takes milliseconds, so it isn't worth finding out which
    racks a swap needs, while someone else moves the same item to a third one.

    `no_key` lets others save a row that points at a rack. Otherwise PostgreSQL's own checks of
    foreign keys would wait for us, and we for them.
    """
    racks = Rack.objects.select_for_update(no_key=True).filter(company_id=company_id)
    return {rack.pk: rack for rack in racks.order_by("pk")}


def check_size(rack: Rack, rows: int, columns: int) -> None:
    """Nothing may hang in the air afterwards. Call this in the transaction that changes it."""
    lock(rack.company_id)
    outside = Q(row__gt=rows) | Q(column__gt=columns)
    if Spot.objects.filter(outside, rack=rack).exists():
        raise SpotTaken("Something hangs outside of the new size. Move it first.")


@transaction.atomic
def set_up(company_id: int) -> list[Rack]:
    """A start: one rack for every category, with its items in the order of their tags. Vehicles
    don't hang on hooks. They stand outside."""
    # Two people who click at once mustn't get two storerooms.
    Company.objects.select_for_update(no_key=True).get(pk=company_id)
    if Rack.objects.filter(company_id=company_id).exists():
        raise StoreroomInUse()
    by_category: dict[str, list[int]] = defaultdict(list)
    items = Asset.objects.filter(company_id=company_id).exclude(category__shape=Shape.VEHICLE)
    items = items.order_by("category__name", "asset_tag")
    for name, asset_id in items.values_list("category__name", "pk")[:MOST_ITEMS]:
        by_category[name].append(asset_id)

    racks, contents = [], []
    for category, assets in by_category.items():
        parts = list(batched(assets, ROWS * MOST_COLUMNS, strict=False))
        for number, part in enumerate(parts, start=1):
            suffix = f" {number}" if len(parts) > 1 else ""
            columns = max(math.ceil(len(part) / ROWS), 3)
            name = f"{category[: 40 - len(suffix)]}{suffix}"
            racks.append(Rack(company_id=company_id, name=name, rows=ROWS, columns=columns))
            contents.append(part)
    arrange(racks)
    Rack.objects.bulk_create(racks)
    Spot.objects.bulk_create(
        Spot(
            company_id=company_id,
            asset_id=asset_id,
            rack=rack,
            row=place // rack.columns + 1,
            column=place % rack.columns + 1,
        )
        for rack, assets in zip(racks, contents, strict=True)
        for place, asset_id in enumerate(assets)
    )
    return racks


def arrange(racks: list[Rack]) -> None:
    """Along three walls that open towards the door, so you see everything when you come in. If
    that's not enough room, in lines behind each other, like shelves in a library."""
    if length_of(racks) > 2 * WIDEST_ROOM:
        put_in_lines(racks)
        return
    left, back, right = divide(racks)
    corner = max(length_of(back), 3.0) / 2 + BETWEEN_RACKS
    across, forward = math.cos(math.radians(OPEN)), math.sin(math.radians(OPEN))
    for rack, along in places_in(back):
        rack.x, rack.z, rack.turned = along, 0, 0
    # You read them from the left of the door, around the room, to the right of it.
    for rack, along in places_in(left):
        from_corner = length_of(left) / 2 - along
        rack.x, rack.z = -corner - from_corner * across, from_corner * forward
        rack.turned = OPEN
    for rack, along in places_in(right):
        from_corner = length_of(right) / 2 + along
        rack.x, rack.z = corner + from_corner * across, from_corner * forward
        rack.turned = 360 - OPEN
    middle = max(rack.z for rack in racks) / 2
    for rack in racks:
        rack.x, rack.z = round(rack.x, 2), round(rack.z - middle, 2)


def divide(racks: list[Rack]) -> tuple[list[Rack], list[Rack], list[Rack]]:
    """About as much on every wall, without changing the order."""
    everything = length_of(racks)
    walls: tuple[list[Rack], list[Rack], list[Rack]] = ([], [], [])
    so_far = 0.0
    for rack in racks:
        middle = so_far + length_of([rack]) / 2
        walls[min(int(3 * middle / everything), 2)].append(rack)
        so_far += length_of([rack]) + BETWEEN_RACKS
    return walls


def put_in_lines(racks: list[Rack]) -> None:
    lines: list[list[Rack]] = [[]]
    for rack in racks:
        if lines[-1] and length_of([*lines[-1], rack]) > WIDEST_ROOM:
            lines.append([])
        lines[-1].append(rack)
    for number, line in enumerate(lines):
        for rack, along in places_in(line):
            rack.x = round(along, 2)
            rack.z = round((number - (len(lines) - 1) / 2) * BETWEEN_LINES, 2)


def places_in(line: list[Rack]) -> list[tuple[Rack, float]]:
    """Where the middle of each one is, seen from the middle of the line."""
    places, left = [], -length_of(line) / 2
    for rack in line:
        width = length_of([rack])
        places.append((rack, left + width / 2))
        left += width + BETWEEN_RACKS
    return places


def length_of(line: list[Rack]) -> float:
    widths = sum(rack.columns * BETWEEN_HOOKS for rack in line)
    return widths + max(len(line) - 1, 0) * BETWEEN_RACKS
