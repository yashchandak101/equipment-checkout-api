"""Kits: one price for things that someone puts together when a customer comes."""

from datetime import timedelta

import pytest
from django.utils import timezone

from core.models import Reservation
from money import books
from money.models import Account
from rentals import services
from rentals.models import Product, Rental, shop_of
from reports import services as services_of_reports

from .factories import api, home, make_asset, make_manager, make_member
from .test_rentals import (
    bring_back,
    day,
    hand_over,
    hold,
    link,
    make_product,
    manage,
    paid_rental,
    rent,
    tags_of,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def shop(settings):
    settings.PRACTICE_PAYMENTS = True
    shop = shop_of(home())
    shop.is_open = True
    shop.gstin = "23ABCDE1234F1Z5"
    shop.save()
    return shop


@pytest.fixture
def camera():
    return make_product("Sony FX3", items=2, daily_price=3000_00, parts=["Battery"])


@pytest.fixture
def light():
    return make_product("LED panel", items=5, daily_price=400_00)


@pytest.fixture
def kit(camera, light):
    """Would cost ₹3,800 a day one by one."""
    kit = make_product("Interview kit", items=0, daily_price=3200_00, deposit=9000_00)
    put_together(kit, {camera: 1, light: 2})
    return kit


def put_together(kit, contents, expected=200):
    data = [{"product": one.slug, "quantity": quantity} for one, quantity in contents.items()]
    answer = api(make_manager()).patch(f"/api/v1/products/{kit.pk}/", {"contents": data})
    assert answer.status_code == expected, answer.json()
    return answer.json()


def in_the_shop(product, first=1, last=2):
    days = f"first_day={day(first)}&last_day={day(last)}"
    found = api(None).get(f"/api/v1/shops/home/products/?{days}").json()
    return next(offer for offer in found if offer["slug"] == product.slug)


def booked(rental):
    """How many items of each product are kept for this rental."""
    products = Product.objects.filter(items__reservations__in=rental.reservations.active())
    names = list(products.values_list("name", flat=True))
    return {name: names.count(name) for name in names}


class TestPuttingOneTogether:
    def test_customers_see_what_is_in_it(self, kit, light):
        light.is_published = False
        light.save()
        offer = in_the_shop(kit)
        inside = [(one["name"], one["quantity"], one["in_shop"]) for one in offer["contents"]]
        # They can't rent a light by itself, so there's no link to it.
        assert inside == [("Sony FX3", 1, True), ("LED panel", 2, False)]
        assert (offer["total"], offer["free"], offer["rent"]) == (2, 2, 6400_00)
        page = api(None).get("/api/v1/shops/home/products/interview-kit/").json()
        assert page["offer"]["total"] == page["calendar"][5]["free"] == 2

    def test_the_contents_keep_their_order_and_can_change(self, kit, camera, light):
        mic = make_product("Shotgun mic")
        answer = put_together(kit, {mic: 2, camera: 1})
        assert [(one["name"], one["quantity"]) for one in answer["contents"]] == [
            ("Shotgun mic", 2),
            ("Sony FX3", 1),
        ]
        assert put_together(kit, {})["contents"] == []

    def test_what_cannot_be_a_kit(self, kit, camera, light):
        bigger, unknown = make_product("Studio", items=0), make_product("Gone", items=0)
        Product.objects.filter(pk=unknown.pk).delete()
        refusals = [
            put_together(camera, {light: 1}, expected=400),
            put_together(kit, {kit: 1}, expected=400),
            put_together(bigger, {kit: 1}, expected=400),
            put_together(bigger, {unknown: 1}, expected=400),
        ]
        assert [refusal["detail"] for refusal in refusals] == [
            "Sony FX3 has items of its own, so it can't be a kit.",
            "A kit can't be in itself.",
            "Interview kit is a kit. Add what's in it instead.",
            "There's no product called gone.",
        ]
        camera.items.update(product=None)
        refusal = put_together(camera, {light: 1}, expected=400)
        assert refusal["detail"] == "Sony FX3 is in Interview kit, so it can't be a kit."

    def test_a_kit_has_no_items_of_its_own(self, kit):
        make_asset(asset_tag="NEW-1")
        manager = api(make_manager())
        answer = manager.put(f"/api/v1/products/{kit.pk}/items/", {"asset_tags": ["NEW-1"]})
        assert answer.json()["detail"] == "Interview kit is a kit, so it has no items of its own."

    def test_only_people_who_manage_rentals_can_change_one(self, kit, light):
        data = {"contents": [{"product": light.slug, "quantity": 1}]}
        url = f"/api/v1/products/{kit.pk}/"
        assert api(make_member()).patch(url, data).status_code == 403

    def test_a_new_kit_comes_with_its_contents_or_not_at_all(self, camera):
        def add(contents):
            data = {"name": "Travel kit", "category": camera.category.slug, "daily_price": 900_00}
            return api(make_manager()).post("/api/v1/products/", data | {"contents": contents})

        once = {"product": camera.slug, "quantity": 1}
        assert add([once, once]).status_code == 400
        assert add([{"product": "unknown", "quantity": 1}]).status_code == 400
        assert not Product.objects.filter(name="Travel kit").exists()
        answer = add([once])
        assert answer.status_code == 201, answer.json()
        assert answer.json()["contents"] == [once | {"name": "Sony FX3"}]

    def test_changing_the_price_keeps_the_contents(self, kit):
        answer = api(make_manager()).patch(f"/api/v1/products/{kit.pk}/", {"daily_price": 1_00})
        assert len(answer.json()["contents"]) == 2

    def test_searching_for_a_camera_also_finds_the_kit_with_it(self, kit):
        found = api(None).get("/api/v1/shops/home/products/?q=fx3").json()
        assert {offer["slug"] for offer in found} == {"sony-fx3", "interview-kit"}


class TestRentingOne:
    def test_it_keeps_everything_that_is_in_it(self, kit):
        rental = paid_rental(kit)
        assert booked(rental) == {"Sony FX3": 1, "LED panel": 2}
        assert (rental.rent, rental.deposit) == (6400_00, 9000_00)
        assert in_the_shop(kit)["free"] == 1

    def test_it_is_free_for_as_long_as_everything_in_it_is(self, kit, camera, light):
        hold(light, quantity=2)
        assert in_the_shop(kit)["free"] == 1  # Three lights are left.
        hold(camera, quantity=2)
        assert in_the_shop(kit)["free"] == 0
        refusal = rent(kit)
        assert refusal.status_code == 409
        # So people at the counter know what to replace.
        assert "Sony FX3 isn't free" in refusal.json()["detail"]
        assert in_the_shop(kit, first=5, last=6)["free"] == 2

    def test_a_kit_and_one_more_of_the_same_camera(self, kit, camera):
        def both(cameras):
            lines = [
                {"product": kit.slug, "quantity": 1},
                {"product": camera.slug, "quantity": cameras},
            ]
            return api(make_manager()).post(
                "/api/v1/rentals/",
                {
                    "lines": lines,
                    "first_day": day(1),
                    "last_day": day(2),
                    "customer": {"full_name": "Kabir", "phone": "98260 00000"},
                },
            )

        assert both(cameras=2).status_code == 409
        answer = both(cameras=1)
        assert answer.status_code == 201, answer.json()
        needs = {need["name"]: need["quantity"] for need in answer.json()["needs"]}
        assert needs == {"Sony FX3": 2, "LED panel": 2}

    def test_changing_the_kit_changes_no_rental(self, kit, light):
        rental = paid_rental(kit)
        put_together(kit, {light: 1})
        kit.daily_price = 1_00
        kit.save()
        shown = api(None).get(link(rental.link_token)).json()["lines"][0]
        assert [one["name"] for one in shown["contents"]] == ["Sony FX3", "LED panel"]
        tags = tags_of(rental)
        assert len(tags) == 3
        assert hand_over(rental).json()["status"] == "OUT"

    def test_the_customer_takes_all_of_it_along(self, kit, light):
        rental = paid_rental(kit)
        tags = tags_of(rental)
        refusal = hand_over(rental, tags[:-1])
        assert refusal.status_code == 400
        assert "needs 2 of LED panel, and not 1" in refusal.json()["detail"]
        other = light.items.exclude(reservations__in=rental.reservations.active()).first()
        answer = hand_over(rental, [*tags[:-1], other.asset_tag])
        assert answer.json()["status"] == "OUT", answer.json()
        line = answer.json()["invoices"][0]["content"]["lines"][0]
        assert (line["text"], line["contents"]) == (
            "Rent of Interview kit",
            "Sony FX3, 2 x LED panel",
        )

    def test_they_sign_for_every_item_in_it(self, kit):
        rental = paid_rental(kit)
        answer = manage(rental, "agreement", {"asset_tags": tags_of(rental)}).json()
        items = answer["content"]["items"]
        assert [one["name"] for one in items] == ["Sony FX3", "LED panel", "LED panel"]
        assert items[0]["parts"] == ["Battery"]
        assert "Every day after that costs ₹3,200 plus GST." in answer["content"]["promise"]

    def test_a_kit_can_stay_longer(self, kit, camera):
        rental = paid_rental(kit)
        hand_over(rental)
        # Someone else needs both cameras two days after that.
        hold(camera, first=4, last=4, quantity=2)
        assert manage(rental, "extend", {"last_day": day(4)}).status_code == 409
        answer = manage(rental, "extend", {"last_day": day(3)})
        assert answer.status_code == 200, answer.json()
        assert answer.json()["rent"] == 9600_00


class TestBringingItBackLate:
    """Two days late. By itself, the camera is ₹3,000 a day and a light is ₹400."""

    def late_fee(self, rental, tags):
        """What it costs if only these are late."""
        in_time = rental.checkouts.exclude(asset__asset_tag__in=tags)
        for checkout in in_time:
            api(make_manager()).post(f"/api/v1/checkouts/{checkout.pk}/return/", {})
        two_days_ago = timezone.now() - timedelta(days=2)
        in_time.update(checked_out_at=two_days_ago, returned_at=two_days_ago)
        bring_back(rental, days_late=4)  # It should have been back in two days from now.
        return rental.late_fee

    def out(self, product, **options):
        rental = paid_rental(product, **options)
        hand_over(rental)
        return rental

    def test_one_light_costs_what_a_light_costs(self, kit, light):
        rental = self.out(kit)
        late = rental.checkouts.filter(asset__product=light).first().asset.asset_tag
        assert self.late_fee(rental, [late]) == 2 * 400_00
        assert rental.fee_gst == 144_00

    def test_all_of_it_never_costs_more_than_the_kit(self, kit):
        rental = self.out(kit)
        everything = list(rental.checkouts.values_list("asset__asset_tag", flat=True))
        assert self.late_fee(rental, everything) == 2 * 3200_00

    def test_one_camera_of_two_kits(self, kit, camera):
        rental = self.out(kit, quantity=2)
        late = rental.checkouts.filter(asset__product=camera).first().asset.asset_tag
        assert self.late_fee(rental, [late]) == 2 * 3000_00


class TestTheReport:
    def test_the_rent_of_a_kit_counts_for_what_is_in_it(self, kit, camera, light):
        """₹6,399.99 for two days: the camera would cost ₹3,000 of ₹3,800, and the lights ₹800."""
        kit.daily_price = 319_999
        kit.weekly_price = None
        kit.save()
        for product in (kit, camera):
            hand_over(paid_rental(product))
        report = services_of_reports.product_report(home(), 30)
        rows = {row["product"]: (row["rentals"], row["rent"]) for row in report["products"]}
        from_kit = 639_998 * 3000 // 3800
        assert rows == {
            "Sony FX3": (2, 600_000 + from_kit),
            "LED panel": (1, 639_998 - from_kit),
        }
        assert report["kits"] == [{"kit": "Interview kit", "rentals": 1, "rent": 639_998}]
        assert sum(rent for _, rent in rows.values()) == -books.balances(home().pk)[Account.RENT]


class TestWhenSomethingChangesWhileSomeoneRents:
    def test_an_item_moves_to_another_booking_to_make_room(self, kit, camera):
        """One customer has camera A on Monday, and another has camera B on Tuesday. A kit for
        both days still fits, because one of them can have the other camera."""
        first, second = camera.items.order_by("pk")
        for number, item in ((1, first), (2, second)):
            rental = Rental.objects.by_link(hold(camera, first=number, last=number))
            rental.reservations.update(asset=item)
        token = hold(kit, first=1, last=2)
        assert booked(Rental.objects.by_link(token)) == {"Sony FX3": 1, "LED panel": 2}

    def test_the_contents_come_back_when_nobody_pays(self, kit):
        rental = Rental.objects.by_link(hold(kit))
        Rental.objects.filter(pk=rental.pk).update(
            held_until=rental.created_at - timedelta(minutes=1)
        )
        assert services.give_up_waiting(rental.pk)
        assert not Reservation.objects.active().exists()
        assert in_the_shop(kit)["free"] == 2
