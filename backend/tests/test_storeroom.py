import math
from cmath import rect
from functools import partial
from itertools import combinations

import pytest

from core.models import Category
from core.shapes import Shape
from storeroom import services
from storeroom.models import Rack, Spot

from .factories import api, home, make_asset, make_category, make_company, make_manager, make_member
from .test_races import all_at_once

pytestmark = pytest.mark.django_db

RACKS = "/api/v1/racks/"


@pytest.fixture
def manager():
    return make_manager()


def make_rack(**fields) -> Rack:
    name = f"Rack {Rack.objects.count() + 1}"
    return Rack.objects.create(**({"company": home(), "name": name} | fields))


def hang(person, asset, rack, row=1, column=1):
    place = {"rack": rack.pk, "row": row, "column": column}
    return api(person).put(f"/api/v1/assets/{asset.pk}/spot/", place)


def place_of(asset) -> tuple[int, int, int] | None:
    spot = Spot.objects.filter(asset=asset).first()
    return spot and (spot.rack_id, spot.row, spot.column)


def test_an_item_gets_a_place_that_everyone_can_see(manager):
    rack = make_rack(name="Cameras", rows=2, columns=4, x=1.5, z=-2, turned=90)
    asset = make_asset()

    assert hang(manager, asset, rack, row=2, column=3).status_code == 200

    [seen] = api(make_member()).get(RACKS).json()
    assert seen == {
        **{"id": rack.pk, "name": "Cameras", "rows": 2, "columns": 4},
        **{"x": 1.5, "z": -2.0, "turned": 90},
        "spots": [{"asset_id": asset.pk, "row": 2, "column": 3}],
    }


def test_two_items_swap_their_places(manager):
    left, right = make_rack(), make_rack()
    camera, tripod = make_asset(), make_asset()
    hang(manager, camera, left, 1, 1), hang(manager, tripod, right, 2, 2)

    assert hang(manager, camera, right, 2, 2).status_code == 200

    assert place_of(camera) == (right.pk, 2, 2)
    assert place_of(tripod) == (left.pk, 1, 1)


def test_a_new_item_does_not_push_another_one_off_its_hook(manager):
    rack, there, new = make_rack(), make_asset(), make_asset()
    hang(manager, there, rack)

    refused = hang(manager, new, rack)

    assert (refused.status_code, refused.json()["code"]) == (409, "spot_taken")
    assert (place_of(there), place_of(new)) == ((rack.pk, 1, 1), None)


@pytest.mark.parametrize(("row", "column"), [(4, 1), (1, 7)])
def test_there_are_only_so_many_hooks(manager, row, column):
    refused = hang(manager, make_asset(), make_rack(rows=3, columns=6), row, column)
    assert (refused.status_code, refused.json()["code"]) == (409, "no_such_spot")


def test_a_rack_does_not_shrink_below_what_hangs_on_it(manager):
    rack, asset = make_rack(rows=3, columns=6), make_asset()
    hang(manager, asset, rack, 3, 2)
    url = f"{RACKS}{rack.pk}/"

    refused = api(manager).patch(url, {"rows": 2, "name": "Small"})
    assert (refused.status_code, refused.json()["code"]) == (409, "spot_taken")
    rack.refresh_from_db()
    assert (rack.rows, rack.name) == (3, "Rack 1")

    api(manager).delete(f"/api/v1/assets/{asset.pk}/spot/")
    assert api(manager).patch(url, {"rows": 2, "name": "Small"}).status_code == 200


def test_without_its_rack_an_item_has_no_place_but_still_exists(manager):
    rack, asset = make_rack(), make_asset()
    hang(manager, asset, rack)
    assert api(manager).delete(f"{RACKS}{rack.pk}/").status_code == 204
    assert place_of(asset) is None
    asset.refresh_from_db()


def test_only_managers_move_things():
    member, rack, asset = make_member(), make_rack(), make_asset()
    assert hang(member, asset, rack).status_code == 403
    assert api(member).delete(f"/api/v1/assets/{asset.pk}/spot/").status_code == 403
    assert api(member).post(f"{RACKS}set-up/").status_code == 403
    assert api(member).patch(f"{RACKS}{rack.pk}/", {"x": 3}).status_code == 403


def test_a_start_has_a_rack_for_every_category(manager):
    cameras, lenses = make_category(home(), "cameras"), make_category(home(), "lenses")
    vans = Category.objects.create(company=home(), name="Vans", slug="vans", shape=Shape.VEHICLE)
    first = make_asset(asset_tag="A-01", category=cameras)
    make_asset(asset_tag="B-1", category=lenses)
    van = make_asset(asset_tag="C-1", category=vans)
    for number in range(2, 51):
        last = make_asset(asset_tag=f"A-{number:02}", category=cameras)

    made = api(manager).post(f"{RACKS}set-up/")

    assert made.status_code == 201
    racks = {rack["name"]: rack for rack in made.json()}
    assert list(racks) == ["Cameras 1", "Cameras 2", "Lenses"], "a rack has 48 hooks at most"
    assert place_of(first) == (racks["Cameras 1"]["id"], 1, 1)
    assert place_of(last) == (racks["Cameras 2"]["id"], 1, 2)
    assert place_of(van) is None, "it stands outside"
    assert api(manager).post(f"{RACKS}set-up/").json()["code"] == "storeroom_in_use"


def ends_of(rack: Rack) -> tuple[complex, complex]:
    """Seen from above, a rack is a line."""
    angle = math.radians(-rack.turned)
    half = rect(rack.columns * 0.6 / 2, angle)
    return complex(rack.x, rack.z) - half, complex(rack.x, rack.z) + half


@pytest.mark.parametrize("sizes", [[6], [4, 4], [4, 5, 2, 3, 4, 4], [16] * 3, [16] * 14, [3] * 60])
def test_racks_stand_clear_of_each_other(sizes):
    racks = [Rack(name=str(n), columns=columns) for n, columns in enumerate(sizes)]
    services.arrange(racks)
    lines = [ends_of(rack) for rack in racks]
    points = [[a + (b - a) * share / 20 for share in range(21)] for a, b in lines]
    for one, other in combinations(points, 2):
        assert min(abs(p - q) for p in one for q in other) > 0.5
    assert all(abs(rack.x) <= 50 and abs(rack.z) <= 50 for rack in racks)


def test_a_small_storeroom_can_be_seen_from_the_door():
    """Racks at the sides face the middle, and nothing stands in front of the back wall."""
    racks = [Rack(name=str(n), columns=4) for n in range(6)]
    services.arrange(racks)
    left, back, right = services.divide(racks)
    assert ([len(left), len(back), len(right)]) == [2, 2, 2]
    assert {r.turned for r in left} == {60} and {r.turned for r in right} == {300}
    assert max(r.x for r in left) < min(r.x for r in back) - 1
    assert max(r.x for r in back) < min(r.x for r in right) - 1
    assert left[0].z > left[1].z > back[0].z, "you read them from the door to the back"


@pytest.mark.django_db(transaction=True)
def test_when_two_people_choose_the_same_hook_one_of_them_wins():
    manager, rack, assets = make_manager(), make_rack(), [make_asset() for _ in range(6)]
    answers = all_at_once([partial(hang, manager, asset, rack) for asset in assets])
    assert sorted(answer.status_code for answer in answers) == [200, 409, 409, 409, 409, 409]
    assert Spot.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_swapping_from_both_sides_at_once_never_gets_stuck():
    manager, racks = make_manager(), [make_rack(), make_rack()]
    assets = [make_asset(), make_asset()]
    for asset, rack in zip(assets, racks, strict=True):
        hang(manager, asset, rack)

    swaps = [partial(hang, manager, asset, rack) for asset in assets for rack in racks * 3]
    assert {answer.status_code for answer in all_at_once(swaps)} == {200}
    places = {place_of(asset) for asset in assets}
    assert places == {(rack.pk, 1, 1) for rack in racks}


def test_another_companys_rack_does_not_exist(manager):
    foreign = Rack.objects.create(company=make_company("other"), name="Theirs")
    assert hang(manager, make_asset(), foreign).status_code == 404
