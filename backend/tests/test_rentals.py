"""Renting to customers, from the shop window to the last rupee of the deposit."""

import json
from datetime import timedelta
from itertools import count
from zoneinfo import ZoneInfo

import pytest
from django.core import mail
from django.utils import timezone

from companies.tenancy import for_all_companies
from core.models import Asset, CheckOut, Reservation
from events.models import Event
from money import books
from money.models import Account, Invoice, Payment, Posting, PracticeOrder, Refund
from money.providers import practice
from money.services import send_refund
from rentals import services
from rentals.models import Product, Rental, shop_of
from rentals.tasks import check_payments, practice_webhook, release_unpaid, remind_customers

from .factories import (
    api,
    home,
    in_days,
    make_asset,
    make_category,
    make_manager,
    make_member,
    make_owner,
)

pytestmark = pytest.mark.django_db

keys = count(1)
CUSTOMER = {
    "full_name": "Kabir Shah",
    "email": "kabir@example.com",
    "phone": "+91 98260 00000",
    "address": "12 MG Road, Indore",
}


@pytest.fixture(autouse=True)
def practice_money(settings):
    settings.PRACTICE_PAYMENTS = True


@pytest.fixture
def shop():
    shop = shop_of(home())
    shop.is_open = True
    shop.gstin = "23ABCDE1234F1Z5"
    shop.save()
    return shop


def make_product(name="Sony FX3", items=2, **fields):
    company = home()
    defaults = {"daily_price": 1000_00, "deposit": 5000_00, "is_published": True}
    product = Product.objects.create(
        company=company,
        name=name,
        slug=name.lower().replace(" ", "-"),
        category=make_category(company),
        **(defaults | fields),
    )
    for _ in range(items):
        make_asset(product=product, name=name)
    return product


def today():
    """In the shop's time zone. In London it can still be yesterday."""
    return timezone.localdate(timezone=ZoneInfo(home().timezone))


def day(number):
    return (today() + timedelta(days=number)).isoformat()


def rent(product, first=1, last=2, quantity=1, key=None, **customer):
    """What the browser sends when someone presses "Continue to payment"."""
    data = {
        "lines": [{"product": product.slug, "quantity": quantity}],
        "first_day": day(first),
        "last_day": day(last),
        "state": customer.pop("state", "MP"),
        "customer": CUSTOMER | customer,
    }
    headers = {"Idempotency-Key": key or f"browser-key-{next(keys)}"}
    return api(None).post("/api/v1/shops/home/rentals/", data, headers=headers)


def hold(product, **options):
    answer = rent(product, **options)
    assert answer.status_code == 201, answer.json()
    return answer.json()["token"]


def link(token, action=""):
    return f"/api/v1/rental-links/{token}/{action}"


def rental_of(token):
    return Rental.objects.by_link(token)


def pay(token):
    """Goes through the practice bank, and comes back with its proof."""
    start = api(None).post(link(token, "pay/")).json()
    order = PracticeOrder.objects.get(order_number=start["details"]["order_id"])
    proof = practice.pay(order) | {"order_number": order.order_number}
    return api(None).post(link(token, "paid/"), proof)


def paid_rental(product, **options):
    token = hold(product, **options)
    assert pay(token).json()["status"] == "CONFIRMED"
    return rental_of(token)


def manage(rental, action, data=None):
    manager = api(make_manager())
    return manager.post(f"/api/v1/rentals/{rental.reference}/{action}/", data or {})


def tags_of(rental):
    return sorted(rental.reservations.active().values_list("asset__asset_tag", flat=True))


def hand_over(rental, tags=None):
    return manage(rental, "hand-over", {"asset_tags": tags or tags_of(rental)})


def bring_back(rental, days_late=0):
    """Everything comes back, on the last day or later."""
    if days_late:
        early = rental.last_day - timedelta(days=days_late)
        Rental.objects.filter(pk=rental.pk).update(last_day=early, first_day=early)
    for checkout in rental.checkouts.filter(returned_at=None):
        answer = api(make_manager()).post(f"/api/v1/checkouts/{checkout.pk}/return/", {})
        assert answer.status_code == 200, answer.json()
    rental.refresh_from_db()


def money():
    """Every account that isn't empty."""
    return {name: amount for name, amount in books.balances(home().pk).items() if amount}


def send_refunds():
    for refund in Refund.objects.filter(status=Refund.Status.PENDING):
        send_refund(refund.pk)


class TestTheShop:
    def test_shows_what_is_free_and_what_it_costs(self, shop):
        camera = make_product(weekly_price=5000_00)
        make_product("Hidden", is_published=False)
        hold(camera, first=2, last=3)

        def offers(first, last):
            days = {"first_day": day(first), "last_day": day(last)}
            return api(None).get("/api/v1/shops/home/products/", days).json()

        [busy], [quiet] = offers(3, 4), offers(4, 9)
        assert (busy["free"], busy["rent"]) == (1, 2000_00)
        assert (quiet["free"], quiet["rent"]) == (2, 5000_00)

        details = api(None).get(f"/api/v1/shops/home/products/{camera.slug}/").json()
        free = {row["day"]: row["free"] for row in details["calendar"]}
        assert [free[day(number)] for number in range(1, 5)] == [2, 1, 1, 2]

    def test_a_price_has_the_right_tax(self, shop):
        make_product()

        def quote(state):
            data = {
                "lines": [{"product": "sony-fx3", "quantity": 2}],
                "first_day": day(1),
                "last_day": day(3),
                "state": state,
            }
            return api(None).post("/api/v1/shops/home/quote/", data).json()

        here, elsewhere = quote("MP"), quote("MH")
        assert (here["rent"], here["cgst"], here["sgst"]) == (6000_00, 540_00, 540_00)
        assert (elsewhere["cgst"], elsewhere["igst"]) == (0, 1080_00)
        assert here["total"] == elsewhere["total"] == 6000_00 + 1080_00 + 2 * 5000_00

    def test_a_closed_shop_shows_nothing(self):
        make_product()
        answer = api(None).get("/api/v1/shops/home/products/")
        assert answer.json()["code"] == "shop_is_closed"

    @pytest.mark.parametrize(("first", "last"), [(-1, 2), (3, 2), (1, 40), (190, 191)], ids=str)
    def test_refuses_days_that_make_no_sense(self, shop, first, last):
        assert rent(make_product(), first=first, last=last).json()["code"] == "invalid_days"

    def test_employees_and_customers_share_the_same_items(self, shop):
        camera = make_product(items=1)
        item = camera.items.get()
        member = api(make_member())
        booking = {
            "asset_tag": item.asset_tag,
            "starts_at": in_days(2).isoformat(),
            "ends_at": in_days(3).isoformat(),
        }
        assert member.post("/api/v1/reservations/", booking).status_code == 201
        assert rent(camera, first=1, last=4).json()["code"] == "not_enough_left"

        hold(camera, first=5, last=6)
        later = {**booking, "starts_at": in_days(5).isoformat(), "ends_at": in_days(6).isoformat()}
        assert member.post("/api/v1/reservations/", later).json()["code"] == "reservation_clash"


class TestPaying:
    def test_a_rental_from_start_to_end(self, shop, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            rental = paid_rental(make_product(), quantity=2)
        total = 2 * (2000_00 + 360_00 + 5000_00)
        assert (rental.status, rental.total) == ("CONFIRMED", total)
        assert money() == {"provider": total, "advances": -total}
        assert mail.outbox[-1].to == ["kabir@example.com"]
        assert rental.link_token in mail.outbox[-1].body

        assert hand_over(rental).json()["status"] == "OUT"
        assert money() == {
            "provider": total,
            "rent": -4000_00,
            "cgst": -360_00,
            "sgst": -360_00,
            "deposits": -10000_00,
        }

        bring_back(rental)
        assert (rental.status, rental.late_fee) == ("BACK", 0)
        assert manage(rental, "close").json()["status"] == "CLOSED"
        send_refunds()
        assert money() == {
            "provider": 4720_00,
            "rent": -4000_00,
            "cgst": -360_00,
            "sgst": -360_00,
        }
        assert Refund.objects.get().status == "DONE"
        assert not Asset.objects.exclude(status="AVAILABLE").exists()

    def test_pressing_pay_twice_makes_one_rental(self, shop):
        camera = make_product()
        first, second = rent(camera, key="the-same-key"), rent(camera, key="the-same-key")
        assert first.json() == second.json()
        assert Rental.objects.count() == 1

    def test_the_browser_and_the_bank_both_tell_us_and_it_counts_once(self, shop):
        token = hold(make_product())
        pay(token)
        order = PracticeOrder.objects.get()
        practice_webhook(order.order_number)
        practice_webhook(order.order_number)

        assert money()["provider"] == rental_of(token).total
        assert Event.objects.filter(type="rental.confirmed").count() == 1

    def test_a_lost_message_is_found_by_asking(self, shop):
        token = hold(make_product())
        api(None).post(link(token, "pay/"))
        order = PracticeOrder.objects.get()
        api(None).post(f"/api/v1/practice-bank/{order.order_number}/", {"outcome": "pay_silently"})
        assert rental_of(token).status == "HELD"

        Payment.objects.update(created_at=timezone.now() - timedelta(minutes=3))
        check_payments()
        assert rental_of(token).status == "CONFIRMED"

    def test_a_forged_proof_is_refused(self, shop):
        camera = make_product()
        cheap, other = hold(camera), hold(camera, first=5, last=20)
        for token in (cheap, other):
            api(None).post(link(token, "pay/"))
        orders = {o.amount: o for o in PracticeOrder.objects.all()}
        paid = orders[rental_of(cheap).total]
        proof = practice.pay(paid)

        # The proof of the cheap rental, for the expensive one.
        expensive = orders[rental_of(other).total].order_number
        answer = api(None).post(link(other, "paid/"), proof | {"order_number": expensive})
        assert answer.json()["code"] == "invalid_signature"
        # And the cheap one's order doesn't belong to the other rental at all.
        answer = api(None).post(link(other, "paid/"), proof | {"order_number": paid.order_number})
        assert answer.status_code == 404
        assert rental_of(other).status == "HELD"

    def test_a_webhook_without_the_right_signature_is_refused(self, shop):
        body = json.dumps({"event": "payment.captured", "payment": {}})
        answer = api(None).generic(
            "POST",
            "/api/v1/payment-webhooks/home/practice/",
            body,
            content_type="application/json",
            headers={"X-Practice-Signature": "nonsense"},
        )
        assert answer.json()["code"] == "invalid_signature"

    def test_a_link_can_not_be_guessed(self, shop):
        rental = rental_of(hold(make_product()))
        forged = f"{rental.public_id}.{'x' * 43}"
        assert api(None).get(link(forged)).status_code == 404
        assert api(None).get(link("nonsense")).status_code == 404


class TestNotPaying:
    def give_up(self):
        Rental.objects.update(held_until=timezone.now() - timedelta(seconds=1))
        release_unpaid()

    def test_others_get_the_items_after_a_quarter_of_an_hour(self, shop):
        camera = make_product(items=1)
        token = hold(camera)
        assert rent(camera).json()["code"] == "not_enough_left"
        release_unpaid()
        assert rental_of(token).status == "HELD"

        self.give_up()
        assert rental_of(token).status == "EXPIRED"
        assert rent(camera).status_code == 201

    def test_paying_late_works_if_the_items_are_still_free(self, shop):
        token = hold(make_product())
        self.give_up()
        rental = rental_of(token)
        payment = Payment.objects.create(
            company=home(), rental=rental, provider="practice", order_number="o1", amount=1
        )
        Payment.objects.update(amount=rental.total)
        payment.refresh_from_db()
        services.payment_arrived(payment, "p1")
        assert rental_of(token).status == "CONFIRMED"
        assert len(tags_of(rental)) == 1

    def test_paying_too_late_gives_all_the_money_back(self, shop):
        camera = make_product(items=1)
        token = hold(camera)
        start = api(None).post(link(token, "pay/")).json()
        self.give_up()
        hold(camera, email="faster@example.com")

        practice.pay(PracticeOrder.objects.get(order_number=start["details"]["order_id"]))
        check = Payment.objects.get(order_number=start["details"]["order_id"])
        services.payment_arrived(check, "pay_late")
        # The bank knows this payment by its own number.
        Payment.objects.filter(pk=check.pk).update(
            payment_number=PracticeOrder.objects.get(order_number=check.order_number).payment_number
        )

        assert rental_of(token).status == "EXPIRED"
        send_refunds()
        assert money() == {}
        assert Refund.objects.get().reason == "NOT_NEEDED"

    def test_nobody_can_keep_everything_without_paying(self, shop):
        camera = make_product(items=9)
        for _ in range(3):
            hold(camera)
        assert rent(camera).json()["code"] == "too_many_holds"


class TestCancelling:
    def test_early_it_costs_nothing(self, shop):
        rental = paid_rental(make_product(), first=5, last=6)
        answer = api(None).post(link(rental.link_token, "cancel/")).json()
        assert (answer["status"], answer["refunds"][0]["amount"]) == ("CANCELLED", rental.total)
        send_refunds()
        assert money() == {}
        assert not Reservation.objects.active().exists()

    def test_late_it_costs_one_day(self, shop):
        rental = paid_rental(make_product(), first=1, last=3)
        shop.free_cancellation_hours = 72
        shop.save()
        page = api(None).get(link(rental.link_token)).json()
        assert page["cancellation_fee"] == 1000_00

        api(None).post(link(rental.link_token, "cancel/"))
        send_refunds()
        assert money() == {
            "provider": 1180_00,
            "fees": -1000_00,
            "cgst": -90_00,
            "sgst": -90_00,
        }

    def test_when_the_company_cancels_everything_goes_back(self, shop):
        rental = paid_rental(make_product())
        shop.free_cancellation_hours = 72  # The customer would have to pay by now.
        shop.save()
        assert manage(rental, "cancel").json()["status"] == "CANCELLED"
        assert Refund.objects.get().amount == rental.total

    def test_someone_who_never_comes_pays_the_rent(self, shop):
        rental = paid_rental(make_product())
        past = timezone.now() - timedelta(days=3)
        Rental.objects.update(starts_at=past, ends_at=past + timedelta(days=1))
        release_unpaid()
        rental.refresh_from_db()
        assert rental.status == "CANCELLED"
        assert Refund.objects.get().amount == rental.deposit


class TestHandingOver:
    def test_any_of_the_same_items_will_do(self, shop):
        camera = make_product(items=3)
        first = paid_rental(camera, first=1, last=2)
        second = paid_rental(camera, first=1, last=2, email="second@example.com")
        assert not set(tags_of(first)) & set(tags_of(second))

        # They take the camera that was meant for the other customer.
        assert hand_over(first, tags_of(second)).status_code == 200
        assert len(tags_of(second)) == 1
        assert hand_over(second).status_code == 200
        assert CheckOut.objects.filter(returned_at=None).count() == 2

    def test_another_one_if_the_booked_one_is_broken(self, shop):
        """The booking is still on the broken item, and nobody at the counter knows that."""
        camera = make_product(items=2)
        rental = paid_rental(camera)
        [booked] = tags_of(rental)
        camera.items.filter(asset_tag=booked).update(status="MAINTENANCE")
        other = camera.items.exclude(asset_tag=booked).get()
        assert hand_over(rental, [other.asset_tag]).status_code == 200
        booking = rental.reservations.get()
        assert (booking.asset, booking.status) == (other, "FULFILLED")

    def test_not_the_one_that_an_employee_booked(self, shop):
        camera = make_product(items=2)
        rental = paid_rental(camera)
        [mine] = tags_of(rental)
        other = camera.items.exclude(asset_tag=mine).get()
        booking = {
            "asset_tag": other.asset_tag,
            "starts_at": in_days(1).isoformat(),
            "ends_at": in_days(2).isoformat(),
        }
        assert api(make_member()).post("/api/v1/reservations/", booking).status_code == 201
        assert hand_over(rental, [other.asset_tag]).json()["code"] == "kept_for_someone_else"

    def test_only_what_was_rented(self, shop):
        rental = paid_rental(make_product(), quantity=2)
        tags = tags_of(rental)
        other = make_asset()
        assert hand_over(rental, tags[:1]).json()["code"] == "wrong_items"
        assert hand_over(rental, [*tags, other.asset_tag]).json()["code"] == "wrong_items"
        assert hand_over(rental, [tags[0], "NOPE"]).json()["code"] == "wrong_items"
        assert hand_over(rental).status_code == 200
        assert hand_over(rental, tags).json()["code"] == "wrong_status"

    def test_invoices_have_numbers_without_gaps(self, shop):
        camera = make_product()
        for index in range(2):
            hand_over(paid_rental(camera, email=f"{index}@example.com"))
        invoices = list(Invoice.objects.order_by("number"))
        assert [invoice.number for invoice in invoices] == [1, 2]
        content = invoices[0].content
        assert (content["amount"], content["cgst"], content["total"]) == (
            2000_00,
            180_00,
            2360_00,
        )

    def test_everyone_sees_that_it_is_out_but_not_with_whom(self, shop):
        rental = paid_rental(make_product(items=1))
        hand_over(rental)

        def board(person):
            [item] = api(person).get("/api/v1/board/").json()["items"]
            return item["is_rented"], item["holder"]

        assert board(make_member()) == (True, "A customer")
        assert board(make_manager()) == (True, "Kabir Shah")


class TestComingBack:
    def test_a_late_return_comes_out_of_the_deposit(self, shop):
        rental = paid_rental(make_product())
        hand_over(rental)
        bring_back(rental, days_late=3)
        assert rental.late_fee == 1000_00 * (today() - rental.last_day).days

        manage(rental, "close", {"damage_fee": 500_00})
        send_refunds()
        rental.refresh_from_db()
        assert rental.fees == rental.late_fee * 118 // 100 + 500_00
        assert Refund.objects.get().amount == rental.deposit - rental.fees
        assert "deposits" not in money()
        assert Invoice.objects.count() == 2

    def test_what_the_deposit_does_not_cover_can_be_paid_later(self, shop):
        rental = paid_rental(make_product(deposit=100_00))
        hand_over(rental)
        bring_back(rental)
        manage(rental, "close", {"damage_fee": 700_00})
        assert money()["receivable"] == 600_00

        page = api(None).get(link(rental.link_token)).json()
        assert page["to_pay"] == 600_00
        assert pay(rental.link_token).json()["to_pay"] == 0
        assert "receivable" not in money()
        assert api(None).post(link(rental.link_token, "pay/")).json()["code"] == "nothing_to_pay"

    def test_a_reminder_goes_out_once(self, shop, monkeypatch):
        rental = paid_rental(make_product())
        hand_over(rental)
        evening = timezone.localtime(timezone=ZoneInfo(home().timezone)).replace(hour=17, minute=0)
        Rental.objects.update(
            last_day=(evening + timedelta(days=1)).date(), ends_at=evening + timedelta(hours=26)
        )
        monkeypatch.setattr("rentals.tasks.timezone.now", lambda: evening)
        before = len(mail.outbox)
        remind_customers()
        remind_customers()
        assert [m.subject.split(" (")[0] for m in mail.outbox[before:]] == [
            "Your rental ends tomorrow"
        ]


def test_the_books_always_add_up(shop):
    """Whatever happened above, PostgreSQL only accepted entries that balance."""
    rental = paid_rental(make_product())
    hand_over(rental)
    with for_all_companies():
        assert sum(Posting.objects.values_list("amount", flat=True)) == 0
    assert set(money()) <= set(Account.values)


class TestManagingTheShop:
    def test_a_product_and_its_items(self, shop):
        make_category(home(), "cameras")
        items = [make_asset().asset_tag for _ in range(3)]
        manager = api(make_manager())
        data = {"name": "Sony FX3", "category": "cameras", "daily_price": 2500_00}
        product = manager.post("/api/v1/products/", data).json()
        again = manager.post("/api/v1/products/", data).json()
        assert (product["slug"], again["slug"]) == ("sony-fx3", "sony-fx3-2")

        path = f"/api/v1/products/{product['id']}/"
        assert manager.put(f"{path}items/", {"asset_tags": items}).json()["items"] == items
        answer = manager.put(f"{path}items/", {"asset_tags": ["NOPE"]})
        assert answer.json()["code"] == "wrong_items"

        shown = "/api/v1/shops/home/products/sony-fx3/"
        assert api(None).get(shown).status_code == 404
        manager.patch(path, {"is_published": True, "name": "Sony FX3 with a cage"})
        assert api(None).get(shown).json()["offer"]["name"] == "Sony FX3 with a cage"

    def test_an_item_that_someone_rented_stays_with_its_product(self, shop):
        camera = make_product(items=1)
        hold(camera)
        manager = api(make_manager())
        path = f"/api/v1/products/{camera.pk}/items/"
        assert manager.put(path, {"asset_tags": []}).json()["code"] == "kept_for_someone_else"

    def test_a_booking_of_a_customer_can_only_be_cancelled_with_the_rental(self, shop):
        rental = paid_rental(make_product())
        booking = rental.reservations.get()
        answer = api(make_manager()).post(f"/api/v1/reservations/{booking.pk}/cancel/")
        assert answer.json()["code"] == "belongs_to_rental"

    def test_a_gst_number_has_to_fit_the_state(self, shop):
        manager = api(make_owner())
        wrong = manager.patch("/api/v1/shop/", {"gstin": "27ABCDE1234F1Z5"})
        assert set(wrong.json()["errors"]) == {"gstin"}
        assert manager.patch("/api/v1/shop/", {"gstin": "nonsense"}).status_code == 400
        hours = {"opens_at": "20:00", "closes_at": "09:00"}
        assert set(manager.patch("/api/v1/shop/", hours).json()["errors"]) == {"closes_at"}

    def test_rentals_can_be_found_by_name_and_status(self, shop):
        camera = make_product(items=3)
        paid = paid_rental(camera, full_name="Meena Joshi", email="meena@example.com")
        hold(camera)
        manager = api(make_manager())

        def found(**query):
            rows = manager.get("/api/v1/rentals/", query).json()["results"]
            return [row["reference"] for row in rows]

        assert found(search="meena") == found(status="CONFIRMED") == [paid.reference]
        assert len(found()) == 2
        details = manager.get(f"/api/v1/rentals/{paid.reference}/").json()
        assert details["summary"] == "Sony FX3"
        assert [item["asset_tag"] for item in details["booked_items"]] == tags_of(paid)
        assert details["payments"][0]["status"] == "PAID"

    def test_searching_the_shop(self, shop):
        make_product("Sony FX3", description="A cinema camera")
        make_product("Tripod")
        path = "/api/v1/shops/home/products/"

        def names(**query):
            return [offer["name"] for offer in api(None).get(path, query).json()]

        assert names() == ["Sony FX3", "Tripod"]
        assert names(q="cinema") == names(category="cameras", q="sony") == ["Sony FX3"]
        assert names(q="helicopter") == []
        assert api(None).get(path, {"first_day": day(1)}).status_code == 400


def test_amounts_are_written_as_in_india():
    from rentals.mail import rupees

    assert [rupees(n) for n in (0, 5, 1050, 125_000_00, 1_23_45_678_90)] == [
        "₹0",
        "₹0.05",
        "₹10.50",
        "₹1,25,000",
        "₹1,23,45,678.90",
    ]


def test_a_customer_can_look_around_for_a_while(shop):
    """One page of the shop needs a few requests, and people open many pages."""
    make_product()
    answers = {api(None).get("/api/v1/shops/home/").status_code for _ in range(60)}
    assert answers == {200}
