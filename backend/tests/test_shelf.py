"""Putting a whole shelf into the shop, and the days on which nobody is there."""

from datetime import date, time

import pytest

from core.models import Asset
from rentals.models import Product, shop_of

from .factories import (
    api,
    home,
    make_asset,
    make_category,
    make_company,
    make_manager,
    make_member,
    make_owner,
)
from .test_counter import at_counter
from .test_races import all_at_once
from .test_rentals import day, make_product, rent

pytestmark = pytest.mark.django_db

SHELF = "/api/v1/products/not-in-shop/"
MANY = "/api/v1/products/many/"


@pytest.fixture(autouse=True)
def shop(settings):
    settings.PRACTICE_PAYMENTS = True
    shop = shop_of(home())
    shop.is_open = True
    shop.opens_at, shop.closes_at = time(0), time(23, 59)
    shop.save()
    return shop


def kind(slug):
    return make_category(home(), slug)


def priced(name, *tags, **more):
    return {"name": name, "daily_price": 500_00, "asset_tags": list(tags), **more}


def add(*products):
    return api(make_manager()).post(MANY, {"products": list(products)})


# --- What isn't in the shop yet -------------------------------------------------------------


def test_items_with_the_same_name_become_one_product():
    cameras = kind("cameras")
    make_asset(asset_tag="CAM-3", name="Canon C70", category=cameras)
    make_asset(asset_tag="CAM-1", name="canon c70 ", category=cameras)
    make_asset(asset_tag="CAM-2", name="Canon C70", category=cameras)
    make_asset(asset_tag="LGT-1", name="Aputure 600d", category=kind("lights"))
    shelf = api(make_manager()).get(SHELF).data
    assert shelf == {
        "things": [
            {
                "name": "Canon C70",
                "category": "cameras",
                "asset_tags": ["CAM-1", "CAM-2", "CAM-3"],
                "prices": None,
            },
            {
                "name": "Aputure 600d",
                "category": "lights",
                "asset_tags": ["LGT-1"],
                "prices": None,
            },
        ],
        "more": 0,
    }


def test_what_is_in_the_shop_already_is_not_on_the_list():
    make_product(items=1)
    make_asset(asset_tag="CAM-2", name="Spare body")
    shelf = api(make_manager()).get(SHELF).data
    assert [thing["asset_tags"] for thing in shelf["things"]] == [["CAM-2"]]


def test_a_very_long_list_comes_in_parts(monkeypatch):
    monkeypatch.setattr("rentals.shelf.MOST_AT_ONCE", 2)
    for name in ["One", "Two", "Three"]:
        make_asset(name=name)
    shelf = api(make_manager()).get(SHELF).data
    assert (len(shelf["things"]), shelf["more"]) == (2, 1)


def test_many_things_get_into_the_shop_at_once(shop):
    cameras = kind("cameras")
    for tag in ["CAM-1", "CAM-2"]:
        make_asset(asset_tag=tag, name="Canon C70", category=cameras)
    make_asset(asset_tag="DRN-1", name="Mavic 4", category=kind("drones"))
    answer = add(
        priced("Canon C70", "CAM-1", "CAM-2", deposit=5000_00, weekly_price=2500_00),
        priced("Mavic 4", "DRN-1", gst_percent=5, worth=250_000_00),
    )
    assert answer.status_code == 201, answer.data
    camera, drone = Product.objects.order_by("name")
    assert (camera.category.slug, camera.deposit, camera.weekly_price) == (
        "cameras",
        5000_00,
        2500_00,
    )
    assert (drone.gst_percent, drone.worth) == (5, 250_000_00)
    offers = api(None).get(f"/api/v1/shops/{shop.company.slug}/products/").data
    assert [(offer["name"], offer["total"]) for offer in offers] == [
        ("Canon C70", 2),
        ("Mavic 4", 1),
    ]
    assert api(make_manager()).get(SHELF).data["things"] == []


def test_sending_it_twice_does_not_make_two_of_everything():
    make_asset(asset_tag="CAM-1")
    assert add(priced("Canon C70", "CAM-1")).status_code == 201
    again = add(priced("Canon C70", "CAM-1"))
    assert (again.status_code, again.data["detail"]) == (400, "CAM-1 is in your shop already.")
    assert Product.objects.count() == 1


def test_hundreds_of_the_same_are_one_product():
    cables = kind("cables")
    Asset.objects.bulk_create(
        Asset(company=home(), asset_tag=f"CAB-{n}", name="XLR cable", category=cables)
        for n in range(600)
    )
    [thing] = api(make_manager()).get(SHELF).data["things"]
    assert add(priced(thing["name"], *thing["asset_tags"])).status_code == 201
    assert Product.objects.get().items.count() == 600


@pytest.mark.parametrize(
    ("products", "message"),
    [
        ([priced("A", "CAM-1"), priced("B", "CAM-9")], "There's no item with the tag CAM-9."),
        ([priced("A", "CAM-1"), priced("B", "CAM-1")], "An item can only be one product."),
        ([priced("A", "CAM-1", "LGT-1")], "A is in two categories."),
    ],
)
def test_if_one_thing_is_wrong_then_nothing_is_added(products, message):
    make_asset(asset_tag="CAM-1", category=kind("cameras"))
    make_asset(asset_tag="LGT-1", category=kind("lights"))
    answer = add(*products)
    assert (answer.status_code, answer.data["detail"]) == (400, message)
    assert not Product.objects.exists()
    assert not Asset.objects.exclude(product=None).exists()


def test_a_price_of_nothing_is_a_mistake():
    make_asset(asset_tag="CAM-1")
    assert add(priced("A", "CAM-1", daily_price=0)).status_code == 400
    assert add().status_code == 400


def test_one_more_of_the_same_joins_the_product_that_is_there():
    """Otherwise customers would see it twice."""
    product = make_product(name="Canon C70", weekly_price=6000_00)
    for tag, name in [("CAM-2", "canon c70"), ("CAM-3", "Canon C70 ")]:
        make_asset(asset_tag=tag, name=name)
    [thing] = api(make_manager()).get(SHELF).data["things"]
    assert thing["prices"]["daily_price"] == 1000_00
    assert thing["prices"]["weekly_price"] == 6000_00

    answer = add(priced("Canon C70", "CAM-2"), priced("canon c70", "CAM-3", weekly_price=None))

    assert [one["slug"] for one in answer.data] == ["canon-c70"]
    product.refresh_from_db()
    assert (product.daily_price, product.weekly_price, product.deposit) == (500_00, None, 5000_00)
    assert product.items.count() == 4


def test_two_things_with_one_name_have_their_own_addresses():
    make_asset(asset_tag="LGT-1", name="Stand", category=kind("lights"))
    make_asset(asset_tag="AUD-1", name="Stand", category=kind("audio"))
    answer = add(priced("Stand", "LGT-1"), priced("Stand", "AUD-1"))
    assert sorted(product["slug"] for product in answer.data) == ["stand", "stand-2"]


def test_members_cannot_change_what_the_shop_has():
    member = api(make_member())
    assert member.get(SHELF).status_code == 403
    assert member.post(MANY, {"products": [priced("A", "CAM-1")]}).status_code == 403


@pytest.mark.django_db(transaction=True)
def test_two_people_cannot_add_the_same_shelf():
    make_asset(asset_tag="CAM-1")
    boss = make_owner()
    body = {"products": [priced("Canon C70", "CAM-1")]}
    answers = all_at_once([lambda: api(boss).post(MANY, body).status_code] * 2)
    assert sorted(answers) == [201, 400]
    assert Product.objects.count() == 1


def test_another_company_keeps_its_shelf_to_itself():
    rival = make_company("rival")
    make_asset(company=rival, asset_tag="SECRET-1", name="Secret prototype")
    assert api(make_manager()).get(SHELF).data == {"things": [], "more": 0}
    answer = add(priced("Mine now", "SECRET-1"))
    assert answer.data["detail"] == "There's no item with the tag SECRET-1."
    assert not Product.objects.exists()


# --- Tags that nobody has to think of ---------------------------------------------------------


def add_item(name, **more):
    data = {"name": name, "category": "cameras", **more}
    return api(make_manager()).post("/api/v1/assets/", data)


def test_a_new_item_gets_the_next_number_of_its_category():
    make_asset(asset_tag="CAM-009", category=kind("cameras"))
    first, second = add_item("Sony FX3"), add_item("Sony FX3", asset_tag="")
    assert [first.data["asset_tag"], second.data["asset_tag"]] == ["CAM-010", "CAM-011"]
    assert first.data["purchase_date"] is None


def test_an_item_keeps_its_tag():
    item = make_asset(asset_tag="CAM-009", category=kind("cameras"))
    answer = api(make_manager()).patch(f"/api/v1/assets/{item.pk}/", {"asset_tag": ""})
    assert answer.status_code == 400
    assert add_item("Sony FX3", asset_tag="CAM-009").status_code == 409


@pytest.mark.django_db(transaction=True)
def test_people_who_add_something_at_once_get_different_numbers():
    kind("cameras")
    boss = make_owner()
    data = {"name": "Sony FX3", "category": "cameras"}
    answers = all_at_once([lambda: api(boss).post("/api/v1/assets/", data).status_code] * 3)
    assert answers == [201] * 3
    tags = Asset.objects.values_list("asset_tag", flat=True).order_by("asset_tag")
    assert list(tags) == ["CAM-001", "CAM-002", "CAM-003"]


# --- Days on which the shop is closed ---------------------------------------------------------


def close_on(shop, *days_ahead):
    shop.holidays = [date.fromisoformat(day(ahead)) for ahead in days_ahead]
    shop.save()


@pytest.mark.parametrize(("first", "last"), [(2, 4), (1, 2)])
def test_nobody_can_come_on_a_day_when_the_shop_is_closed(shop, first, last):
    product = make_product()
    close_on(shop, 2)
    answer = rent(product, first=first, last=last)
    closed = date.fromisoformat(day(2))
    assert answer.status_code == 400
    assert answer.data["detail"] == (
        f"The shop is closed on {closed:%A, %-d %B}. Pick another day to come."
    )


def test_a_rental_can_go_past_a_day_when_the_shop_is_closed(shop):
    product = make_product()
    close_on(shop, 2)
    assert rent(product, first=1, last=3).status_code == 201


def test_the_same_day_of_every_week_can_be_closed(shop):
    product = make_product()
    shop.closed_weekdays = [date.fromisoformat(day(3)).isoweekday()]
    shop.save()
    assert rent(product, first=3, last=4).status_code == 400
    assert rent(product, first=2, last=10).status_code == 400
    assert rent(product, first=2, last=4).status_code == 201


def test_at_the_counter_people_know_themselves_when_they_are_there(shop):
    product = make_product()
    close_on(shop, 1)
    assert at_counter(product, first=1, last=2).status_code == 201


def test_the_owner_says_when_the_shop_is_closed(shop):
    owner = api(make_owner())
    days = [day(5), day(3), day(5), day(-1)]
    answer = owner.patch("/api/v1/shop/", {"closed_weekdays": [7, 1, 7], "holidays": days})
    assert answer.status_code == 200, answer.data
    assert answer.data["closed_weekdays"] == [1, 7]
    assert answer.data["holidays"] == [day(3), day(5)]
    front = api(None).get(f"/api/v1/shops/{shop.company.slug}/").data
    assert front["closed_weekdays"] == [1, 7]
    assert front["holidays"] == [day(3), day(5)]


def test_a_shop_cannot_be_closed_all_week():
    answer = api(make_owner()).patch("/api/v1/shop/", {"closed_weekdays": [1, 2, 3, 4, 5, 6, 7]})
    assert answer.status_code == 400
    assert answer.data["errors"]["closed_weekdays"] == ["It has to be open on at least one day."]
