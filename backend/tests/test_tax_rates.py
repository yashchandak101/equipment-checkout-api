"""A camera has 18% GST and a drone has 5%, and someone rents both."""

from datetime import timedelta

import pytest
from django.utils import timezone
from hypothesis import example, given
from hypothesis import strategies as st

from core.models import CheckOut
from money.models import Invoice
from rentals.models import Rental, shop_of
from rentals.prices import GST_RATES, at_most, bill_of, split

from .factories import api, home, make_manager
from .test_rentals import (
    CUSTOMER,
    bring_back,
    day,
    hand_over,
    link,
    make_product,
    manage,
    money,
    paid_rental,
)

amounts = st.lists(st.tuples(st.sampled_from(GST_RATES), st.integers(0, 10_00_000_00)), max_size=5)


class TestTheArithmetic:
    @given(amounts, st.booleans(), st.integers(0, 10_00_000_00))
    # The 16 paise became one, and then the rounding took two away from it.
    @example([(5, 400469), (18, 16)], False, 27080)
    def test_a_smaller_bill_has_exactly_that_total(self, amounts, is_same_state, most):
        bill = bill_of(amounts, is_same_state=is_same_state)
        smaller = at_most(bill, most, is_same_state=is_same_state)
        assert all(part.amount > 0 for part in smaller.parts)
        # Nobody keeps less than a rupee.
        assert smaller.total == min(most, bill.total) or (smaller.total == 0 and most < 100)

    @given(st.integers(0, 10**9), st.lists(st.integers(0, 10**9), min_size=1, max_size=6))
    def test_a_discount_is_split_without_losing_a_paisa(self, percent, shares):
        amount = min(percent, sum(shares))
        found = split(amount, shares)
        assert sum(found) == amount
        assert all(0 <= part <= share for part, share in zip(found, shares, strict=True))

    @given(amounts, st.booleans())
    def test_people_pay_whole_rupees_and_the_tax_stays_exact(self, amounts, is_same_state):
        bill = bill_of(amounts, is_same_state=is_same_state)
        assert bill.total % 100 == 0
        assert -50 < bill.rounding <= 50
        assert bill.amount == sum(amount for _, amount in amounts)

    @given(amounts, amounts)
    def test_adding_bills_keeps_every_paisa(self, first, second):
        one = bill_of(first, is_same_state=True)
        two = bill_of(second, is_same_state=True)
        assert (one + two).total == one.total + two.total
        assert (one + two).gst.cgst == one.gst.cgst + two.gst.cgst


@pytest.fixture
def shop(settings):
    settings.PRACTICE_PAYMENTS = True
    shop = shop_of(home())
    shop.is_open = True
    shop.gstin = "23ABCDE1234F1Z5"
    shop.save()
    return shop


@pytest.fixture
def both(shop):
    camera = make_product("Sony FX3", daily_price=3000_00, deposit=0)
    drone = make_product("Camera drone", daily_price=1000_00, deposit=0, gst_percent=5)
    return [camera, drone]


def wish(products, first=1, last=1, **more):
    lines = [{"product": product.slug, "quantity": 1} for product in products]
    return {"lines": lines, "first_day": day(first), "last_day": day(last), **more}


def at_the_counter(products, **more):
    customer = {"full_name": "Kabir Shah", "phone": "98260 00000"}
    data = wish(products, **{"customer": customer} | more)
    answer = api(make_manager()).post("/api/v1/rentals/", data)
    assert answer.status_code == 201, answer.json()
    return Rental.objects.get(reference=answer.json()["reference"])


def rates(taxes):
    return {
        one["percent"]: (one["amount"], one["cgst"] + one["sgst"] + one["igst"]) for one in taxes
    }


@pytest.mark.django_db
class TestRentingBoth:
    def test_each_has_its_own_rate(self, both):
        price = api(None).post("/api/v1/shops/home/quote/", wish(both, state="MP")).json()
        assert rates(price["taxes"]) == {18: (3000_00, 540_00), 5: (1000_00, 50_00)}
        assert (price["cgst"], price["sgst"], price["total"]) == (295_00, 295_00, 4590_00)
        elsewhere = api(None).post("/api/v1/shops/home/quote/", wish(both, state="MH")).json()
        assert (elsewhere["cgst"], elsewhere["igst"]) == (0, 590_00)

    def test_a_discount_lowers_both(self, both):
        """₹400 off ₹4,000: ₹300 from the camera, and ₹100 from the drone."""
        price = api(make_manager()).post("/api/v1/rentals/quote/", wish(both, discount=400_00))
        assert rates(price.json()["taxes"]) == {18: (2700_00, 486_00), 5: (900_00, 45_00)}

    def test_without_a_gst_number_there_is_no_tax(self, both, shop):
        shop.gstin = ""
        shop.save()
        price = api(None).post("/api/v1/shops/home/quote/", wish(both, state="MP")).json()
        assert rates(price["taxes"]) == {0: (4000_00, 0)}
        assert price["total"] == 4000_00

    def test_the_invoice_has_both_rates(self, both):
        rental = at_the_counter(both, discount=400_00)
        manage(rental, "payments", {"amount": rental.total, "provider": "cash"})
        assert hand_over(rental).json()["status"] == "OUT"
        content = Invoice.objects.get().content
        assert [
            (line["text"], line["amount"], line["gst_percent"]) for line in content["lines"]
        ] == [
            ("Rent of Sony FX3", 3000_00, 18),
            ("Rent of Camera drone", 1000_00, 5),
            ("Discount", -300_00, 18),
            ("Discount", -100_00, 5),
        ]
        assert rates(content["taxes"]) == {18: (2700_00, 486_00), 5: (900_00, 45_00)}
        assert content["total"] == rental.total == 4131_00
        assert money() == {
            "cash": 4131_00,
            "rent": -3600_00,
            "cgst": -265_50,
            "sgst": -265_50,
        }

    def test_more_days_have_the_same_rates(self, both):
        rental = at_the_counter(both)
        hand_over_unpaid(rental)
        answer = manage(rental, "extend", {"last_day": day(2)}).json()
        assert rates(answer["taxes"]) == {18: (6000_00, 1080_00), 5: (2000_00, 100_00)}
        newest = Invoice.objects.order_by("-number").first().content
        assert rates(newest["taxes"]) == {18: (3000_00, 540_00), 5: (1000_00, 50_00)}

    def test_only_what_was_late_decides_the_rate_of_the_fee(self, both):
        rental = at_the_counter(both)
        hand_over_unpaid(rental)
        camera = rental.checkouts.get(asset__product=both[0])
        api(make_manager()).post(f"/api/v1/checkouts/{camera.pk}/return/", {})
        two_days_ago = timezone.now() - timedelta(days=2)
        CheckOut.objects.filter(pk=camera.pk).update(
            checked_out_at=two_days_ago, returned_at=two_days_ago
        )
        bring_back(rental, days_late=2)
        assert (rental.late_fee, rental.fee_gst) == (1000_00, 50_00)
        manage(rental, "close", {"damage_fee": 0})
        last = Invoice.objects.order_by("-number").first().content
        assert rates(last["taxes"]) == {5: (1000_00, 50_00)}

    @pytest.fixture
    def too_late(self, shop):
        """Tomorrow morning is less than a day away in the evening, and more than that at night."""
        shop.free_cancellation_hours = 72
        shop.save()

    def test_cancelling_too_late_costs_a_day_of_each(self, both, too_late):
        rental = at_the_counter(both, first=1, last=3)
        manage(rental, "payments", {"amount": rental.total, "provider": "cash"})
        shown = api(None).get(link(rental.link_token)).json()
        assert shown["cancellation_fee"] == 4000_00
        api(None).post(link(rental.link_token, "cancel/"))
        content = Invoice.objects.get().content
        assert rates(content["taxes"]) == {18: (3000_00, 540_00), 5: (1000_00, 50_00)}

    def test_cancelling_never_costs_more_than_they_paid(self, both, too_late):
        rental = at_the_counter(both, first=1, last=3)
        manage(rental, "payments", {"amount": 1000_00, "provider": "cash"})
        api(None).post(link(rental.link_token, "cancel/"))
        content = Invoice.objects.get().content
        assert content["total"] == 1000_00
        assert set(rates(content["taxes"])) == {18, 5}


def hand_over_unpaid(rental):
    tags = list(rental.reservations.active().values_list("asset__asset_tag", flat=True))
    answer = manage(rental, "hand-over", {"asset_tags": tags, "pays_later": True})
    assert answer.status_code == 200, answer.json()


@pytest.mark.django_db
class TestWholeRupees:
    """₹999 a day is ₹1,178.82 with GST. Nobody at the counter has coins for that."""

    @pytest.fixture
    def rental(self, shop):
        rental = at_the_counter([make_product(daily_price=999_00, deposit=2000_00)])
        assert (rental.rent, rental.tax, rental.rounding) == (999_00, 179_82, 18)
        assert rental.total == 1179_00 + 2000_00
        return rental

    def test_they_pay_the_whole_total_and_nothing_is_open(self, rental):
        manage(rental, "payments", {"amount": 3179_00, "provider": "cash"})
        answer = hand_over(rental).json()
        assert (answer["status"], answer["owed"], answer["rounding"]) == ("OUT", 0, 18)
        content = Invoice.objects.get().content
        assert (content["amount"], content["rounding"], content["total"]) == (999_00, 18, 1179_00)
        assert money() == {
            "cash": 3179_00,
            "deposits": -2000_00,
            "rent": -999_00,
            "cgst": -89_91,
            "sgst": -89_91,
            "rounding": -18,
        }

    def test_a_late_fee_is_rounded_too(self, rental):
        manage(rental, "payments", {"amount": 3179_00, "provider": "cash"})
        hand_over(rental)
        bring_back(rental, days_late=2)
        assert (rental.late_fee, rental.fee_gst, rental.fee_rounding) == (999_00, 179_82, 18)
        answer = manage(rental, "close", {"damage_fee": 0, "pay_back_by": "cash"}).json()
        [refund] = answer["payments"][0]["refunds"]
        assert refund["amount"] == 2000_00 - 1179_00
        assert (answer["owed"], money()["cash"]) == (0, 2 * 1179_00)
        assert money()["rounding"] == -36

    def test_every_extension_is_rounded_by_itself(self, rental):
        hand_over_unpaid(rental)
        answer = manage(rental, "extend", {"last_day": day(2)}).json()
        assert (answer["rent"], answer["rounding"]) == (1998_00, 36)
        assert answer["owed"] == 2 * 1179_00 + 2000_00
        assert money()["receivable"] == answer["owed"]


@pytest.mark.django_db
class TestOldRentals:
    """From before there were rates: everything had 18%."""

    def test_they_still_say_what_they_cost(self, shop):
        rental = paid_rental(make_product(deposit=0), last=1)
        Rental.objects.filter(pk=rental.pk).update(taxes=[])
        rental.refresh_from_db()
        assert rental.bill.as_data() == [
            {"percent": 18, "amount": 1000_00, "cgst": 90_00, "sgst": 90_00, "igst": 0}
        ]
        hand_over(rental)
        bring_back(rental, days_late=2)
        Rental.objects.filter(pk=rental.pk).update(fee_taxes=[])
        manage(rental, "close", {"damage_fee": 0})
        last = Invoice.objects.order_by("-number").first().content
        assert rates(last["taxes"]) == {18: (1000_00, 180_00)}


@pytest.mark.django_db
class TestTheCatalog:
    def test_a_product_has_18_percent_unless_someone_says_something_else(self, both):
        manager = api(make_manager())
        camera, drone = both
        url = f"/api/v1/products/{camera.pk}/"
        assert manager.get(url).json()["gst_percent"] == 18
        assert manager.patch(url, {"gst_percent": 5}).json()["gst_percent"] == 5
        assert manager.patch(url, {"gst_percent": 17}).status_code == 400
        # A new price, or a new rate, is for new rentals.
        rental = at_the_counter([drone])
        manager.patch(f"/api/v1/products/{drone.pk}/", {"gst_percent": 18})
        assert rates(rental.bill.as_data()) == {5: (1000_00, 50_00)}

    def test_a_customers_gst_number_has_to_fit_their_state(self, both):
        """It decides between CGST with SGST, and IGST. So a mistake would be the wrong tax."""
        customer = CUSTOMER | {"gstin": "27ABCDE1234F1Z5"}
        url = "/api/v1/shops/home/rentals/"
        headers = {"Idempotency-Key": "gst-number-1"}
        wrong = api(None).post(url, wish(both, state="MP", customer=customer), headers=headers)
        assert wrong.status_code == 400
        assert "another state" in str(wrong.json()["errors"])
        right = api(None).post(url, wish(both, state="MH", customer=customer), headers=headers)
        assert right.status_code == 201
        known = Rental.objects.get().customer
        manager = api(make_manager())
        url = f"/api/v1/customers/{known.pk}/"
        assert manager.patch(url, {"state": "MP"}).status_code == 400
        assert manager.patch(url, {"note": "Always early"}).status_code == 200
